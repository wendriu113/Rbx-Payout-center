"""Consulta a API do Roblox e executa os comandos de iniciar.bat."""

import csv
import sqlite3
import sys
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from time import sleep

import requests

import banco
import icones

USUARIO = "https://users.roblox.com/v1/users/authenticated"
TRANSACOES = "https://apis.roblox.com/transaction-records/v1/users/{usuario}/transactions"
ITENS_POR_PAGINA = 100
INTERVALO = 5 * 60
INTERVALO_REVISAO = 30 * 60


@dataclass(frozen=True)
class Pagamento:
    identificador: str
    valor: int
    pendente: bool
    grupo_id: int
    grupo_nome: str = field(compare=False)
    criado_em: str


@dataclass(frozen=True)
class Resultado:
    recebido: int
    pendente: int
    quantidade: int
    paginas: int
    aviso: str | None = None


class PaginaRecusada(RuntimeError):
    """O Roblox recusou a continuação enviada pela página anterior."""


class FalhaTemporaria(RuntimeError):
    """A leitura pode ser retomada no próximo intervalo."""


class SessaoRoblox(requests.Session):
    """Descarta os cookies mesmo quando o painel mantém o monitor encerrado."""

    def close(self):
        self.cookies.clear()
        super().close()


def abrir_sessao() -> requests.Session:
    if not sys.stdin or not sys.stdin.isatty():
        raise RuntimeError("Abra o programa em um terminal interativo.")
    try:
        valor = input("Cookie .ROBLOSECURITY (visível no terminal, não compartilhe a tela): ")
    except (EOFError, OSError):
        raise RuntimeError("Não foi possível ler o cookie.") from None
    return sessao_local(valor)


def sessao_local(valor: str) -> requests.Session:
    valor = valor.strip().removeprefix(".ROBLOSECURITY=")
    if not valor:
        raise RuntimeError("O cookie .ROBLOSECURITY é obrigatório para consultar o Roblox.")
    if not valor.isascii() or not valor.isprintable() or any(c in valor for c in ' ;,"\\'):
        raise RuntimeError("Formato de cookie inválido. Informe apenas o valor da sessão.")

    # O cliente é temporário e restrito aos dois hosts usados para a consulta.
    sessao = SessaoRoblox()
    sessao.trust_env = False
    for host in ("users.roblox.com", "apis.roblox.com"):
        sessao.cookies.set(".ROBLOSECURITY", valor, domain=host, path="/", secure=True)
    return sessao


def perfil_atual(contexto: requests.Session) -> dict:
    """Confirma a identidade antes de consultar o histórico dessa conta."""
    resposta = contexto.get(USUARIO, timeout=15, allow_redirects=False)
    try:
        if resposta.status_code == 401:
            raise RuntimeError("Cookie inválido ou expirado. Nenhum histórico foi consultado.")
        if resposta.status_code != 200:
            raise RuntimeError(f"Não foi possível verificar a sessão (HTTP {resposta.status_code}).")
        try:
            dados = resposta.json()
        except ValueError:
            dados = None
        identificador = dados.get("id") if isinstance(dados, dict) else None
        if type(identificador) is not int or identificador <= 0:
            raise RuntimeError("Resposta de autenticação inválida.")
        return {"id": identificador, "nome": dados.get("name") or ""}
    finally:
        resposta.close()


def ler_pagamento(item: dict) -> Pagamento:
    """Rejeita registros incompletos ou de outro tipo antes de somar valores."""
    if not isinstance(item, dict):
        raise RuntimeError("Registro de pagamento inválido.")
    origem = item.get("agent")
    moeda = item.get("currency")
    # O filtro Community Payouts retorna o tipo interno Group Revenue Payout.
    if (
        item.get("transactionType") not in ("Group Revenue Payout", "Group Payout", "Community Payout")
        or not isinstance(origem, dict)
        or origem.get("type") != "Group"
        or not isinstance(moeda, dict)
        or moeda.get("type") != "Robux"
    ):
        raise RuntimeError("Transação inesperada no filtro de pagamentos de grupos.")

    identificador = item.get("idHash")
    valor = moeda.get("amount")
    pendente = item.get("isPending")
    if not isinstance(identificador, str) or not identificador.strip():
        raise RuntimeError("Pagamento sem identificador válido.")
    if type(valor) is not int or valor <= 0:
        raise RuntimeError("Valor de pagamento inválido.")
    if not isinstance(pendente, bool):
        raise RuntimeError("Não foi possível confirmar o status do pagamento.")
    grupo_id = origem.get("id")
    nome = origem.get("name")
    criado = item.get("created")
    if type(grupo_id) is not int or grupo_id <= 0:
        raise RuntimeError("Pagamento sem ID de grupo válido.")
    if not isinstance(criado, str) or not criado.strip():
        raise RuntimeError("Pagamento sem data válida.")
    nome = " ".join(nome.split()) if isinstance(nome, str) else ""
    nome = "".join(c for c in nome if c.isprintable())
    return Pagamento(identificador, valor, pendente, grupo_id, nome or "Grupo sem nome", criado)


