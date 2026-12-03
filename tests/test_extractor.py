
import pytest

from services.extractor import (
    extract_medicine_candidates,
    extract_medicine_name,
    clean_medicine_line,
    is_instruction_line,
    clean_instruction,
    extract_composition,
)


def get_medicines(text):
    return extract_medicine_candidates(text).medicines


# --------------------------------------------------
# 1. MEDICINE CANDIDATE EXTRACTION
# --------------------------------------------------

def test_extracts_three_medicine_candidates():
    text = """
    Tab. Dolo 650 mg
    Cap. Example 500 mg
    Syrup Sample 100 ml
    """

    medicines = get_medicines(text)

    assert len(medicines) == 3


def test_extracts_medicine_names():
    medicines = get_medicines(
        "Tab. Dolo 650 mg\nCap. Example 500 mg"
    )

    assert medicines[0].brand_name == "Dolo"
    assert medicines[1].brand_name == "Example"


def test_extracts_recognized_strengths():
    medicines = get_medicines(
        "Tab. Dolo 650 mg\nCap. Example 500 mg"
    )

    assert medicines[0].strength == "650 mg"
    assert medicines[1].strength == "500 mg"


def test_all_candidates_need_review():
    medicines = get_medicines(
        "Tab. Dolo 650 mg\nCap. Example 500 mg"
    )

    assert all(
        medicine.verification_status == "needs_review"
        for medicine in medicines
    )


def test_extracts_multiple_medicine_name_candidates():
    medicines = get_medicines(
        "Tab. Dolo 650 mg\n"
        "Cap. Example 500 mg\n"
        "Tab. Sample 250 mg"
    )

    assert [m.brand_name for m in medicines] == [
        "Dolo", "Example", "Sample"
    ]


# --------------------------------------------------
# 2. INSTRUCTION EXTRACTION
# --------------------------------------------------

def test_instructions_are_attached_to_correct_candidates():
    medicines = get_medicines(
        "Tab. Dolo 650 mg\n"
        "Take once daily\n"
        "Cap. Example 500 mg\n"
        "Take twice daily"
    )

    assert len(medicines) == 2
    assert "once daily" in medicines[0].instructions.lower()
    assert "twice daily" in medicines[1].instructions.lower()


def test_extracts_instruction_with_explicit_prefix():
    medicines = get_medicines(
        "Tab. Dolo 650 mg\nInstructions: Take once daily"
    )

    assert "once daily" in medicines[0].instructions.lower()


def test_extracts_instruction_without_prefix():
    medicines = get_medicines(
        "Tab. Dolo 650 mg\nTake twice daily"
    )

    assert "twice daily" in medicines[0].instructions.lower()


def test_attaches_multiple_instruction_lines():
    medicines = get_medicines(
        "Tab. Dolo 650 mg\n"
        "Take once daily\n"
        "After food\n"
        "For 5 days"
    )

    instructions = medicines[0].instructions.lower()

    assert "once daily" in instructions
    assert "after food" in instructions
    assert "5 days" in instructions


def test_missing_instructions_remain_none():
    medicines = get_medicines("Tab. Dolo 650 mg")

    assert medicines[0].instructions is None


# --------------------------------------------------
# 3. MEDICINE NAME CLEANING
# --------------------------------------------------

def test_removes_tab_prefix_from_medicine_name():
    medicines = get_medicines("Tab. Dolo 650 mg")

    assert medicines[0].brand_name == "Dolo"


def test_removes_cap_prefix_from_medicine_name():
    medicines = get_medicines("Cap. Example 500 mg")

    assert medicines[0].brand_name == "Example"


def test_extracts_name_with_ocr_corrupted_strength():
    medicines = get_medicines("Tab. Dolo 650 rg")

    assert medicines[0].brand_name == "Dolo"


def test_missing_medicine_name_returns_none():
    medicines = get_medicines("650 mg tablet")

    assert len(medicines) == 1
    assert medicines[0].brand_name is None


# --------------------------------------------------
# 4. SOURCE TEXT AND VERIFICATION
# --------------------------------------------------

def test_preserves_original_prescription_line():
    text = "Tab. Dolo 650 mg"

    medicines = get_medicines(text)

    assert medicines[0].source_text == text


