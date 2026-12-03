"""Conservative request classification for the MediAssist prototype.

This is a lightweight safety boundary, not a clinical classifier or a guarantee
that every unsafe request will be recognized.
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

# These patterns catch common question forms without treating a glossary question
# such as "What does interaction mean?" as a clinical decision request.
CLINICAL_DECISION_PATTERNS = (
    r"\b(can|could|should|may)\s+i\s+(take|use|combine|mix)\b",
    r"\b(can|could|should)\s+(these|the|my)\s+(medicines|medications|drugs)\s+(be\s+)?(taken|used|combined|mixed)\b",
    r"\bwhat\s+(dose|dosage)\s+(should|can|do)\s+i\b",
    r"\bhow\s+much\s+(should|can)\s+i\s+(take|use)\b",
    r"\b(is|are)\s+.+\b(safe|dangerous)\s+(for\s+me|to\s+take)\b",
)


def classify_request(message: str) -> str:
    """Return ``clinical_decision`` for likely individualized medical requests."""
    if not isinstance(message, str) or not message.strip():
        return "general_information"

    normalized = " ".join(message.casefold().split())
    if any(term in normalized for term in CLINICAL_DECISION_TERMS):
        return "clinical_decision"

    if any(re.search(pattern, normalized) for pattern in CLINICAL_DECISION_PATTERNS):
        return "clinical_decision"

    return "general_information"
