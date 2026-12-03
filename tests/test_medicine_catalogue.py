import json
import pytest
from services.medicine_catalogue import (
    parse_medicine_catalogue_bytes, deduplicate_medicine_records,
    find_medicine_duplicate_conflicts, build_medicine_catalogue_quality_report,
    update_medicine_review_status, export_medicine_catalogue_json,
)
from services.medicine_catalogue import (
    parse_medicine_catalogue_bytes,
    deduplicate_medicine_records,
    find_medicine_duplicate_conflicts,
    build_medicine_catalogue_quality_report,
    update_medicine_review_status,
    export_medicine_catalogue_json,
    normalize_medicine_record,
)
CSV = b"product_code,product_name,generic_name,strength,dosage_form,manufacturer,pack_size,source_updated_at\nP-001,Demo Brand,Example ingredient,10 mg,Tablet,Demo Labs,10 tablets,2026-12-01\n"

def test_parse_csv_preserves_original_source_fields():
    record = parse_medicine_catalogue_bytes(CSV, "demo.csv", source_name="Demo Source")[0]
    assert record["product_name"] == "Demo Brand"
    assert record["generic_name"] == "Example ingredient"
    assert record["original_record"]["product_code"] == "P-001"


def test_parse_json_records_wrapper():
    payload = json.dumps({"records": [{"name": "Demo"}]}).encode()
    assert parse_medicine_catalogue_bytes(payload, "demo.json", source_name="Demo")[0]["product_name"] == "Demo"


def test_rejects_missing_product_name():
    with pytest.raises(ValueError, match="product_name"):
        parse_medicine_catalogue_bytes(b"generic_name\nIngredient\n", "bad.csv", source_name="Demo")


def test_rejects_invalid_extension():
    with pytest.raises(ValueError, match="CSV and JSON"):
        parse_medicine_catalogue_bytes(CSV, "demo.txt", source_name="Demo")


def test_deduplicates_same_identity():
    records = parse_medicine_catalogue_bytes(CSV + CSV.splitlines()[1] + b"\n", "demo.csv", source_name="Demo")
    unique, count = deduplicate_medicine_records(records)
    assert len(unique) == 1 and count == 1


def test_quality_report_flags_missing_fields():
    record = parse_medicine_catalogue_bytes(b"product_name\nDemo\n", "demo.csv", source_name="Demo")[0]
    report = build_medicine_catalogue_quality_report([record])
    assert report["incomplete_records"] == 1
    assert "Strength" in report["missing_fields"]


def test_review_status_updates_admin_metadata_only():
    record = parse_medicine_catalogue_bytes(CSV, "demo.csv", source_name="Demo")[0]
    reviewed = update_medicine_review_status(record, "reviewed_for_data_quality", "Fields checked")
    assert reviewed["review_status"] == "reviewed_for_data_quality"
    assert "not clinical validation" in reviewed["review_scope"]


def test_rejects_unknown_review_status():
    with pytest.raises(ValueError, match="review status"):
        update_medicine_review_status({}, "clinically_approved")


def test_export_json_is_readable():
    records = parse_medicine_catalogue_bytes(CSV, "demo.csv", source_name="Demo")
    assert json.loads(export_medicine_catalogue_json(records))[0]["product_code"] == "P-001"


def test_conflict_detection_for_same_key_different_source_payload():
    first = parse_medicine_catalogue_bytes(CSV, "demo.csv", source_name="Demo")[0]
    changed = dict(first)
    changed["original_record"] = {"product_code": "P-001", "product_name": "Changed"}
    assert find_medicine_duplicate_conflicts([first, changed])[0]["review_required"] is True

def test_missing_composition_is_reported():
    record = normalize_medicine_record(
        {"product_name": "Demo Brand", "strength": "10 mg"},
        source_name="Demo",
        source_url="https://example.com",
    )

    report = build_medicine_catalogue_quality_report([record])

    assert report["incomplete_records"] == 1
    assert report["missing_fields"]["Source-provided composition"] == 1


def test_missing_strength_is_reported():
    record = normalize_medicine_record(
        {"product_name": "Demo Brand", "generic_name": "Example ingredient"},
        source_name="Demo",
        source_url="https://example.com",
    )

    report = build_medicine_catalogue_quality_report([record])

    assert report["incomplete_records"] == 1
    assert report["missing_fields"]["Strength"] == 1


def test_empty_catalogue_quality_report():
    report = build_medicine_catalogue_quality_report([])

    assert report["total_records"] == 0
    assert report["complete_records"] == 0
    assert report["incomplete_records"] == 0
    assert report["missing_fields"] == {}


def test_empty_json_catalogue_is_rejected():
    with pytest.raises(ValueError, match="No records"):
        parse_medicine_catalogue_bytes(
            b"[]", "empty.json", source_name="Demo"
        )


def test_empty_csv_catalogue_is_rejected():
    with pytest.raises(ValueError, match="No records"):
        parse_medicine_catalogue_bytes(
            b"product_name,generic_name,strength\n",
            "empty.csv",
            source_name="Demo",
        )


def test_multiple_incomplete_records_are_counted():
    records = [
        normalize_medicine_record(
            {"product_name": "Demo A", "strength": "10 mg"},
            source_name="Demo",
        ),
        normalize_medicine_record(
            {"product_name": "Demo B", "generic_name": "Example ingredient"},
            source_name="Demo",
        ),
    ]

    report = build_medicine_catalogue_quality_report(records)

    assert report["total_records"] == 2
    assert report["incomplete_records"] == 2
    assert report["missing_fields"]["Source-provided composition"] == 1
    assert report["missing_fields"]["Strength"] == 1


def test_missing_dosage_form_is_reported():
    record = normalize_medicine_record(
        {
            "product_name": "Demo Brand",
            "generic_name": "Example ingredient",
            "strength": "10 mg",
        },
        source_name="Demo",
    )

    report = build_medicine_catalogue_quality_report([record])

    assert report["missing_fields"]["Dosage form"] == 1
