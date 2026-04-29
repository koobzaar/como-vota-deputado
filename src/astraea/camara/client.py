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
        files_base_url: str = "https://dadosabertos.camara.leg.br/arquivos",
        timeout_seconds: float = 30.0,
        max_retries: int = 3,
        http_client: httpx.AsyncClient | None = None,
        max_concurrent_requests: int = 15,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.files_base_url = files_base_url.rstrip("/")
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

    async def _request_json(
        self,
        path_or_url: str,
        params: Mapping[str, Any] | None = None,
    ) -> Any:
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                async with self._semaphore:
                    response = await self._client.get(path_or_url, params=params)
                response.raise_for_status()
                return response.json()
            except (httpx.HTTPError, ValueError, CamaraAPIError) as exc:
                last_error = exc
                if attempt >= self.max_retries:
                    break
                await asyncio.sleep(0.25 * (2**attempt))
        raise CamaraAPIError(f"Camara API request failed: {last_error}") from last_error

    async def get_json(
        self,
        path_or_url: str,
        params: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload = await self._request_json(path_or_url, params=params)
        if not isinstance(payload, dict):
            raise CamaraAPIError("Camara API returned a non-object JSON payload")
        return payload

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

    async def get_file_json(self, dataset: str, year: int | None = None) -> Any:
        filename = f"{dataset}-{year}.json" if year is not None else f"{dataset}.json"
        return await self._request_json(f"{self.files_base_url}/{dataset}/json/{filename}")

    async def get_named_file_json(self, dataset: str, filename: str) -> Any:
        return await self._request_json(f"{self.files_base_url}/{dataset}/json/{filename}")

    async def iter_file_records(
        self,
        dataset: str,
        year: int | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        payload = await self.get_file_json(dataset, year)
        if isinstance(payload, list):
            records = payload
        elif isinstance(payload, dict):
            records = payload.get("dados") or payload.get("data") or payload.get(dataset) or []
        else:
            records = []
        if not isinstance(records, list):
            raise CamaraAPIError(f"Camara file {dataset} has non-list records")
        for item in records:
            if isinstance(item, dict):
                yield item

    async def iter_named_file_records(
        self,
        dataset: str,
        filename: str,
    ) -> AsyncIterator[dict[str, Any]]:
        payload = await self.get_named_file_json(dataset, filename)
        if isinstance(payload, list):
            records = payload
        elif isinstance(payload, dict):
            records = payload.get("dados") or payload.get("data") or payload.get(dataset) or []
        else:
            records = []
        if not isinstance(records, list):
            raise CamaraAPIError(f"Camara file {filename} has non-list records")
        for item in records:
            if isinstance(item, dict):
                yield item

    def iter_proposition_file(self, year: int) -> AsyncIterator[dict[str, Any]]:
        return self.iter_file_records("proposicoes", year)

    def iter_voting_file(self, year: int) -> AsyncIterator[dict[str, Any]]:
        return self.iter_file_records("votacoes", year)

    def iter_voting_propositions_file(self, year: int) -> AsyncIterator[dict[str, Any]]:
        return self.iter_file_records("votacoesProposicoes", year)

    def iter_voting_votes_file(self, year: int) -> AsyncIterator[dict[str, Any]]:
        return self.iter_file_records("votacoesVotos", year)

    def iter_orgao_deputies_file(self, legislature_id: int) -> AsyncIterator[dict[str, Any]]:
        return self.iter_named_file_records(
            "orgaosDeputados",
            f"orgaosDeputados-L{legislature_id}.json",
        )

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

    def iter_deputy_discourses(
        self,
        deputy_id: int,
        params: Mapping[str, Any] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        return self.iter_collection(f"/deputados/{deputy_id}/discursos", params=params)

    def iter_deputy_events(
        self,
        deputy_id: int,
        params: Mapping[str, Any] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        return self.iter_collection(f"/deputados/{deputy_id}/eventos", params=params)

    def iter_deputy_history(self, deputy_id: int) -> AsyncIterator[dict[str, Any]]:
        return self.iter_collection(f"/deputados/{deputy_id}/historico")

    def iter_deputy_frentes(self, deputy_id: int) -> AsyncIterator[dict[str, Any]]:
        return self.iter_collection(f"/deputados/{deputy_id}/frentes")

    def iter_deputy_occupations(self, deputy_id: int) -> AsyncIterator[dict[str, Any]]:
        return self.iter_collection(f"/deputados/{deputy_id}/ocupacoes")

    def iter_deputy_professions(self, deputy_id: int) -> AsyncIterator[dict[str, Any]]:
        return self.iter_collection(f"/deputados/{deputy_id}/profissoes")

    def iter_deputy_expenses(
        self,
        deputy_id: int,
        params: Mapping[str, Any] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        return self.iter_collection(f"/deputados/{deputy_id}/despesas", params=params)

    def iter_legislature_leaders(
        self,
        legislature_id: int,
        params: Mapping[str, Any] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        return self.iter_collection(f"/legislaturas/{legislature_id}/lideres", params=params)
