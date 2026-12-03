"""Collect Germany data-role job postings from Bundesagentur für Arbeit API.

Saves raw, minimally filtered records (excluding personal contact details) to
data/raw/<YYYY-MM-DD>/postings_raw.jsonl without overwriting previous runs.
"""

from __future__ import annotations

import argparse
import base64
import json
import logging
import random
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from src.config import (
    BA_API_KEY,
    BA_BASE_URL,
    BA_DETAILS_PATH,
    BA_SEARCH_PATH,
    BA_WEB_DETAIL_URL,
    DEFAULT_MAX_PAGES_PER_TERM,
    DEFAULT_PAGE_SIZE,
    DEFAULT_PUBLISHED_WITHIN_DAYS,
    MAX_RETRIES,
    RAW_DATA_DIR,
    REQUEST_DELAY_SECONDS,
    REQUEST_TIMEOUT_SECONDS,
    SEARCH_TERMS,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger(__name__)


def build_session() -> requests.Session:
    """Create an HTTP session with the required Jobsuche header."""
    session = requests.Session()
    session.headers.update(
        {
            "X-API-Key": BA_API_KEY,
            "Accept": "application/json",
            "User-Agent": "germany-job-market-intel/0.1 (non-commercial-portfolio)",
        }
    )
    return session


def encode_refnr(refnr: str) -> str:
    """Base64-encode a job reference number for the jobdetails endpoint."""
    return base64.b64encode(refnr.encode("utf-8")).decode("utf-8")


def request_json_with_retry(
    session: requests.Session,
    url: str,
    params: dict[str, Any] | None = None,
) -> tuple[int, dict[str, Any] | None]:
    """Perform a GET request with backoff on 429/5xx. Returns (status_code, json_or_none)."""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = session.get(url, params=params, timeout=REQUEST_TIMEOUT_SECONDS)
        except requests.RequestException as exc:
            wait = REQUEST_DELAY_SECONDS * (2**attempt)
            logger.warning("Network error on %s (%s). Retry %d/%d in %.1fs", url, exc, attempt, MAX_RETRIES, wait)
            time.sleep(wait)
            continue

        if response.status_code == 200:
            try:
                return 200, response.json()
            except ValueError:
                logger.warning("Invalid JSON from %s", url)
                return 200, None

        if response.status_code in (429, 500, 502, 503, 504):
            wait = REQUEST_DELAY_SECONDS * (2**attempt) + random.uniform(0.1, 0.5)
            logger.warning("HTTP %d from %s. Retry %d/%d in %.1fs", response.status_code, url, attempt, MAX_RETRIES, wait)
            time.sleep(wait)
            continue

        # 400/401/403/404 are non-retryable client or missing-resource responses
        return response.status_code, None

    return 0, None


def _polite_sleep() -> None:
    time.sleep(REQUEST_DELAY_SECONDS + random.uniform(0.05, 0.25))


def _extract_company(search_item: dict[str, Any], details: dict[str, Any] | None) -> str | None:
    """Safely extract employer name across API schema variations."""
    for source in (details, search_item):
        if not source:
            continue
        ag = source.get("arbeitgeber")
        if isinstance(ag, dict) and ag.get("name"):
            return str(ag["name"]).strip()
        if isinstance(ag, str) and ag.strip():
            return ag.strip()
        for key in ("arbeitgeberName", "firma"):
            val = source.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    return None


def _extract_location(search_item: dict[str, Any], details: dict[str, Any] | None) -> dict[str, str | None]:
    """Safely extract city, postal code, region, and country across v4/v6 schemas."""
    loc: dict[str, Any] = {}
    for source in (details, search_item):
        if not source:
            continue
        if isinstance(source.get("arbeitsort"), dict):
            loc = source["arbeitsort"]
            break
        if isinstance(source.get("arbeitsorte"), list) and source["arbeitsorte"]:
            first_loc = source["arbeitsorte"][0]
            if isinstance(first_loc, dict):
                loc = first_loc
                break
        if isinstance(source.get("stellenlokationen"), list) and source["stellenlokationen"]:
            first_loc = source["stellenlokationen"][0]
            if isinstance(first_loc, dict):
                loc = first_loc.get("adresse") if isinstance(first_loc.get("adresse"), dict) else first_loc
                break

    return {
        "city": loc.get("ort"),
        "postal_code": loc.get("plz"),
        "region": loc.get("region"),
        "country": loc.get("land"),
    }


def _extract_work_models(search_item: dict[str, Any], details: dict[str, Any]) -> list[str] | None:
    """Extract work-time models from legacy list or v6 boolean flags."""
    legacy = details.get("arbeitszeitmodelle") or search_item.get("arbeitszeitmodelle")
    if legacy:
        return legacy

    source = details if details else search_item
    models: list[str] = []
    if source.get("arbeitszeitVollzeit") or search_item.get("arbeitszeitVollzeit"):
        models.append("VOLLZEIT")
    teilzeit_keys = (
        "arbeitszeitTeilzeitFlexibel",
        "arbeitszeitTeilzeitVormittag",
        "arbeitszeitTeilzeitNachmittag",
        "arbeitszeitTeilzeitAbend",
    )
    if any(source.get(k) or search_item.get(k) for k in teilzeit_keys):
        models.append("TEILZEIT")
    if source.get("arbeitszeitSchichtNachtWochenende") or search_item.get("arbeitszeitSchichtNachtWochenende"):
        models.append("SCHICHT_NACHT_WOCHENENDE")
    if source.get("homeofficemoeglich") or search_item.get("homeofficemoeglich"):
        models.append("HOMEOFFICE")
    return models or None


def _first_non_empty(*values: Any) -> Any:
    for val in values:
        if val is not None and val != "":
            return val
    return None


def extract_minimal_record(
    search_item: dict[str, Any],
    details: dict[str, Any] | None,
    detail_status: int,
    search_term: str,
    collected_at: str,
) -> dict[str, Any]:
    """Keep only needed non-personal fields (no recruiter email/phone/name)."""
    refnr = search_item.get("refnr") or search_item.get("referenznummer")
    details = details or {}

    title = _first_non_empty(
        details.get("titel"),
        details.get("stellenangebotsTitel"),
        search_item.get("titel"),
        search_item.get("stellenangebotsTitel"),
        search_item.get("beruf"),
        search_item.get("hauptberuf"),
    )
    description_html = _first_non_empty(
        details.get("stellenbeschreibung"),
        details.get("stellenangebotsBeschreibung"),
    )
    det_pub_range = details.get("veroeffentlichungszeitraum") or {}
    search_pub_range = search_item.get("veroeffentlichungszeitraum") or {}
    published_date = _first_non_empty(
        details.get("aktuelleVeroeffentlichungsDatum"),
        details.get("datumErsteVeroeffentlichung"),
        det_pub_range.get("von") if isinstance(det_pub_range, dict) else None,
        search_item.get("aktuelleVeroeffentlichungsdatum"),
        search_item.get("aktuelleVeroeffentlichungsDatum"),
        search_item.get("datumErsteVeroeffentlichung"),
        search_pub_range.get("von") if isinstance(search_pub_range, dict) else None,
    )
    det_entry_range = details.get("eintrittszeitraum") or {}
    search_entry_range = search_item.get("eintrittszeitraum") or {}
    entry_date = _first_non_empty(
        details.get("eintrittstermin"),
        det_entry_range.get("von") if isinstance(det_entry_range, dict) else None,
        search_item.get("eintrittsdatum"),
        search_entry_range.get("von") if isinstance(search_entry_range, dict) else None,
    )
    location = _extract_location(search_item, details)

    return {
        "refnr": refnr,
        "search_term": search_term,
        "collected_at": collected_at,
        "title": title,
        "profession": _first_non_empty(
            details.get("beruf"),
            details.get("hauptberuf"),
            search_item.get("beruf"),
            search_item.get("hauptberuf"),
        ),
        "company": _extract_company(search_item, details),
        "city": location["city"],
        "postal_code": location["postal_code"],
        "region": location["region"],
        "country": location["country"],
        "published_date": published_date,
        "modified_date": _first_non_empty(
            details.get("aenderungsdatum"),
            search_item.get("modifikationsTimestamp"),
            search_item.get("aenderungsdatum"),
        ),
        "entry_date": entry_date,
        "work_models": _extract_work_models(search_item, details),
        "job_type": _first_non_empty(details.get("stellenangebotsart"), search_item.get("stellenangebotsart")),
        "contract_duration": _first_non_empty(details.get("vertragsdauer"), search_item.get("vertragsdauer")),
        "homeoffice_possible": _first_non_empty(
            details.get("homeofficemoeglich"), search_item.get("homeofficemoeglich")
        ),
        "description_html": description_html,
        "ba_url": BA_WEB_DETAIL_URL.format(refnr=refnr) if refnr else None,
        "external_url": _first_non_empty(
            search_item.get("externeUrl"),
            details.get("externeUrl"),
            details.get("allianzpartnerUrl"),
            search_item.get("allianzpartnerUrl"),
        ),
        "detail_status": detail_status,
    }


def search_jobs(
    session: requests.Session,
    term: str,
    page: int,
    size: int,
    days: int,
) -> dict[str, Any] | None:
    """Query one page of BA job search results."""
    url = f"{BA_BASE_URL}{BA_SEARCH_PATH}"
    params = {
        "was": term,
        "page": page,
        "size": size,
        "veroeffentlichtseit": days,
        # angebotsart omitted by default so both regular jobs (1) and internships/trainee (34) appear
    }
    status, payload = request_json_with_retry(session, url, params=params)
    if status != 200 or payload is None:
        logger.error("Search failed for term='%s' page=%d (status=%d)", term, page, status)
        return None
    return payload


def fetch_job_details(session: requests.Session, refnr: str) -> tuple[int, dict[str, Any] | None]:
    """Fetch full job details for a single reference number."""
    encoded = encode_refnr(refnr)
    url = f"{BA_BASE_URL}{BA_DETAILS_PATH}/{encoded}"
    return request_json_with_retry(session, url)


def collect(
    terms: list[str],
    days: int,
    size: int,
    max_pages: int,
    output_dir: Path,
    max_details: int | None = None,
    smoke_test: bool = False,
) -> Path:
    """Run collection across search terms and write raw JSONL + run metadata."""
    session = build_session()
    run_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    collected_at = datetime.now(timezone.utc).isoformat()

    run_dir = output_dir / ("smoke_test" if smoke_test else run_date)
    run_dir.mkdir(parents=True, exist_ok=True)
    raw_file = run_dir / "postings_raw.jsonl"
    meta_file = run_dir / "run_metadata.json"

    # Cache details per refnr within the same run so overlapping terms don't refetch the same job
    detail_cache: dict[str, tuple[int, dict[str, Any] | None]] = {}
    records_written = 0
    details_fetched = 0
    detail_failures = 0

    with raw_file.open("w", encoding="utf-8") as fh:
        for term in terms:
            logger.info("Searching term='%s' (days=%d, max_pages=%d)", term, days, max_pages)
            for page in range(1, max_pages + 1):
                payload = search_jobs(session, term=term, page=page, size=size, days=days)
                _polite_sleep()
                if not payload:
                    break

                items = payload.get("stellenangebote") or payload.get("ergebnisliste") or []
                if smoke_test and page == 1:
                    logger.info("Smoke test search top-level keys: %s", list(payload.keys()))
                    if items:
                        logger.info("Smoke test first search item keys: %s", list(items[0].keys()))

                if not items:
                    break

                for item in items:
                    refnr = item.get("refnr") or item.get("referenznummer")
                    if not refnr:
                        continue

                    if refnr in detail_cache:
                        status, details = detail_cache[refnr]
                    elif max_details is not None and details_fetched >= max_details:
                        status, details = -1, None  # skipped due to max_details cap
                    else:
                        status, details = fetch_job_details(session, refnr)
                        details_fetched += 1
                        if status != 200:
                            detail_failures += 1
                        if smoke_test and details_fetched == 1 and details:
                            logger.info("Smoke test detail keys: %s", list(details.keys()))
                        detail_cache[refnr] = (status, details)
                        _polite_sleep()

                    record = extract_minimal_record(
                        search_item=item,
                        details=details,
                        detail_status=status,
                        search_term=term,
                        collected_at=collected_at,
                    )
                    fh.write(json.dumps(record, ensure_ascii=False) + "\n")
                    records_written += 1

                max_total = payload.get("maxErgebnisse")
                if len(items) < size or (isinstance(max_total, int) and page * size >= max_total):
                    break

    metadata = {
        "run_date": run_date,
        "collected_at": collected_at,
        "terms": terms,
        "days": days,
        "page_size": size,
        "max_pages": max_pages,
        "records_written": records_written,
        "unique_refnrs_fetched": len(detail_cache),
        "detail_failures": detail_failures,
        "smoke_test": smoke_test,
    }
    meta_file.write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info("Done. Wrote %d records (%d unique jobs) to %s", records_written, len(detail_cache), raw_file)
    return raw_file


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Collect Germany data job postings from BA API.")
    parser.add_argument("--days", type=int, default=DEFAULT_PUBLISHED_WITHIN_DAYS, help="Published within last N days (0-100).")
    parser.add_argument("--size", type=int, default=DEFAULT_PAGE_SIZE, help="Results per page.")
    parser.add_argument("--max-pages", type=int, default=DEFAULT_MAX_PAGES_PER_TERM, help="Max pages per search term.")
    parser.add_argument("--max-details", type=int, default=None, help="Optional cap on unique job detail API calls.")
    parser.add_argument("--terms", nargs="+", default=None, help="Optional subset of search terms (overrides config.SEARCH_TERMS).")
    parser.add_argument("--smoke-test", action="store_true", help="Run 1 query, 5 results, max 2 detail calls and log JSON keys.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.smoke_test:
        collect(
            terms=["Data Analyst"],
            days=args.days,
            size=5,
            max_pages=1,
            output_dir=RAW_DATA_DIR,
            max_details=2,
            smoke_test=True,
        )
    else:
        collect(
            terms=args.terms or SEARCH_TERMS,
            days=args.days,
            size=args.size,
            max_pages=args.max_pages,
            output_dir=RAW_DATA_DIR,
            max_details=args.max_details,
        )


if __name__ == "__main__":
    main()
