
import re

from models.medicine import MedicineRecord, ExtractionReport
from services.validator import validate_record


# --------------------------------------------------
# REGULAR EXPRESSIONS
# --------------------------------------------------

# Captures common strength expressions, including combinations such as
# "500 mg/125 mg" and concentration expressions such as "250 mg per 5 mL".
STRENGTH_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:mg|mcg|µg|g|ml|mL|IU|units?)"
    r"(?:\s*(?:/|per)\s*\d+(?:\.\d+)?\s*(?:mg|mcg|µg|g|ml|mL|IU|units?))*\b",
    re.IGNORECASE
)

OCR_STRENGTH_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:rg|rnl|rnq)\b",
    re.IGNORECASE
)

FORM_RE = re.compile(
    r"\b(tablets?|tabs?|capsules?|caps?|syrups?|suspensions?|"
    r"injections?|creams?|ointments?|drops?|gels?|solutions?|"
    r"powders?|sachets?|inhalers?|sprays?|lozenges?|patches?)\b",
    re.IGNORECASE
)

FORM_PREFIX_RE = re.compile(
    r"^\s*(?:tablet|tab|capsule|cap|syrup|suspension|"
    r"injection|cream|ointment|drops|gel)\.?\s+",
    re.IGNORECASE
)

NUMBER_PREFIX_RE = re.compile(
    r"^\s*(?:\(\d+\)|\d+[.)])\s*"
)

INSTRUCTION_PREFIX_RE = re.compile(
    r"^\s*(?:instructions?|directions?|dosage instructions?)\s*:\s*",
    re.IGNORECASE
)

INSTRUCTION_HINT_RE = re.compile(
    r"\b(take|once|twice|thrice|daily|weekly|"
    r"times?\s+(?:a|per)\s+day|"
    r"after food|before food|with food|"
    r"after meals?|before meals?|"
    r"empty stomach|if fever|at night|"
    r"morning|evening|bedtime|"
    r"for\s+\d+\s*(?:days?|weeks?)|"
    r"every\s+\d+\s+hours?)\b",
    re.IGNORECASE
)

COMPOSITION_PREFIX_RE = re.compile(
    r"^\s*(?:"
    r"composition|active\s+ingredients?|chemical\s+composition|"
    r"salt\s+composition|ingredient\s+composition|"
    r"each\s+(?:(?:film[- ]coated\s+)?tablet|tab|capsule|cap|"
    r"\d+(?:\.\d+)?\s*ml)\s+contains|"
    r"per\s+\d+(?:\.\d+)?\s*ml\s*:?\s*contains"
    r")\s*[:\-]?\s*",
    re.IGNORECASE
)

DOSE_QUANTITY_RE = re.compile(
    r"\b(?:\d+(?:\.\d+)?|\d+\s*/\s*\d+|½|¼)\s*"
    r"(?:tablets?|tabs?|capsules?|caps?|"
    r"teaspoons?|tsp|ml|mL|drops?|puffs?|units?)\b",
    re.IGNORECASE
)

FREQUENCY_PATTERNS = [
    re.compile(
        r"\b(?:once|twice|thrice)\s+daily\b",
        re.IGNORECASE
    ),
    re.compile(
        r"\b\d+\s+times?\s+(?:a|per)\s+day\b",
        re.IGNORECASE
    ),
    re.compile(
        r"\bevery\s+\d+\s+hours?\b",
        re.IGNORECASE
    ),
    re.compile(
        r"\b(?:once|twice|thrice)\s+(?:a\s+day|per\s+day)\b",
        re.IGNORECASE
    ),
    re.compile(
        r"\b(?:daily|weekly|at bedtime)\b",
        re.IGNORECASE
    ),
    # Common prescription abbreviations are retained verbatim; they are not
    # expanded or interpreted by this extractor.
    re.compile(
        r"\b(?:OD|BD|BID|TDS|TID|QID|HS|SOS|PRN)\b",
        re.IGNORECASE
    ),
    re.compile(
        r"\b\d+\s*-\s*\d+\s*-\s*\d+(?:\s*-\s*\d+)?\b"
    )
]

