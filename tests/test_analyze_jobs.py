"""Offline unit tests for Stage 3 market analysis and report generation."""

import json
from pathlib import Path

from src.analyze_jobs import compute_market_analysis, generate_reports


def test_compute_market_analysis_and_reports(tmp_path: Path) -> None:
    processed_file = tmp_path / "postings_clean.jsonl"
    reports_dir = tmp_path / "reports"

    sample_records = [
        {
            "refnr": "1",
            "city": "Berlin",
            "seniority_level": "junior_entry",
            "is_fresher_friendly": True,
            "posting_language": "en",
            "german_requirement": "none_required",
            "work_arrangement": "hybrid",
            "visa_or_relocation_mentioned": True,
            "skills": ["python", "sql", "dbt"],
            "detail_status": 200,
        },
        {
            "refnr": "2",
            "city": "Munich",
            "seniority_level": "mid_senior",
            "is_fresher_friendly": False,
            "posting_language": "de",
            "german_requirement": "c1_c2_fluent",
            "work_arrangement": "onsite_or_unspecified",
            "visa_or_relocation_mentioned": False,
            "skills": ["sql", "power_bi"],
            "detail_status": 200,
        },
        {
            "refnr": "4",
            "city": "Frankfurt",
            "seniority_level": "junior_entry",
            "is_fresher_friendly": True,
            "posting_language": "en",
            "german_requirement": "c1_c2_fluent",
            "work_arrangement": "onsite_or_unspecified",
            "visa_or_relocation_mentioned": False,
            "skills": ["python"],
            "detail_status": 200,
        },
        {
            "refnr": "3",
            "city": "Hamburg",
            "seniority_level": "unspecified",
            "is_fresher_friendly": False,
            "posting_language": "unknown",
            "german_requirement": "unspecified",
            "work_arrangement": "onsite_or_unspecified",
            "visa_or_relocation_mentioned": False,
            "skills": [],
            "detail_status": -1,
        },
    ]
    processed_file.write_text(
        "\n".join(json.dumps(r) for r in sample_records) + "\n",
        encoding="utf-8",
    )

    analysis = compute_market_analysis(sample_records)
    assert analysis["total_unique_postings"] == 4
    assert analysis["detailed_postings_analyzed"] == 3
    assert analysis["fresher_friendly_count"] == 2
    assert analysis["fresher_friendly_share_pct"] == 66.7
    assert analysis["english_friendly_count"] == 1
    assert analysis["fresher_and_english_friendly_count"] == 1
    assert analysis["visa_or_relocation_mentions"] == 1
    assert analysis["top_skills"][0] == {"label": "python", "count": 2, "share_pct": 66.7} or analysis["top_skills"][0] == {"label": "sql", "count": 2, "share_pct": 66.7}

    md_path, html_path, json_path = generate_reports(processed_file=processed_file, reports_dir=reports_dir)
    assert md_path.exists()
    assert html_path.exists()
    assert json_path.exists()
    assert "Berlin" in md_path.read_text(encoding="utf-8")
    assert "Germany Data Job Market Intelligence" in html_path.read_text(encoding="utf-8")
