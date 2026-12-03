
from datetime import datetime, timezone
from urllib.parse import urlparse
from typing import Optional

from models.medicine import MedicineReference


REFERENCE_SOURCES = {
    "RxNorm": {
        "url": "https://www.nlm.nih.gov/research/umls/rxnorm/",
        "description": "Public medicine terminology reference from the US National Library of Medicine."
    },
    "openFDA": {
        "url": "https://open.fda.gov/apis/drug/",
        "description": "Public FDA drug-label and regulatory information."
    },
    "PMBI": {
        "url": "https://janaushadhi.gov.in/",
        "description": "Pradhan Mantri Bhartiya Janaushadhi Pariyojana public information portal."
    }
}


def get_current_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def validate_source_url(url: Optional[str]) -> Optional[str]:
    if not url or not isinstance(url, str):
        return None

    try:
        parsed = urlparse(url.strip())

        if (
            parsed.scheme in ("http", "https")
            and parsed.netloc
            and "." in parsed.netloc
        ):
            return url.strip()

        return None

    except Exception:
        return None


def create_reference(
    source_name: str,
    source_url: Optional[str] = None,
    match_status: str = "needs_review",
    matched_term: Optional[str] = None,
    notes: Optional[list] = None
) -> MedicineReference:

    allowed_statuses = {
        "exact_match",
        "possible_match",
        "no_match",
        "unavailable",
        "needs_review"
    }

    if match_status not in allowed_statuses:
        raise ValueError("Invalid reference status.")

    validated_url = validate_source_url(source_url)

    reference_notes = list(notes or [])

    if source_url and validated_url is None:
        reference_notes.append(
            "Invalid source URL was rejected."
        )

    return MedicineReference(
        source_name=source_name,
        source_url=validated_url,
        retrieved_at=get_current_timestamp(),
        matched_term=matched_term,
        match_status=match_status,
        notes=reference_notes
    )


def create_known_source_reference(
    source_name: str
) -> MedicineReference:

    source = REFERENCE_SOURCES.get(source_name)

    if source is None:
        return create_reference(
            source_name=source_name,
            match_status="unavailable",
            notes=["Source is not configured."]
        )

    return create_reference(
        source_name=source_name,
        source_url=source["url"],
        match_status="needs_review",
        notes=[
            source["description"],
            "Source configured; no live lookup has been performed.",
            "No clinical verification is implied."
        ]
    )


def create_unavailable_reference(
    source_name: str,
    reason: Optional[str] = None
) -> MedicineReference:

    notes = [
        reason or "Reference source is currently unavailable.",
        "No reference result was retrieved."
    ]

    source = REFERENCE_SOURCES.get(source_name)

    return create_reference(
        source_name=source_name,
        source_url=source["url"] if source else None,
        match_status="unavailable",
        notes=notes
    )


def summarize_references(references: list) -> dict:

    summary = {
        "total": len(references),
        "exact_match": 0,
        "possible_match": 0,
        "no_match": 0,
        "unavailable": 0,
        "needs_review": 0
    }

    for reference in references:

        if hasattr(reference, "match_status"):
            status = reference.match_status
        elif isinstance(reference, dict):
            status = reference.get("match_status")
        else:
            continue

        if status in summary and status != "total":
            summary[status] += 1

    return summary


def get_reference_source_catalogue() -> list:

    return [
        {
            "source_name": name,
            "source_url": details["url"],
            "description": details["description"],
            "configuration_status": "configured",
            "lookup_status": "not_performed"
        }
        for name, details in REFERENCE_SOURCES.items()
    ]
