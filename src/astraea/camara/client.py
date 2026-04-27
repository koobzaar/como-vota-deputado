from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Mapping
from typing import Any

import httpx


class CamaraAPIError(RuntimeError):
    pass


class CamaraClient:
    """Thin transport client for Dados Abertos.

    The project-specific mapping lives in the ETL layer. This class mirrors the
    public API shape: JSON envelopes with `dados` and paginated `links`.
    """

    def __init__(
        self,
        base_url: str = "https://dadosabertos.camara.leg.br/api/v2",
        timeout_seconds: float = 30.0,
        max_retries: int = 3,
        http_client: httpx.AsyncClient | None = None,
        max_concurrent_requests: int = 15,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self._owns_client = http_client is None
        self._semaphore = asyncio.Semaphore(max_concurrent_requests)
        self._client = http_client or httpx.AsyncClient(
            base_url=self.base_url,
            timeout=timeout_seconds,
            headers={"Accept": "application/json"},
            limits=httpx.Limits(max_connections=max_concurrent_requests, max_keepalive_connections=max_concurrent_requests)  # noqa: E501
        )

    async def __aenter__(self) -> CamaraClient:
        return self

    async def __aexit__(self, *_args: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def get_json(
        self,
        path_or_url: str,
        params: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                async with self._semaphore:
                    response = await self._client.get(path_or_url, params=params)
                response.raise_for_status()
                payload = response.json()
                if not isinstance(payload, dict):
                    raise CamaraAPIError("Camara API returned a non-object JSON payload")
                return payload
            except (httpx.HTTPError, ValueError, CamaraAPIError) as exc:
                last_error = exc
                if attempt >= self.max_retries:
                    break
                await asyncio.sleep(0.25 * (2**attempt))
        raise CamaraAPIError(f"Camara API request failed: {last_error}") from last_error

    async def iter_collection(
        self,
        path: str,
        params: Mapping[str, Any] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        next_url: str | None = path
        next_params: Mapping[str, Any] | None = params

        while next_url:
            payload = await self.get_json(next_url, params=next_params)
            data = payload.get("dados", [])
            if not isinstance(data, list):
                raise CamaraAPIError("Camara API collection response has non-list `dados`")
            for item in data:
                if isinstance(item, dict):
                    yield item

            links = payload.get("links", [])
            next_url = None
            next_params = None
            if isinstance(links, list):
                for link in links:
                    if isinstance(link, dict) and link.get("rel") == "next" and link.get("href"):
                        next_url = str(link["href"])
                        break

    async def get_detail(self, path: str) -> dict[str, Any]:
        payload = await self.get_json(path)
        data = payload.get("dados", payload)
        if not isinstance(data, dict):
            raise CamaraAPIError("Camara API detail response has non-object `dados`")
        return data

    def iter_propositions(self, params: Mapping[str, Any]) -> AsyncIterator[dict[str, Any]]:
        return self.iter_collection("/proposicoes", params=params)

    def iter_votacoes(self, params: Mapping[str, Any]) -> AsyncIterator[dict[str, Any]]:
        return self.iter_collection("/votacoes", params=params)

    async def get_proposition(self, proposition_id: int) -> dict[str, Any]:
        return await self.get_detail(f"/proposicoes/{proposition_id}")

    def iter_proposition_votings(self, proposition_id: int) -> AsyncIterator[dict[str, Any]]:
        return self.iter_collection(f"/proposicoes/{proposition_id}/votacoes")

    async def get_voting_session(self, voting_id: str) -> dict[str, Any]:
        return await self.get_detail(f"/votacoes/{voting_id}")

    def iter_voting_votes(self, voting_id: str) -> AsyncIterator[dict[str, Any]]:
        return self.iter_collection(f"/votacoes/{voting_id}/votos")

    def iter_deputies(self, params: Mapping[str, Any]) -> AsyncIterator[dict[str, Any]]:
        return self.iter_collection("/deputados", params=params)

    async def get_deputy(self, deputy_id: int) -> dict[str, Any]:
        return await self.get_detail(f"/deputados/{deputy_id}")

    def iter_deputy_orgaos(self, deputy_id: int) -> AsyncIterator[dict[str, Any]]:
        return self.iter_collection(f"/deputados/{deputy_id}/orgaos")

