"""Reference dataset registry for MediAssist AI.

Imports, validates and audits reference records, and performs
conservative exact matching against structured interaction pairs.

Interaction severity is displayed only when explicitly supplied by
the source. This module does not independently determine clinical risk,
recommend substitutions, or provide patient-specific medical advice.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional
from urllib.parse import urlparse


MAX_UPLOAD_BYTES = 5 * 1024 * 1024
ALLOWED_EXTENSIONS = {".csv", ".json"}

REVIEW_STATUSES = {
    "not_reviewed",
    "needs_professional_review",
    "reviewed_for_data_quality",
}

DATASET_PURPOSES = {
    "interaction_reference",
    "source_classification",
    "terminology_glossary",
    "medicine_catalogue",
    "pmbi_catalogue",
    "other",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def validate_http_url(value: Optional[str]) -> Optional[str]:
    if not isinstance(value, str) or not value.strip():
        return None

    candidate = value.strip()
    parsed = urlparse(candidate)

    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.netloc
        or "." not in parsed.netloc
    ):
        return None

    return candidate


def _clean(value: Any) -> Optional[str]:
    if value is None:
        return None

    if isinstance(value, (dict, list)):
        text = json.dumps(value, ensure_ascii=False)
    else:
        text = str(value)

    return text.strip() or None


def validate_timestamp(value: Optional[str]) -> bool:
    """Check whether a source timestamp is recognizable."""
    if not isinstance(value, str) or not value.strip():
        return False

    candidate = value.strip()

    try:
        datetime.fromisoformat(candidate.replace("Z", "+00:00"))
        return True
    except ValueError:
        pass

    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            datetime.strptime(candidate, fmt)
            return True
        except ValueError:
            continue

    return False


def normalize_record(
    raw: dict[str, Any],
    *,
    source_name: str,
    source_url: Optional[str] = None,
    dataset_name: Optional[str] = None,
    row_number: int = 1,
) -> dict[str, Any]:
    """Normalize a source row while preserving original source values."""

    if not isinstance(raw, dict):
        raise ValueError(
            f"Row {row_number}: each record must be an object."
        )

    external_id = _clean(
        raw.get("external_id")
        or raw.get("record_id")
        or raw.get("id")
    )

    title = _clean(
        raw.get("title")
        or raw.get("name")
        or raw.get("label")
    )

    if not external_id and not title:
        raise ValueError(
            f"Row {row_number}: provide at least an external_id or title/name."
        )

    raw_source_url = raw.get("source_url")

    if raw_source_url and not validate_http_url(str(raw_source_url)):
        raise ValueError(f"Row {row_number}: invalid source_url.")

    if source_url and not validate_http_url(source_url):
        raise ValueError("Invalid dataset source URL.")

    row_source_url = (
        validate_http_url(str(raw_source_url))
        or validate_http_url(source_url)
    )

    source_classification = _clean(
        raw.get("source_classification")
        or raw.get("classification")
    )

    description = _clean(
        raw.get("description")
        or raw.get("summary")
    )

    category = _clean(
        raw.get("category")
        or raw.get("record_type")
    )

    source_updated_at = _clean(
        raw.get("source_updated_at")
        or raw.get("updated_at")
    )

    identity = (
        f"{source_name}|{external_id or ''}|{title or ''}"
    ).casefold()

    record_key = hashlib.sha256(
        identity.encode("utf-8")
    ).hexdigest()[:20]

    return {
        "record_key": record_key,
        "external_id": external_id,
        "title": title,
        "category": category,
        "description": description,
        "source_classification": source_classification,
        "source_name": source_name.strip(),
        "source_url": row_source_url,
        "dataset_name": _clean(dataset_name),
        "source_updated_at": source_updated_at,
        "source_timestamp_valid": (
            validate_timestamp(source_updated_at)
            if source_updated_at
            else False
        ),
        "imported_at": utc_now(),
        "review_status": "not_reviewed",
        "source_record": deepcopy(raw),
        "limitations": [
            "Source-provided content is stored without clinical interpretation.",
            "Import does not establish accuracy, completeness, or clinical validity.",
            "Professional review is required before any clinical use.",
        ],
    }


def parse_dataset_bytes(
    data: bytes,
    filename: str,
    *,
    source_name: str,
    source_url: Optional[str] = None,
    dataset_name: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Parse CSV or JSON dataset bytes."""

    if not isinstance(data, (bytes, bytearray)):
        raise TypeError("Dataset content must be bytes.")

    if not data:
        raise ValueError("The uploaded dataset is empty.")

    if len(data) > MAX_UPLOAD_BYTES:
        raise ValueError("Dataset exceeds the 5 MB upload limit.")

    extension = Path(filename).suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise ValueError("Only CSV and JSON datasets are supported.")

    try:
        text = bytes(data).decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("Dataset must use UTF-8 encoding.") from exc

    if extension == ".csv":
        reader = csv.DictReader(io.StringIO(text))

        if not reader.fieldnames:
            raise ValueError("CSV must contain a header row.")

        raw_records = list(reader)

    else:
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON: {exc.msg}.") from exc

        if isinstance(parsed, dict):
            raw_records = parsed.get("records")
        else:
            raw_records = parsed

        if not isinstance(raw_records, list):
            raise ValueError(
                "JSON must be a list of records or an object "
                "with a 'records' list."
            )

    records = []
    errors = []

    for row_number, raw in enumerate(raw_records, start=1):
        try:
            records.append(
                normalize_record(
                    raw,
                    source_name=source_name,
                    source_url=source_url,
                    dataset_name=dataset_name or Path(filename).stem,
                    row_number=row_number,
                )
            )
        except (TypeError, ValueError) as exc:
            errors.append(str(exc))

    if errors:
        preview = "; ".join(errors[:5])
        extra = (
            f" ({len(errors) - 5} more errors)"
            if len(errors) > 5
            else ""
        )
        raise ValueError(
            f"Dataset import rejected: {preview}{extra}"
        )

    if not records:
        raise ValueError("No valid records were found.")

    return records


