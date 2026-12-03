"""Configuration for Bundesagentur für Arbeit job collection."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DATA_DIR = PROJECT_ROOT / "data" / "raw"
PROCESSED_DATA_DIR = PROJECT_ROOT / "data" / "processed"

# Bundesagentur für Arbeit public Jobsuche endpoints.
# Note: Community docs (bundesAPI/jobsuche-api) report /pc/v6/jobs and /pc/v4/jobdetails.
BA_BASE_URL = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service"
BA_SEARCH_PATH = "/pc/v6/jobs"
BA_DETAILS_PATH = "/pc/v4/jobdetails"
BA_API_KEY = "jobboerse-jobsuche"
BA_WEB_DETAIL_URL = "https://www.arbeitsagentur.de/jobsuche/jobdetail/{refnr}"

# Bilingual search queries targeting junior/entry-level data roles + broader baselines
# so Stage 3 & 4 can compare junior vs. mid/senior and EN vs. DE shares.
SEARCH_TERMS = [
    # English queries
    "Data Analyst",
    "Data Scientist",
    "Junior Data",
    "Business Intelligence Analyst",
    "Data Engineer",
    "Machine Learning Engineer",
    "Werkstudent Data",
    # German queries
    "Datenanalyst",
    "Datenwissenschaftler",
    "Werkstudent Daten",
    "Junior Datenanalyst",
]

# Polite scraping / API defaults
DEFAULT_PAGE_SIZE = 50
DEFAULT_MAX_PAGES_PER_TERM = 5
DEFAULT_PUBLISHED_WITHIN_DAYS = 30
REQUEST_TIMEOUT_SECONDS = 15
REQUEST_DELAY_SECONDS = 0.6
MAX_RETRIES = 3
