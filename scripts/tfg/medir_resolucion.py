"""Se ejecuta dentro del scraper aislado. Lee el catálogo y no publica las resoluciones."""
import asyncio
import json
import sys
from collections import Counter
from time import perf_counter

from sqlalchemy import select

from app.core.config import get_settings
from app.db.enums import ResolutionStatus
from app.db.models import SoftwareApp
from app.db.session import AsyncSessionLocal, engine
from app.scraper.platform_worker import (
    PlatformScraperWorker,
    dedupe_valid_installers,
    fallback_candidates,
    publishable_app_installers,
)
from app.scraper.winstall import parse_winstall_app


async def resolver(worker, ficha):
    async with AsyncSessionLocal() as sesion:
        registro = (await sesion.execute(
            select(SoftwareApp).where(SoftwareApp.slug == ficha["slug"])
        )).scalar_one()
        app = parse_winstall_app(registro.metadata_json)
        url = registro.official_url
        estrategia = worker.candidate_resolvers.find(url).name
        if str(registro.id) != ficha["appId"] or estrategia != ficha["estrategia"]:
            raise ValueError("Ficha o ruta de resolución distinta del protocolo")

    async def validar(via):
        inicio = perf_counter()
        directa = via == ResolutionStatus.DIRECT
        agotado = False
        if directa:
            try:
                async with asyncio.timeout(min(30, max(8, worker.settings.scrape_app_timeout_seconds * .34))):
                    candidatos = await worker._collect_official_candidates(None, app, url)
            except TimeoutError:
                candidatos, agotado = [], True
        else:
            candidatos = fallback_candidates({}, app)
        validos, diagnostico = await worker._validate_candidate_group(
            app, candidatos, via, max_candidates=96 if directa else 48, max_valid=12
        )
        return validos, dict(diagnostico.as_metadata(), agotado=agotado,
                             s=round(perf_counter() - inicio, 6))

    inicio = perf_counter()
    (directos, d), (alternos, a) = await asyncio.gather(
        validar(ResolutionStatus.DIRECT), validar(ResolutionStatus.FALLBACK)
    )
    trazas = {"direct": d, "fallback": a}
    aptos = publishable_app_installers(app, dedupe_valid_installers(directos + alternos), trazas)
    return dict(ficha, s=round(perf_counter() - inicio, 6), trazas=trazas,
                sistemas=Counter(x.operating_system for x in aptos),
                vias=Counter(x.status.value for x in aptos))


async def main():
    worker = PlatformScraperWorker(get_settings())
    try:
        for ficha in json.loads(sys.argv[1]):
            inicio = perf_counter()
            try:
                async with asyncio.timeout(worker.settings.scrape_app_timeout_seconds):
                    fila = await resolver(worker, ficha)
            except Exception as error:
                fila = dict(ficha, error=type(error).__name__, sistemas={},
                            s=round(perf_counter() - inicio, 6))
            print("TFG_RESULTADO " + json.dumps(fila), flush=True)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
