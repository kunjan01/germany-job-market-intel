# Germany Job Market Intelligence for International Freshers

Collects, cleans, and structures German data-role job postings from the public Bundesagentur für Arbeit (BA) Jobsuche API to analyze entry-level / fresher accessibility, English vs. German language requirements, remote/hybrid flexibility, and in-demand technical skills.

## Project Status
- **Stage 1 (Setup & Data Collection):** Implemented in [`src/collect_jobs.py`](src/collect_jobs.py) (supports both v4 and live v6 BA Jobsuche response schemas).
- **Stage 2 (Cleaning, Deduplication & Enrichment):** Implemented in [`src/process_jobs.py`](src/process_jobs.py) (filters to Germany postings by default, deduplicates by `refnr`, extracts seniority/language/skills, and writes `postings_clean.jsonl`, `postings_clean.csv`, and `summary_stats.json` under `data/processed/`).
- **Stage 3 (Analysis & Reporting):** Implemented in [`src/analyze_jobs.py`](src/analyze_jobs.py) (generates [`reports/market_summary.md`](reports/market_summary.md), [`reports/dashboard.html`](reports/dashboard.html), and `reports/market_analysis.json`).

## Quickstart

1. Create a virtual environment and install dependencies:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\pip.exe install -r requirements.txt
   ```

2. Run offline unit tests:
   ```powershell
   .\.venv\Scripts\pytest.exe -v
   ```

3. Run a Stage 1 API smoke test (1 query, 5 results, max 2 detail calls):
   ```powershell
   .\.venv\Scripts\python.exe -m src.collect_jobs --smoke-test
   ```
   Or run the full bilingual collection across all configured search terms:
   ```powershell
   .\.venv\Scripts\python.exe -m src.collect_jobs
   ```

4. Run Stage 2 cleaning and feature extraction:
   ```powershell
   .\.venv\Scripts\python.exe -m src.process_jobs
   ```
   (Pass `--include-smoke-test` to include `data/raw/smoke_test/postings_raw.jsonl`, or `--include-dach` to keep Austria/Switzerland postings.)

5. Run Stage 3 analysis and generate reports:
   ```powershell
   .\.venv\Scripts\python.exe -m src.analyze_jobs
   ```

6. Or run the full pipeline (Stages 1–3) in a single command:
   ```powershell
   .\.venv\Scripts\python.exe -m src.run_pipeline
   ```
   (Use `--skip-collect` to re-run Stages 2–3 on existing raw files.)

## Data Source Note
Job postings are collected via the public Bundesagentur für Arbeit Jobsuche endpoints (`/pc/v6/jobs` and `/pc/v4/jobdetails`) for non-commercial portfolio and labor-market analysis. Only non-personal posting fields (title, company, city, posting date, description, and URL) are retained; contact details are intentionally excluded, and raw/processed datasets under `data/` are excluded from Git via `.gitignore`.
