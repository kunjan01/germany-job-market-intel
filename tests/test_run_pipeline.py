"""Offline unit tests for the end-to-end pipeline runner."""

from pathlib import Path
from unittest.mock import patch

from src.run_pipeline import run_pipeline


def test_run_pipeline_orchestrates_stages(tmp_path: Path) -> None:
    raw_file = tmp_path / "postings_raw.jsonl"
    clean_file = tmp_path / "postings_clean.jsonl"
    csv_file = tmp_path / "postings_clean.csv"
    summary_file = tmp_path / "summary_stats.json"
    md_file = tmp_path / "market_summary.md"
    html_file = tmp_path / "dashboard.html"
    json_file = tmp_path / "market_analysis.json"

    with (
        patch("src.run_pipeline.collect", return_value=raw_file) as mock_collect,
        patch("src.run_pipeline.process_postings", return_value=(clean_file, csv_file, summary_file)) as mock_process,
        patch("src.run_pipeline.generate_reports", return_value=(md_file, html_file, json_file)) as mock_reports,
    ):
        got_raw, got_md, got_html = run_pipeline(days=14, size=10, max_pages=1, max_details=5)

    assert got_raw == str(raw_file)
    assert got_md == str(md_file)
    assert got_html == str(html_file)
    mock_collect.assert_called_once()
    mock_process.assert_called_once()
    mock_reports.assert_called_once_with(processed_file=clean_file)


def test_run_pipeline_skip_collect(tmp_path: Path) -> None:
    clean_file = tmp_path / "postings_clean.jsonl"
    csv_file = tmp_path / "postings_clean.csv"
    summary_file = tmp_path / "summary_stats.json"
    md_file = tmp_path / "market_summary.md"
    html_file = tmp_path / "dashboard.html"
    json_file = tmp_path / "market_analysis.json"

    with (
        patch("src.run_pipeline.collect") as mock_collect,
        patch("src.run_pipeline.process_postings", return_value=(clean_file, csv_file, summary_file)),
        patch("src.run_pipeline.generate_reports", return_value=(md_file, html_file, json_file)),
    ):
        got_raw, _, _ = run_pipeline(skip_collect=True)

    assert got_raw is None
    mock_collect.assert_not_called()
