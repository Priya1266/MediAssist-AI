
import pytest

from services.medicine_reference import (
    create_reference,
    create_known_source_reference,
    create_unavailable_reference,
    summarize_references,
    validate_source_url,
)


def test_valid_https_url():
    assert validate_source_url("https://example.com") == "https://example.com"


def test_invalid_url():
    assert validate_source_url("not-a-valid-url") is None


def test_reject_non_http_url():
    assert validate_source_url("file:///test.txt") is None


def test_create_reference():
    reference = create_reference(
        source_name="Test Source",
        source_url="https://example.com",
        matched_term="SampleMed",
        match_status="possible_match"
    )

    assert reference.source_name == "Test Source"
    assert reference.match_status == "possible_match"
    assert reference.matched_term == "SampleMed"
    assert reference.retrieved_at is not None


def test_create_reference_with_invalid_status():
    with pytest.raises(ValueError):
        create_reference(
            source_name="Test Source",
            match_status="invalid"
        )


def test_create_reference_with_invalid_url():
    reference = create_reference(
        source_name="Test Source",
        source_url="invalid-url"
    )

    assert reference.source_url is None
    assert any("invalid" in note.lower() for note in reference.notes)


def test_known_source_reference():
    reference = create_known_source_reference("RxNorm")

    assert reference.source_name == "RxNorm"
    assert reference.source_url is not None
    assert reference.match_status == "needs_review"


def test_unknown_source_reference():
    reference = create_known_source_reference("Unknown Source")

    assert reference.match_status == "unavailable"


def test_unavailable_reference():
    reference = create_unavailable_reference(
        "Test API",
        "Connection timed out"
    )

    assert reference.match_status == "unavailable"
    assert "Connection timed out" in reference.notes


def test_reference_summary():
    references = [
        create_reference("Source A", match_status="exact_match"),
        create_reference("Source B", match_status="possible_match"),
        create_reference("Source C", match_status="unavailable"),
    ]

    summary = summarize_references(references)

    assert summary["total"] == 3
    assert summary["exact_match"] == 1
    assert summary["possible_match"] == 1
    assert summary["unavailable"] == 1