DURATION_RE = re.compile(
    r"\b(?:for\s+)?\d+(?:\.\d+)?\s*(?:days?|weeks?|months?)\b",
    re.IGNORECASE
)

FOOD_INSTRUCTION_RE = re.compile(
    r"\b(?:after food|before food|with food|"
    r"after meals?|before meals?|empty stomach)\b",
    re.IGNORECASE
)


# --------------------------------------------------
# TEXT CLEANING
# --------------------------------------------------

def clean_medicine_line(line: str) -> str:
    """Remove explicit numbering and dosage-form prefixes."""

    cleaned = NUMBER_PREFIX_RE.sub("", line).strip()

    previous = None

    while previous != cleaned:
        previous = cleaned
        cleaned = FORM_PREFIX_RE.sub("", cleaned).strip()

    return cleaned


def normalize_dosage_form(value):
    """Normalize recognized dosage-form labels."""

    if not value:
        return None

    value = value.lower().strip()

    if value in ("tab", "tabs", "tablet", "tablets"):
        return "Tablet"

    if value in ("cap", "caps", "capsule", "capsules"):
        return "Capsule"

    if value in ("syrup", "syrups"):
        return "Syrup"

    if value in ("suspension", "suspensions"):
        return "Suspension"

    if value in ("injection", "injections"):
        return "Injection"

    if value in ("cream", "creams"):
        return "Cream"

    if value in ("ointment", "ointments"):
        return "Ointment"

    if value in ("drop", "drops"):
        return "Drops"

    if value in ("gel", "gels"):
        return "Gel"

    if value in ("solution", "solutions"):
        return "Solution"

    if value in ("powder", "powders", "sachet", "sachets"):
        return "Powder/Sachet"

    if value in ("inhaler", "inhalers"):
        return "Inhaler"

    if value in ("spray", "sprays"):
        return "Spray"

    if value in ("lozenge", "lozenges"):
        return "Lozenge"

    if value in ("patch", "patches"):
        return "Patch"

    return value.title()


# --------------------------------------------------
# MEDICINE NAME EXTRACTION
# --------------------------------------------------

def extract_medicine_name(line: str, strength_match=None, form_match=None):
    """Extract a possible medicine-name candidate."""

    cleaned_line = clean_medicine_line(line)

    # A line beginning with a strength has no name before it.
    if re.match(
        r"^\s*\d+(?:\.\d+)?\s*"
        r"(?:mg|mcg|µg|g|ml|mL|IU|units?|rg|rnl|rnq)\b",
        cleaned_line,
        re.IGNORECASE
    ):
        return None

    strength = (
        STRENGTH_RE.search(cleaned_line)
        or OCR_STRENGTH_RE.search(cleaned_line)
    )

    if strength:
        cleaned_line = cleaned_line[:strength.start()].strip()

    form = FORM_RE.search(cleaned_line)

    if form:
        cleaned_line = cleaned_line[:form.start()].strip()

    name = cleaned_line.strip(" :-|,.;()[]")

    if not name:
        return None

    if re.fullmatch(
        r"(?:mg|mcg|µg|g|ml|IU|units?|rg|rnl|rnq)",
        name,
        re.IGNORECASE
    ):
        return None

    if not re.search(r"[A-Za-z]", name):
        return None

    return name


# --------------------------------------------------
# INSTRUCTION HANDLING
# --------------------------------------------------

def is_instruction_line(line: str) -> bool:
    return bool(
        INSTRUCTION_PREFIX_RE.search(line)
        or INSTRUCTION_HINT_RE.search(line)
    )


def clean_instruction(line: str) -> str:
    cleaned = INSTRUCTION_PREFIX_RE.sub("", line).strip()
    return cleaned or line.strip()


