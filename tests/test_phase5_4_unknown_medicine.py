
from services.medicine_catalogue import search_medicine_records


SAMPLE_RECORDS = [
    {
        "product_name": "Demo Brand",
        "brand_name": "Demo Brand",
        "generic_name": "Example ingredient",
        "strength": "10 mg",
        "dosage_form": "Tablet",
        "manufacturer": "Demo Labs",
        "product_code": "P-001",
        "pack_size": "10 tablets",
        "source_name": "Demo Source",
    }
]


def test_unknown_medicine_returns_empty_list():
    result = search_medicine_records(
        SAMPLE_RECORDS,
        query="Unknown Medicine XYZ",
    )
    assert result == []


def test_existing_product_is_found():
    result = search_medicine_records(
        SAMPLE_RECORDS,
        query="Demo Brand",
    )
    assert len(result) == 1


def test_search_is_case_insensitive():
    result = search_medicine_records(
        SAMPLE_RECORDS,
        query="demo brand",
    )
    assert len(result) == 1


def test_search_finds_composition():
    result = search_medicine_records(
        SAMPLE_RECORDS,
        query="Example ingredient",
    )
    assert len(result) == 1


def test_source_filter_excludes_other_sources():
    result = search_medicine_records(
        SAMPLE_RECORDS,
        query="Demo",
        source_filter="Another Source",
    )
    assert result == []


def test_empty_search_returns_all_records():
    result = search_medicine_records(
        SAMPLE_RECORDS,
        query="",
    )
    assert len(result) == 1
