from __future__ import annotations

import asyncio
import tempfile
from dataclasses import dataclass, field
from typing import Any

import httpx

from astraea.camara.client import CamaraClient
from astraea.config import Settings


@dataclass
class PropositionExtraData:
    authors: list[dict[str, Any]] = field(default_factory=list)
    tramitations: list[dict[str, Any]] = field(default_factory=list)
    full_text: str | None = None
    full_text_status: str = "UNAVAILABLE"
    full_text_source_url: str | None = None


async def load_proposition_extra_data(
    proposition_id: int,
    raw_payload: dict[str, Any] | None,
    settings: Settings,
) -> PropositionExtraData:
    payload = raw_payload or {}
    extras = PropositionExtraData(
        authors=_persisted_collection(payload, "autores", "authors"),
        tramitations=_persisted_collection(payload, "tramitacoes", "tramitations"),
        full_text=_persisted_string(payload, "textoInteiroTeor", "full_text"),
        full_text_source_url=_persisted_string(payload, "urlInteiroTeor", "full_text_source_url"),
    )

    if extras.full_text:
        extras.full_text_status = (
            _persisted_string(payload, "textoInteiroTeorStatus", "full_text_status")
            or "AVAILABLE"
        )
    elif extras.full_text_source_url and _persisted_string(payload, "full_text_status") == "FAILED":
        extras.full_text_status = "FAILED"

    async with CamaraClient(
        base_url=settings.camara_base_url,
        timeout_seconds=settings.camara_timeout_seconds,
        max_retries=settings.camara_max_retries,
    ) as client:
        if not extras.authors:
            try:
                extras.authors = await _fetch_authors(client, proposition_id, payload)
            except Exception:  # noqa: BLE001
                extras.authors = []
        if not extras.tramitations:
            try:
                extras.tramitations = await _fetch_tramitations(client, proposition_id)
            except Exception:  # noqa: BLE001
                extras.tramitations = []

    if extras.full_text is None and extras.full_text_source_url:
        extras.full_text = await _extract_full_text(extras.full_text_source_url, settings)
        extras.full_text_status = "AVAILABLE" if extras.full_text else "FAILED"

    if extras.full_text is None and extras.full_text_status != "FAILED":
        extras.full_text_status = "UNAVAILABLE"

    return extras


def _persisted_collection(payload: dict[str, Any], *keys: str) -> list[dict[str, Any]]:
    for key in keys:
        value = payload.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
    return []


def _persisted_string(payload: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        value = payload.get(key)
        if isinstance(value, str) and value:
            return value
    return None


async def _fetch_authors(
    client: CamaraClient,
    proposition_id: int,
    payload: dict[str, Any],
) -> list[dict[str, Any]]:
    authors_uri = payload.get("uriAutores")
    if isinstance(authors_uri, str) and authors_uri:
        response = await client.get_json(authors_uri)
        data = response.get("dados", [])
        return [item for item in data if isinstance(item, dict)]

    response = await client.get_json(f"/proposicoes/{proposition_id}/autores")
    data = response.get("dados", [])
    return [item for item in data if isinstance(item, dict)]


async def _fetch_tramitations(client: CamaraClient, proposition_id: int) -> list[dict[str, Any]]:
    response = await client.get_json(f"/proposicoes/{proposition_id}/tramitacoes")
    data = response.get("dados", [])
    return [item for item in data if isinstance(item, dict)]


async def _extract_full_text(source_url: str, settings: Settings) -> str | None:
    try:
        async with httpx.AsyncClient(timeout=settings.camara_timeout_seconds) as client:
            response = await client.get(source_url)
            response.raise_for_status()
            return await _pdf_bytes_to_text(response.content)
    except Exception:  # noqa: BLE001
        return None


async def _pdf_bytes_to_text(pdf_bytes: bytes) -> str | None:
    if not pdf_bytes:
        return None

    with tempfile.NamedTemporaryFile(suffix=".pdf") as source, tempfile.NamedTemporaryFile(
        suffix=".txt"
    ) as target:
        source.write(pdf_bytes)
        source.flush()
        process = await asyncio.create_subprocess_exec(
            "pdftotext",
            "-layout",
            source.name,
            target.name,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await process.communicate()
        if process.returncode != 0:
            message = stderr.decode("utf-8", errors="ignore").strip()
            raise RuntimeError(message or "pdftotext failed")
        target.seek(0)
        text = target.read().decode("utf-8", errors="ignore").strip()
        return text or None
