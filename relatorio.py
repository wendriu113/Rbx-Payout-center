"""Relatório de grupos compartilhado pelo terminal e pelo painel."""

import os
import sqlite3
from io import BytesIO
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.textsplit import wordSplit
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

LARGURA = A4[0]
MARGEM = 32
POR_PAGINA = 11
ALTURA_LINHA = 54
AZUL = "#192E47"
CINZA = "#52657A"
COLUNAS = (("ID do grupo", 316), ("Pagamentos", 389), ("Recebido", 472), ("Pendente", 555))


def _fontes() -> tuple[str, str]:
    pasta = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    if not all((pasta / arq).is_file() for arq in ("segoeui.ttf", "segoeuib.ttf")):
        return "Helvetica", "Helvetica-Bold"
    for nome, arquivo in (("SegoeUI", "segoeui.ttf"), ("SegoeUI-Bold", "segoeuib.ttf")):
        if nome not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(nome, str(pasta / arquivo)))
    return "SegoeUI", "SegoeUI-Bold"


def _numero(valor: int) -> str:
    return f"{valor:,}".replace(",", ".")


def _icone(pdf: Canvas, png: bytes | None, meio: float) -> None:
    if png:
        try:
            imagem = ImageReader(BytesIO(png))
            pdf.drawImage(imagem, 40, meio - 21, 42, 42, mask="auto", preserveAspectRatio=True)
            return
        except (OSError, ValueError, SyntaxError):
            pass
    pdf.setStrokeColor("#A8B6C6")
    pdf.line(56, meio, 66, meio)


def gerar_pdf(grupos: list[sqlite3.Row], data: str, parcial: bool) -> bytes:
    """Monta o PDF em memória para download ou gravação pelo terminal."""
    normal, negrito = _fontes()
    paginas = max(1, (len(grupos) + POR_PAGINA - 1) // POR_PAGINA)
    arquivo = BytesIO()
    pdf = Canvas(arquivo, pagesize=A4, pageCompression=1)
    pdf.setTitle("Pagamentos por grupo")

    for pagina in range(paginas):
        inicio = pagina * POR_PAGINA
        linhas_pagina = grupos[inicio:inicio + POR_PAGINA]
        altura = 240 + ALTURA_LINHA * max(1, len(linhas_pagina))
        pdf.setPageSize((LARGURA, altura))
        pdf.setFillColor(AZUL)
        pdf.setFont(negrito, 20)
        pdf.drawString(MARGEM, altura - 51, "Pagamentos por grupo")
        pdf.setFont(normal, 9)
        pdf.setFillColor(CINZA)
        pdf.drawRightString(LARGURA - MARGEM, altura - 36, "Última consulta")
        pdf.setFont(negrito, 10)
        pdf.drawRightString(LARGURA - MARGEM, altura - 51, data)

        pdf.setFillColor("#FFF1D3" if parcial else "#E9F3F1")
        pdf.rect(MARGEM, altura - 94, LARGURA - 2 * MARGEM, 25, fill=1, stroke=0)
        pdf.setFillColor("#804100" if parcial else "#15584B")
        pdf.setFont(negrito, 9.5)
        aviso = (
            "Histórico incompleto. Os valores em Robux e as quantidades são parciais."
            if parcial else "Valores em Robux. A quantidade de pagamentos inclui concluídos e pendentes."
        )
        pdf.drawString(42, altura - 85, aviso)

        pdf.setFillColor(AZUL)
        pdf.rect(MARGEM, altura - 132, LARGURA - 2 * MARGEM, 24, fill=1, stroke=0)
        pdf.setFillColor("#FFFFFF")
        pdf.setFont(negrito, 9)
        pdf.drawString(40, altura - 123, "Grupo")
        for titulo, x in COLUNAS:
            pdf.drawRightString(x, altura - 123, titulo)

        for i, grupo in enumerate(linhas_pagina):
            meio = altura - 132 - ALTURA_LINHA * (i + 0.5)
            if i % 2:
                pdf.setFillColor("#F2F6FA")
                pdf.rect(MARGEM, meio - ALTURA_LINHA / 2, LARGURA - 2 * MARGEM, ALTURA_LINHA, fill=1, stroke=0)
            _icone(pdf, grupo["icone_png"], meio)
            pdf.setFillColor(AZUL)
            pdf.setFont(normal, 9.5)
            nome = " ".join(grupo["nome"].split()) or "Sem nome"
            linhas = wordSplit(nome, 145, normal, 9.5)
            if len(linhas) <= 1:
                pdf.drawString(92, meio - 3, nome)
            else:
                pdf.drawString(92, meio + 2, linhas[0][1])
                segunda = linhas[1][1]
                if len(linhas) > 2:
                    segunda = wordSplit(segunda, 134, normal, 9.5)[0][1] + "…"
                pdf.drawString(92, meio - 9, segunda)

            valores = (
                str(grupo["grupo_id"]),
                _numero(grupo["quantidade"]),
                _numero(grupo["recebido"]),
                _numero(grupo["pendente"]),
            )
            for (_, x), valor in zip(COLUNAS, valores):
                pdf.drawRightString(x, meio - 3, valor)

        if grupos and pagina == paginas - 1:
            pdf.setFillColor("#E3EEF6")
            pdf.rect(MARGEM, 74, LARGURA - 2 * MARGEM, 34, fill=1, stroke=0)
            pdf.setFillColor(AZUL)
            pdf.setFont(negrito, 10)
            pdf.drawString(40, 87, "Subtotal dos grupos salvos" if parcial else "Total dos grupos")
            for chave, (_, x) in zip(("quantidade", "recebido", "pendente"), COLUNAS[1:]):
                pdf.drawRightString(x, 87, _numero(sum(g[chave] for g in grupos)))

        pdf.setFillColor(CINZA)
        if not grupos:
            pdf.setFont(normal, 10)
            pdf.drawCentredString(LARGURA / 2, altura - 164, "Nenhum pagamento de grupo registrado.")
        pdf.setStrokeColor("#D7E0E9")
        pdf.line(MARGEM, 52, LARGURA - MARGEM, 52)
        pdf.setFont(normal, 9)
        rodape = "1 grupo" if len(grupos) == 1 else f"{_numero(len(grupos))} grupos"
        pdf.drawString(MARGEM, 35, rodape)
        pdf.drawRightString(LARGURA - MARGEM, 35, f"Página {pagina + 1} de {paginas}")
        pdf.showPage()

    pdf.save()
    return arquivo.getvalue()