# --------------------------------------------------
# COMPOSITION HANDLING
# --------------------------------------------------

def extract_composition(line: str):

    match = COMPOSITION_PREFIX_RE.search(line)

    if not match:
        return None

    composition = line[match.end():].strip()

    return composition or None


def split_active_ingredients(composition):
    """Split explicitly labelled composition into ingredient candidates."""

    if not composition:
        return []

    parts = re.split(
        r"\s*(?:\+|;|\band\b)\s*",
        composition,
        flags=re.IGNORECASE
    )

    ingredients = []
    seen = set()

    for part in parts:
        ingredient = part.strip(" ,.;:-")
        normalized = ingredient.casefold()

        if ingredient and normalized not in seen:
            ingredients.append(ingredient)
            seen.add(normalized)

    return ingredients


# --------------------------------------------------
# DOSAGE DETAIL EXTRACTION
# --------------------------------------------------

def extract_dose_quantity(text):
    match = DOSE_QUANTITY_RE.search(text)

    return match.group(0).strip() if match else None


def extract_frequency(text):
    for pattern in FREQUENCY_PATTERNS:
        match = pattern.search(text)

        if match:
            return match.group(0).strip()

    return None


def extract_duration(text):
    match = DURATION_RE.search(text)

    return match.group(0).strip() if match else None


def extract_food_instruction(text):
    match = FOOD_INSTRUCTION_RE.search(text)

    return match.group(0).strip() if match else None


def update_dosage_details(record, text):
    """Populate only dosage details explicitly found in the text."""

    if not text:
        return

    if not record["dose_quantity"]:
        record["dose_quantity"] = extract_dose_quantity(text)

    if not record["frequency"]:
        record["frequency"] = extract_frequency(text)

    if not record["duration"]:
        record["duration"] = extract_duration(text)

    if not record["food_instruction"]:
        record["food_instruction"] = extract_food_instruction(text)


# --------------------------------------------------
# SOURCE TEXT HANDLING
# --------------------------------------------------

def append_source_text(current, line):

    existing_lines = current["source_text"].splitlines()

    if line not in existing_lines:
        current["source_text"] += "\n" + line


def append_instruction(current, line):

    instruction_text = clean_instruction(line)

    if current["instructions"]:
        current["instructions"] += "; " + instruction_text
    else:
        current["instructions"] = instruction_text

    append_source_text(current, line)

    update_dosage_details(current, instruction_text)


# --------------------------------------------------
# MAIN EXTRACTION FUNCTION
# --------------------------------------------------

