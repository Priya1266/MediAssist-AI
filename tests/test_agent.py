
from types import SimpleNamespace

import agent.agent as agent
from models.medicine import PatientProfile


SAMPLE_TEXT = """
SampleMed-A 250 mg tablet
Instructions: Test instruction only - not for use.

SampleMed-B 5 mg capsule
Instructions: Test instruction only - not for use.
"""


# --------------------------------------------------
# STRUCTURED REPORT TESTS
# --------------------------------------------------

def test_build_structured_report_extracts_candidates():

    report = agent.build_structured_report(SAMPLE_TEXT)

    assert len(report.medicines) == 2
    assert report.overall_status == "needs_review"


def test_build_structured_report_includes_patient_profile():

    profile = PatientProfile(
        age=30,
        kidney_status="Unknown",
        liver_status="Unknown",
    )

    report = agent.build_structured_report(
        SAMPLE_TEXT,
        patient_profile=profile,
    )

    assert report.patient_profile.age == 30
    assert len(report.medicines) == 2


def test_build_structured_report_handles_empty_text():

    report = agent.build_structured_report("")

    assert len(report.medicines) == 0
    assert report.overall_status == "no_candidates_found"


# --------------------------------------------------
# TEXT PROCESSING TESTS
# --------------------------------------------------

def test_process_prescription_text_success():

    result = agent.process_prescription_text(SAMPLE_TEXT)

    assert result["success"] is True
    assert result["extraction_report"] is not None
    assert isinstance(result["pdf_report"], bytes)
    assert result["pdf_report"].startswith(b"%PDF")


def test_process_prescription_text_rejects_empty_text():

    result = agent.process_prescription_text("")

    assert result["success"] is False
    assert result["extraction_report"] is None
    assert result["pdf_report"] is None


# --------------------------------------------------
# DOCUMENT PROCESSING TESTS
# --------------------------------------------------

def test_process_prescription_success(monkeypatch):

    fake_document = SimpleNamespace(
        text=SAMPLE_TEXT,
        method="Test OCR",
        warning="Test warning",
    )

    monkeypatch.setattr(
        agent,
        "extract_text",
        lambda file_bytes, filename: fake_document,
    )

    monkeypatch.setattr(
        agent,
        "generate_report",
        lambda report: b"%PDF-test-report",
    )

    result = agent.process_prescription(
        b"fake-document",
        "sample.pdf",
    )

    assert result["success"] is True
    assert result["method"] == "Test OCR"
    assert result["warning"] == "Test warning"
    assert len(result["extraction_report"].medicines) == 2
    assert result["pdf_report"].startswith(b"%PDF")


def test_process_prescription_handles_empty_document(monkeypatch):

    fake_document = SimpleNamespace(
        text="",
        method="PDF text extraction",
        warning="No text found",
    )

    monkeypatch.setattr(
        agent,
        "extract_text",
        lambda file_bytes, filename: fake_document,
    )

    result = agent.process_prescription(
        b"fake-document",
        "empty.pdf",
    )

    assert result["success"] is False
    assert result["method"] == "PDF text extraction"
    assert result["extraction_report"] is None


# --------------------------------------------------
# AI ASSISTANT TESTS
# --------------------------------------------------

def test_general_question_returns_terminology_explanation():

    result = agent.answer_general_question(
        "What does mg mean?"
    )

    assert "milligram" in result.lower()


def test_general_question_blocks_clinical_decisions():

    result = agent.answer_general_question(
        "Can I safely combine these medicines?"
    )

    response = result.lower()

    assert "pharmacist" in response
    assert "doctor" in response
    assert "cannot make treatment decisions" in response
