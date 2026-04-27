from __future__ import annotations

import httpx
import pytest

from astraea.camara.client import CamaraClient


@pytest.mark.asyncio
async def test_iter_collection_follows_next_links() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if "pagina=2" in str(request.url):
            return httpx.Response(
                200,
                json={"dados": [{"id": 2}], "links": [{"rel": "self", "href": str(request.url)}]},
            )
        return httpx.Response(
            200,
            json={
                "dados": [{"id": 1}],
                "links": [
                    {"rel": "self", "href": str(request.url)},
                    {
                        "rel": "next",
                        "href": "https://dadosabertos.camara.leg.br/api/v2/proposicoes?pagina=2",
                    },
                ],
            },
        )

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(
        base_url="https://dadosabertos.camara.leg.br/api/v2",
        transport=transport,
    ) as http_client:
        client = CamaraClient(http_client=http_client)
        items = [item async for item in client.iter_collection("/proposicoes", {"pagina": 1})]

    assert items == [{"id": 1}, {"id": 2}]
    assert len(calls) == 2

