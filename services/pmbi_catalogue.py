"""
PMBI Catalogue Data Management

Purpose:
- Import CSV and JSON catalogue records.
- Normalize product identity fields where the source provides them.
- Preserve published source values and original records.
- Capture composition, strength, dosage form, manufacturer and price context.
- Detect duplicates and missing fields.
- Track source attribution, evidence references and update dates.

Important:
- A PMBI catalogue listing is source evidence of a listing, not by itself
  proof of CDSCO approval, therapeutic equivalence, or suitability for a patient.
- This module stores source claims; it does not independently verify them.
- This module does not recommend medicines or substitutions, compare prices,
  or make clinical decisions.
"""

import csv
import hashlib
import io
import json
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from urllib.parse import urlparse


MAX_FILE_SIZE = 5 * 1024 * 1024

FIELD_ALIASES = {
    "product_code": [
        "product_code", "product_id", "item_code", "code", "sku",
        "product_code_pmbj", "pmbi_code",
    ],
    "product_name": [
        "product_name", "name", "product", "item_name", "medicine_name",
    ],
    "generic_name": [
        "generic_name", "generic", "chemical_name", "molecule",
        "medicine_generic_name",
    ],
    "active_ingredient": [
        "active_ingredient", "active_ingredients", "ingredient",
        "ingredients", "composition", "salt", "salts",
    ],
    "strength": [
        "strength", "medicine_strength", "dosage_strength",
        "composition_strength",
    ],
    "dosage_form": [
        "dosage_form", "form", "medicine_form", "product_form",
        "pharmaceutical_form",
    ],
    "manufacturer": [
        "manufacturer", "manufacturer_name", "marketer", "company",
        "supplier",
    ],
    "pack_size": [
        "pack_size", "package_size", "pack", "quantity",
        "unit_pack_size",
    ],
    "published_price": [
        "published_price", "mrp", "price", "maximum_retail_price",
        "unit_price", "selling_price",
    ],
    "price_basis": [
        "price_basis", "price_unit", "price_per", "unit_of_sale",
        "pack_price_basis",
    ],
    "currency": ["currency", "price_currency"],
    "source_updated_at": [
        "source_updated_at", "updated_at", "last_updated",
        "effective_date", "price_effective_date",
    ],
    "source_reference_id": [
        "source_reference_id", "reference_id", "document_id",
        "notification_number", "tender_id",
    ],
    "source_evidence_url": [
        "source_evidence_url", "evidence_url", "document_url",
        "catalogue_url", "source_url",
    ],
    "listing_status": [
        "listing_status", "status", "availability_status",
        "catalogue_status",
    ],
}


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def clean_value(value):
    if value is None:
        return None

    value = str(value).strip()
    return value if value else None


def validate_source_url(url):
    url = clean_value(url)

    if not url:
        return None

    parsed = urlparse(url)

    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Source URL must be a valid HTTP or HTTPS URL.")

    return url


def normalize_price(value):
    """
    Validate a source-provided price field while preserving its original text.
    No price conversion or comparison is performed.
    """

    value = clean_value(value)

    if value is None:
        return None

    normalized = (
        value.replace("₹", "")
        .replace("INR", "")
        .replace(",", "")
        .strip()
    )

    try:
        amount = Decimal(normalized)
    except InvalidOperation:
        # Preserve non-numeric source text for manual data-quality review.
        return value

    if not amount.is_finite() or amount < 0:
        raise ValueError("Invalid published price value.")

    return value


def get_field(record, aliases):
    """Case-insensitive field lookup with whitespace-tolerant headers."""

    lowered = {
        str(key).strip().lower().replace(" ", "_"): value
        for key, value in record.items()
    }

    for alias in aliases:
        if alias in lowered:
            return lowered[alias]

    return None


def _source_value(record, field_name):
    return clean_value(get_field(record, FIELD_ALIASES[field_name]))


