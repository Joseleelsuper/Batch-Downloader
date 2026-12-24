"""Ejecutar en la imagen del scraper, sin red externa ni binarios."""
import asyncio
import json
import platform
from importlib.metadata import version
from urllib.parse import urlsplit

from app.scraper.playwright_fallback import (
    collect_page_candidates,
    explore_download_controls,
)
from playwright.async_api import async_playwright

PAGINAS = {
    "/producto": '<a href="/plataforma">Download</a>',
    "/plataforma": '<button onclick="location.href=\'/version\'">Download for Windows</button>',
    "/version": '<a href="/Programa-x64-2.0.exe">Download version 2.0</a>',
}
OBJETIVO = "https://editor.test/Programa-x64-2.0.exe"


async def comprobar():
    vistas = []

    async def servir(route):
        ruta = urlsplit(route.request.url).path
        if ruta not in PAGINAS:
            await route.abort()
            return
        vistas.append(ruta)
        await route.fulfill(content_type="text/html", body=PAGINAS[ruta])

    async with async_playwright() as pw:
        navegador = await pw.chromium.launch(headless=True)
        try:
            pagina = await navegador.new_page(accept_downloads=False)
            await pagina.route("**/*", servir)
            await pagina.goto("https://editor.test/producto")
            candidatos = {}
            await collect_page_candidates(candidatos, pagina, pagina.url)
            assert OBJETIVO not in candidatos
            await explore_download_controls(pagina, candidatos)
            assert vistas == list(PAGINAS), vistas
            assert OBJETIVO in candidatos, list(candidatos)
            return {
                "python": platform.python_version(),
                "playwright": version("playwright"),
                "chromium": navegador.version,
                "paginas": vistas,
                "candidato": OBJETIVO,
                "fuente": candidatos[OBJETIVO].source,
            }
        finally:
            await navegador.close()


if __name__ == "__main__":
    print(json.dumps(asyncio.run(comprobar()), ensure_ascii=False))
