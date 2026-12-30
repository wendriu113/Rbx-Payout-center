"""Painel local de uso individual. As sessões existem apenas no processo do terminal."""
import base64
import io
import json
import sqlite3
import sys
import threading
import time
import webbrowser
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import requests
import banco
import main
import icones
import relatorio

WEB = Path(__file__).parent / "interface"
CONFIG = banco.DADOS / "perfis.json"
PORTA = 8765
# A trava protege o estado compartilhado. Cada aba confirma seus próprios perfis.
trava = threading.RLock()
monitores = {}
abas = {}
perfis = {}


def ler():
    """Usa uma visão consistente do banco durante toda a leitura da página."""
    db = sqlite3.connect(banco.ARQUIVO.as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    db.execute("BEGIN")
    return db


def salvar(uid, dados):
    novo = {**perfis, uid: dados}
    tmp = CONFIG.with_suffix(".tmp")
    tmp.write_text(json.dumps(novo, ensure_ascii=False), encoding="utf8")
    tmp.replace(CONFIG)
    perfis.update(novo)


def imagem(png):
    return "data:image/png;base64," + base64.b64encode(png).decode() if png else ""


def avatar(uid):
    with requests.Session() as http:
        http.trust_env = False
        try:
            dados = icones.baixar(http, "https://thumbnails.roblox.com/v1/users/avatar-headshot",
                                   dict(userIds=uid, size="150x150", format="Png", isCircular="false"))
            url = dados["data"][0]["imageUrl"]
            if url and url.startswith("https://") and (urlsplit(url).hostname or "").endswith(".rbxcdn.com"):
                png = icones.baixar(http, url)
                if png and len(png) < 150000 and png.startswith(b"\x89PNG"):
                    return imagem(png)
        except (requests.RequestException, KeyError, ValueError, TypeError, IndexError):
            pass
    return ""


class Monitor:
    """Um monitor por conta, mesmo que ela esteja aberta em várias abas."""

    def __init__(self, uid, sessao):
        self.uid = uid
        self.sessao = sessao
        self.evento = threading.Event()
        self.revisar_agora = True
        self.parar = False
        self.ocupado = True
        self.proxima = None
        self.erro = ""

    def executar(self):
        with self.sessao:
            while not self.parar:
                self.ocupado = True
                self.erro = ""
                try:
                    with closing(banco.abrir()) as db:
                        revisar = self.revisar_agora or main.revisao_devida(db, self.uid)
                        self.revisar_agora = False
                        _, self.erro = main.sincronizar(self.sessao, self.uid, db, revisar)
                        icones.atualizar(db, self.uid)
                except (main.FalhaTemporaria, requests.RequestException, sqlite3.Error):
                    self.erro = "Falha temporária. Nova tentativa em 5 minutos."
                except RuntimeError as erro:
                    self.erro = str(erro)
                    self.parar = True
                except Exception:
                    self.erro = "Monitor interrompido. Reconecte a conta."
                    self.parar = True
                self.proxima = None if self.parar else int(time.time()) + main.INTERVALO
                self.ocupado = False
                if self.parar:
                    break
                self.evento.wait(main.INTERVALO)
                self.evento.clear()


def conectar(alvo, cancelar, sessao, entrada, permitidas):
    """Valida a conta em segundo plano e descarta respostas de tentativas canceladas."""
    resultado = {}
    try:
        if cancelar.is_set():
            return
        p = main.perfil_atual(sessao)
        uid = p["id"]
        with trava:
            if cancelar.is_set():
                return
            if alvo and alvo != uid:
                raise RuntimeError("A sessão pertence a outra conta.")
            if not alvo and uid in permitidas:
                raise RuntimeError("Conta já cadastrada. Use Conectar no perfil existente.")
            p["alias"] = perfis.get(uid, {}).get("alias", "")
        p["avatar"] = avatar(uid)
        resultado = dict(perfil=p, sessao=sessao)
    except RuntimeError as erro:
        resultado = dict(erro=str(erro))
    except Exception:
        resultado = dict(erro="Não foi possível confirmar a conta. Tente novamente.")
    finally:
        with trava:
            if entrada.get("cancelar") is cancelar and not cancelar.is_set():
                entrada.update(resultado, aguardando=False)
                if "sessao" in resultado:
                    sessao = None
        if sessao:
            sessao.close()


def estado(db, entrada, permitidas):
    """Expõe à aba apenas perfis autorizados e campos públicos da conexão."""
    lista = []
    for uid in sorted(permitidas):
        perfil = perfis.get(uid)
        if not perfil or perfil.get("oculto"):
            continue
        c = banco.ultima_consulta(db, uid)
        m = monitores.get(uid)
        lista.append({
            "id": uid,
            "nome": perfil.get("nome", ""),
            "alias": perfil.get("alias", ""),
            "avatar": perfil.get("avatar", ""),
            "ultima": c["data"] if c else "",
            "versao": [c["id"], c["paginas"], c["fim"]] if c else [],
            "online": bool(m and not m.parar),
            "ocupado": bool(m and m.ocupado),
            "proxima": m.proxima if m else None,
            "erro": m.erro if m else "",
        })
    campos = ("alvo", "aguardando", "perfil", "erro")
    return dict(sessaoLocal=True, porAba=True, perfis=lista,
                entrada={k: entrada[k] for k in campos if k in entrada})


def cancelar_entrada(entrada):
    if entrada:
        entrada["cancelar"].set()
        if entrada.get("sessao"):
            entrada["sessao"].close()
        entrada.clear()


def comando(acao, uid, body, entrada, permitidas):
    alias = str(body.get("alias", "")).strip()[:40]
    if acao == "conectar":
        if entrada:
            if entrada["alvo"] == uid:
                return {"ok": True}
            raise ValueError("Finalize ou cancele a conexão da outra conta.")
        if uid in monitores and not monitores[uid].parar:
            raise ValueError("Esta conta já está conectada.")
        valor = body.pop("sessao", None)
        if not isinstance(valor, str) or not 0 < len(valor) <= 8192:
            raise ValueError("Informe a sessão da sua conta.")
        try:
            sessao = main.sessao_local(valor)
        except RuntimeError as erro:
            raise ValueError(str(erro)) from None
        cancelar = threading.Event()
        entrada.update(aguardando=True, alvo=uid, cancelar=cancelar)
        threading.Thread(target=conectar, args=(uid, cancelar, sessao, entrada, permitidas), daemon=True).start()
    elif acao == "cancelar":
        cancelar_entrada(entrada)
    elif acao == "confirmar":
        p = entrada.get("perfil")
        if not p or p["id"] != uid:
            raise ValueError("Valide a conta primeiro.")
        salvar(uid, dict(p, alias=alias))
        permitidas.add(uid)
        if uid in monitores and not monitores[uid].parar:
            cancelar_entrada(entrada)
            return {"ok": True}
        m = monitores[uid] = Monitor(uid, entrada["sessao"])
        entrada.clear()
        threading.Thread(target=m.executar, daemon=True).start()
    elif acao == "editar":
        salvar(uid, dict(perfis[uid], alias=alias))
    elif acao == "remover":
        m = monitores.get(uid)
        if m and m.ocupado:
            raise ValueError("Aguarde o término da consulta antes de remover.")
        if entrada.get("alvo") == uid:
            raise ValueError("Cancele a conexão antes de remover.")
        salvar(uid, {"oculto": True})
        for aba in abas.values():
            aba["permitidas"].discard(uid)
        if m:
            m.parar = True
            m.evento.set()
            del monitores[uid]
    elif acao == "atualizar":
        m = monitores.get(uid)
        if not m or m.parar or m.ocupado:
            raise ValueError("Conecte a conta ou aguarde a consulta atual.")
        m.revisar_agora = True
        m.ocupado = True
        m.evento.set()
    else:
        raise ValueError("Operação inválida.")
    return {"ok": True}


def dados(db, uid, acao):
    """Gera relatórios em memória e carrega somente a tabela solicitada."""
    if acao == "csv":
        saida = io.StringIO(newline="")
        main.escrever_csv(db, uid, saida)
        return saida.getvalue().encode("utf-8-sig")
    consulta = banco.ultima_consulta(db, uid)
    parcial = bool(consulta and (consulta["aviso"] or not consulta["fim"]))
    grupos = banco.listar_grupos(db, uid)
    if acao == "pdf":
        return relatorio.gerar_pdf(grupos, consulta["data"] if consulta else "—", parcial)
    resumo = dict(parcial=parcial, destaque=banco.GRUPO_DESTAQUE,
                  grupos=[dict(g, icone_png=imagem(g["icone_png"])) for g in grupos])
    if acao == "pagamentos":
        resumo["linhas"] = [list(r) for r in db.execute("""
            SELECT datetime(criado_em,'localtime'),grupo_id,valor,pendente FROM pagamentos
            WHERE usuario_id=? ORDER BY julianday(criado_em) DESC, id_hash""", (uid,))]
    elif acao == "historico":
        resumo["linhas"] = [dict(r) for r in db.execute("""
            SELECT * FROM atualizacoes WHERE usuario_id=? ORDER BY consulta_id DESC,grupo_id""", (uid,))]
    return resumo


def api(body):
    """Confere a permissão da aba antes de ler os dados ou alterar um perfil."""
    acao = body.get("acao")
    uid = body.get("id", 0)
    chave = body.get("aba")
    if not isinstance(chave, str) or len(chave) != 36:
        raise ValueError("Recarregue o painel para iniciar uma sessão.")
    if type(uid) is not int or uid < 0:
        raise ValueError("ID inválido.")
    with trava:
        agora = time.monotonic()
        for anterior, item in list(abas.items()):
            if agora - item["ultima"] > 3600:
                cancelar_entrada(abas.pop(anterior)["entrada"])
        aba = abas.setdefault(chave, {"entrada": {}, "permitidas": set()})
        aba["ultima"] = agora
        entrada, permitidas = aba["entrada"], aba["permitidas"]
        if acao == "sair":
            cancelar_entrada(entrada)
            del abas[chave]
            return {"ok": True}
        if acao == "estado":
            with closing(ler()) as db:
                return estado(db, entrada, permitidas)
        if acao not in ("confirmar", "cancelar") and not (acao == "conectar" and not uid):
            if uid not in permitidas or uid not in perfis or perfis[uid].get("oculto"):
                raise ValueError("Selecione uma conta.")
        if acao not in ("resumo", "pdf", "csv", "pagamentos", "historico"):
            return comando(acao, uid, body, entrada, permitidas)
    # Consultas e relatórios podem demorar. Libere a trava antes de abrir o SQLite.
    with closing(ler()) as db:
        return dados(db, uid, acao)


ARQUIVOS = {"/": ("index.html", "text/html; charset=utf-8"),
            "/assets/geist-latin.woff2": ("assets/geist-latin.woff2", "font/woff2")}
for nome in ["tema.css", "painel.css", "dados.css", "painel.js", "dados.js", "contas.js", "assets/lucide.js"]:
    ARQUIVOS["/" + nome] = (nome, "text/css" if nome.endswith(".css") else "text/javascript")


class Painel(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def enviar(self, objeto, tipo="application/json", codigo=200, nome=None):
        bruto = objeto if isinstance(objeto, bytes) else json.dumps(objeto, ensure_ascii=False).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(bruto)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        if nome:
            self.send_header("Content-Disposition", f'attachment; filename="{nome}"')
        self.end_headers()
        self.wfile.write(bruto)

    def do_GET(self):
        if self.headers.get("Host") != self.server.host_local or self.path not in ARQUIVOS:
            return self.enviar({}, codigo=404)
        nome, tipo = ARQUIVOS[self.path]
        self.enviar((WEB / nome).read_bytes(), tipo)

    def do_POST(self):
        if (self.path != "/api" or self.headers.get("Host") != self.server.host_local
                or self.headers.get("Origin") != "http://" + self.server.host_local
                or self.headers.get("Content-Type") != "application/json"):
            return self.enviar({}, codigo=403)
        try:
            tamanho = int(self.headers.get("Content-Length", 0))
            if not 0 < tamanho <= 12288:
                raise ValueError("Tamanho inválido.")
            body = json.loads(self.rfile.read(tamanho))
            if not isinstance(body, dict):
                raise ValueError("Pedido inválido.")
            resultado = api(body)
            if isinstance(resultado, bytes):
                ext = body["acao"]
                return self.enviar(resultado, "application/pdf" if ext == "pdf" else "text/csv",
                                   nome=f"roblox-{body['id']}.{ext}")
            self.enviar(resultado)
        except ValueError as erro:
            self.enviar({"erro": str(erro)}, codigo=400)
        except (ConnectionError, BrokenPipeError):
            pass
        except Exception:
            self.enviar({"erro": "Falha no painel local. Verifique o banco e tente novamente."}, codigo=500)


def iniciar(porta=PORTA):
    servidor = ThreadingHTTPServer(("127.0.0.1", porta), Painel)
    servidor.host_local = f"127.0.0.1:{servidor.server_port}"
    if not banco.ARQUIVO.exists():
        banco.abrir().close()
    if CONFIG.exists():
        perfis.update({int(k): v for k, v in json.loads(CONFIG.read_text(encoding="utf8")).items()})
    return servidor


if __name__ == "__main__":
    with iniciar() as servidor:
        url = "http://" + servidor.host_local
        print("Painel local em", url)
        print("Para conectar, use Contas Roblox no painel local.")
        print("Encerre o monitor antigo antes de conectar a mesma conta. Ctrl+C encerra o painel.")
        if "--sem-abrir" not in sys.argv:
            webbrowser.open(url)
        try:
            servidor.serve_forever()
        except KeyboardInterrupt:
            print("Painel encerrado.")

