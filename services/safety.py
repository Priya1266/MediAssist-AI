"""Conservative safety boundaries for the MediAssist prototype.

This module provides:
- Lightweight classification of likely individualized clinical-decision requests.
- Evidence-only patient-profile finding aggregation.

It is not a clinical classifier, drug-interaction engine, diagnostic tool,
or guarantee that every unsafe request will be recognized. It does not create
clinical rules or infer safety from missing evidence.
"""

import re


CLINICAL_DECISION_TERMS = (
    "drug interaction", "medicine interaction", "medication interaction",
    "drug interactions", "medicine interactions", "medication interactions",
    "can i take", "can i use", "is it safe", "safe to combine",
    "take together", "taken together", "mix these medicines", "mix these drugs",
    "interaction checker", "interaction severity", "side effects for me",
    "is this safe for me", "what should i take", "which medicine should i take",
    "which medication should i take", "change my dose", "change the dose",
    "increase my dose", "decrease my dose", "reduce my dose", "stop taking",
    "missed dose", "forgot a dose", "double dose", "overdose",
    "generic alternative", "generic substitute", "replace this medicine",
    "substitute this medicine", "cheaper alternative", "medicine for my",
    "treat my", "diagnose", "pregnant and taking", "while breastfeeding",
)

CLINICAL_DECISION_PATTERNS = (
    r"\b(can|could|should|may)\s+i\s+(take|use|combine|mix)\b",
    r"\b(can|could|should)\s+(these|the|my)\s+"
    r"(medicines|medications|drugs)\s+(be\s+)?"
    r"(taken|used|combined|mixed)\b",
    r"\bwhat\s+(dose|dosage)\s+(should|can|do)\s+i\b",
    r"\bhow\s+much\s+(should|can)\s+i\s+(take|use)\b",
    r"\b(is|are)\s+.+\b(safe|dangerous)\s+(for\s+me|to\s+take)\b",
)

PROFILE_FIELDS = (
    "age",
    "kidney_status",
    "liver_status",
    "pregnancy_status",
)

ALLOWED_FINDING_STATUSES = {
    "source_warning_found",
    "no_source_warning_found",
    "insufficient_data",
    "not_assessed",
}


def classify_request(message: str) -> str:
    """Return 'clinical_decision' for likely individualized medical requests."""
    if not isinstance(message, str) or not message.strip():
        return "general_information"

    normalized = " ".join(message.casefold().split())

    if any(term in normalized for term in CLINICAL_DECISION_TERMS):
        return "clinical_decision"

    if any(
        re.search(pattern, normalized)
        for pattern in CLINICAL_DECISION_PATTERNS
    ):
        return "clinical_decision"

    return "general_information"


def assess_patient_profile_evidence(profile, source_findings=None):
    """Aggregate explicit source findings for patient-profile fields.

    This function does not apply medical rules. It only accepts findings
    explicitly supplied by a reviewed reference source. Missing source
    evidence is returned as 'not_assessed', never as a negative finding.

    Expected source finding keys:
      - profile_field: one of PROFILE_FIELDS
      - finding_status: one of ALLOWED_FINDING_STATUSES
      - explanation: source-provided explanation
      - source_name, source_url, source_reference_id: optional provenance
      - source_classification: optional source classification

    A 'no_source_warning_found' result means only that the supplied source
    did not report a warning; it does not mean the medicine is safe.
    """
    if not isinstance(profile, dict):
        profile = {}

    source_findings = source_findings or []
    if not isinstance(source_findings, (list, tuple)):
        source_findings = []

    findings_by_field = {field: [] for field in PROFILE_FIELDS}

    for item in source_findings:
        if not isinstance(item, dict):
            continue

        field = item.get("profile_field")
        status = item.get("finding_status")

        if field not in findings_by_field or status not in ALLOWED_FINDING_STATUSES:
            continue

        findings_by_field[field].append(item)

    results = []

    for field in PROFILE_FIELDS:
        profile_value = profile.get(field)

        if profile_value is None or not str(profile_value).strip():
            status = "insufficient_data"
            explanation = "Patient profile information was not provided."
            evidence = []
        elif not findings_by_field[field]:
            status = "not_assessed"
            explanation = (
                "No applicable reviewed source finding was supplied. "
                "No clinical conclusion can be drawn."
            )
            evidence = []
        else:
            evidence = [
                {
                    "source_name": item.get("source_name"),
                    "source_url": item.get("source_url"),
                    "source_reference_id": item.get("source_reference_id"),
                    "source_classification": item.get("source_classification"),
                    "explanation": item.get("explanation"),
                    "finding_status": item.get("finding_status"),
                }
                for item in findings_by_field[field]
            ]

            statuses = {
                item.get("finding_status")
                for item in findings_by_field[field]
            }

            if "source_warning_found" in statuses:
                status = "source_warning_found"
                explanation = (
                    "At least one supplied source reports a warning for "
                    "this profile field. Professional review is required."
                )
            elif statuses == {"no_source_warning_found"}:
                status = "no_source_warning_found"
                explanation = (
                    "The supplied source did not report a warning for this "
                    "profile field. This is not proof of safety."
                )
            elif "insufficient_data" in statuses:
                status = "insufficient_data"
                explanation = (
                    "The supplied source indicates insufficient information "
                    "for this profile field."
                )
            else:
                status = "not_assessed"
                explanation = (
                    "The supplied evidence does not support a conclusion."
                )

        results.append({
            "profile_field": field,
            "profile_value_provided": bool(
                profile_value is not None and str(profile_value).strip()
            ),
            "finding_status": status,
            "explanation": explanation,
            "evidence": evidence,
            "requires_professional_review": status in {
                "source_warning_found",
                "insufficient_data",
                "not_assessed",
            },
        })

    return results