def validate_records_for_purpose(
    records: Iterable[dict[str, Any]],
    dataset_purpose: str,
) -> dict[str, Any]:
    """Check reference-data completeness for the selected dataset purpose.

    These are administrative checks only. They do not validate
    clinical meaning or medical accuracy.
    """

    if dataset_purpose not in DATASET_PURPOSES:
        raise ValueError(
            f"Unsupported dataset purpose: {dataset_purpose}"
        )

    items = list(records)
    warnings = []

    for index, record in enumerate(items, start=1):
        prefix = f"Record {index}"

        if dataset_purpose == "interaction_reference":
            if not record.get("external_id"):
                warnings.append(
                    f"{prefix}: missing external reference identifier."
                )

            if not record.get("title"):
                warnings.append(
                    f"{prefix}: missing reference title."
                )

            if not record.get("source_url"):
                warnings.append(
                    f"{prefix}: missing source URL."
                )

            if not record.get("description"):
                warnings.append(
                    f"{prefix}: missing source description."
                )

        elif dataset_purpose == "medicine_catalogue":
            if not record.get("title"):
                warnings.append(
                    f"{prefix}: missing medicine name."
                )

        elif dataset_purpose == "pmbi_catalogue":
            if not record.get("external_id"):
                warnings.append(
                    f"{prefix}: missing product identifier."
                )

        if not record.get("source_updated_at"):
            warnings.append(
                f"{prefix}: source update timestamp not provided."
            )
        elif not record.get("source_timestamp_valid", False):
            warnings.append(
                f"{prefix}: source update timestamp has an "
                "unrecognized format."
            )

    return {
        "dataset_purpose": dataset_purpose,
        "record_count": len(items),
        "warning_count": len(warnings),
        "warnings": warnings,
        "review_scope": "Administrative data quality only; not clinical validation.",
    }


