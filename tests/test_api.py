from __future__ import annotations

import datetime as dt

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from astraea.db.models import (
    Legislator,
    LegislatorTerm,
    Proposition,
    Vote,
    VoteValue,
    VotingSession,
)


@pytest.fixture
async def seeded(sessionmaker: async_sessionmaker) -> None:
    async with sessionmaker() as session:
        legislator_a = Legislator(
            camara_id=1,
            name="Deputada A",
            current_party="AAA",
            current_uf="SP",
            current_legislature_id=56,
        )
        legislator_b = Legislator(
            camara_id=2,
            name="Deputado B",
            current_party="BBB",
            current_uf="RJ",
            current_legislature_id=56,
        )
        legislator_c = Legislator(
            camara_id=3,
            name="Deputada Áurea",
            current_party="MISSÃO",
            current_uf="MG",
            current_legislature_id=56,
        )
        proposition = Proposition(
            camara_id=100,
            type_acronym="PL",
            type_code=139,
            number=10,
            year=2019,
            ementa="Ementa oficial sobre transparencia",
            chamber_url="https://www.camara.leg.br/proposicoesWeb/fichadetramitacao?idProposicao=100",
            last_vote_at=dt.datetime(2019, 2, 1, 12, tzinfo=dt.UTC),
            raw_payload={
                "descricaoTipo": "Projeto de Lei",
                "dataApresentacao": "2019-01-15T10:00:00Z",
                "statusProposicao": {
                    "descricaoSituacao": "Transformado em Norma Juridica",
                    "descricaoTramitacao": "Aprovacao de Proposicao (Plenario)",
                    "despacho": "Aprovado em turno unico.",
                },
                "autores": [
                    {
                        "nome": "Deputada A",
                        "tipo": "Deputada",
                        "ordemAssinatura": 1,
                        "proponente": 1,
                    }
                ],
                "tramitacoes": [
                    {
                        "dataHora": "2019-02-01T12:00:00Z",
                        "sequencia": 1,
                        "siglaOrgao": "PLEN",
                        "descricaoTramitacao": "Aprovacao de Proposicao (Plenario)",
                        "descricaoSituacao": "Transformado em Norma Juridica",
                        "despacho": "Aprovado em turno unico.",
                    }
                ],
                "textoInteiroTeor": "Art. 1o Texto integral de teste.",
                "textoInteiroTeorStatus": "AVAILABLE",
            },
        )
        session.add_all([legislator_a, legislator_b, legislator_c, proposition])
        await session.flush()
        session.add(
            LegislatorTerm(
                legislator_id=legislator_a.id,
                legislature_id=56,
                party="AAA",
                uf="SP",
            )
        )
        voting_session = VotingSession(
            camara_id="123-abc",
            proposition_id=proposition.id,
            start_at=dt.datetime(2019, 2, 1, 12, tzinfo=dt.UTC),
            description="Votacao nominal",
            result="Aprovado",
            participation_rate=0.5,
        )
        session.add(voting_session)
        await session.flush()
        session.add_all(
            [
                Vote(
                    voting_session_id=voting_session.id,
                    legislator_id=legislator_a.id,
                    value=VoteValue.SIM,
                    party="AAA",
                    uf="SP",
                    legislature_id=56,
                    legislator_name="Deputada A",
                ),
                Vote(
                    voting_session_id=voting_session.id,
                    legislator_id=legislator_b.id,
                    value=VoteValue.AUSENCIA,
                    party="BBB",
                    uf="RJ",
                    legislature_id=56,
                    legislator_name="Deputado B",
                ),
            ]
        )
        await session.commit()


@pytest.mark.asyncio
async def test_health(api_client: AsyncClient) -> None:
    response = await api_client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


