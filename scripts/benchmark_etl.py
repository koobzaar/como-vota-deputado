import argparse
import asyncio
import time

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from astraea.camara.client import CamaraClient
from astraea.config import get_settings
from astraea.etl.service import CamaraETL, default_end_date, default_start_date, parse_date_arg


async def run_benchmark(args):
    print("Starting ETL Benchmark...")
    print(f"Start Date: {args.start_date}")
    print(f"End Date: {args.end_date}")
    print(f"Max Propositions: {args.max_propositions}")

    settings = get_settings()
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
    
    start_time = time.perf_counter()
    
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
        
    end_time = time.perf_counter()
    duration = end_time - start_time
    
    await engine.dispose()
    
    print("\n--- Benchmark Results ---")
    print(f"Time Taken:             {duration:.2f} seconds")
    print(f"Propositions Processed: {result.propositions_count}")
    print(f"Voting Sessions:        {result.voting_sessions_count}")
    print(f"Total Votes:            {result.votes_count}")
    print(f"Errors:                 {len(result.errors)}")
    
    if duration > 0 and result.propositions_count > 0:
        throughput = result.propositions_count / duration
        print(f"Throughput:             {throughput:.2f} propositions/second")
    else:
        print("Throughput:             N/A")

def main():
    parser = argparse.ArgumentParser(description="Benchmark Astraea Camara ETL pipeline.")
    parser.add_argument("--start-date", default="2025-01-01", help="Inclusive ISO date.")
    parser.add_argument("--end-date", default="2025-12-31", help="Inclusive ISO date.")
    parser.add_argument("--max-propositions", type=int, default=50, help="Max propositions to inspect.")  # noqa: E501
    
    args = parser.parse_args()
    asyncio.run(run_benchmark(args))

if __name__ == "__main__":
    main()