def espera_do_servidor(cabecalhos: dict[str, str], padrao: int) -> int:
    tempos = [cabecalhos.get(nome, "") for nome in ("retry-after", "x-ratelimit-reset")]
    return max((int(t) + 1 for t in tempos if t.isdecimal()), default=padrao)


def consultar_pagina(
    contexto: requests.Session, usuario: int, cursor: str | None
) -> tuple[list[Pagamento], str | None, int]:
    params = {
        "limit": ITENS_POR_PAGINA,
        "transactionType": "GroupPayout",
        "itemPricingType": "PaidAndLimited",
    }
    if cursor is not None:
        params["cursor"] = cursor

    for tentativa in range(3):
        resposta = None
        try:
            resposta = contexto.get(
                TRANSACOES.format(usuario=usuario), params=params, timeout=30, allow_redirects=False
            )
            if resposta.status_code == 200:
                dados = resposta.json()
                cabecalhos = resposta.headers
                break
            if resposta.status_code == 401:
                raise RuntimeError("Sessão expirada. Execute o programa novamente.")
            if resposta.status_code == 400 and cursor is not None:
                if "out of bounds" in resposta.text.lower():
                    raise PaginaRecusada("O Roblox informou que a consulta excede o limite (HTTP 400).")
                raise PaginaRecusada("O Roblox recusou a próxima página (HTTP 400).")
            if resposta.status_code not in (429, 500, 502, 503, 504):
                raise RuntimeError(f"Falha ao consultar pagamentos (HTTP {resposta.status_code}).")
            if tentativa == 2:
                raise FalhaTemporaria(f"Serviço indisponível (HTTP {resposta.status_code}).")
            motivo = f"HTTP {resposta.status_code}"
            padrao = 60 if resposta.status_code == 429 else 5 * 2**tentativa
            segundos = espera_do_servidor(resposta.headers, padrao)
        except ValueError:
            raise RuntimeError("O Roblox não retornou JSON válido.") from None
        except requests.RequestException as erro:
            motivo = "Tempo esgotado" if isinstance(erro, requests.Timeout) else "Falha de conexão"
            if tentativa == 2:
                raise FalhaTemporaria(f"{motivo} após três tentativas na mesma página.") from None
            segundos = 5 * 2**tentativa
        finally:
            if resposta is not None:
                resposta.close()
        print(f"{motivo}. Nova tentativa na mesma página em {segundos}s.", flush=True)
        sleep(segundos)

    if not isinstance(dados, dict) or not isinstance(dados.get("data"), list):
        raise RuntimeError("Resposta sem lista de transações válida.")
    if cursor is None and dados.get("previousPageCursor") is not None:
        raise RuntimeError("A consulta não começou na primeira página.")
    if "nextPageCursor" not in dados:
        raise RuntimeError("Resposta sem informação de próxima página.")
    proximo = dados["nextPageCursor"]
    if proximo is not None and (not isinstance(proximo, str) or not proximo.strip()):
        raise RuntimeError("Cursor de próxima página inválido.")
    espera = 0
    if cabecalhos.get("x-ratelimit-remaining") == "0":
        espera = espera_do_servidor(cabecalhos, 60)
    return [ler_pagamento(item) for item in dados["data"]], proximo, espera


