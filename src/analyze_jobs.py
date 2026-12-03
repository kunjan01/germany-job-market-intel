"""Stage 3: Generate market intelligence reports from cleaned job postings.

Reads ``data/processed/postings_clean.jsonl`` and produces:
- ``reports/market_summary.md`` (GitHub-ready Markdown report)
- ``reports/dashboard.html`` (self-contained visual HTML summary)
"""

from __future__ import annotations

import argparse
import html
import json
import logging
from collections import Counter
from pathlib import Path
from typing import Any

from src.config import PROCESSED_DATA_DIR, PROJECT_ROOT

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger(__name__)

REPORTS_DIR = PROJECT_ROOT / "reports"


def load_clean_postings(jsonl_path: Path) -> list[dict[str, Any]]:
    """Load processed postings from JSONL."""
    if not jsonl_path.exists():
        raise FileNotFoundError(f"Processed postings file not found: {jsonl_path}")
    records: list[dict[str, Any]] = []
    with jsonl_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def _pct(part: int, total: int) -> float:
    return round((part / total) * 100, 1) if total else 0.0


def _counter_rows(counter: Counter[str], total: int, limit: int | None = None) -> list[dict[str, Any]]:
    items = counter.most_common(limit) if limit is not None else counter.most_common()
    return [
        {"label": key, "count": count, "share_pct": _pct(count, total)}
        for key, count in items
    ]


def _is_english_friendly(record: dict[str, Any]) -> bool:
    """Return True when a role does not require intermediate/fluent German."""
    german_req = record.get("german_requirement")
    if german_req in ("none_required", "a1_a2_basic"):
        return True
    return record.get("posting_language") == "en" and german_req not in (
        "b1_b2_intermediate",
        "c1_c2_fluent",
    )