@pytest.mark.asyncio
async def test_list_and_get_propositions(api_client: AsyncClient, seeded: None) -> None:
    response = await api_client.get(
        "/api/v1/propositions",
        params={"type": "PL", "search": "transparencia"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["id"] == 100
    assert body["items"][0]["has_nominal_voting_sessions"] is True
    assert body["items"][0]["latest_nominal_session"]["vote_totals"]["sim"] == 1

    detail = await api_client.get("/api/v1/propositions/100")
    assert detail.status_code == 200
    body = detail.json()
    assert body["voting_sessions"][0]["id"] == "123-abc"
    assert body["descricao_tipo"] == "Projeto de Lei"
    assert body["official_status"]["state"] == "ENACTED"
    assert body["authors"][0]["nome"] == "Deputada A"
    assert body["tramitations"][0]["orgao_sigla"] == "PLEN"
    assert body["full_text"] == "Art. 1o Texto integral de teste."


@pytest.mark.asyncio
async def test_voting_session_detail_preserves_absence(
    api_client: AsyncClient,
    seeded: None,
) -> None:
    response = await api_client.get("/api/v1/voting-sessions/123-abc")
    assert response.status_code == 200
    body = response.json()
    votes = body["votes"]
    assert {vote["value"] for vote in votes} == {"SIM", "AUSENCIA"}
    assert body["participation_rate"] == 0.5
    assert body["proposition"]["has_nominal_voting_sessions"] is True
    assert body["proposition"]["nominal_voting_sessions_count"] == 1
    assert body["proposition"]["latest_nominal_session"]["id"] == "123-abc"
    assert body["proposition"]["latest_nominal_session"]["vote_totals"]["sim"] == 1
    assert body["proposition"]["latest_nominal_session"]["vote_totals"]["ausencia"] == 1


@pytest.mark.asyncio
async def test_legislator_filters_and_profile(api_client: AsyncClient, seeded: None) -> None:
    response = await api_client.get("/api/v1/legislators", params={"uf": "SP", "party": "AAA"})
    assert response.status_code == 200
    assert response.json()["items"][0]["id"] == 1

    for party_query in ["M", "MI", "MISS", "MISSAO", "missão"]:
        response = await api_client.get("/api/v1/legislators", params={"party": party_query})
        assert response.status_code == 200
        assert [item["id"] for item in response.json()["items"]] == [3]

    for name_query in ["Aurea", "áurea"]:
        response = await api_client.get("/api/v1/legislators", params={"name": name_query})
        assert response.status_code == 200
        assert [item["id"] for item in response.json()["items"]] == [3]

    profile = await api_client.get("/api/v1/legislators/1")
    assert profile.status_code == 200
    body = profile.json()
    assert body["terms"][0]["legislature_id"] == 56
    assert body["votes"][0]["value"] == "SIM"


@pytest.fixture
async def seeded_legislator_vote_totals(sessionmaker: async_sessionmaker) -> None:
    async with sessionmaker() as session:
        legislator = Legislator(
            camara_id=42,
            name="Deputada Contagem",
            current_party="AAA",
            current_uf="SP",
            current_legislature_id=57,
        )
        prop_2025 = Proposition(
            camara_id=4201,
            type_acronym="PL",
            number=1,
            year=2025,
            ementa="Proposicao de 2025",
        )
        prop_2026 = Proposition(
            camara_id=4202,
            type_acronym="PL",
            number=2,
            year=2026,
            ementa="Proposicao de 2026",
        )
        session.add_all([legislator, prop_2025, prop_2026])
        await session.flush()

        sessions = [
            VotingSession(
                camara_id=f"totals-{index}",
                proposition_id=prop_2026.id if year == 2026 else prop_2025.id,
                start_at=dt.datetime(year, month, 1, 12, tzinfo=dt.UTC),
                participation_rate=1.0,
            )
            for index, (year, month) in enumerate(
                [(2026, 4), (2026, 3), (2026, 2), (2025, 5), (2025, 4)],
                start=1,
            )
        ]
        session.add_all(sessions)
        await session.flush()

        for voting_session, value in zip(
            sessions,
            [
                VoteValue.SIM,
                VoteValue.NAO,
                VoteValue.AUSENCIA,
                VoteValue.SIM,
                VoteValue.ABSTENCAO,
            ],
            strict=True,
        ):
            session.add(
                Vote(
                    voting_session_id=voting_session.id,
                    legislator_id=legislator.id,
                    value=value,
                    party="AAA",
                    uf="SP",
                    legislature_id=57,
                    legislator_name="Deputada Contagem",
                )
            )
        await session.commit()


@pytest.mark.asyncio
async def test_legislator_vote_totals_are_aggregated_beyond_page(
    api_client: AsyncClient,
    seeded_legislator_vote_totals: None,
) -> None:
    response = await api_client.get("/api/v1/legislators/42", params={"votes_size": 2})
    assert response.status_code == 200
    body = response.json()

    assert len(body["votes"]) == 2
    assert body["votes_total"] == 5
    assert body["vote_totals"] == {
        "sim": 2,
        "nao": 1,
        "abstencao": 1,
        "ausencia": 1,
        "total": 5,
    }
    yearly = {item["year"]: item for item in body["vote_totals_by_year"]}
    assert yearly[2026]["propositions_count"] == 1
    assert yearly[2026]["voting_sessions_count"] == 3
    assert yearly[2026]["vote_totals"] == {
        "sim": 1,
        "nao": 1,
        "abstencao": 0,
        "ausencia": 1,
        "total": 3,
    }
    assert yearly[2025]["vote_totals"] == {
        "sim": 1,
        "nao": 0,
        "abstencao": 1,
        "ausencia": 0,
        "total": 2,
    }


@pytest.mark.asyncio
async def test_legislator_vote_history_can_be_filtered_by_year(
    api_client: AsyncClient,
    seeded_legislator_vote_totals: None,
) -> None:
    response = await api_client.get(
        "/api/v1/legislators/42",
        params={"year": 2026, "votes_size": 2},
    )
    assert response.status_code == 200
    body = response.json()

    assert len(body["votes"]) == 2
    assert body["votes_total"] == 3
    assert body["vote_totals"] == {
        "sim": 1,
        "nao": 1,
        "abstencao": 0,
        "ausencia": 1,
        "total": 3,
    }
    assert {vote["proposition_id"] for vote in body["votes"]} == {4202}


@pytest.fixture
async def seeded_multi_propositions(sessionmaker: async_sessionmaker) -> None:
    """Create two propositions: PEC 3/2021 and PL 10/2019."""
    async with sessionmaker() as session:
        prop_pec = Proposition(
            camara_id=200,
            type_acronym="PEC",
            type_code=136,
            number=3,
            year=2021,
            ementa="Reforma administrativa",
            chamber_url="https://example.com/200",
            last_vote_at=dt.datetime(2021, 6, 1, 12, tzinfo=dt.UTC),
        )
        prop_pl = Proposition(
            camara_id=201,
            type_acronym="PL",
            type_code=139,
            number=10,
            year=2019,
            ementa="Ementa oficial sobre transparencia",
            chamber_url="https://example.com/201",
            last_vote_at=dt.datetime(2019, 2, 1, 12, tzinfo=dt.UTC),
        )
        # Another PEC from 2021 to verify ranking (same type+year, different number)
        prop_pec_other = Proposition(
            camara_id=202,
            type_acronym="PEC",
            type_code=136,
            number=45,
            year=2021,
            ementa="Reforma tributaria",
            chamber_url="https://example.com/202",
            last_vote_at=dt.datetime(2021, 5, 1, 12, tzinfo=dt.UTC),
        )
        session.add_all([prop_pec, prop_pl, prop_pec_other])
        await session.commit()


@pytest.mark.asyncio
async def test_proposition_smart_search(
    api_client: AsyncClient,
    seeded_multi_propositions: None,
) -> None:
    # 1. Full structured ref: "PEC 3/2021" → exact match first
    resp = await api_client.get(
        "/api/v1/propositions", params={"search": "PEC 3/2021"}
    )
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert len(items) >= 1
    assert items[0]["id"] == 200  # PEC 3/2021 is the exact match
    assert items[0]["type_acronym"] == "PEC"
    assert items[0]["number"] == 3
    assert items[0]["year"] == 2021

    # 2. No-space variant: "pec3/2021"
    resp = await api_client.get(
        "/api/v1/propositions", params={"search": "pec3/2021"}
    )
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert items[0]["id"] == 200

    # 2b. Embedded reference still resolves against the catalog record.
    resp = await api_client.get(
        "/api/v1/propositions", params={"search": "PEC 3/2021 inteiro teor"}
    )
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert items[0]["id"] == 200
    assert items[0]["has_nominal_voting_sessions"] is False

    # 3. Space-separated variant: "PEC 3 2021"
    resp = await api_client.get(
        "/api/v1/propositions", params={"search": "PEC 3 2021"}
    )
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert items[0]["id"] == 200

    # 4. Number-only: "3/2021" without type → matches both PEC 3/2021
    resp = await api_client.get(
        "/api/v1/propositions", params={"search": "3/2021"}
    )
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert items[0]["id"] == 200

    # 5. Number-only with type dropdown: "3/2021" + type=PEC
    resp = await api_client.get(
        "/api/v1/propositions", params={"search": "3/2021", "type": "PEC"}
    )
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert items[0]["id"] == 200

    # 6. Freetext fallback: "transparencia" → ementa search
    resp = await api_client.get(
        "/api/v1/propositions", params={"search": "transparencia"}
    )
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert len(items) == 1
    assert items[0]["id"] == 201  # PL 10/2019

    # 7. Explicit number param (API-only, not in UI)
    resp = await api_client.get(
        "/api/v1/propositions", params={"type": "PEC", "number": 3, "year": 2021}
    )
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert len(items) == 1
    assert items[0]["id"] == 200

    # 8. "PEC 3/2021" should rank exact match above PEC 45/2021
    resp = await api_client.get(
        "/api/v1/propositions", params={"search": "PEC 3/2021"}
    )
    items = resp.json()["items"]
    ids = [item["id"] for item in items]
    assert ids.index(200) < ids.index(202)  # exact before same-type-year

    detail = await api_client.get("/api/v1/propositions/200")
    assert detail.status_code == 200
    body = detail.json()
    assert body["id"] == 200
    assert body["has_nominal_voting_sessions"] is False
    assert body["voting_sessions"] == []
