from typing import Optional, Literal

from pydantic import BaseModel, Field, ConfigDict


class PatientProfile(BaseModel):
    """User-provided context; not a clinical assessment."""

    model_config = ConfigDict(extra="forbid")

    age: Optional[int] = Field(default=None, ge=0, le=120)
    kidney_status: Optional[str] = None
    liver_status: Optional[str] = None
    pregnancy_status: Optional[str] = None


class SourceEvidence(BaseModel):
    """Traceable source evidence; presence does not establish clinical validity."""

    model_config = ConfigDict(extra="forbid")

    source_name: str
    source_url: Optional[str] = None
    external_id: Optional[str] = None
    source_updated_at: Optional[str] = None
    retrieved_at: Optional[str] = None
    evidence_type: Optional[str] = None
    evidence_status: Literal[
        "not_verified",
        "source_record_present",
        "reviewed_for_data_quality",
        "requires_professional_review",
    ] = "not_verified"
    notes: list[str] = Field(default_factory=list)


class PatientProfileReferenceFinding(BaseModel):
    """A source-linked finding associated with a profile field.

    This model stores evidence supplied by a reference source. It does not
    calculate risk, diagnose, recommend treatment, or determine medicine safety.
    """

    model_config = ConfigDict(extra="forbid")

    profile_field: Literal[
        "age",
        "kidney_status",
        "liver_status",
        "pregnancy_status",
    ]
    finding_status: Literal[
        "source_warning_found",
        "no_source_warning_found",
        "insufficient_data",
        "not_assessed",
    ] = "not_assessed"
    source_classification: Optional[str] = None
    explanation: Optional[str] = None
    evidence: list[SourceEvidence] = Field(default_factory=list)
    requires_professional_review: bool = True


class MedicineReference(BaseModel):
    """Records the origin and review status of external medicine information."""

    model_config = ConfigDict(extra="forbid")

    source_name: str
    source_url: Optional[str] = None
    retrieved_at: Optional[str] = None
    matched_term: Optional[str] = None
    external_id: Optional[str] = None
    source_updated_at: Optional[str] = None

    match_status: Literal[
        "exact_match",
        "possible_match",
        "no_match",
        "unavailable",
        "needs_review",
    ] = "needs_review"

    notes: list[str] = Field(default_factory=list)


class MedicineRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_text: str = Field(
        description="Original prescription text associated with this candidate"
    )

    # Medicine identity candidates
    brand_name: Optional[str] = None
    active_ingredient: Optional[str] = None
    active_ingredients: list[str] = Field(default_factory=list)

    # Product strength and dosage form
    strength: Optional[str] = None
    dosage_form: Optional[str] = None

    # Prescribed administration details
    dose_quantity: Optional[str] = None
    frequency: Optional[str] = None
    duration: Optional[str] = None
    food_instruction: Optional[str] = None

    # Original instruction text
    instructions: Optional[str] = None

    ingredient_source: Optional[str] = Field(
        default=None,
        description="Origin of the extracted active ingredient"
    )

    extraction_method: Optional[str] = None

    reference_matches: list[MedicineReference] = Field(
        default_factory=list
    )

    verification_status: Literal[
        "needs_review",
        "verified_by_user",
    ] = "needs_review"

    uncertainty_notes: list[str] = Field(default_factory=list)


class ExtractionReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    patient_profile: Optional[PatientProfile] = None

    medicines: list[MedicineRecord] = Field(
        default_factory=list
    )

    overall_status: Literal[
        "needs_review",
        "no_candidates_found",
    ] = "needs_review"

    disclaimer: str = (
        "Automated extraction is not a verified medication list. "
        "Compare every field with the original prescription and "
        "confirm unclear details with a pharmacist."
    )