def compute_market_analysis(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute Stage 3 labor-market metrics for international freshers."""
    total = len(records)
    detailed = [r for r in records if r.get("detail_status") == 200]
    sample = detailed if detailed else records
    sample_n = len(sample)

    fresher_roles = [r for r in sample if r.get("is_fresher_friendly")]
    seniority_counts = Counter(r.get("seniority_level") or "unspecified" for r in sample)
    lang_counts = Counter(r.get("posting_language") or "unknown" for r in sample)
    german_counts = Counter(r.get("german_requirement") or "unspecified" for r in sample)
    arrangement_counts = Counter(r.get("work_arrangement") or "onsite_or_unspecified" for r in sample)

    fresher_lang_counts = Counter(r.get("posting_language") or "unknown" for r in fresher_roles)
    fresher_german_counts = Counter(r.get("german_requirement") or "unspecified" for r in fresher_roles)

    city_counts: Counter[str] = Counter()
    en_city_counts: Counter[str] = Counter()
    skill_counts: Counter[str] = Counter()
    fresher_skill_counts: Counter[str] = Counter()

    for rec in sample:
        city = rec.get("city")
        if city:
            city_counts[city] += 1
            if _is_english_friendly(rec):
                en_city_counts[city] += 1
        skills = rec.get("skills") or []
        skill_counts.update(skills)
        if rec.get("is_fresher_friendly"):
            fresher_skill_counts.update(skills)

    en_or_no_de = sum(1 for r in sample if _is_english_friendly(r))
    fresher_en_or_no_de = sum(1 for r in fresher_roles if _is_english_friendly(r))
    visa_mentions = sum(1 for r in sample if r.get("visa_or_relocation_mentioned"))

    return {
        "total_unique_postings": total,
        "detailed_postings_analyzed": len(detailed),
        "sample_size": sample_n,
        "fresher_friendly_count": len(fresher_roles),
        "fresher_friendly_share_pct": _pct(len(fresher_roles), sample_n),
        "english_friendly_count": en_or_no_de,
        "english_friendly_share_pct": _pct(en_or_no_de, sample_n),
        "fresher_and_english_friendly_count": fresher_en_or_no_de,
        "fresher_and_english_friendly_share_pct": _pct(fresher_en_or_no_de, sample_n),
        "visa_or_relocation_mentions": visa_mentions,
        "seniority": _counter_rows(seniority_counts, sample_n),
        "posting_language": _counter_rows(lang_counts, sample_n),
        "fresher_posting_language": _counter_rows(fresher_lang_counts, len(fresher_roles)),
        "german_requirement": _counter_rows(german_counts, sample_n),
        "fresher_german_requirement": _counter_rows(fresher_german_counts, len(fresher_roles)),
        "work_arrangement": _counter_rows(arrangement_counts, sample_n),
        "top_cities": _counter_rows(city_counts, sample_n, limit=10),
        "top_english_friendly_cities": _counter_rows(en_city_counts, en_or_no_de, limit=10),
        "top_skills": _counter_rows(skill_counts, sample_n, limit=15),
        "top_fresher_skills": _counter_rows(fresher_skill_counts, len(fresher_roles), limit=12),
    }


def _md_table(rows: list[dict[str, Any]], label_header: str) -> str:
    if not rows:
        return "_No records available._\n"
    lines = [
        f"| {label_header} | Count | Share |",
        "| --- | ---: | ---: |",
    ]
    for row in rows:
        lines.append(f"| `{row['label']}` | {row['count']} | {row['share_pct']}% |")
    return "\n".join(lines) + "\n"


def render_markdown_report(analysis: dict[str, Any]) -> str:
    """Format Stage 3 metrics as a readable Markdown report."""
    sections = [
        "# Germany Data Job Market Report (International Freshers)",
        "",
        "## Overview",
        f"- **Total unique postings collected:** {analysis['total_unique_postings']}",
        f"- **Postings with full description analyzed (`detail_status == 200`):** {analysis['detailed_postings_analyzed']}",
        f"- **Fresher-friendly roles (Intern / Werkstudent / Junior / Entry):** {analysis['fresher_friendly_count']} ({analysis['fresher_friendly_share_pct']}%)",
        f"- **English-friendly / low-German roles:** {analysis['english_friendly_count']} ({analysis['english_friendly_share_pct']}%)",
        f"- **Both fresher-friendly AND English-friendly:** {analysis['fresher_and_english_friendly_count']} ({analysis['fresher_and_english_friendly_share_pct']}%)",
        f"- **Postings mentioning visa / Blue Card / relocation:** {analysis['visa_or_relocation_mentions']}",
        "",
        "## Seniority Breakdown",
        _md_table(analysis["seniority"], "Seniority"),
        "## Posting Language & German Requirement (All Analyzed Postings)",
        _md_table(analysis["posting_language"], "Posting Language"),
        _md_table(analysis["german_requirement"], "German Requirement"),
        "## Fresher-Friendly Roles: Language & German Requirement",
        _md_table(analysis["fresher_posting_language"], "Posting Language"),
        _md_table(analysis["fresher_german_requirement"], "German Requirement"),
        "## Work Arrangement",
        _md_table(analysis["work_arrangement"], "Work Arrangement"),
        "## Top Hiring Cities",
        _md_table(analysis["top_cities"], "City"),
        "## Top Cities for English-Friendly Roles",
        _md_table(analysis["top_english_friendly_cities"], "City"),
        "## Top Requested Skills (All Roles)",
        _md_table(analysis["top_skills"], "Skill"),
        "## Top Requested Skills (Fresher-Friendly Roles)",
        _md_table(analysis["top_fresher_skills"], "Skill"),
    ]
    return "\n".join(sections)


def _bar_chart_html(title: str, rows: list[dict[str, Any]], color: str) -> str:
    if not rows:
        body = '<p class="empty">No data available.</p>'
    else:
        max_pct = max((r["share_pct"] for r in rows), default=1) or 1
        bars = []
        for r in rows:
            width = max(2.0, round((r["share_pct"] / max_pct) * 100, 1))
            label = html.escape(str(r["label"]))
            bars.append(
                '<div class="bar-row">'
                f'<span class="bar-label">{label}</span>'
                '<div class="bar-track">'
                f'<div class="bar-fill" style="width:{width}%;background:{color}"></div>'
                "</div>"
                f'<span class="bar-val">{r["count"]} ({r["share_pct"]}%)</span>'
                "</div>"
            )
        body = "\n".join(bars)
    return f'<section class="card"><h2>{html.escape(title)}</h2>{body}</section>'


def render_html_dashboard(analysis: dict[str, Any]) -> str:
    """Render a self-contained static HTML dashboard with bar charts."""
    cards = [
        _bar_chart_html("Seniority Breakdown", analysis["seniority"], "#2563eb"),
        _bar_chart_html("German Requirement (All Roles)", analysis["german_requirement"], "#0d9488"),
        _bar_chart_html("Top Technical Skills", analysis["top_skills"], "#7c3aed"),
        _bar_chart_html("Top Hiring Cities", analysis["top_cities"], "#d97706"),
        _bar_chart_html("Fresher Skills Demand", analysis["top_fresher_skills"], "#059669"),
        _bar_chart_html("Work Arrangement", analysis["work_arrangement"], "#4f46e5"),
    ]
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Germany Data Job Market Intelligence</title>
<style>
  body {{ font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; margin: 0; padding: 24px; background: #f8fafc; color: #0f172a; }}
  .wrap {{ max-width: 1120px; margin: 0 auto; }}
  h1 {{ margin: 0 0 8px; font-size: 1.75rem; }}
  .sub {{ color: #475569; margin-bottom: 20px; }}
  .kpis {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 12px; margin-bottom: 24px; }}
  .kpi {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 16px; }}
  .kpi .num {{ font-size: 1.5rem; font-weight: 700; color: #0f172a; }}
  .kpi .lbl {{ font-size: 0.85rem; color: #64748b; margin-top: 4px; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(460px, 100%), 1fr)); gap: 16px; }}
  .card {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 18px; }}
  .card h2 {{ font-size: 1.05rem; margin: 0 0 12px; }}
  .bar-row {{ display: grid; grid-template-columns: 160px 1fr 96px; align-items: center; gap: 10px; margin: 8px 0; font-size: 0.88rem; }}
  .bar-label {{ overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
  .bar-track {{ background: #f1f5f9; border-radius: 6px; height: 12px; overflow: hidden; }}
  .bar-fill {{ height: 100%; border-radius: 6px; }}
  .bar-val {{ text-align: right; color: #334155; font-variant-numeric: tabular-nums; }}
  .empty {{ color: #64748b; font-style: italic; }}
</style>
</head>
<body>
<div class="wrap">
  <h1>Germany Data Job Market Intelligence</h1>
  <p class="sub">Snapshot for international freshers based on Bundesagentur für Arbeit Jobsuche postings.</p>
  <div class="kpis">
    <div class="kpi"><div class="num">{analysis['total_unique_postings']}</div><div class="lbl">Unique Postings</div></div>
    <div class="kpi"><div class="num">{analysis['detailed_postings_analyzed']}</div><div class="lbl">Full Descriptions Analyzed</div></div>
    <div class="kpi"><div class="num">{analysis['fresher_friendly_share_pct']}%</div><div class="lbl">Fresher-Friendly ({analysis['fresher_friendly_count']})</div></div>
    <div class="kpi"><div class="num">{analysis['english_friendly_share_pct']}%</div><div class="lbl">English-Friendly ({analysis['english_friendly_count']})</div></div>
    <div class="kpi"><div class="num">{analysis['fresher_and_english_friendly_share_pct']}%</div><div class="lbl">Fresher + English ({analysis['fresher_and_english_friendly_count']})</div></div>
  </div>
  <div class="grid">
    {''.join(cards)}
  </div>
</div>
</body>
</html>
"""


def generate_reports(
    processed_file: Path = PROCESSED_DATA_DIR / "postings_clean.jsonl",
    reports_dir: Path = REPORTS_DIR,
) -> tuple[Path, Path, Path]:
    """Run Stage 3 analysis and write Markdown, HTML, and JSON reports."""
    records = load_clean_postings(processed_file)
    analysis = compute_market_analysis(records)

    reports_dir.mkdir(parents=True, exist_ok=True)
    md_path = reports_dir / "market_summary.md"
    html_path = reports_dir / "dashboard.html"
    json_path = reports_dir / "market_analysis.json"

    md_path.write_text(render_markdown_report(analysis), encoding="utf-8")
    html_path.write_text(render_html_dashboard(analysis), encoding="utf-8")
    json_path.write_text(json.dumps(analysis, indent=2, ensure_ascii=False), encoding="utf-8")

    logger.info("Generated Stage 3 reports in %s (%d postings analyzed)", reports_dir, analysis["sample_size"])
    return md_path, html_path, json_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate Stage 3 market intelligence reports.")
    parser.add_argument(
        "--input",
        type=Path,
        default=PROCESSED_DATA_DIR / "postings_clean.jsonl",
        help="Path to processed postings JSONL.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=REPORTS_DIR,
        help="Directory for generated reports.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    generate_reports(processed_file=args.input, reports_dir=args.output_dir)


if __name__ == "__main__":
    main()