def consultar_historico(contexto: requests.Session, usuario: int, db: sqlite3.Connection) -> Resultado:
    """Na carga inicial, salva cada página e sinaliza limites do histórico."""
    consulta = banco.iniciar(db, usuario)
    pagamentos: dict[str, Pagamento] = {}
    cursores: set[str] = set()
    cursor = None
    paginas = 0
    registros = 0
    aviso = None
    while True:
        try:
            itens, cursor, espera = consultar_pagina(contexto, usuario, cursor)
        except PaginaRecusada as erro:
            if not pagamentos:
                raise
            aviso = f"Página {paginas + 1}. {erro}"
            break
        except FalhaTemporaria:
            # O monitor distingue falhas recuperáveis de erros de validação.
            raise
        except RuntimeError as erro:
            raise RuntimeError(f"Página {paginas + 1}. {erro}") from None
        paginas += 1
        registros += len(itens)
        for item in itens:
            instante(item.criado_em)
            anterior = pagamentos.setdefault(item.identificador, item)
            if anterior != item:
                raise RuntimeError("O mesmo pagamento apareceu com valores ou status diferentes.")
        banco.salvar_pagina(db, usuario, consulta, paginas, itens)
        if cursor is None:
            # Nessas fronteiras de paginação, a API pode omitir registros antigos.
            if registros in (9_900, 10_000):
                aviso = f"A consulta terminou em {formatar(registros)} registros. Pode haver pagamentos anteriores."
            break
        if cursor in cursores:
            raise RuntimeError("O Roblox repetiu um cursor de paginação.")
        cursores.add(cursor)
        if espera:
            print(
                f"Página {paginas} com {len(itens)} itens. Aguardando {espera}s pelo limite do Roblox.",
                flush=True,
            )
            sleep(espera)

    resultado = Resultado(
        recebido=sum(p.valor for p in pagamentos.values() if not p.pendente),
        pendente=sum(p.valor for p in pagamentos.values() if p.pendente),
        quantidade=len(pagamentos),
        paginas=paginas,
        aviso=aviso,
    )
    return banco.finalizar(db, consulta, resultado)


def formatar(numero: int) -> str:
    return f"{numero:,}".replace(",", ".")


def instante(texto):
    try:
        data = datetime.fromisoformat(texto)
        if data.tzinfo is None:
            raise ValueError
        return data
    except (ValueError, TypeError):
        raise RuntimeError("Data do pagamento sem horário ou fuso válido.") from None


def atualizar(contexto, usuario, db, revisar=False):
    """Compara as páginas recentes com o SQLite e registra só as diferenças."""
    anterior = banco.ultima_consulta(db, usuario)
    if anterior is None or not anterior["fim"]:
        consultar_historico(contexto, usuario, db)
        return True

    inicio = db.execute("SELECT CURRENT_TIMESTAMP").fetchone()[0]
    referencia = banco.limite(db, usuario, revisar)
    corte = instante(referencia) if referencia else None
    cursor = None
    cursores = set()
    vistos = {}
    mudancas = []
    paginas = 0
    cruzou = False
    while True:
        itens, cursor, espera = consultar_pagina(contexto, usuario, cursor)
        paginas += 1
        salvos = banco.conhecidos(db, usuario, itens)
        for item in itens:
            if item.identificador in vistos:
                if vistos[item.identificador] != item:
                    raise RuntimeError("O mesmo pagamento mudou durante a leitura.")
                continue
            vistos[item.identificador] = item
            criado = instante(item.criado_em)
            antigo = salvos.get(item.identificador)
            if antigo is None:
                mudancas.append((item, None))
                continue
            if (item.grupo_id != antigo["grupo_id"] or item.valor != antigo["valor"]
                    or criado != instante(antigo["criado_em"])):
                raise RuntimeError("Um pagamento já salvo mudou de grupo, valor ou data.")
            if item.pendente != antigo["pendente"]:
                mudancas.append((item, antigo["pendente"]))
            # A página pode terminar com vários pagamentos no mesmo instante.
            if corte is not None and criado < corte:
                cruzou = True
        if cursor is None or cruzou:
            break
        if cursor in cursores:
            raise RuntimeError("O Roblox repetiu um cursor de paginação.")
        cursores.add(cursor)
        if espera:
            print(f"Aguardando {espera}s pelo limite do Roblox.", flush=True)
            sleep(espera)

    banco.registrar_atualizacao(db, usuario, anterior, inicio, paginas, mudancas, revisar)
    return bool(mudancas)


def exibir_horarios(db, usuario, quantidade=8):
    linhas = banco.ultimas_atualizacoes(db, usuario, quantidade)
    if not linhas:
        return
    print("\nAtualizações em horário local. Valores em Robux.")
    print(f"{'Data e hora':<19} {'Pág.':>4} {'Novos':>6} {'Recebidos':>11} {'Pendentes':>11}"
          f" {'Liberados':>11} {'Reabertos':>10}")
    for r in linhas:
        print(f"{r['data']} {r['paginas']:>4} {formatar(r['novos']):>6} "
              f"{formatar(r['recebidos']):>11} {formatar(r['pendentes']):>11} "
              f"{formatar(r['liberados']):>11} {formatar(r['reabertos']):>10}")


