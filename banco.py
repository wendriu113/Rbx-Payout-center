"""Histórico local de pagamentos, separado por conta e identificador da transação."""

import sqlite3
from dataclasses import replace
from pathlib import Path


DADOS = Path(__file__).resolve().parent / "dados"
ARQUIVO = DADOS / "pagamentos.sqlite3"


def grupo_destaque():
    """A preferência é opcional e fica fora do repositório."""
    try:
        grupo = int((DADOS / "grupo_destaque.txt").read_text(encoding="utf-8-sig").strip())
    except (OSError, ValueError):
        return None
    return grupo if 0 < grupo < 2**63 else None


GRUPO_DESTAQUE = grupo_destaque()


def abrir(arquivo: Path = ARQUIVO) -> sqlite3.Connection:
    """Cria as tabelas e visões ausentes sem substituir registros existentes."""
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(arquivo)
    db.row_factory = sqlite3.Row
    db.executescript("""
        PRAGMA foreign_keys = ON;
        CREATE TABLE IF NOT EXISTS consultas (
            id INTEGER PRIMARY KEY,
            usuario_id INTEGER,
            inicio TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            fim TEXT,
            paginas INTEGER NOT NULL DEFAULT 0,
            recebido INTEGER,
            pendente INTEGER,
            quantidade INTEGER,
            aviso TEXT,
            origem TEXT NOT NULL DEFAULT 'Roblox'
        );
        CREATE TABLE IF NOT EXISTS grupos (
            id INTEGER PRIMARY KEY,
            nome TEXT NOT NULL,
            icone_png BLOB
        );
        CREATE INDEX IF NOT EXISTS consultas_por_conta ON consultas(usuario_id, id DESC);
        CREATE TABLE IF NOT EXISTS pagamentos (
            usuario_id INTEGER NOT NULL,
            id_hash TEXT NOT NULL,
            grupo_id INTEGER NOT NULL REFERENCES grupos(id),
            criado_em TEXT NOT NULL,
            valor INTEGER NOT NULL CHECK (valor > 0),
            pendente INTEGER NOT NULL CHECK (pendente IN (0,1)),
            ultima_consulta INTEGER NOT NULL REFERENCES consultas(id),
            PRIMARY KEY (usuario_id, id_hash)
        );
        CREATE INDEX IF NOT EXISTS por_data ON pagamentos(usuario_id, julianday(criado_em));
        CREATE INDEX IF NOT EXISTS pendencias ON pagamentos(usuario_id, julianday(criado_em))
            WHERE pendente = 1;
        CREATE TABLE IF NOT EXISTS mudancas (
            consulta_id INTEGER NOT NULL REFERENCES consultas(id),
            id_hash TEXT NOT NULL,
            anterior INTEGER CHECK (anterior IN (0,1)),
            pendente INTEGER NOT NULL CHECK (pendente IN (0,1)),
            PRIMARY KEY (consulta_id, id_hash)
        );
        CREATE VIEW IF NOT EXISTS atualizacoes AS
            SELECT c.id AS consulta_id, c.usuario_id, c.origem, c.paginas,
                datetime(c.fim, 'localtime') AS horario, p.grupo_id, g.nome,
                COUNT(CASE WHEN m.anterior IS NULL THEN m.id_hash END) AS novos,
                SUM(CASE WHEN m.anterior IS NULL AND m.pendente = 0 THEN p.valor ELSE 0 END) AS recebidos,
                SUM(CASE WHEN m.anterior IS NULL AND m.pendente = 1 THEN p.valor ELSE 0 END) AS pendentes,
                SUM(CASE WHEN m.anterior = 1 AND m.pendente = 0 THEN p.valor ELSE 0 END) AS liberados,
                SUM(CASE WHEN m.anterior = 0 AND m.pendente = 1 THEN p.valor ELSE 0 END) AS reabertos
            FROM consultas c
            LEFT JOIN mudancas m ON m.consulta_id = c.id
            LEFT JOIN pagamentos p ON p.usuario_id = c.usuario_id AND p.id_hash = m.id_hash
            LEFT JOIN grupos g ON g.id = p.grupo_id
            WHERE c.fim IS NOT NULL AND c.origem IN ('Novos', 'Pendências')
            GROUP BY c.id, p.grupo_id;
        CREATE VIEW IF NOT EXISTS resumo_grupos AS
            SELECT p.usuario_id, p.grupo_id, g.nome,
                SUM(CASE WHEN p.pendente = 0 THEN p.valor ELSE 0 END) AS recebido,
                SUM(CASE WHEN p.pendente = 1 THEN p.valor ELSE 0 END) AS pendente,
                COUNT(*) AS quantidade
            FROM pagamentos p JOIN grupos g ON g.id = p.grupo_id
            GROUP BY p.usuario_id, p.grupo_id;
    """)
    return db


