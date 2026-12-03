
"""
PMBI Catalogue Data Management

Purpose:
- Import CSV and JSON catalogue records.
- Normalize product identity fields.
- Preserve published source values.
- Detect duplicates and missing fields.
- Track source attribution and update dates.
- Generate data-quality summaries.

This module does not recommend medicines or substitutions,
compare prices, or make clinical decisions.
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
        "product_code",
        "product_id",
        "item_code",
        "code",
        "sku",
    ],
    "product_name": [
        "product_name",
        "name",
        "product",
        "item_name",
        "medicine_name",
    ],
    "pack_size": [
        "pack_size",
        "package_size",
        "pack",
        "quantity",
    ],
    "published_price": [
        "published_price",
        "mrp",
        "price",
        "maximum_retail_price",
    ],
    "source_updated_at": [
        "source_updated_at",
        "updated_at",
        "last_updated",
        "effective_date",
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
    if not url:
        return None

    parsed = urlparse(url)

    if parsed.scheme not in ("http", "https"):
        raise ValueError("Source URL must use HTTP or HTTPS.")

    if not parsed.netloc:
        raise ValueError("Invalid source URL.")

    return url


def normalize_price(value):
    """
    Validate a source-provided price field.
    Preserve its original text; do not calculate comparisons.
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
        return value

    if not amount.is_finite() or amount < 0:
        raise ValueError("Invalid published price value.")

    return value


def get_field(record, aliases):
    """
    Case-insensitive field lookup.
    """

    lowered = {
        str(key).strip().lower(): value
        for key, value in record.items()
    }

    for alias in aliases:
        if alias in lowered:
            return lowered[alias]

    return None


def normalize_catalogue_record(
    record,
    source_name="PMBI",
    source_url=None,
    dataset_name=None,
):
    if not isinstance(record, dict):
        raise ValueError("Each catalogue record must be an object.")

    product_code = clean_value(
        get_field(record, FIELD_ALIASES["product_code"])
    )

    product_name = clean_value(
        get_field(record, FIELD_ALIASES["product_name"])
    )

    pack_size = clean_value(
        get_field(record, FIELD_ALIASES["pack_size"])
    )

    published_price = normalize_price(
        get_field(record, FIELD_ALIASES["published_price"])
    )

    source_updated_at = clean_value(
        get_field(record, FIELD_ALIASES["source_updated_at"])
    )

    if not product_code and not product_name:
        raise ValueError(
            "Record must contain a product code or product name."
        )

    source_url = validate_source_url(source_url)

    identity = (
        product_code or "",
        product_name or "",
        pack_size or "",
    )

    record_key = hashlib.sha256(
        "|".join(identity).lower().encode("utf-8")
    ).hexdigest()

    return {
        "record_key": record_key,
        "product_code": product_code,
        "product_name": product_name,
        "pack_size": pack_size,
        "published_price": published_price,
        "currency": "INR",
        "source_name": source_name,
        "source_url": source_url,
        "dataset_name": dataset_name,
        "source_updated_at": source_updated_at,
        "imported_at": utc_now(),
        "review_status": "not_reviewed",
        "missing_fields": [
            field
            for field, value in {
                "product_code": product_code,
                "product_name": product_name,
                "pack_size": pack_size,
                "published_price": published_price,
                "source_updated_at": source_updated_at,
            }.items()
            if not value
        ],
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
    except UnicodeDecodeError:
        raise ValueError("File must use UTF-8 encoding.")

    extension = filename.lower().rsplit(".", 1)[-1]

    if extension == "csv":
        reader = csv.DictReader(io.StringIO(content))
        raw_records = list(reader)

        if not reader.fieldnames:
            raise ValueError("CSV file has no header row.")

    elif extension == "json":
        parsed = json.loads(content)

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
        key = record["record_key"]

        if key in seen:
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
        }

    missing_counts = {}

    complete_count = 0

    for record in records:
        missing = record.get("missing_fields", [])

        if not missing:
            complete_count += 1

        for field in missing:
            missing_counts[field] = (
                missing_counts.get(field, 0) + 1
            )

    return {
        "generated_at": utc_now(),
        "total_records": total,
        "complete_records": complete_count,
        "incomplete_records": total - complete_count,
        "missing_fields": missing_counts,
        "source_count": len({
            record.get("source_name")
            for record in records
        }),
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
