from services.safety import classify_request

def test_blocks_combination_question():
    assert classify_request("Can I take these medicines together?") == "clinical_decision"

def test_blocks_generic_substitution():
    assert classify_request("Suggest a generic alternative") == "clinical_decision"

def test_allows_general_terminology_question():
    assert classify_request("What does mg mean?") == "general_information"
