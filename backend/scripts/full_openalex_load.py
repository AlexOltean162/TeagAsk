"""
Full OpenAlex data loading script for TeagAsk.
Ingests all Teagasc papers with abstracts using existing ingestion flow.
"""

import argparse
import asyncio
import math
import os
import sys

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services.graphiti_service import GraphitiService
from services.openalex_service import OpenAlexService


async def ingest_all_papers(per_page: int, delay_seconds: float) -> dict:
    """Ingest all available Teagasc papers with abstracts."""
    graphiti = GraphitiService()
    openalex = OpenAlexService()

    await graphiti.initialize()

    try:
        total_available = await openalex.get_total_papers_count()
        total_pages = max(1, math.ceil(total_available / per_page))
        existing_ids = await graphiti.get_ingested_paper_ids()

        print("=" * 60)
        print("TeagAsk Full OpenAlex Ingestion")
        print("=" * 60)
        print(f"Total available (OpenAlex): {total_available}")
        print(f"Already ingested: {len(existing_ids)}")
        print(f"Per page: {per_page}")
        print(f"Pages to scan: {total_pages}")
        print(f"Delay between papers: {delay_seconds}s")
        print()

        ingested = 0
        skipped = 0
        failed = 0

        for page in range(1, total_pages + 1):
            papers = await openalex.fetch_teagasc_papers(page=page, per_page=per_page)
            if not papers:
                continue

            print(f"Page {page}/{total_pages} - {len(papers)} papers")

            for idx, paper in enumerate(papers, start=1):
                paper_id = paper.get("id", "")
                title = paper.get("title", "Unknown")[:60]

                if paper_id in existing_ids:
                    skipped += 1
                    print(f"  [{idx}/{len(papers)}] Skipped (already ingested): {title}")
                else:
                    try:
                        print(f"  [{idx}/{len(papers)}] Ingesting: {title}...")
                        full_paper = await openalex.fetch_paper_details(paper_id)
                        await graphiti.ingest_research_paper(full_paper)
                        ingested += 1
                        existing_ids.add(paper_id)
                    except Exception as exc:
                        failed += 1
                        print(f"  ⚠️ Error ingesting {paper_id}: {str(exc)[:120]}")

                if delay_seconds > 0:
                    await asyncio.sleep(delay_seconds)

        print("\n" + "=" * 60)
        print("Summary")
        print("=" * 60)
        print(f"Ingested: {ingested}")
        print(f"Skipped: {skipped}")
        print(f"Failed: {failed}")
        print(f"Total processed: {ingested + skipped + failed}")

        return {
            "ingested": ingested,
            "skipped": skipped,
            "failed": failed,
            "total_processed": ingested + skipped + failed,
        }
    finally:
        await graphiti.close()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Ingest all Teagasc OpenAlex papers with abstracts."
    )
    parser.add_argument(
        "--per-page",
        type=int,
        default=200,
        help="OpenAlex page size (max 200).",
    )
    parser.add_argument(
        "--delay-seconds",
        type=float,
        default=2.0,
        help="Delay between each paper to avoid rate limiting.",
    )
    return parser.parse_args()


async def main():
    args = parse_args()
    per_page = max(1, min(200, args.per_page))
    await ingest_all_papers(per_page=per_page, delay_seconds=args.delay_seconds)


if __name__ == "__main__":
    asyncio.run(main())
