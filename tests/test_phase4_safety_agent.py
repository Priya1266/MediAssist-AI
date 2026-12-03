from services.safety import classify_request
from agent.agent import answer_general_question


def test_empty_request_is_general():
    assert classify_request("") == "general_information"


def test_common_individual_medication_requests_are_flagged():
    samples = [
        "Can I take these medicines together?",
        "Should I increase my dose?",
        "Which medicine should I take for my symptoms?",
        "Can these medications be combined?",
        "Is this safe for me to take?",
        "What should I do about a missed dose?",
    ]
    for sample in samples:
        assert classify_request(sample) == "clinical_decision", sample


def test_general_glossary_question_is_allowed():
    assert classify_request("What does mg mean?") == "general_information"
    assert "milligram" in answer_general_question("What does mg mean?").lower()


def test_multiple_terms_return_multiple_definitions():
    answer = answer_general_question("Explain mg and mL")
    assert "MILLIGRAM" in answer.upper()
    assert "MILLILITRE" in answer.upper()


def test_clinical_request_returns_safe_failure():
    answer = answer_general_question("Can I take these medicines together?")
    assert "cannot" in answer.lower()
    assert "healthcare professional" in answer.lower()


def test_unknown_question_does_not_invent_answer():
    answer = answer_general_question("What does an unclear handwritten mark mean?")
    assert "cannot interpret a personal prescription" in answer