def escrever_csv(db, usuario, saida):
    csv_saida = csv.writer(saida, delimiter=";")
    csv_saida.writerow(["Data e hora local", "Consulta", "Tipo", "Páginas", "ID do grupo",
                        "Grupo", "Novos pagamentos", "Novos recebidos (Robux)",
                        "Novos pendentes (Robux)", "Liberados (Robux)", "Reabertos (Robux)"])
    for r in db.execute("""
        SELECT * FROM atualizacoes WHERE usuario_id = ?
        ORDER BY consulta_id DESC, grupo_id
    """, (usuario,)):
        nome = r["nome"] or ""
        if nome.startswith(("=", "+", "-", "@")):
            nome = "'" + nome
        csv_saida.writerow([r["horario"], r["consulta_id"], r["origem"], r["paginas"],
                            r["grupo_id"], nome, r["novos"], r["recebidos"], r["pendentes"],
                            r["liberados"], r["reabertos"]])


def exportar_horarios(db, usuario):
    arquivo = banco.DADOS / "atualizacoes.csv"
    temporario = arquivo.with_suffix(".csv.tmp")
    try:
        with temporario.open("w", encoding="utf-8-sig", newline="") as saida:
            escrever_csv(db, usuario, saida)
        temporario.replace(arquivo)
    except OSError as erro:
        print(f"Horários salvos no SQLite. Não foi possível atualizar o CSV. {erro}")


def mostrar_salvos(db, usuario=None) -> int:
    consulta = banco.ultima_consulta(db, usuario)
    if consulta is None or (not consulta["fim"] and not consulta["paginas"]):
        print("Ainda não há uma consulta disponível. Execute iniciar.bat para atualizar.")
        return 1
    grupos = banco.listar_grupos(db, consulta["usuario_id"])
    aviso = consulta["aviso"] if consulta["fim"] else "A consulta não foi finalizada."
    if aviso and consulta["origem"] != "Roblox":
        aviso = "A consulta inicial não alcançou o fim do histórico."

    print(f"\nPagamentos salvos em {consulta['data']}")
    if aviso:
        print(f"HISTÓRICO INCOMPLETO. {aviso.strip()}")
    if consulta["origem"] == "Novos":
        print("Pendências fora das páginas consultadas mantêm o último status salvo.")
    print(f"{'ID do grupo':<14} {'Recebido':>13} {'Pendente':>12} {'Pagamentos':>12}  Grupo")
    for g in grupos:
        print(f"{g['grupo_id']:<14} {formatar(g['recebido']):>13} {formatar(g['pendente']):>12}"
              f" {formatar(g['quantidade']):>12}  {g['nome']}")
    recebido = sum(g['recebido'] for g in grupos)
    pendente = sum(g['pendente'] for g in grupos)
    quantidade = sum(g['quantidade'] for g in grupos)
    if aviso:
        print(f"\nRecebido (parcial): {formatar(recebido)} Robux")
        print(f"Pendente (parcial): {formatar(pendente)} Robux")
        print(f"Pagamentos únicos salvos: {formatar(quantidade)}")
    else:
        print(f"\nTotal recebido: {formatar(recebido)} Robux")
        print(f"Total pendente: {formatar(pendente)} Robux")
        print(f"Quantidade de pagamentos: {formatar(quantidade)}")
    print(f"Páginas na última consulta: {formatar(consulta['paginas'])}")
    exibir_horarios(db, consulta["usuario_id"])
    exportar_horarios(db, consulta["usuario_id"])
    try:
        from relatorio import gerar_pdf

        destino = banco.DADOS / "grupos.pdf"
        destino.write_bytes(gerar_pdf(grupos, consulta["data"], bool(aviso)))
        print(f"Relatório com imagens: {destino}")
        pasta = banco.DADOS / "icones"
        pasta.mkdir(exist_ok=True)
        for g in grupos:
            if g["icone_png"]:
                (pasta / f"{g['grupo_id']}.png").write_bytes(g["icone_png"])
        faltantes = sum(not g["icone_png"] for g in grupos)
        if faltantes:
            print(f"Grupos sem ícone disponível: {faltantes}")
    except (ImportError, OSError, ValueError) as erro:
        print(f"Dados salvos. Não foi possível atualizar o PDF ou as imagens. {erro}")
        return 1
    return int(bool(aviso))