def normalize_catalogue_record(
    record,
    source_name="PMBI",
    source_url=None,
    dataset_name=None,
):
    if not isinstance(record, dict):
        raise ValueError("Each catalogue record must be an object.")

    normalized_fields = {
        field: _source_value(record, field)
        for field in (
            "product_code",
            "product_name",
            "generic_name",
            "active_ingredient",
            "strength",
            "dosage_form",
            "manufacturer",
            "pack_size",
            "price_basis",
            "currency",
            "source_updated_at",
            "source_reference_id",
            "source_evidence_url",
            "listing_status",
        )
    }

    published_price = normalize_price(
        get_field(record, FIELD_ALIASES["published_price"])
    )

    product_code = normalized_fields["product_code"]
    product_name = normalized_fields["product_name"]

    if not product_code and not product_name:
        raise ValueError(
            "Record must contain a product code or product name."
        )

    source_url = validate_source_url(source_url)
    evidence_url = validate_source_url(
        normalized_fields["source_evidence_url"]
    )

    # Keep the source URL and record-level evidence URL distinct.
    identity = (
        product_code or "",
        product_name or "",
        normalized_fields["generic_name"] or "",
        normalized_fields["strength"] or "",
        normalized_fields["dosage_form"] or "",
        normalized_fields["pack_size"] or "",
    )

    record_key = hashlib.sha256(
        "|".join(identity).casefold().encode("utf-8")
    ).hexdigest()

    missing_fields = [
        field
        for field, value in {
            "product_code": product_code,
            "product_name": product_name,
            "generic_name": normalized_fields["generic_name"],
            "active_ingredient": normalized_fields["active_ingredient"],
            "strength": normalized_fields["strength"],
            "dosage_form": normalized_fields["dosage_form"],
            "pack_size": normalized_fields["pack_size"],
            "published_price": published_price,
            "source_updated_at": normalized_fields["source_updated_at"],
        }.items()
        if not value
    ]

    return {
        "record_key": record_key,
        **normalized_fields,
        "published_price": published_price,
        "currency": normalized_fields["currency"] or "INR",
        "source_name": clean_value(source_name) or "PMBI",
        "source_url": source_url,
        "source_evidence_url": evidence_url,
        "dataset_name": clean_value(dataset_name),
        "imported_at": utc_now(),
        "review_status": "not_reviewed",
        "missing_fields": missing_fields,
        "evidence_type": "pmbi_catalogue_record",
        "evidence_note": (
            "Source catalogue record only; does not independently establish "
            "regulatory approval, therapeutic equivalence, or patient suitability."
        ),
        "original_record": record,
    }


def parse_catalogue_bytes(
    file_bytes,
    filename,
    source_name="PMBI",
    source_url=None,
):
    if not file_bytes:
        raise ValueError("Uploaded file is empty.")

    if len(file_bytes) > MAX_FILE_SIZE:
        raise ValueError("Maximum file size is 5 MB.")

    try:
        content = file_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError("File must use UTF-8 encoding.") from error

    extension = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""

    if extension == "csv":
        reader = csv.DictReader(io.StringIO(content))
        raw_records = list(reader)

        if not reader.fieldnames:
            raise ValueError("CSV file has no header row.")

    elif extension == "json":
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as error:
            raise ValueError(f"Invalid JSON file: {error}") from error

        if isinstance(parsed, list):
            raw_records = parsed
        elif isinstance(parsed, dict):
            raw_records = parsed.get("records", [])
        else:
            raise ValueError("JSON must contain a list of records.")

        if not isinstance(raw_records, list):
            raise ValueError("JSON 'records' must be a list.")

    else:
        raise ValueError("Only CSV and JSON files are supported.")

    if not raw_records:
        raise ValueError("No catalogue records found.")

    normalized = []

    for index, record in enumerate(raw_records, start=1):
        try:
            normalized.append(
                normalize_catalogue_record(
                    record,
                    source_name=source_name,
                    source_url=source_url,
                    dataset_name=filename,
                )
            )
        except Exception as error:
            raise ValueError(
                f"Invalid record at row {index}: {error}"
            ) from error

    return normalized


def detect_duplicates(records):
    seen = set()
    unique_records = []
    duplicate_records = []

    for record in records:
        key = record.get("record_key")

        if not key:
            # Do not silently collapse records that lack a stable key.
            unique_records.append(record)
        elif key in seen:
            duplicate_records.append(record)
        else:
            seen.add(key)
            unique_records.append(record)

    return unique_records, duplicate_records


def build_catalogue_quality_report(records):
    total = len(records)

    if total == 0:
        return {
            "generated_at": utc_now(),
            "total_records": 0,
            "complete_records": 0,
            "incomplete_records": 0,
            "missing_fields": {},
            "source_count": 0,
            "records_with_price": 0,
            "records_with_composition_identity": 0,
            "records_with_source_evidence_url": 0,
        }

    missing_counts = {}
    complete_count = 0

    for record in records:
        missing = record.get("missing_fields", [])

        if not missing:
            complete_count += 1

        for field in missing:
            missing_counts[field] = missing_counts.get(field, 0) + 1

    return {
        "generated_at": utc_now(),
        "total_records": total,
        "complete_records": complete_count,
        "incomplete_records": total - complete_count,
        "missing_fields": missing_counts,
        "source_count": len({
            record.get("source_name")
            for record in records
            if record.get("source_name")
        }),
        "records_with_price": sum(
            1 for record in records if record.get("published_price")
        ),
        "records_with_composition_identity": sum(
            1 for record in records
            if record.get("generic_name") or record.get("active_ingredient")
        ),
        "records_with_source_evidence_url": sum(
            1 for record in records if record.get("source_evidence_url")
        ),
        "review_status_counts": {
            status: sum(
                1 for record in records
                if record.get("review_status") == status
            )
            for status in {
                record.get("review_status", "not_reviewed")
                for record in records
            }
        },
    }


def update_review_status(record, status, note=""):
    allowed = {
        "not_reviewed",
        "reviewed_for_data_quality",
        "needs_correction",
    }

    if status not in allowed:
        raise ValueError("Unsupported review status.")

    updated = dict(record)
    updated["review_status"] = status
    updated["review_note"] = clean_value(note)
    updated["reviewed_at"] = utc_now()

    return updated


def export_catalogue_json(records):
    return json.dumps(
        records,
        ensure_ascii=False,
        indent=2,
    ).encode("utf-8")