def iniciar(db, usuario):
    with db:
        return db.execute("INSERT INTO consultas(usuario_id) VALUES (?)", (usuario,)).lastrowid


def salvar_pagina(db, usuario, consulta, pagina, itens):
    # Uma transação por página preserva as páginas anteriores se houver interrupção.
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM consultas WHERE usuario_id = ? AND id > ? LIMIT 1",
                      (usuario, consulta)).fetchone():
            raise RuntimeError("Outra consulta desta conta já começou. Repita a atualização.")
        _gravar(db, usuario, consulta, itens)
        db.execute("UPDATE consultas SET paginas = ? WHERE id = ?", (pagina, consulta))


def _gravar(db, usuario, consulta, itens):
    nomes = {p.grupo_id: p.grupo_nome for p in itens}
    db.executemany("""
        INSERT INTO grupos(id, nome) VALUES (?, ?)
        ON CONFLICT(id) DO UPDATE SET nome = excluded.nome WHERE nome <> excluded.nome
    """, nomes.items())
    alterados = db.executemany("""
        INSERT INTO pagamentos
            (usuario_id, id_hash, grupo_id, criado_em, valor, pendente, ultima_consulta)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(usuario_id, id_hash) DO UPDATE SET
            pendente = excluded.pendente, ultima_consulta = excluded.ultima_consulta
        WHERE grupo_id = excluded.grupo_id AND valor = excluded.valor
            AND criado_em = excluded.criado_em
    """, [(usuario, p.identificador, p.grupo_id, p.criado_em, p.valor, p.pendente, consulta)
          for p in itens])
    if alterados.rowcount != len(itens):
        raise RuntimeError("Um pagamento salvo mudou de grupo, data ou valor. Página não gravada.")


def limite(db, usuario, revisar):
    """Determina até onde paginar para buscar novidades ou revisar pendências."""
    if revisar:
        linha = db.execute("""
            SELECT criado_em FROM pagamentos WHERE usuario_id = ? AND pendente = 1
            ORDER BY julianday(criado_em) LIMIT 1
        """, (usuario,)).fetchone()
        if linha:
            return linha[0]
    linha = db.execute("""
        SELECT criado_em FROM pagamentos WHERE usuario_id = ?
        ORDER BY julianday(criado_em) DESC LIMIT 1
    """, (usuario,)).fetchone()
    return linha[0] if linha else None


def conhecidos(db, usuario, itens):
    if not itens:
        return {}
    marcas = ",".join("?" for _ in itens)
    linhas = db.execute(f"""
        SELECT id_hash, pendente, grupo_id, valor, criado_em FROM pagamentos
        WHERE usuario_id = ? AND id_hash IN ({marcas})
    """, [usuario, *(p.identificador for p in itens)])
    return {r["id_hash"]: r for r in linhas}