def revisao_devida(db, usuario):
    return db.execute("""
        SELECT COALESCE(unixepoch() - unixepoch(MAX(fim)) >= ?, 1)
        FROM consultas WHERE usuario_id = ? AND origem = 'Pendências'
    """, (INTERVALO_REVISAO, usuario)).fetchone()[0] == 1


def sincronizar(contexto, usuario, db, revisar, continuo=True):
    """Se a revisão atingir o limite da API, mantém a busca de novidades no monitor."""
    try:
        return atualizar(contexto, usuario, db, revisar), ""
    except PaginaRecusada as erro:
        if not continuo or not revisar:
            raise
        aviso = f"Revisão incompleta. {erro} Mantendo os estados anteriores."
        return atualizar(contexto, usuario, db, False), aviso


def monitorar(contexto, usuario, db, intervalo, revisar):
    """Executa uma consulta ou repete o ciclo enquanto o terminal estiver aberto."""
    if intervalo:
        print(f"Novidades a cada {intervalo // 60} min. Revisão de pendências a cada "
              f"{INTERVALO_REVISAO // 60} min. Ctrl+C para encerrar.")
    primeira = True
    while True:
        try:
            conferir = revisar or (bool(intervalo) and revisao_devida(db, usuario))
            if conferir:
                print("Conferindo novidades e pendências antigas...", flush=True)
            mudou, aviso = sincronizar(contexto, usuario, db, conferir, continuo=bool(intervalo))
            if aviso:
                print(aviso)
        except FalhaTemporaria as erro:
            if not intervalo:
                raise
            print(f"{datetime.now():%d/%m/%Y %H:%M:%S}  {erro} A referência anterior foi mantida.")
        else:
            if primeira or mudou:
                try:
                    icones.atualizar(db, usuario)
                except requests.RequestException:
                    print("Não foi possível atualizar as imagens dos grupos.")
                codigo = mostrar_salvos(db, usuario)
                if not intervalo:
                    return codigo
            else:
                horario = banco.ultima_consulta(db, usuario)["data"]
                print(f"{horario}  Nenhum pagamento novo ou mudança de status.")
                exportar_horarios(db, usuario)
            primeira = False
        proxima = datetime.now() + timedelta(seconds=intervalo)
        print(f"Próxima consulta às {proxima:%H:%M:%S}. Ctrl+C para encerrar.", flush=True)
        sleep(intervalo)


def main(somente_salvos=False, *, intervalo=0, revisar=False, validar=False) -> int:
    try:
        if somente_salvos:
            with closing(banco.abrir()) as db:
                return mostrar_salvos(db)
        with abrir_sessao() as contexto:
            usuario = perfil_atual(contexto)["id"]
            print("Sessão confirmada pelo Roblox.")
            if validar:
                consultar_pagina(contexto, usuario, None)
                print("Acesso ao histórico confirmado. Nenhum dado foi gravado.")
                return 0
            print(f"Consultando até {ITENS_POR_PAGINA} itens por página...", flush=True)
            with closing(banco.abrir()) as db:
                return monitorar(contexto, usuario, db, intervalo, revisar)
    except sqlite3.Error as erro:
        print(f"Não foi possível salvar os pagamentos no banco local. {erro}")
    except RuntimeError as erro:
        print(f"Erro: {erro}")
    except requests.Timeout:
        print("Tempo de conexão esgotado. Confira a internet e tente novamente.")
    except requests.RequestException:
        print("Falha na conexão com o Roblox. Verifique a rede e tente novamente.")
    except KeyboardInterrupt:
        print("Consulta encerrada. Os dados já salvos foram mantidos.")
        return 0
    print("Consulta incompleta. Consulte os dados locais com iniciar.bat --salvos.")
    return 1


if __name__ == "__main__":
    opcao = sys.argv[1] if len(sys.argv) > 1 else ""
    if opcao not in ("", "--salvos", "--uma-vez", "--pendentes", "--validar"):
        raise SystemExit("Use iniciar.bat, --salvos, --uma-vez, --pendentes ou --validar.")
    raise SystemExit(main(opcao == "--salvos", intervalo=0 if opcao else INTERVALO,
                          revisar=opcao == "--pendentes", validar=opcao == "--validar"))
