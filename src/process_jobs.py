"""Stage 2: Clean, deduplicate, and enrich raw job postings for analysis.

Reads raw JSONL files produced by ``src.collect_jobs`` from ``data/raw/``,
cleans descriptions, deduplicates by ``refnr``, extracts seniority, language,
German/English requirements, remote options, and technical skills, and writes
structured datasets to ``data/processed/``.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import logging
import re
from collections import Counter
from pathlib import Path
from typing import Any

from src.config import PROCESSED_DATA_DIR, RAW_DATA_DIR

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger(__name__)

_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")

_DE_STOPWORDS = frozenset({
    "und", "der", "die", "das", "für", "mit", "von", "auf", "ein", "eine",
    "als", "wir", "sie", "du", "deine", "ihre", "über", "bei", "oder", "zur",
    "zum", "auch", "sind", "wird", "kann", "durch", "sowie", "aus",
})

_EN_STOPWORDS = frozenset({
    "and", "the", "for", "with", "from", "you", "your", "our", "we", "are",
    "will", "can", "this", "that", "have", "has", "about", "into", "their",
    "work", "team", "data", "experience", "skills", "required",
})

SKILL_PATTERNS: dict[str, re.Pattern[str]] = {
    "sql": re.compile(r"\b(sql|postgresql|mysql|t-sql|pl/sql|sqlite)\b", re.IGNORECASE),
    "python": re.compile(r"\bpython\b", re.IGNORECASE),
    "r": re.compile(r"(?:^|[\s,;/(\[])R(?=$|[\s,;/.)+\]])"),
    "excel": re.compile(r"\b(excel|vba)\b", re.IGNORECASE),
    "power_bi": re.compile(r"\bpower\s*bi\b", re.IGNORECASE),
    "tableau": re.compile(r"\btableau\b", re.IGNORECASE),
    "looker": re.compile(r"\blooker(?:\s*studio)?\b", re.IGNORECASE),
    "sap": re.compile(r"\bsap(?:\s+analytics\s+cloud|\s+bw|\s+bi|\s+hana)?\b", re.IGNORECASE),
    "snowflake": re.compile(r"\bsnowflake\b", re.IGNORECASE),
    "bigquery": re.compile(r"\bbigquery\b", re.IGNORECASE),
    "redshift": re.compile(r"\bredshift\b", re.IGNORECASE),
    "aws": re.compile(r"\b(aws|amazon web services)\b", re.IGNORECASE),
    "azure": re.compile(r"\bazure\b", re.IGNORECASE),
    "gcp": re.compile(r"\b(gcp|google cloud)\b", re.IGNORECASE),
    "spark": re.compile(r"\b(spark|pyspark|databricks)\b", re.IGNORECASE),
    "dbt": re.compile(r"\bdbt\b", re.IGNORECASE),
    "airflow": re.compile(r"\bairflow\b", re.IGNORECASE),
    "git": re.compile(r"\bgit(?:hub|lab)?\b", re.IGNORECASE),
    "docker": re.compile(r"\bdocker\b", re.IGNORECASE),
    "machine_learning": re.compile(r"\b(machine learning|scikit-learn|sklearn|tensorflow|pytorch|deep learning|ki-umfeld)\b", re.IGNORECASE),
    "statistics": re.compile(r"\b(statistics|statistik|a/b testing|hypothesis)\b", re.IGNORECASE),
    "pandas": re.compile(r"\bpandas\b", re.IGNORECASE),
}

_INTERN_RE = re.compile(
    r"\b(werkstudent|working\s+student|praktik(?:um|ant)|intern(?:ship)?|studentische\s+hilfskraft|abschlussarbeit|thesis)\b",
    re.IGNORECASE,
)
_JUNIOR_RE = re.compile(
    r"\b(junior|entry[\s-]level|graduate|trainee|berufseinsteiger|absolvent(?:en|innen)?|einstieg|associate)\b",
    re.IGNORECASE,
)
_SENIOR_TITLE_RE = re.compile(
    r"\b(senior|sr\.?|lead|principal|staff|head\s+of|director|manager|architect|expert)\b",
    re.IGNORECASE,
)
_YEARS_EXP_RE = re.compile(
    r"(?:mehr\s+als\s+|mindestens\s+|at\s+least\s+|min\.?\s*)?(\d+)\s*(?:\+|bis\s+\d+|-\s*\d+)?\s*(?:jahre|years?)\s+(?:of\s+(?:\w+\s+)?)?(?:berufserfahrung|erfahrung|experience)",
    re.IGNORECASE,
)

_C_LEVEL_GERMAN_RE = re.compile(
    r"(?:\b(?:deutsch(?:kenntnisse)?|german)[^.\n,;]{0,30}\b(?:c1|c2|fließend\w*|fliessend\w*|verhandlungssicher\w*|muttersprach\w*|sehr\s+gut\w*\b(?!\s+englisch)|fluent|native)"
    r"|(?:c1|c2|fließend\w*|fliessend\w*|verhandlungssicher\w*|muttersprach\w*|sehr\s+gut\w*)\s+(?:deutsch|german)"
    r"|(?:fluent|native|business\s+fluent)\s+german)",
    re.IGNORECASE,
)
_B_LEVEL_GERMAN_RE = re.compile(
    r"(?:\b(?:deutsch(?:kenntnisse)?|german)[^.\n,;]{0,30}\b(?:b1|b2|gut\w*\b(?!\s+englisch)|fortgeschritten\w*|good|intermediate)"
    r"|(?:b1|b2|gut\w*)\s+(?:deutsch|german)"
    r"|good\s+german)",
    re.IGNORECASE,
)
_A_LEVEL_GERMAN_RE = re.compile(
    r"(?:\b(?:deutsch(?:kenntnisse)?|german)[^.\n,;]{0,30}\b(?:a1|a2|grundkenntnisse|basis|basic)"
    r"|(?:a1|a2)\s+deutsch"
    r"|basic\s+german)",
    re.IGNORECASE,
)
_NO_GERMAN_RE = re.compile(
    r"\b(no\s+german\s+required|german\s+is\s+not\s+required|english[\s-]only|keine\s+deutschkenntnisse)\b",
    re.IGNORECASE,
)
_ENGLISH_REQ_RE = re.compile(
    r"\b(english|englisch(?:kenntnisse)?)\b",
    re.IGNORECASE,
)
_VISA_RE = re.compile(
    r"\b(visa|visum|blue\s*card|blaue\s*karte|relocation|sponsorship|umzugshilfe)\b",
    re.IGNORECASE,
)


def clean_description(raw_html: str | None) -> str:
    """Convert HTML or markdown-ish job description into normalized plain text."""
    if not raw_html:
        return ""
    text = html.unescape(raw_html)
    text = re.sub(r"</?(?:p|div|br|li|ul|ol|h[1-6])[^>]*>", "\n", text, flags=re.IGNORECASE)
    text = _TAG_RE.sub(" ", text)
    lines = [_WHITESPACE_RE.sub(" ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def detect_posting_language(title: str, description: str) -> str:
    """Classify posting language as 'de', 'en', or 'mixed'."""
    tokens = re.findall(r"[a-zäöüß]+", f"{title} {description}".lower())
    if not tokens:
        return "unknown"
    de_hits = sum(1 for tok in tokens if tok in _DE_STOPWORDS)
    en_hits = sum(1 for tok in tokens if tok in _EN_STOPWORDS)
    total = de_hits + en_hits
    if total < 3:
        return "unknown"
    de_ratio = de_hits / total
    if de_ratio >= 0.70:
        return "de"
    if de_ratio <= 0.30:
        return "en"
    return "mixed"


def detect_seniority(title: str, description: str) -> tuple[str, bool]:
    """Infer seniority bucket and whether the role is accessible to freshers."""
    if _INTERN_RE.search(title):
        return "intern_working_student", True
    if _JUNIOR_RE.search(title):
        return "junior_entry", True
    if _SENIOR_TITLE_RE.search(title):
        return "mid_senior", False

    # Fall back to explicit years-of-experience or junior cues in description
    years_matches = [int(m.group(1)) for m in _YEARS_EXP_RE.finditer(description)]
    if years_matches and max(years_matches) >= 3:
        return "mid_senior", False
    if _JUNIOR_RE.search(description) or (years_matches and max(years_matches) <= 2):
        return "junior_entry", True
    if _INTERN_RE.search(description):
        return "intern_working_student", True
    return "unspecified", False


def detect_german_requirement(description: str, posting_language: str) -> str:
    """Estimate required German level from description and posting language."""
    if _NO_GERMAN_RE.search(description):
        return "none_required"
    if _C_LEVEL_GERMAN_RE.search(description):
        return "c1_c2_fluent"
    if _B_LEVEL_GERMAN_RE.search(description):
        return "b1_b2_intermediate"
    if _A_LEVEL_GERMAN_RE.search(description):
        return "a1_a2_basic"
    if posting_language == "de":
        return "likely_required_de_posting"
    return "unspecified"


def detect_work_arrangement(homeoffice_possible: bool | None, title: str, description: str) -> str:
    """Classify work mode into 'remote', 'hybrid', or 'onsite_or_unspecified'."""
    combined = f"{title}\n{description}"
    if re.search(r"\b(100\s*%\s*remote|fully\s+remote|full\s+remote)\b", combined, re.IGNORECASE):
        return "remote"
    if re.search(r"\b(hybrid|mobiles\s+arbeiten|home\s*office|remote\s+work)\b", combined, re.IGNORECASE) or homeoffice_possible:
        return "hybrid"
    return "onsite_or_unspecified"


def extract_skills(title: str, description: str) -> list[str]:
    """Return sorted list of recognized technical skills mentioned in the posting."""
    combined = f"{title}\n{description}"
    return sorted(name for name, pattern in SKILL_PATTERNS.items() if pattern.search(combined))


def enrich_record(raw: dict[str, Any]) -> dict[str, Any]:
    """Transform a raw Stage 1 posting dict into a clean Stage 2 analytical record."""
    title = (raw.get("title") or "").strip()
    description_text = clean_description(raw.get("description_html"))
    posting_language = detect_posting_language(title, description_text)
    seniority_level, is_fresher_friendly = detect_seniority(title, description_text)
    skills = extract_skills(title, description_text)

    search_terms = raw.get("search_terms")
    if not search_terms:
        search_terms = [raw["search_term"]] if raw.get("search_term") else []

    return {
        "refnr": raw.get("refnr"),
        "title": title or None,
        "profession": raw.get("profession"),
        "company": raw.get("company"),
        "city": raw.get("city"),
        "postal_code": raw.get("postal_code"),
        "region": raw.get("region"),
        "country": raw.get("country"),
        "published_date": raw.get("published_date"),
        "entry_date": raw.get("entry_date"),
        "work_models": raw.get("work_models") or [],
        "job_type": raw.get("job_type"),
        "contract_duration": raw.get("contract_duration"),
        "homeoffice_possible": raw.get("homeoffice_possible"),
        "work_arrangement": detect_work_arrangement(raw.get("homeoffice_possible"), title, description_text),
        "seniority_level": seniority_level,
        "is_fresher_friendly": is_fresher_friendly,
        "posting_language": posting_language,
        "german_requirement": detect_german_requirement(description_text, posting_language),
        "english_mentioned": bool(_ENGLISH_REQ_RE.search(f"{title}\n{description_text}")),
        "visa_or_relocation_mentioned": bool(_VISA_RE.search(description_text)),
        "skills": skills,
        "skill_count": len(skills),
        "description_length_chars": len(description_text),
        "description_text": description_text,
        "search_terms": sorted(set(search_terms)),
        "ba_url": raw.get("ba_url"),
        "external_url": raw.get("external_url"),
        "detail_status": raw.get("detail_status"),
        "collected_at": raw.get("collected_at"),
    }


def load_and_deduplicate_raw(input_files: list[Path]) -> list[dict[str, Any]]:
    """Read raw JSONL files and deduplicate by refnr, merging search terms."""
    by_refnr: dict[str, dict[str, Any]] = {}
    for file_path in input_files:
        with file_path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                record = json.loads(line)
                refnr = record.get("refnr")
                if not refnr:
                    continue
                term = record.get("search_term")
                if refnr not in by_refnr:
                    merged = dict(record)
                    merged["search_terms"] = [term] if term else []
                    by_refnr[refnr] = merged
                else:
                    existing = by_refnr[refnr]
                    if term and term not in existing["search_terms"]:
                        existing["search_terms"].append(term)
                    # Prefer record with full description; on tie, prefer newer collected_at
                    existing_has_desc = bool(existing.get("description_html"))
                    record_has_desc = bool(record.get("description_html"))
                    newer = (record.get("collected_at") or "") >= (existing.get("collected_at") or "")
                    if (not existing_has_desc and record_has_desc) or (
                        existing_has_desc == record_has_desc and newer
                    ):
                        terms_keep = existing["search_terms"]
                        by_refnr[refnr] = dict(record)
                        by_refnr[refnr]["search_terms"] = terms_keep
    return list(by_refnr.values())


def discover_raw_files(raw_dir: Path, include_smoke_test: bool = False) -> list[Path]:
    """Find ``postings_raw.jsonl`` files under ``data/raw/``."""
    files = sorted(raw_dir.glob("*/postings_raw.jsonl"))
    if not include_smoke_test:
        non_smoke = [p for p in files if p.parent.name != "smoke_test"]
        if non_smoke:
            return non_smoke
    return files


def build_summary(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute aggregate Stage 2 summary metrics."""
    skill_counts: Counter[str] = Counter()
    city_counts: Counter[str] = Counter()
    seniority_counts: Counter[str] = Counter()
    language_counts: Counter[str] = Counter()
    german_counts: Counter[str] = Counter()

    for rec in records:
        skill_counts.update(rec.get("skills") or [])
        if rec.get("city"):
            city_counts[rec["city"]] += 1
        seniority_counts[rec.get("seniority_level", "unknown")] += 1
        language_counts[rec.get("posting_language", "unknown")] += 1
        german_counts[rec.get("german_requirement", "unknown")] += 1

    total = len(records)
    fresher_count = sum(1 for r in records if r.get("is_fresher_friendly"))
    return {
        "total_unique_postings": total,
        "fresher_friendly_count": fresher_count,
        "fresher_friendly_share": round(fresher_count / total, 4) if total else 0.0,
        "by_seniority": dict(seniority_counts),
        "by_posting_language": dict(language_counts),
        "by_german_requirement": dict(german_counts),
        "top_cities": dict(city_counts.most_common(15)),
        "top_skills": dict(skill_counts.most_common(20)),
    }


