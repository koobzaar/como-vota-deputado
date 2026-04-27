from __future__ import annotations

import datetime as dt
import re
import unicodedata
from typing import Any

from astraea.db.models import VoteValue


def strip_accents(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def normalize_key(value: str) -> str:
    return re.sub(r"\s+", " ", strip_accents(value)).strip().upper()


def normalize_vote_value(raw_value: str | None) -> VoteValue:
    if raw_value is None:
        raise ValueError("Missing vote value")
    value = normalize_key(raw_value)
    if value in {"SIM", "S", "YES"}:
        return VoteValue.SIM
    if value in {"NAO", "NÃO", "N", "NO"}:
        return VoteValue.NAO
    if value in {"ABSTENCAO", "ABSTENÇÃO", "ABSTENCAO TOTAL"}:
        return VoteValue.ABSTENCAO
    if value in {"OBSTRUCAO", "OBSTRUÇÃO"}:
        return VoteValue.ABSTENCAO
    if value in {"AUSENCIA", "AUSÊNCIA", "AUSENTE"}:
        return VoteValue.AUSENCIA
    raise ValueError(f"Unsupported vote value: {raw_value!r}")


def parse_datetime(value: str | None) -> dt.datetime | None:
    if not value:
        return None
    cleaned = value.replace("Z", "+00:00")
    parsed = dt.datetime.fromisoformat(cleaned)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=dt.UTC)
    return parsed


def parse_date(value: str | None) -> dt.date | None:
    if not value:
        return None
    return dt.date.fromisoformat(value[:10])


def chamber_proposition_url(camara_id: int) -> str:
    return f"https://www.camara.leg.br/proposicoesWeb/fichadetramitacao?idProposicao={camara_id}"


def pick_voting_start(payload: dict[str, Any]) -> dt.datetime | None:
    return parse_datetime(
        payload.get("dataHoraInicio")
        or payload.get("dataHoraRegistro")
        or payload.get("data")
        or payload.get("dataHora")
    )


def pick_voting_end(payload: dict[str, Any]) -> dt.datetime | None:
    return parse_datetime(payload.get("dataHoraFim"))


def pick_voting_result(payload: dict[str, Any]) -> str | None:
    value = payload.get("resultado") or payload.get("resultadoVotacao") or payload.get("aprovacao")
    if value is None or value == "":
        return None
    return str(value)


def deputy_payload(payload: dict[str, Any]) -> dict[str, Any]:
    deputy = payload.get("deputado_") or payload.get("deputado") or payload.get("parlamentar")
    if isinstance(deputy, dict):
        return deputy
    return payload


def deputy_camara_id(payload: dict[str, Any]) -> int | None:
    deputy = deputy_payload(payload)
    raw_id = deputy.get("id") or deputy.get("idDeputado") or deputy.get("codDeputado")
    if raw_id is None:
        return None
    return int(raw_id)


def deputy_name(payload: dict[str, Any]) -> str | None:
    deputy = deputy_payload(payload)
    return deputy.get("nome") or deputy.get("nomeParlamentar")


def deputy_party(payload: dict[str, Any]) -> str | None:
    deputy = deputy_payload(payload)
    party = payload.get("siglaPartido") or deputy.get("siglaPartido")
    return party.upper() if isinstance(party, str) else party


def deputy_uf(payload: dict[str, Any]) -> str | None:
    deputy = deputy_payload(payload)
    uf = (
        payload.get("siglaUf")
        or payload.get("siglaUF")
        or deputy.get("siglaUf")
        or deputy.get("siglaUF")
    )
    return uf.upper() if isinstance(uf, str) else uf


def deputy_legislature_id(payload: dict[str, Any]) -> int | None:
    deputy = deputy_payload(payload)
    raw_id = payload.get("idLegislatura") or deputy.get("idLegislatura")
    if raw_id is None:
        return None
    return int(raw_id)


def infer_legislature_id(moment: dt.datetime | None) -> int | None:
    if moment is None:
        return None
    if 2019 <= moment.year <= 2022:
        return 56
    if 2023 <= moment.year <= 2026:
        return 57
    return None
