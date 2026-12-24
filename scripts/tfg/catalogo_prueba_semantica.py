"""Prepara los tres registros de demostración dentro del contenedor del scraper."""
import asyncio

from sqlalchemy import select

from app.db.models import SoftwareApp
from app.db.session import AsyncSessionLocal, engine
from app.scraper.text import normalize_text


APPS = {
    "tfg-cofre": ("Cofre", "Administrador de contraseñas que almacena credenciales cifradas y protege los accesos personales."),
    "tfg-onda": ("Onda", "Editor de audio para mezclar música, recortar grabaciones y ajustar el volumen de varias pistas."),
    "tfg-lente": ("Lente", "Editor de fotografía para corregir el color, ajustar el brillo y recortar imágenes."),
}


async def main():
    try:
        async with AsyncSessionLocal.begin() as session:
            rows = await session.execute(
                select(SoftwareApp.slug, SoftwareApp.name, SoftwareApp.description, SoftwareApp.app_status)
                .limit(len(APPS) + 1)
            )
            existing = {slug: (name, description, status) for slug, name, description, status in rows}
            if existing:
                if existing != {slug: (*fields, "active") for slug, fields in APPS.items()}:
                    raise SystemExit("La demostración requiere un catálogo vacío o sus tres fichas originales.")
                return
            for slug, (name, description) in APPS.items():
                session.add(SoftwareApp(
                    winstall_id=slug, slug=slug, name=name, normalized_name=normalize_text(name),
                    description=description, app_status="active", operating_systems=[],
                ))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