def registrar_atualizacao(db, usuario, anterior, inicio, paginas, mudancas, revisar):
    """Grava totais, pagamentos alterados e histórico em uma única transação."""
    # A referência de tempo só avança quando a busca inteira é gravada.
    recebido, pendente, quantidade = anterior["recebido"], anterior["pendente"], anterior["quantidade"]
    for item, antes in mudancas:
        if antes is None:
            quantidade += 1
        elif antes:
            pendente -= item.valor
        else:
            recebido -= item.valor
        if item.pendente:
            pendente += item.valor
        else:
            recebido += item.valor
    with db:
        db.execute("BEGIN IMMEDIATE")
        if ultima_consulta(db, usuario)["id"] != anterior["id"]:
            raise RuntimeError("Outra atualização já alterou a base. Repita a consulta.")
        consulta = db.execute("""
            INSERT INTO consultas(usuario_id, inicio, fim, paginas, recebido, pendente,
                                  quantidade, aviso, origem)
            VALUES (?, ?, CURRENT_TIMESTAMP, ?, ?, ?, ?, ?, ?)
        """, (usuario, inicio, paginas, recebido, pendente, quantidade,
              anterior["aviso"], "Pendências" if revisar else "Novos")).lastrowid
        if mudancas:
            _gravar(db, usuario, consulta, [item for item, _ in mudancas])
            db.executemany("""
                INSERT INTO mudancas (consulta_id, id_hash, anterior, pendente) VALUES (?, ?, ?, ?)
            """, [(consulta, item.identificador, antes, item.pendente) for item, antes in mudancas])
    return consulta


def ultimas_atualizacoes(db, usuario, quantidade=8):
    return db.execute("""
        SELECT consulta_id, strftime('%d/%m/%Y %H:%M:%S', horario) AS data, paginas,
               SUM(novos) AS novos, SUM(recebidos) AS recebidos, SUM(pendentes) AS pendentes,
               SUM(liberados) AS liberados, SUM(reabertos) AS reabertos
        FROM atualizacoes WHERE usuario_id = ?
        GROUP BY consulta_id ORDER BY consulta_id DESC LIMIT ?
    """, (usuario, quantidade)).fetchall()


def finalizar(db, consulta, resultado):
    """Confere o lote recebido e inclui registros preservados de cargas interrompidas."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        usuario = db.execute("SELECT usuario_id FROM consultas WHERE id = ?", (consulta,)).fetchone()[0]
        if ultima_consulta(db, usuario)["id"] != consulta:
            raise RuntimeError("Outra atualização já alterou a base. Repita a consulta.")

        # Uma única leitura separa a carga atual dos itens fora da janela da API.
        totais = db.execute("""
            SELECT ultima_consulta = ? AS atual, SUM(valor * (1 - pendente)),
                   SUM(valor * pendente), COUNT(*)
            FROM pagamentos WHERE usuario_id = ? GROUP BY atual
        """, (consulta, usuario))
        por_lote = {r[0]: tuple(r[1:]) for r in totais}
        atual = por_lote.get(1, (0, 0, 0))
        if atual != (resultado.recebido, resultado.pendente, resultado.quantidade):
            raise RuntimeError("Os valores do banco e da consulta não coincidem.")
        if 0 in por_lote:
            recebidos, pendentes, quantidade = por_lote[0]
            resultado = replace(
                resultado,
                recebido=resultado.recebido + recebidos,
                pendente=resultado.pendente + pendentes,
                quantidade=resultado.quantidade + quantidade,
                aviso=resultado.aviso or "Há pagamentos salvos que não voltaram na última leitura.",
            )
        db.execute("""
            UPDATE consultas SET fim = CURRENT_TIMESTAMP,
                recebido = ?, pendente = ?, quantidade = ?, aviso = ? WHERE id = ?
        """, (resultado.recebido, resultado.pendente, resultado.quantidade, resultado.aviso, consulta))
    return resultado


def listar_grupos(db, usuario):
    """Mantém o mesmo grupo em destaque no terminal, no painel e no PDF."""
    return db.execute("""
        SELECT r.*, g.icone_png FROM resumo_grupos r JOIN grupos g ON g.id = r.grupo_id
        WHERE r.usuario_id = ?
        ORDER BY r.grupo_id = ? DESC, recebido DESC, pendente DESC, grupo_id
    """, (usuario, GRUPO_DESTAQUE)).fetchall()


def ultima_consulta(db, usuario=None):
    sql = """
        SELECT c.*, strftime('%d/%m/%Y %H:%M:%S', COALESCE(fim, inicio), 'localtime') AS data
        FROM consultas c
        WHERE c.usuario_id IS NOT NULL AND (c.paginas > 0 OR c.fim IS NOT NULL)
    """
    if usuario is not None:
        sql += " AND c.usuario_id = ?"
    return db.execute(sql + " ORDER BY c.id DESC LIMIT 1",
                      (usuario,) if usuario is not None else ()).fetchone()
