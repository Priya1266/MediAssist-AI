
import json
import pytest

from services.medicine_catalogue import (
    normalize_medicine_record,
    build_medicine_catalogue_quality_report,
    parse_medicine_catalogue_bytes,
)


def make_record(**overrides):
    raw = {
        "product_name": "Demo Medicine",
        "generic_name": "Demo Composition",
        "strength": "100 mg",
        "dosage_form": "Tablet",
        "manufacturer": "Demo Manufacturer",
        "source_url": "https://example.com/medicine",
    }
    raw.update(overrides)

    return normalize_medicine_record(
        raw,
        source_name="Demo Source",
    )


def test_missing_composition_is_reported():
    record = make_record(generic_name=None)

    report = build_medicine_catalogue_quality_report([record])

    assert report["total_records"] == 1
    assert report["incomplete_records"] == 1
    assert report["missing_fields"]["Source-provided composition"] == 1


def test_missing_strength_is_reported():
    record = make_record(strength=None)

    report = build_medicine_catalogue_quality_report([record])

    assert report["incomplete_records"] == 1
    assert report["missing_fields"]["Strength"] == 1


def test_missing_dosage_form_is_reported():
    record = make_record(dosage_form=None)

    report = build_medicine_catalogue_quality_report([record])

    assert report["missing_fields"]["Dosage form"] == 1


def test_incomplete_record_is_not_marked_complete():
    record = make_record(generic_name=None, strength=None)

    report = build_medicine_catalogue_quality_report([record])

    assert report["complete_records"] == 0
    assert report["incomplete_records"] == 1


def test_complete_record_is_counted_correctly():
    record = make_record()

    report = build_medicine_catalogue_quality_report([record])

    assert report["total_records"] == 1
    assert report["complete_records"] == 1
    assert report["incomplete_records"] == 0


def test_empty_catalogue_quality_report():
    report = build_medicine_catalogue_quality_report([])

    assert report["total_records"] == 0
    assert report["complete_records"] == 0
    assert report["incomplete_records"] == 0
    assert report["missing_fields"] == {}


def test_empty_json_catalogue_is_rejected():
    with pytest.raises(ValueError, match="No records"):
        parse_medicine_catalogue_bytes(
            b"[]",
            "empty.json",
            source_name="Demo Source",
        )


def test_empty_csv_catalogue_is_rejected():
    csv_data = b"product_name,generic_name,strength\n"

    with pytest.raises(ValueError, match="No records"):
        parse_medicine_catalogue_bytes(
            csv_data,
            "empty.csv",
            source_name="Demo Source",
        )


def test_record_without_product_name_is_rejected():
    with pytest.raises(ValueError, match="product_name"):
        normalize_medicine_record(
            {"generic_name": "Demo Composition"},
            source_name="Demo Source",
        )


def test_multiple_incomplete_records_are_counted():
    record1 = make_record(generic_name=None)
    record2 = make_record(strength=None)

    report = build_medicine_catalogue_quality_report(
        [record1, record2]
    )

    assert report["total_records"] == 2
    assert report["incomplete_records"] == 2
    assert report["missing_fields"]["Source-provided composition"] == 1
    assert report["missing_fields"]["Strength"] == 1
