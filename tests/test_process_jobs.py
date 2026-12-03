"""Offline unit tests for Stage 2 cleaning and feature extraction."""

import json
from pathlib import Path

from src.process_jobs import (
    clean_description,
    detect_german_requirement,
    detect_posting_language,
    detect_seniority,
    enrich_record,
    extract_skills,
    load_and_deduplicate_raw,
    process_postings,
)


def test_clean_description_strips_html_and_normalizes_whitespace() -> None:
    raw = "<p>Hello &amp; welcome!</p><ul><li>SQL &nbsp; Python</li></ul>"
    cleaned = clean_description(raw)
    assert cleaned == "Hello & welcome!\nSQL Python"


def test_detect_language_and_german_requirement() -> None:
    en_text = "We are looking for a Junior Data Analyst. Work with our data team. No German required, fluent English."
    lang = detect_posting_language("Junior Data Analyst", en_text)
    assert lang == "en"
    assert detect_german_requirement(en_text, lang) == "none_required"

    de_text = "Wir suchen einen Datenanalyst mit sehr gutem Deutsch (C1) und Erfahrung mit SQL und Python für unser Team."
    de_lang = detect_posting_language("Datenanalyst (m/w/d)", de_text)
    assert de_lang == "de"
    assert detect_german_requirement(de_text, de_lang) == "c1_c2_fluent"
    assert detect_german_requirement("Requires German (B2) and English.", "en") == "b1_b2_intermediate"
    assert detect_german_requirement("Gute Deutsch- und sehr gute Englischkenntnisse.", "de") == "b1_b2_intermediate"


def test_detect_seniority_and_skills() -> None:
    assert detect_seniority("Werkstudent Data Analytics (m/w/d)", "SQL and Power BI") == ("intern_working_student", True)
    assert detect_seniority("Junior Data Engineer", "Python and dbt") == ("junior_entry", True)
    assert detect_seniority("Senior Data Scientist", "5+ years experience") == ("mid_senior", False)
    assert detect_seniority("Data Engineer", "At least 4 years of professional experience in cloud ETL") == ("mid_senior", False)
    assert detect_seniority("Data Analyst (m/w/d)", "Mehr als 4 Jahre Berufserfahrung mit Snowflake") == ("mid_senior", False)

    skills = extract_skills("Data Analyst", "Must know Python, SQL, Power BI, BigQuery, and R.")
    assert skills == ["bigquery", "power_bi", "python", "r", "sql"]


def test_load_dedup_and_process_postings(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    run1 = raw_dir / "2026-12-03"
    run1.mkdir(parents=True)
    out_dir = tmp_path / "processed"

    records = [
        {
            "refnr": "100-A",
            "search_term": "Data Analyst",
            "title": "Junior Data Analyst (m/w/d)",
            "city": "Berlin",
            "description_html": None,
            "detail_status": -1,
        },
        {
            "refnr": "100-A",
            "search_term": "Junior Data",
            "title": "Junior Data Analyst (m/w/d)",
            "city": "Berlin",
            "country": "DEUTSCHLAND",
            "description_html": "<p>We use SQL, Python and Power BI. English only, no German required.</p>",
            "detail_status": 200,
        },
        {
            "refnr": "200-AT",
            "search_term": "Data Analyst",
            "title": "Data Analyst (m/w/d)",
            "city": "Wien",
            "country": "OESTERREICH",
            "description_html": "<p>SQL and Python</p>",
            "detail_status": 200,
        },
    ]
    (run1 / "postings_raw.jsonl").write_text(
        "\n".join(json.dumps(r) for r in records) + "\n",
        encoding="utf-8",
    )

    deduped = load_and_deduplicate_raw([run1 / "postings_raw.jsonl"])
    assert len(deduped) == 2
    assert sorted(deduped[0]["search_terms"]) == ["Data Analyst", "Junior Data"]
    assert deduped[0]["description_html"] is not None

    jsonl_path, csv_path, summary_path = process_postings(raw_dir=raw_dir, output_dir=out_dir)
    assert jsonl_path.exists()
    assert csv_path.exists()
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert summary["total_unique_postings"] == 1
    assert summary["filtered_non_germany_count"] == 1
    assert summary["fresher_friendly_count"] == 1
    assert summary["top_skills"]["sql"] == 1

    enriched = enrich_record(deduped[0])
    assert enriched["german_requirement"] == "none_required"
