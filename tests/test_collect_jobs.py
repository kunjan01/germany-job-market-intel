"""Offline unit tests for Stage 1 job collection helpers."""

import base64
import json

from src.collect_jobs import encode_refnr, extract_minimal_record


def test_encode_refnr_matches_base64_utf8() -> None:
    refnr = "10000-1234567890-S"
    encoded = encode_refnr(refnr)
    assert base64.b64decode(encoded).decode("utf-8") == refnr


def test_extract_minimal_record_handles_schema_variants_and_strips_contacts() -> None:
    search_item = {
        "refnr": "10001-999-S",
        "titel": "Junior Data Analyst",
        "arbeitgeber": "Example GmbH",
        "arbeitsort": {"ort": "Berlin", "plz": "10115", "region": "Berlin", "land": "Deutschland"},
        "aktuelleVeroeffentlichungsdatum": "2026-12-01",
    }
    details = {
        "titel": "Junior Data Analyst (m/w/d)",
        "stellenbeschreibung": "<p>SQL and Python required. English speaking team.</p>",
        "arbeitgeber": {"name": "Example GmbH"},
        "arbeitsorte": [{"ort": "Berlin", "plz": "10115", "region": "Berlin", "land": "Deutschland"}],
        "kontakt": {"email": "hr@example.com", "telefon": "+49 30 123456"},
    }

    record = extract_minimal_record(
        search_item=search_item,
        details=details,
        detail_status=200,
        search_term="Data Analyst",
        collected_at="2026-12-03T07:00:00+00:00",
    )

    assert record["refnr"] == "10001-999-S"
    assert record["title"] == "Junior Data Analyst (m/w/d)"
    assert record["company"] == "Example GmbH"
    assert record["city"] == "Berlin"
    assert "hr@example.com" not in json.dumps(record)
    assert record["ba_url"] == "https://www.arbeitsagentur.de/jobsuche/jobdetail/10001-999-S"


def test_extract_minimal_record_supports_v6_schema() -> None:
    search_item = {
        "referenznummer": "20806-44576593-1116-S",
        "stellenangebotsTitel": "Data Analyst (m/w/d)",
        "stellenangebotsart": "ARBEIT",
        "firma": "Example Medien",
        "hauptberuf": "Data-Analyst/in",
        "stellenlokationen": [
            {
                "adresse": {
                    "plz": "55100",
                    "ort": "Mainz am Rhein",
                    "region": "RHEINLAND_PFALZ",
                    "land": "DEUTSCHLAND",
                }
            }
        ],
        "datumErsteVeroeffentlichung": "2026-11-17",
        "aenderungsdatum": "2026-11-16T14:21:01.915",
        "eintrittszeitraum": {"von": "2026-11-17"},
        "arbeitszeitVollzeit": False,
        "arbeitszeitTeilzeitFlexibel": True,
        "homeofficemoeglich": False,
        "vertragsdauer": "BEFRISTET",
    }
    details = {
        "referenznummer": "20806-44576593-1116-S",
        "stellenangebotsTitel": "Data Analyst (m/w/d)",
        "stellenangebotsBeschreibung": "SQL, Python, Power BI.",
        "allianzpartnerUrl": "https://partner.example.de/job/1",
    }

    record = extract_minimal_record(
        search_item=search_item,
        details=details,
        detail_status=200,
        search_term="Data Analyst",
        collected_at="2026-12-03T08:00:00+00:00",
    )

    assert record["refnr"] == "20806-44576593-1116-S"
    assert record["title"] == "Data Analyst (m/w/d)"
    assert record["profession"] == "Data-Analyst/in"
    assert record["company"] == "Example Medien"
    assert record["city"] == "Mainz am Rhein"
    assert record["postal_code"] == "55100"
    assert record["region"] == "RHEINLAND_PFALZ"
    assert record["country"] == "DEUTSCHLAND"
    assert record["published_date"] == "2026-11-17"
    assert record["entry_date"] == "2026-11-17"
    assert record["work_models"] == ["TEILZEIT"]
    assert record["job_type"] == "ARBEIT"
    assert record["contract_duration"] == "BEFRISTET"
    assert record["homeoffice_possible"] is False
    assert record["description_html"] == "SQL, Python, Power BI."
    assert record["external_url"] == "https://partner.example.de/job/1"
