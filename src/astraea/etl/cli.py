from __future__ import annotations

import argparse
import asyncio

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from astraea.camara.client import CamaraClient
from astraea.config import get_settings
from astraea.etl.service import CamaraETL, default_end_date, default_start_date, parse_date_arg


async def run_etl(args: argparse.Namespace) -> None:
    settings = get_settings()
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
    async with CamaraClient(
        base_url=settings.camara_base_url,
        timeout_seconds=settings.camara_timeout_seconds,
        max_retries=settings.camara_max_retries,
    ) as client:
        service = CamaraETL(sessionmaker=sessionmaker, client=client)
        result = await service.run(
            start_date=parse_date_arg(args.start_date, default_start_date()),
            end_date=parse_date_arg(args.end_date, default_end_date()),
            max_propositions=args.max_propositions,
        )
    await engine.dispose()
    print(
        "ETL complete: "
        f"propositions={result.propositions_count}, "
        f"voting_sessions={result.voting_sessions_count}, "
        f"votes={result.votes_count}, "
        f"errors={len(result.errors)}"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the Astraea Camara ETL pipeline.")
    parser.add_argument("--start-date", help="Inclusive ISO date. Defaults to 2019-01-01.")
    parser.add_argument("--end-date", help="Inclusive ISO date. Defaults to today.")
    parser.add_argument(
        "--max-propositions",
        type=int,
        help="Development safeguard limiting proposition summaries inspected.",
    )
    return parser


def main() -> None:
    parser = build_parser()
    asyncio.run(run_etl(parser.parse_args()))


if __name__ == "__main__":
    main()

