"""Automated, resumable, quota-aware YouTube creator discovery runner.

Usage:
    python scripts/run_discovery.py                  # generate jobs, then run
    python scripts/run_discovery.py --generate-only   # only generate jobs
    python scripts/run_discovery.py --run-only        # only run existing jobs
    python scripts/run_discovery.py --max-requests 10 # override the budget

    # Targeted keyword discovery -- coexists with the broad category x
    # city/state workflow above. Never touches unrelated pending jobs.
    python scripts/run_discovery.py --keyword "ssc exam" --max-requests 50
    python scripts/run_discovery.py --keyword "ssc cgl" --keyword "ssc chsl"
"""

import argparse
import asyncio

from config.settings import get_settings
from database.session import AsyncSessionFactory, engine
from services.discovery_job_service import DiscoveryJobGenerator
from services.discovery_runner import DiscoveryRunner
from services.keyword_expansion import KeywordExpansionService
from utils.logging import configure_logging, get_logger

settings = get_settings()
configure_logging(settings)
logger = get_logger(__name__)


def normalize_keywords(raw: list[str] | None) -> list[str]:
    """Strips, drops blanks, and de-duplicates repeated ``--keyword`` values
    while preserving first-seen order."""
    if not raw:
        return []
    return list(dict.fromkeys(keyword.strip() for keyword in raw if keyword.strip()))


async def generate_jobs() -> tuple[int, int]:
    async with AsyncSessionFactory() as session:
        generator = DiscoveryJobGenerator(session, settings)
        return await generator.generate_and_persist()


async def generate_keyword_jobs(keywords: list[str]) -> tuple[int, int]:
    async with AsyncSessionFactory() as session:
        generator = DiscoveryJobGenerator(session, settings)
        return await generator.generate_and_persist_keywords(keywords)


async def expanded_queries(keywords: list[str]) -> list[str]:
    """The full set of queries the seed keywords correspond to.

    Mirrors the expansion applied by ``DiscoveryJobGenerator`` so the runner
    claims exactly the jobs that generation created. With V2 expansion off
    this returns the seeds unchanged.
    """
    return KeywordExpansionService(settings).expand_many(keywords)


async def run_discovery(
    max_requests: int | None,
    queries: list[str] | None = None,
    desired_topic: str | None = None,
) -> None:
    async with AsyncSessionFactory() as session:
        runner = DiscoveryRunner(session, settings, desired_topic=desired_topic)
        summary = await runner.run(max_requests=max_requests, queries=queries)
        logger.info("Discovery run finished", **summary.as_dict())


async def async_main(args: argparse.Namespace) -> None:
    """Runs job generation and/or execution inside a single event loop.

    The module-level async engine (and its underlying asyncpg connection
    pool) is created once at import time but only ever *connects* lazily,
    inside whichever event loop is running when a session first executes a
    query. Previously this script called ``asyncio.run()`` twice -- once for
    generation, once for the run -- which spins up two independent event
    loops. Connections opened against the first loop were then reused
    against the second (now-closed) loop, producing
    ``Future ... attached to a different loop`` / ``RuntimeError: Event loop
    is closed``. Keeping both phases inside one ``asyncio.run()`` call (and
    therefore one event loop) fixes that at the source. The engine is
    disposed at the end of the same loop so pooled connections are closed
    cleanly rather than left dangling for garbage collection.
    """
    keywords = normalize_keywords(args.keyword)
    try:
        if keywords:
            # Targeted keyword discovery: independent of, and never touches,
            # pending jobs from the broad category x city/state workflow.
            if not args.run_only:
                total_queries, created = await generate_keyword_jobs(keywords)
                logger.info(
                    "Targeted keyword jobs generated",
                    keywords=keywords,
                    total_queries=total_queries,
                    newly_created=created,
                    skipped_existing=total_queries - created,
                )

            if args.generate_only:
                return

            # Under V2 the seed keywords were expanded into several jobs at
            # generation time, so the run must claim every expanded query --
            # not just the seeds the operator typed, which would leave the
            # expansion sitting unprocessed.
            await run_discovery(
                args.max_requests,
                queries=await expanded_queries(keywords),
                desired_topic=args.desired_topic,
            )
            return

        if not args.run_only:
            total_queries, created = await generate_jobs()
            logger.info(
                "Discovery jobs generated",
                total_queries=total_queries,
                newly_created=created,
                skipped_existing=total_queries - created,
            )

        if args.generate_only:
            return

        await run_discovery(args.max_requests, desired_topic=args.desired_topic)
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Automated YouTube creator discovery runner")
    parser.add_argument(
        "--generate-only",
        action="store_true",
        help="Only generate discovery jobs from categories x cities/states; don't run them.",
    )
    parser.add_argument(
        "--run-only",
        action="store_true",
        help="Skip job generation; only process pending/resumable jobs.",
    )
    parser.add_argument(
        "--max-requests",
        type=int,
        default=None,
        help="Override DISCOVERY_MAX_SEARCH_REQUESTS_PER_RUN for this invocation.",
    )
    parser.add_argument(
        "--keyword",
        action="append",
        default=None,
        help=(
            "Run targeted discovery for this keyword instead of the broad "
            "categories x cities/states workflow. Repeatable "
            "(--keyword a --keyword b). Existing pending jobs are left untouched."
        ),
    )
    parser.add_argument(
        "--desired-topic",
        default=None,
        help=(
            "V2 only: prefer creators who actually publish about this topic "
            "(e.g. 'Online MBA') rather than merely ranking for the keyword. "
            "Overrides DESIRED_TOPIC for this invocation."
        ),
    )
    args = parser.parse_args()

    asyncio.run(async_main(args))


if __name__ == "__main__":
    main()
