"""Baixa ícones públicos dos grupos e guarda os PNGs validados no SQLite."""

from io import BytesIO
from urllib.parse import urlsplit

from PIL import Image
import requests


URL = "https://thumbnails.roblox.com/v1/groups/icons"


def baixar(http, url, parametros=None):
    resposta = http.get(url, params=parametros, timeout=12, allow_redirects=False)
    try:
        if resposta.status_code == 200:
            return resposta.json() if parametros else resposta.content
    finally:
        resposta.close()


def atualizar(db, usuario):
    """Consulta apenas grupos que ainda não têm imagem salva."""
    ids = [r[0] for r in db.execute("""
        SELECT DISTINCT g.id FROM grupos g JOIN pagamentos p ON p.grupo_id = g.id
        WHERE p.usuario_id = ? AND g.icone_png IS NULL
    """, (usuario,))]
    if not ids:
        return

    # As imagens são públicas. A sessão autenticada não participa destes downloads.
    with requests.Session() as http:
        http.trust_env = False
        for inicio in range(0, len(ids), 20):
            lote = ids[inicio:inicio + 20]
            try:
                dados = baixar(http, URL, {
                    "groupIds": ",".join(map(str, lote)), "size": "150x150",
                    "format": "Png", "isCircular": "false",
                })
            except (requests.RequestException, ValueError):
                continue
            if not isinstance(dados, dict) or not isinstance(dados.get("data"), list):
                continue
            for item in dados["data"]:
                if not isinstance(item, dict) or item.get("state") != "Completed":
                    continue
                grupo, url = item.get("targetId"), item.get("imageUrl")
                if grupo not in lote or not isinstance(url, str):
                    continue
                try:
                    endereco = urlsplit(url)
                    if endereco.scheme != "https" or not (endereco.hostname or "").endswith(".rbxcdn.com"):
                        continue
                    png = baixar(http, url)
                    if not png:
                        continue
                    with Image.open(BytesIO(png), formats=["PNG"]) as imagem:
                        if max(imagem.size) > 420:
                            continue
                        imagem.verify()
                except (requests.RequestException, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
                    continue
                with db:
                    db.execute("UPDATE grupos SET icone_png = ? WHERE id = ?", (png, grupo))
