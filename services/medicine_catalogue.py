"""Administrative medicine catalogue for MediAssist AI.

Stores source-provided product identity, price, regulatory-evidence and
provenance fields. Imported claims are not independently verified.
A catalogue match does not establish clinical equivalence or recommend
substitution.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlparse

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
ALLOWED_EXTENSIONS = {".csv", ".json"}
REVIEW_STATUSES = {
    "not_reviewed",
    "reviewed_for_data_quality",
    "needs_correction",
}


def _text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False)
    cleaned = str(value).strip()
    return cleaned or None


def _valid_url(value: str | None) -> str | None:
    if not value:
        return None
    parsed = urlparse(value.strip())
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.netloc
        or "." not in parsed.netloc
    ):
        return None
    return value.strip()


def _valid_timestamp(value: str | None) -> bool:
    if not value:
        return False
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        return True
    except ValueError:
        for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
            try:
                datetime.strptime(value, fmt)
                return True
            except ValueError:
                pass
    return False


def normalize_medicine_record(
    raw: dict[str, Any],
    *,
    source_name: str,
    source_url: str | None = None,
    dataset_name: str | None = None,
    row_number: int = 1,
) -> dict[str, Any]:
    """Normalize a product row while preserving every original source value."""
    if not isinstance(raw, dict):
        raise ValueError(f"Row {row_number}: each record must be an object.")

    name = _text(
        raw.get("product_name")
        or raw.get("medicine_name")
        or raw.get("brand_name")
        or raw.get("name")
        or raw.get("title")
    )
    if not name:
        raise ValueError(
            f"Row {row_number}: a product_name, medicine_name, brand_name, "
            "name or title is required."
        )

    row_url_raw = _text(raw.get("source_url"))
    if row_url_raw and not _valid_url(row_url_raw):
        raise ValueError(f"Row {row_number}: invalid source_url.")
    if source_url and not _valid_url(source_url):
        raise ValueError("Invalid dataset source URL.")

    # Approval evidence is retained as source-provided data. It is not
    # interpreted as proof that a product is currently approved.
    approval_evidence_url = _text(
        raw.get("approval_evidence_url")
        or raw.get("regulatory_source_url")
        or raw.get("approval_source_url")
    )
    if approval_evidence_url and not _valid_url(approval_evidence_url):
        raise ValueError(f"Row {row_number}: invalid approval_evidence_url.")

    product_code = _text(
        raw.get("product_code") or raw.get("external_id") or raw.get("id")
    )
    brand_name = _text(
        raw.get("brand_name")
        or raw.get("product_name")
        or raw.get("medicine_name")
        or raw.get("name")
    )
    generic_name = _text(
        raw.get("generic_name")
        or raw.get("active_ingredient")
        or raw.get("ingredient")
        or raw.get("composition")
    )
    strength = _text(raw.get("strength") or raw.get("product_strength"))
    dosage_form = _text(raw.get("dosage_form") or raw.get("form"))
    manufacturer = _text(raw.get("manufacturer") or raw.get("marketer"))
    pack_size = _text(raw.get("pack_size") or raw.get("pack"))
    source_updated_at = _text(raw.get("source_updated_at") or raw.get("updated_at"))

    # Keep prices as supplied; do not infer pack-level or per-unit meaning.
    price = _text(
        raw.get("price")
        or raw.get("mrp")
        or raw.get("unit_price")
        or raw.get("selling_price")
        or raw.get("price_inr")
        or raw.get("cost")
    )
    price_basis = _text(raw.get("price_basis") or raw.get("price_unit"))
    currency = _text(raw.get("currency")) or ("INR" if price else None)

    regulatory_authority = _text(
        raw.get("regulatory_authority")
        or raw.get("approval_authority")
        or raw.get("authority")
    )
    approval_reference = _text(
        raw.get("approval_reference")
        or raw.get("approval_number")
        or raw.get("licence_number")
        or raw.get("license_number")
        or raw.get("registration_number")
    )
    approval_status = _text(
        raw.get("approval_status")
        or raw.get("regulatory_status")
        or raw.get("registration_status")
    )
    approval_checked_at = _text(
        raw.get("approval_checked_at")
        or raw.get("evidence_checked_at")
    )

    identity = "|".join([
        source_name.strip().casefold(),
        (product_code or "").casefold(),
        name.casefold(),
        (strength or "").casefold(),
        (dosage_form or "").casefold(),
    ])
    key = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:20]

    return {
        "record_key": key,
        "product_code": product_code,
        "product_name": name,
        "brand_name": brand_name,
        "generic_name": generic_name,
        "strength": strength,
        "dosage_form": dosage_form,
        "manufacturer": manufacturer,
        "pack_size": pack_size,
        "price": price,
        "price_basis": price_basis,
        "currency": currency,
        "regulatory_authority": regulatory_authority,
        "approval_reference": approval_reference,
        "approval_status": approval_status,
        "approval_evidence_url": _valid_url(approval_evidence_url),
        "approval_checked_at": approval_checked_at,
        "approval_timestamp_valid": _valid_timestamp(approval_checked_at),
        "source_name": source_name.strip(),
        "source_url": _valid_url(row_url_raw) or _valid_url(source_url),
        "dataset_name": _text(dataset_name),
        "source_updated_at": source_updated_at,
        "source_timestamp_valid": _valid_timestamp(source_updated_at),
        "imported_at": datetime.now(timezone.utc).isoformat(),
        "review_status": "not_reviewed",
        "reviewed_at": None,
        "reviewer_note": None,
        "original_record": deepcopy(raw),
        "review_scope": (
            "Administrative identity, provenance and field-completeness review "
            "only; not independent regulatory verification, clinical validation "
            "or therapeutic-equivalence assessment."
        ),
    }


def parse_medicine_catalogue_bytes(
    data: bytes,
    filename: str,
    *,
    source_name: str,
    source_url: str | None = None,
) -> list[dict[str, Any]]:
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise ValueError("Catalogue content must be non-empty bytes.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValueError("Catalogue exceeds the 5 MB upload limit.")
    extension = Path(filename).suffix.casefold()
    if extension not in ALLOWED_EXTENSIONS:
        raise ValueError("Only CSV and JSON files are supported.")
    try:
        decoded = bytes(data).decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("Catalogue must use UTF-8 encoding.") from exc

    if extension == ".csv":
        reader = csv.DictReader(io.StringIO(decoded))
        if not reader.fieldnames:
            raise ValueError("CSV must contain a header row.")
        raw_records = list(reader)
    else:
        try:
            parsed = json.loads(decoded)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON: {exc.msg}.") from exc
        raw_records = parsed.get("records") if isinstance(parsed, dict) else parsed
        if not isinstance(raw_records, list):
            raise ValueError(
                "JSON must be a list or an object containing a 'records' list."
            )

    if not raw_records:
        raise ValueError("No records were found in the catalogue.")

    records, errors = [], []
    for row_number, raw in enumerate(raw_records, 1):
        try:
            records.append(normalize_medicine_record(
                raw,
                source_name=source_name,
                source_url=source_url,
                dataset_name=Path(filename).stem,
                row_number=row_number,
            ))
        except (TypeError, ValueError) as exc:
            errors.append(str(exc))
    if errors:
        raise ValueError("Catalogue import rejected: " + "; ".join(errors[:5]))
    return records


def deduplicate_medicine_records(
    records: Iterable[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    unique, duplicates = {}, 0
    for record in records:
        key = record.get("record_key")
        if not key:
            raise ValueError("Every catalogue record must have a record_key.")
        if key in unique:
            duplicates += 1
        else:
            unique[key] = record
    return list(unique.values()), duplicates


def find_medicine_duplicate_conflicts(
    records: Iterable[dict[str, Any]],
) -> list[dict[str, Any]]:
    seen, conflicts = {}, []
    for record in records:
        key = record.get("record_key")
        if not key:
            raise ValueError("Every catalogue record must have a record_key.")
        if key in seen and seen[key].get("original_record") != record.get("original_record"):
            conflicts.append({
                "record_key": key,
                "product_name": record.get("product_name"),
                "product_code": record.get("product_code"),
                "review_required": True,
            })
        else:
            seen.setdefault(key, record)
    return conflicts


def build_medicine_catalogue_quality_report(
    records: Iterable[dict[str, Any]],
) -> dict[str, Any]:
    items = list(records)
    fields = {
        "Product code": "product_code",
        "Brand/product name": "product_name",
        "Source-provided composition": "generic_name",
        "Strength": "strength",
        "Dosage form": "dosage_form",
        "Manufacturer": "manufacturer",
        "Pack size": "pack_size",
        "Source URL": "source_url",
        "Source update timestamp": "source_updated_at",
        "Regulatory authority": "regulatory_authority",
        "Approval reference": "approval_reference",
        "Approval status": "approval_status",
        "Approval evidence URL": "approval_evidence_url",
        "Approval evidence checked date": "approval_checked_at",
    }
    missing = {
        label: sum(not item.get(key) for item in items)
        for label, key in fields.items()
    }
    missing = {label: count for label, count in missing.items() if count}

    complete = sum(
        all(item.get(key) for key in (
            "product_name",
            "generic_name",
            "strength",
            "dosage_form",
            "source_name",
            "source_url",
        ))
        for item in items
    )
    approval_evidence_complete = sum(
        all(item.get(key) for key in (
            "regulatory_authority",
            "approval_reference",
            "approval_status",
            "approval_evidence_url",
        ))
        for item in items
    )
    price_available = sum(bool(item.get("price")) for item in items)

    return {
        "total_records": len(items),
        "complete_records": complete,
        "incomplete_records": len(items) - complete,
        "records_with_regulatory_evidence_fields": approval_evidence_complete,
        "records_with_source_price": price_available,
        "missing_fields": missing,
        "review_scope": (
            "Administrative completeness and provenance only. Populated "
            "regulatory fields are source claims, not independently verified "
            "approval or clinical equivalence."
        ),
    }


def update_medicine_review_status(
    record: dict[str, Any],
    status: str,
    note: str | None = None,
) -> dict[str, Any]:
    if status not in REVIEW_STATUSES:
        raise ValueError(
            f"Review status must be one of: {', '.join(sorted(REVIEW_STATUSES))}"
        )
    updated = dict(record)
    updated.update({
        "review_status": status,
        "reviewed_at": datetime.now(timezone.utc).isoformat(),
        "reviewer_note": _text(note),
        "review_scope": (
            "Administrative identity/provenance review only; not independent "
            "regulatory verification, clinical validation or equivalence assessment."
        ),
    })
    return updated


def export_medicine_catalogue_json(
    records: Iterable[dict[str, Any]],
) -> bytes:
    return json.dumps(
        list(records), ensure_ascii=False, indent=2, default=str
    ).encode("utf-8")


def search_medicine_records(
    records: Iterable[dict[str, Any]],
    query: str = "",
    source_filter: str = "All sources",
) -> list[dict[str, Any]]:
    search_text = (query or "").strip().casefold()
    results = []

    for item in records:
        if (
            source_filter != "All sources"
            and (item.get("source_name") or "Unknown") != source_filter
        ):
            continue

        searchable = " ".join(
            str(item.get(key) or "")
            for key in (
                "product_code",
                "product_name",
                "brand_name",
                "generic_name",
                "strength",
                "dosage_form",
                "manufacturer",
                "pack_size",
                "regulatory_authority",
                "approval_reference",
                "approval_status",
            )
        ).casefold()

        if not search_text or search_text in searchable:
            results.append(item)

    return results
