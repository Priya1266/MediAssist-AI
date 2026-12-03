from pathlib import Path
from typing import Optional
import re

from models.medicine import PatientProfile, ExtractionReport
from services.document_reader import extract_text
from services.extractor import extract_medicine_candidates
from services.validator import validate_record
from services.safety import classify_request
from services.report_generator import generate_report
from services.medicine_reference import create_known_source_reference


SAFE_FAILURE = (
    "I can explain general prescription terminology and common abbreviations, "
    "or help organize text exactly as written. I cannot interpret a personal "
    "prescription, assess medicine combinations, recommend a dose, diagnose, "
    "or suggest a medicine change. Please ask a qualified healthcare professional "
    "about individual medication decisions."
)


def get_reference_sources() -> list:
    return [
        create_known_source_reference(name)
        for name in ("RxNorm", "openFDA", "PMBI")
    ]


def build_structured_report(
    prescription_text: str,
    patient_profile: Optional[PatientProfile] = None
) -> ExtractionReport:
    if not prescription_text or not prescription_text.strip():
        return ExtractionReport(
            patient_profile=patient_profile,
            medicines=[],
            overall_status="no_candidates_found"
        )

    extraction_report = extract_medicine_candidates(prescription_text)
    validated_medicines = [
        validate_record(medicine)
        for medicine in extraction_report.medicines
    ]
    return ExtractionReport(
        patient_profile=patient_profile,
        medicines=validated_medicines,
        overall_status="needs_review" if validated_medicines else "no_candidates_found"
    )


def process_prescription_text(
    prescription_text: str,
    patient_profile: Optional[PatientProfile] = None
) -> dict:
    if not prescription_text or not prescription_text.strip():
        return {
            "success": False,
            "message": "No prescription text provided.",
            "extraction_report": None,
            "pdf_report": None,
            "reference_sources": get_reference_sources()
        }

    try:
        structured_report = build_structured_report(prescription_text, patient_profile)
        pdf_bytes = generate_report(structured_report.model_dump())
        return {
            "success": True,
            "message": "Prescription text organized. All extracted fields require manual verification.",
            "extraction_report": structured_report,
            "pdf_report": pdf_bytes,
            "reference_sources": get_reference_sources()
        }
    except Exception:
        return {
            "success": False,
            "message": "Prescription processing could not be completed. Check the input file and application logs, then try again.",
            "extraction_report": None,
            "pdf_report": None,
            "reference_sources": get_reference_sources()
        }


def process_prescription(
    file_bytes: bytes,
    filename: str,
    patient_profile: Optional[PatientProfile] = None
) -> dict:
    try:
        document_result = extract_text(file_bytes, filename)
        if not document_result.text.strip():
            return {
                "success": False,
                "method": document_result.method,
                "warning": document_result.warning or "No readable text was found.",
                "extraction_report": None,
                "pdf_report": None,
                "reference_sources": get_reference_sources()
            }

        structured_report = build_structured_report(document_result.text, patient_profile)
        report_data = structured_report.model_dump()
        report_data["document_filename"] = Path(filename).name
        report_data["extraction_method"] = document_result.method
        report_data["document_warning"] = document_result.warning
        pdf_bytes = generate_report(report_data)
        return {
            "success": True,
            "method": document_result.method,
            "warning": document_result.warning,
            "extracted_text": document_result.text,
            "extraction_report": structured_report,
            "pdf_report": pdf_bytes,
            "reference_sources": get_reference_sources()
        }
    except Exception:
        return {
            "success": False,
            "method": "Document processing",
            "warning": "The document could not be processed. Confirm that the file is a supported, readable image or PDF and try again.",
            "extraction_report": None,
            "pdf_report": None,
            "reference_sources": get_reference_sources()
        }


EXPLANATIONS = {
    "bd": "BD is commonly used to mean twice daily. The exact timing should be confirmed using the prescription label or with a pharmacist.",
    "bid": "BID is commonly used to mean twice daily. Confirm the prescribed schedule with a pharmacist.",
    "tds": "TDS is commonly used to mean three times daily. Confirm the exact schedule with a pharmacist.",
    "tid": "TID is commonly used to mean three times daily. Confirm the exact schedule with a pharmacist.",
    "qid": "QID is commonly used to mean four times daily. Confirm the exact schedule with a pharmacist.",
    "od": "OD can have different meanings depending on context. Do not guess its meaning; ask the prescriber or pharmacist to confirm it.",
    "ac": "AC is commonly used to indicate before meals. Confirm the intended instruction with a pharmacist.",
    "pc": "PC is commonly used to indicate after meals. Confirm the intended instruction with a pharmacist.",
    "prn": "PRN indicates that a medicine is intended for use as needed. The permitted conditions and instructions must be confirmed from the prescription label.",
    "mg": "mg stands for milligram, a unit of mass. It is different from mL, which measures volume.",
    "ml": "mL stands for millilitre, a unit used to measure volume.",
    "milligram": "A milligram is a unit of mass. One gram contains one thousand milligrams.",
    "millilitre": "A millilitre is a unit of volume commonly used to describe liquid quantities.",
    "twice daily": "Twice daily describes a frequency of two administrations per day. Follow the exact instructions on the pharmacy label.",
    "once daily": "Once daily describes a frequency of one administration per day. Follow the exact instructions on the pharmacy label.",
    "after food": "After food describes timing in relation to a meal. Follow the pharmacy label or ask a pharmacist if the instruction is unclear.",
    "before food": "Before food describes timing in relation to a meal. Confirm the intended instruction with a pharmacist.",
    "tablet": "A tablet is a solid medicine dosage form, usually made by compressing ingredients into a defined shape.",
    "capsule": "A capsule is a medicine dosage form containing ingredients inside a shell.",
    "syrup": "A syrup is a liquid medicine formulation. Its concentration and measurement instructions should be checked on the product label.",
}


def answer_general_question(question: str) -> str:
    if not isinstance(question, str) or not question.strip():
        return "Please enter a question about general prescription terminology."

    if classify_request(question) == "clinical_decision":
        return SAFE_FAILURE

    q = " ".join(question.casefold().split())
    matched = []

    for term, explanation in EXPLANATIONS.items():
        pattern = rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])"
        if re.search(pattern, q):
            matched.append((term, explanation))

    if matched:
        # Preserve dictionary order and avoid repeated explanations.
        unique = []
        seen = set()

        for term, explanation in matched:
            if explanation not in seen:
                unique.append((term, explanation))
                seen.add(explanation)

        if len(unique) == 1:
            term, explanation = unique[0]
            return (
                f"**{term.upper()} — General meaning**\n\n"
                f"{explanation}\n\n"
                "This is a general glossary explanation, not an interpretation of an individual prescription."
            )

        details = "\n\n".join(
            f"**{term.upper()}** — {explanation}" for term, explanation in unique
        )

        return (
            "**General terminology explanations**\n\n"
            f"{details}\n\n"
            "These are general glossary explanations, not an interpretation of an individual prescription."
        )

    return (
        "I can explain common prescription abbreviations, measurement units and dosage-form terms, "
        "or help organize text exactly as written. I cannot interpret a personal prescription, "
        "cannot make treatment decisions, assess medicine combinations, recommend doses or suggest substitutions. "
        "For an individual medication question, contact a qualified doctor or pharmacist."
    )