def extract_medicine_candidates(text: str) -> ExtractionReport:

    lines = [
        " ".join(line.split()).strip(" •-*")
        for line in text.splitlines()
        if line.strip()
    ]

    grouped_records = []
    current = None

    for line in lines:

        strength = STRENGTH_RE.search(line)
        possible_ocr_strength = OCR_STRENGTH_RE.search(line)
        form = FORM_RE.search(line)

        instruction_prefix = bool(
            INSTRUCTION_PREFIX_RE.search(line)
        )

        instruction_hint = bool(
            INSTRUCTION_HINT_RE.search(line)
        )

        composition = extract_composition(line)

        # Attach labelled composition to the current candidate.
        if current and composition:

            existing_composition = current["active_ingredient"] or ""
            if composition.casefold() not in existing_composition.casefold():
                current["active_ingredient"] = (
                    f"{existing_composition}; {composition}"
                    if existing_composition else composition
                )

            existing = {
                ingredient.casefold()
                for ingredient in current["active_ingredients"]
            }

            for ingredient in split_active_ingredients(composition):
                if ingredient.casefold() not in existing:
                    current["active_ingredients"].append(ingredient)
                    existing.add(ingredient.casefold())

            current["ingredient_source"] = "prescription_text"

            append_source_text(current, line)

            continue

        # Attach separately written instruction lines.
        # A word such as "tablet" inside "Take 1 tablet..."
        # must not be treated as a new medicine candidate.

        is_dosage_instruction = bool(
            re.match(
                r"^\s*(?:take|give|use|apply|consume)\b",
                line,
                re.IGNORECASE
            )
        )

        if current and (
            instruction_prefix
            or (
                instruction_hint
                and not strength
                and (
                    not form
                    or is_dosage_instruction
                )
            )
        ):
            append_instruction(current, line)
            continue
        # Start a new medicine candidate.
        if strength or possible_ocr_strength or form:

            if current:
                grouped_records.append(current)

            strength_candidate = strength or possible_ocr_strength

            medicine_name = extract_medicine_name(
                line,
                strength_candidate,
                form
            )

            current = {
                "source_text": line,
                "brand_name": medicine_name,
                "active_ingredient": None,
                "active_ingredients": [],
                "ingredient_source": None,
                "strength": strength.group(0) if strength else None,
                "dosage_form": normalize_dosage_form(
                    form.group(0) if form else None
                ),
                "dose_quantity": None,
                "frequency": None,
                "duration": None,
                "food_instruction": None,
                "instructions": None,
                "ocr_strength_warning": bool(
                    possible_ocr_strength and not strength
                )
            }

            if composition:
                current["active_ingredient"] = composition
                current["active_ingredients"] = (
                    split_active_ingredients(composition)
                )
                current["ingredient_source"] = "prescription_text"

            # Capture details that appear on the same line.
            if instruction_hint:
                current["instructions"] = line
                update_dosage_details(current, line)

            continue

        # Preserve additional explicitly labelled instruction details.
        if current and instruction_hint:
            append_instruction(current, line)

    if current:
        grouped_records.append(current)

    # --------------------------------------------------
    # BUILD PYDANTIC RECORDS
    # --------------------------------------------------

    medicines = []

    for item in grouped_records:

        notes = [
            "Medicine name is an automatically extracted text candidate.",
            "Brand identity is not independently verified.",
            "Compare all extracted fields with the original prescription."
        ]

        if not item["brand_name"]:
            notes.append(
                "Medicine name could not be confidently extracted."
            )

        if item["active_ingredient"]:

            notes.append(
                "Composition was captured from prescription text. "
                "Its identity and accuracy have not been independently verified."
            )

        else:

            notes.append(
                "Active ingredient was not explicitly identified in the prescription."
            )

        if item["ocr_strength_warning"]:

            notes.append(
                "Possible OCR-corrupted strength detected. "
                "Compare it with the original prescription."
            )

        elif not item["strength"]:

            notes.append(
                "Strength not confidently detected. "
                "Check the original prescription."
            )

        if not item["instructions"]:

            notes.append(
                "Instructions not confidently detected."
            )

        if item["instructions"] and not item["frequency"]:
            notes.append(
                "Frequency was not explicitly identified."
            )

        if item["instructions"] and not item["dose_quantity"]:
            notes.append(
                "Dose quantity was not explicitly identified."
            )

        if item["instructions"] and not item["duration"]:
            notes.append(
                "Duration was not explicitly identified."
            )

        if item["instructions"] and not item["food_instruction"]:
            notes.append(
                "No explicit food instruction was detected."
            )

        record = MedicineRecord(
            source_text=item["source_text"],
            brand_name=item["brand_name"],
            active_ingredient=item["active_ingredient"],
            active_ingredients=item["active_ingredients"],
            ingredient_source=item["ingredient_source"],
            strength=item["strength"],
            dosage_form=item["dosage_form"],
            dose_quantity=item["dose_quantity"],
            frequency=item["frequency"],
            duration=item["duration"],
            food_instruction=item["food_instruction"],
            instructions=item["instructions"],
            extraction_method="rule_based_text_extraction",
            verification_status="needs_review",
            uncertainty_notes=notes
        )

        medicines.append(validate_record(record))

    return ExtractionReport(
        medicines=medicines,
        overall_status=(
            "needs_review" if medicines else "no_candidates_found"
        )
    )
