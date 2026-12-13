"""Administración interna de modelos, sin aceptar rutas del cliente."""
from __future__ import annotations

import asyncio
import logging
from zipfile import BadZipFile

import anyio
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.http_context import require_internal_service_token, settings
from app.model_library import MAX_UPLOAD, ModelLibrary

router = APIRouter(
    prefix="/internal/v1/semantic/models",
    dependencies=[Depends(require_internal_service_token)],
)
library = ModelLibrary(settings)
upload_lock = asyncio.Lock()
logger = logging.getLogger(__name__)


@router.get("")
def models() -> dict:
    selection = library.selection()
    return {
        "selectedId": selection.id,
        "status": selection.status,
        "models": [
            {
                "id": key,
                "version": model.model_version,
                "dimensions": model.dimensions,
                "queryPrefix": model.query_prefix,
                "passagePrefix": model.passage_prefix,
                "minimumSimilarity": model.minimum_similarity,
            }
            for key, model in library.available().items()
        ],
    }


@router.post("")
async def upload(
    request: Request, version: str, minimumSimilarity: float,
    queryPrefix: str = "", passagePrefix: str = "",
) -> JSONResponse:
    if request.headers.get("content-type") != "application/zip":
        return JSONResponse({"code": "invalid_model_zip"}, status_code=415)
    if upload_lock.locked():
        return JSONResponse({"code": "model_upload_busy"}, status_code=409)
    metadata = {
        "modelVersion": version, "queryPrefix": queryPrefix, "passagePrefix": passagePrefix,
        "minimumSimilarity": minimumSimilarity,
    }
    async with upload_lock:
        await anyio.Path(library.root).mkdir(parents=True, exist_ok=True)
        async with anyio.TemporaryFile[bytes](dir=str(library.root)) as archive:
            received = 0
            async for chunk in request.stream():
                received += len(chunk)
                if received > MAX_UPLOAD:
                    return JSONResponse({"code": "model_too_large"}, status_code=413)
                await archive.write(chunk)
            try:
                key = await anyio.to_thread.run_sync(library.install, archive.wrapped, metadata)
            except BadZipFile:
                return JSONResponse({"code": "invalid_model_zip"}, status_code=422)
            except FileExistsError:
                return JSONResponse({"code": "duplicate_model"}, status_code=409)
            except Exception as error:
                logger.warning("semantic_model_upload_failed error=%s", type(error).__name__)
                code = str(error)
                if code not in {
                    "unsupported_model_file", "unsupported_model_module", "model_too_large",
                    "semantic_model_manifest_dimensions_invalid", "invalid_model_zip",
                }:
                    code = "invalid_model"
                return JSONResponse({"code": code}, status_code=422)
    return JSONResponse({"id": key}, status_code=201)


@router.post("/{model_id}/activate")
def activate(model_id: str, confirmed: bool = False) -> JSONResponse:
    if not confirmed:
        return JSONResponse({"code": "confirmation_required"}, status_code=400)
    try:
        library.activate(model_id)
    except FileExistsError:
        return JSONResponse({"code": "activation_conflict"}, status_code=409)
    except FileNotFoundError:
        return JSONResponse({"code": "unknown_model"}, status_code=404)
    return JSONResponse({"id": model_id}, status_code=202)
