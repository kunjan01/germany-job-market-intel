"""End-to-end runner executing Stage 1 (collect), Stage 2 (process), and Stage 3 (analyze)."""

from __future__ import annotations

import argparse
import logging

from src.analyze_jobs import generate_reports
from src.collect_jobs import collect
from src.config import (
    DEFAULT_MAX_PAGES_PER_TERM,
    DEFAULT_PAGE_SIZE,
    DEFAULT_PUBLISHED_WITHIN_DAYS,
    PROCESSED_DATA_DIR,
    RAW_DATA_DIR,
    SEARCH_TERMS,
)
from src.process_jobs import process_postings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger(__name__)


def run_pipeline(
    days: int = DEFAULT_PUBLISHED_WITHIN_DAYS,
    size: int = DEFAULT_PAGE_SIZE,
    max_pages: int = DEFAULT_MAX_PAGES_PER_TERM,
    max_details: int | None = None,
    terms: list[str] | None = None,
    skip_collect: bool = False,
    include_dach: bool = False,
) -> tuple[str | None, str, str]:
    """Run collection (optional), cleaning/enrichment, and report generation."""
    raw_file = None
    if not skip_collect:
        raw_path = collect(
            terms=terms or SEARCH_TERMS,
            days=days,
            size=size,
            max_pages=max_pages,
            output_dir=RAW_DATA_DIR,
            max_details=max_details,
        )
        raw_file = str(raw_path)

    jsonl_path, _, _ = process_postings(
        raw_dir=RAW_DATA_DIR,
        output_dir=PROCESSED_DATA_DIR,
        germany_only=not include_dach,
    )
    md_path, html_path, _ = generate_reports(processed_file=jsonl_path)
    logger.info("Pipeline finished. Reports: %s, %s", md_path, html_path)
    return raw_file, str(md_path), str(html_path)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run full Germany Job Market Intelligence pipeline (Stages 1-3).")
    parser.add_argument("--days", type=int, default=DEFAULT_PUBLISHED_WITHIN_DAYS, help="Published within last N days (0-100).")
    parser.add_argument("--size", type=int, default=DEFAULT_PAGE_SIZE, help="Results per page.")
    parser.add_argument("--max-pages", type=int, default=DEFAULT_MAX_PAGES_PER_TERM, help="Max pages per search term.")
    parser.add_argument("--max-details", type=int, default=None, help="Optional cap on unique job detail API calls.")
    parser.add_argument("--terms", nargs="+", default=None, help="Optional subset of search terms.")
    parser.add_argument("--skip-collect", action="store_true", help="Skip Stage 1 API calls and re-run Stages 2-3 on local raw data.")
    parser.add_argument("--include-dach", action="store_true", help="Keep non-Germany postings (Austria/Switzerland).")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    run_pipeline(
        days=args.days,
        size=args.size,
        max_pages=args.max_pages,
        max_details=args.max_details,
        terms=args.terms,
        skip_collect=args.skip_collect,
        include_dach=args.include_dach,
    )


if __name__ == "__main__":
    main()