def deduplicate_records(
    records: Iterable[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    """Deduplicate by deterministic record_key, preserving first occurrence."""

    unique = {}
    duplicate_count = 0

    for record in records:
        key = record.get("record_key")

        if not key:
            raise ValueError("Every record must have a record_key.")

        if key in unique:
            duplicate_count += 1
            continue

        unique[key] = record

    return list(unique.values()), duplicate_count


def find_duplicate_conflicts(
    records: Iterable[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Find duplicate identities whose original source content differs."""

    seen = {}
    conflicts = []

    for record in records:
        key = record.get("record_key")

        if not key:
            raise ValueError("Every record must have a record_key.")

        if key not in seen:
            seen[key] = record
            continue

        previous = seen[key]

        if previous.get("source_record") != record.get("source_record"):
            conflicts.append({
                "record_key": key,
                "title": record.get("title"),
                "external_id": record.get("external_id"),
                "first_source_record": previous.get("source_record"),
                "conflicting_source_record": record.get("source_record"),
                "review_required": True,
            })

    return conflicts


def build_dataset_summary(
    records: Iterable[dict[str, Any]],
) -> dict[str, Any]:

    items = list(records)
    sources = {}
    statuses = {}

    for item in items:
        source = item.get("source_name") or "Unknown"
        status = item.get("review_status") or "unknown"

        sources[source] = sources.get(source, 0) + 1
        statuses[status] = statuses.get(status, 0) + 1

    return {
        "record_count": len(items),
        "source_count": len(sources),
        "records_by_source": dict(sorted(sources.items())),
        "records_by_review_status": dict(sorted(statuses.items())),
        "generated_at": utc_now(),
    }


def set_data_quality_review_status(
    record: dict[str, Any],
    status: str,
    reviewer_note: Optional[str] = None,
) -> dict[str, Any]:
    """Set an administrative data-review status, not clinical approval."""

    if status not in REVIEW_STATUSES:
        raise ValueError(
            f"review_status must be one of: "
            f"{', '.join(sorted(REVIEW_STATUSES))}"
        )

    updated = dict(record)
    updated["review_status"] = status
    updated["reviewed_at"] = utc_now()
    updated["reviewer_note"] = _clean(reviewer_note)
    updated["review_scope"] = (
        "Data quality and provenance only; not clinical validation."
    )

    return updated


def source_catalogue_status(
    catalogue: dict[str, dict[str, str]],
    *,
    connectivity_results: Optional[dict[str, bool]] = None,
) -> list[dict[str, Any]]:
    """Report configured sources without making network requests."""

    connectivity_results = connectivity_results or {}
    output = []

    for name, details in catalogue.items():
        url = validate_http_url(details.get("url"))

        if not url:
            connection_status = "invalid_configuration"
        elif name not in connectivity_results:
            connection_status = "not_checked"
        else:
            connection_status = (
                "reachable"
                if connectivity_results[name]
                else "unreachable"
            )

        output.append({
            "source_name": name,
            "source_url": url,
            "description": details.get("description", ""),
            "configuration_status": "configured" if url else "invalid",
            "connectivity_status": connection_status,
            "checked_at": (
                utc_now() if name in connectivity_results else None
            ),
            "lookup_status": "not_performed",
        })

    return output

def _normalize_medicine_name(value: Any) -> str:
    """Normalize a medicine name for conservative exact matching."""
    if value is None:
        return ""

    if isinstance(value, (list, tuple, set)):
        return ""

    text = str(value).strip().casefold()

    return " ".join(
        "".join(
            char if char.isalnum() else " "
            for char in text
        ).split()
    )


def _get_medicine_ingredients(medicine: Any) -> set[str]:
    """Extract explicitly supplied medicine names and ingredients."""
    if isinstance(medicine, str):
        values = [medicine]

    elif isinstance(medicine, dict):
        values = []

        for key in (
            "brand_name",
            "active_ingredient",
            "active_ingredients",
            "chemical_composition",
            "ingredient",
            "ingredients",
        ):
            value = medicine.get(key)

            if isinstance(value, (list, tuple, set)):
                values.extend(value)
            elif value:
                values.append(value)

    else:
        values = []

    return {
        normalized
        for value in values
        if (normalized := _normalize_medicine_name(value))
    }


def _get_interaction_pair(source_record: dict[str, Any]):
    """Read an explicitly structured medicine pair from a source record."""
    field_pairs = (
        ("drug_a", "drug_b"),
        ("drug1", "drug2"),
        ("drug_1", "drug_2"),
        ("medicine_a", "medicine_b"),
        ("medicine_1", "medicine_2"),
        ("ingredient_a", "ingredient_b"),
        ("ingredient1", "ingredient2"),
        ("drug_1_name", "drug_2_name"),
        ("interacting_drug_1", "interacting_drug_2"),
    )

    for first_key, second_key in field_pairs:
        first = _normalize_medicine_name(
            source_record.get(first_key)
        )
        second = _normalize_medicine_name(
            source_record.get(second_key)
        )

        if first and second:
            return first, second

    drugs = source_record.get("interacting_drugs")

    if isinstance(drugs, list) and len(drugs) == 2:
        first = _normalize_medicine_name(drugs[0])
        second = _normalize_medicine_name(drugs[1])

        if first and second:
            return first, second

    return None


def _get_source_severity(
    source_record: dict[str, Any],
    normalized_record: dict[str, Any],
) -> dict[str, Optional[str]]:
    """Read an explicit source severity without inferring clinical risk.

    Recognized source labels are normalized for display:
      mild/minor -> Mild
      moderate   -> Moderate
      severe/major -> Severe

    Unknown labels remain Unclassified. Terms such as "contraindicated",
    "high", or free-text descriptions are deliberately not guessed into
    a severity category.
    """
    severity_fields = (
        "severity",
        "severity_level",
        "interaction_severity",
        "risk_severity",
        "clinical_severity",
    )

    raw_value = None
    source_field = None

    for field in severity_fields:
        value = source_record.get(field)
        cleaned = _clean(value)
        if cleaned:
            raw_value = cleaned
            source_field = field
            break

    # Some datasets store their explicit severity in a generic
    # source_classification/classification field.
    if not raw_value:
        raw_value = _clean(
            source_record.get("source_classification")
            or source_record.get("classification")
            or normalized_record.get("source_classification")
        )
        if raw_value:
            source_field = "source_classification"

    if not raw_value:
        return {
            "severity": "Unclassified",
            "source_severity": None,
            "severity_source_field": None,
            "severity_basis": "No explicit severity supplied by source.",
        }

    label = " ".join(
        "".join(
            char if char.isalnum() else " "
            for char in raw_value.casefold()
        ).split()
    )

    severity_aliases = {
        "mild": "Mild",
        "minor": "Mild",
        "moderate": "Moderate",
        "severe": "Severe",
        "major": "Severe",
    }
    mapped = severity_aliases.get(label)

    return {
        "severity": mapped or "Unclassified",
        "source_severity": raw_value,
        "severity_source_field": source_field,
        "severity_basis": (
            "Normalized from an explicit source classification."
            if mapped
            else "Source classification is present but is not a recognized severity label."
        ),
    }


def find_interaction_matches(
    medicines: Iterable[Any],
    records: Iterable[dict[str, Any]],
) -> dict[str, Any]:
    """
    Match extracted medicine names against explicitly structured
    source interaction pairs.

    Severity is normalized only from an explicit source label. This
    function does not independently assess clinical risk or infer a
    classification from medicine names or descriptions.
    """
    medicine_items = list(medicines)
    reference_items = list(records)

    normalized_medicines = {}

    for medicine in medicine_items:
        names = _get_medicine_ingredients(medicine)

        for name in names:
            normalized_medicines.setdefault(name, []).append(medicine)

    matched_records = []
    skipped_records = 0

    for record in reference_items:
        if not isinstance(record, dict):
            skipped_records += 1
            continue

        source_record = record.get("source_record", {})

        if not isinstance(source_record, dict):
            skipped_records += 1
            continue

        pair = _get_interaction_pair(source_record)

        if not pair:
            skipped_records += 1
            continue

        first, second = pair

        if first not in normalized_medicines:
            continue

        if second not in normalized_medicines:
            continue

        severity_data = _get_source_severity(source_record, record)

        matched_records.append({
            "record_key": record.get("record_key"),
            "external_id": record.get("external_id"),
            "medicine_a": first,
            "medicine_b": second,
            "source_title": record.get("title"),
            "source_description": record.get("description"),
            "source_classification": record.get(
                "source_classification"
            ),
            "severity": severity_data["severity"],
            "source_severity": severity_data["source_severity"],
            "severity_source_field": severity_data["severity_source_field"],
            "severity_basis": severity_data["severity_basis"],
            "source_name": record.get("source_name"),
            "source_url": record.get("source_url"),
            "source_updated_at": record.get("source_updated_at"),
            "review_status": record.get("review_status"),
            "review_required": True,
            "limitations": record.get("limitations", []),
        })

    return {
        "status": (
            "matches_found"
            if matched_records
            else "no_matching_reference_found"
        ),
        "matched_count": len(matched_records),
        "skipped_unstructured_records": skipped_records,
        "matches": matched_records,
        "message": (
            "Matching source records found. Severity is shown only when "
            "explicitly provided by the source. Professional review is "
            "required; this is not an independent clinical assessment."
            if matched_records
            else
            "No matching structured interaction reference was found. "
            "This does not establish that the medicines have no interaction."
        ),
    }