def is_germany_posting(record: dict[str, Any]) -> bool:
    """Return True if posting is in Germany or country metadata is missing."""
    country = record.get("country")
    if not country:
        return True
    return str(country).strip().upper() in {"DEUTSCHLAND", "GERMANY", "DE"}


def process_postings(
    raw_dir: Path = RAW_DATA_DIR,
    output_dir: Path = PROCESSED_DATA_DIR,
    include_smoke_test: bool = False,
    germany_only: bool = True,
) -> tuple[Path, Path, Path]:
    """Run Stage 2 processing and write JSONL, CSV, and summary JSON."""
    input_files = discover_raw_files(raw_dir, include_smoke_test=include_smoke_test)
    if not input_files:
        raise FileNotFoundError(f"No postings_raw.jsonl files found in {raw_dir}")

    logger.info("Loading raw postings from %d file(s)", len(input_files))
    deduped = load_and_deduplicate_raw(input_files)
    filtered_non_germany = 0
    if germany_only:
        before = len(deduped)
        deduped = [rec for rec in deduped if is_germany_posting(rec)]
        filtered_non_germany = before - len(deduped)
        if filtered_non_germany:
            logger.info("Filtered out %d non-Germany postings", filtered_non_germany)

    enriched = [enrich_record(rec) for rec in deduped]
    summary = build_summary(enriched)
    summary["filtered_non_germany_count"] = filtered_non_germany

    output_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = output_dir / "postings_clean.jsonl"
    csv_path = output_dir / "postings_clean.csv"
    summary_path = output_dir / "summary_stats.json"

    with jsonl_path.open("w", encoding="utf-8") as fh:
        for rec in enriched:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    csv_fields = [
        "refnr", "title", "profession", "company", "city", "postal_code", "region",
        "country", "published_date", "entry_date", "work_models", "job_type",
        "contract_duration", "homeoffice_possible", "work_arrangement",
        "seniority_level", "is_fresher_friendly", "posting_language",
        "german_requirement", "english_mentioned", "visa_or_relocation_mentioned",
        "skills", "skill_count", "description_length_chars", "search_terms",
        "ba_url", "external_url", "detail_status", "collected_at",
    ]
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=csv_fields)
        writer.writeheader()
        for rec in enriched:
            row = {k: rec.get(k) for k in csv_fields}
            row["work_models"] = "|".join(rec.get("work_models") or [])
            row["skills"] = "|".join(rec.get("skills") or [])
            row["search_terms"] = "|".join(rec.get("search_terms") or [])
            writer.writerow(row)

    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info("Processed %d unique postings -> %s, %s", len(enriched), jsonl_path, csv_path)
    return jsonl_path, csv_path, summary_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Clean and enrich raw BA job postings (Stage 2).")
    parser.add_argument("--include-smoke-test", action="store_true", help="Include data/raw/smoke_test even if dated runs exist.")
    parser.add_argument("--include-dach", action="store_true", help="Keep non-Germany postings (e.g. Austria/Switzerland) in output.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    process_postings(
        include_smoke_test=args.include_smoke_test,
        germany_only=not args.include_dach,
    )


if __name__ == "__main__":
    main()