def test_extracted_name_is_not_marked_as_verified():
    medicines = get_medicines("Tab. Dolo 650 mg")

    medicine = medicines[0]

    assert medicine.brand_name == "Dolo"
    assert medicine.verification_status == "needs_review"

    assert any(
        "not independently verified" in note.lower()
        for note in medicine.uncertainty_notes
    )


# --------------------------------------------------
# 5. HELPER FUNCTION TESTS
# --------------------------------------------------

def test_clean_medicine_line_removes_number_and_prefix():
    result = clean_medicine_line("1. Tab. Dolo 650 mg")

    assert result == "Dolo 650 mg"


def test_instruction_and_composition_helpers():
    assert is_instruction_line("Take once daily") is True

    assert clean_instruction(
        "Instructions: Take once daily"
    ) == "Take once daily"

    assert extract_composition(
        "Composition: Example ingredient"
    ) == "Example ingredient"


# --------------------------------------------------
# 6. ACTIVE INGREDIENT EXTRACTION
# --------------------------------------------------

def test_extracts_explicit_active_ingredient():
    medicines = get_medicines(
        "Tab. Example 500 mg\n"
        "Composition: Example ingredient"
    )

    assert medicines[0].active_ingredient == "Example ingredient"
    assert medicines[0].active_ingredients == [
        "Example ingredient"
    ]
    assert medicines[0].ingredient_source == "prescription_text"


def test_extracts_multiple_explicit_ingredients():
    medicines = get_medicines(
        "Tab. Example 500 mg\n"
        "Composition: Ingredient A + Ingredient B"
    )

    assert medicines[0].active_ingredients == [
        "Ingredient A",
        "Ingredient B"
    ]


def test_does_not_invent_missing_ingredient():
    medicines = get_medicines("Tab. Example 500 mg")

    assert medicines[0].active_ingredient is None
    assert medicines[0].active_ingredients == []


# --------------------------------------------------
# 7. STRUCTURED DOSAGE EXTRACTION
# --------------------------------------------------

def test_extracts_dose_quantity():
    medicines = get_medicines(
        "Tab. Example 500 mg\n"
        "Take 1 tablet twice daily"
    )

    assert medicines[0].dose_quantity == "1 tablet"


def test_extracts_frequency():
    medicines = get_medicines(
        "Tab. Example 500 mg\n"
        "Take once daily"
    )

    assert medicines[0].frequency == "once daily"


def test_extracts_duration():
    medicines = get_medicines(
        "Tab. Example 500 mg\n"
        "Take once daily\n"
        "For 5 days"
    )

    assert medicines[0].duration == "For 5 days"


def test_extracts_food_instruction():
    medicines = get_medicines(
        "Tab. Example 500 mg\n"
        "Take once daily after food"
    )

    assert medicines[0].food_instruction == "after food"


def test_extracts_all_structured_dosage_fields():
    medicines = get_medicines(
        "Tab. Example 500 mg\n"
        "Take 1 tablet twice daily after food\n"
        "For 5 days"
    )

    medicine = medicines[0]

    assert medicine.strength == "500 mg"
    assert medicine.dosage_form == "Tablet"
    assert medicine.dose_quantity == "1 tablet"
    assert medicine.frequency == "twice daily"
    assert medicine.duration == "For 5 days"
    assert medicine.food_instruction == "after food"


def test_missing_dosage_details_remain_none():
    medicines = get_medicines("Tab. Example 500 mg")

    medicine = medicines[0]

    assert medicine.dose_quantity is None
    assert medicine.frequency is None
    assert medicine.duration is None
    assert medicine.food_instruction is None


def test_extracts_dosage_details_from_same_line():
    medicines = get_medicines(
        "Tab. Example 500 mg - Take 1 tablet twice daily"
    )

    medicine = medicines[0]

    assert medicine.brand_name == "Example"
    assert medicine.strength == "500 mg"
    assert medicine.dose_quantity == "1 tablet"
    assert medicine.frequency == "twice daily"


# --------------------------------------------------
# 8. REPORT VALIDATION
# --------------------------------------------------

def test_extraction_report_contains_disclaimer():
    report = extract_medicine_candidates("Tab. Example 500 mg")

    assert report.disclaimer
    assert report.overall_status == "needs_review"
