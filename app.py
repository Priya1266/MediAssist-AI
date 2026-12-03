import uuid
import json
from datetime import datetime

import streamlit as st


def _normalize_catalogue_value(value):
    """Normalize source-provided identity fields for conservative exact matching."""
    if value is None:
        return ""
    return " ".join(
        "".join(ch if ch.isalnum() else " " for ch in str(value).casefold()).split()
    )


def _source_severity_label(match):
    """Return a normalized label only when the imported source explicitly supplies one."""
    candidates = [
        match.get("severity_level"),
        match.get("severity"),
        match.get("interaction_severity"),
        match.get("risk_level"),
        match.get("source_classification"),
    ]
    source_record = match.get("source_record")
    if isinstance(source_record, dict):
        candidates.extend([
            source_record.get("severity_level"),
            source_record.get("severity"),
            source_record.get("interaction_severity"),
            source_record.get("risk_level"),
            source_record.get("clinical_significance"),
            source_record.get("source_classification"),
            source_record.get("classification"),
        ])

    for raw in candidates:
        if raw is None:
            continue
        value = str(raw).strip().casefold().replace("_", " ").replace("-", " ")
        if not value:
            continue
        if value in {"mild", "minor", "low", "low severity"}:
            return "Mild", str(raw)
        if value in {"moderate", "medium", "moderate severity"}:
            return "Moderate", str(raw)
        if value in {"severe", "major", "high", "high severity", "contraindicated"}:
            return "Severe", str(raw)
    return "Unclassified", None


def _find_catalogue_identity_matches(medicines, catalogue_records):
    """Return catalogue records with exact composition, strength and form matches.

    This is a source-data identity comparison only, not a substitution decision.
    """
    matches = []
    skipped = 0

    for medicine in medicines:
        if not isinstance(medicine, dict):
            skipped += 1
            continue

        ingredients = medicine.get("active_ingredients") or []
        if not ingredients and medicine.get("active_ingredient"):
            ingredients = [medicine.get("active_ingredient")]
        if not ingredients and medicine.get("generic_name"):
            ingredients = [medicine.get("generic_name")]

        composition = _normalize_catalogue_value(" ".join(str(x) for x in ingredients if x))
        strength = _normalize_catalogue_value(medicine.get("strength"))
        dosage_form = _normalize_catalogue_value(medicine.get("dosage_form"))

        if not composition or not strength or not dosage_form:
            skipped += 1
            continue

        medicine_brand = _normalize_catalogue_value(medicine.get("brand_name"))
        candidate_records = []
        for record in catalogue_records:
            if not isinstance(record, dict):
                continue
            record_composition = _normalize_catalogue_value(
                record.get("generic_name") or record.get("active_ingredient")
                or record.get("composition")
            )
            record_strength = _normalize_catalogue_value(record.get("strength"))
            record_form = _normalize_catalogue_value(
                record.get("dosage_form") or record.get("form")
            )
            if (record_composition == composition and record_strength == strength
                    and record_form == dosage_form):
                record_brand = _normalize_catalogue_value(
                    record.get("brand_name") or record.get("product_name")
                )
                if medicine_brand and record_brand == medicine_brand:
                    continue
                original = record.get("original_record") or {}
                if not isinstance(original, dict):
                    original = {}
                price = next((
                    record.get(key) if record.get(key) not in (None, "") else original.get(key)
                    for key in ("price", "mrp", "unit_price", "selling_price", "price_inr", "cost", "published_price")
                    if record.get(key) not in (None, "") or original.get(key) not in (None, "")
                ), None)
                candidate_records.append({
                    "product_name": record.get("product_name"),
                    "brand_name": record.get("brand_name"),
                    "generic_name": record.get("generic_name") or record.get("active_ingredient") or record.get("composition"),
                    "strength": record.get("strength"),
                    "dosage_form": record.get("dosage_form") or record.get("form"),
                    "manufacturer": record.get("manufacturer"),
                    "pack_size": record.get("pack_size"),
                    "regulatory_authority": record.get("regulatory_authority") or original.get("regulatory_authority"),
                    "approval_status_source": record.get("approval_status") or original.get("approval_status"),
                    "approval_reference": record.get("approval_reference") or original.get("approval_reference") or record.get("license_number") or original.get("license_number"),
                    "approval_source_url": record.get("approval_source_url") or original.get("approval_source_url"),
                    "approval_evidence_status": (
                        "Source evidence supplied; verification required"
                        if any((record.get(key) or original.get(key)) for key in (
                            "approval_status", "approval_reference", "license_number",
                            "approval_source_url", "regulatory_authority"
                        ))
                        else "No approval evidence supplied"
                    ),
                    "source_price": price,
                    "price_basis": record.get("price_basis") or original.get("price_basis") or original.get("price_unit") or "As supplied by source",
                    "product_code": record.get("product_code"),
                    "source_name": record.get("source_name"),
                    "source_url": record.get("source_url") or record.get("source_evidence_url"),
                    "source_updated_at": record.get("source_updated_at"),
                    "review_status": record.get("review_status"),
                })

        matches.append({
            "prescription_medicine": medicine.get("brand_name") or medicine.get("active_ingredient") or "Unnamed medicine",
            "composition": composition,
            "strength": medicine.get("strength"),
            "dosage_form": medicine.get("dosage_form"),
            "candidates": candidate_records,
        })

    return {"matches": matches, "skipped_incomplete": skipped}

from agent.agent import (
    answer_general_question,
    process_prescription_text,
)
from models.medicine import PatientProfile
from services.document_reader import extract_text
from services.report_generator import (
    generate_report,
    generate_food_instruction_slip,
)
from services.safety import classify_request, assess_patient_profile_evidence
from services.medicine_reference import get_reference_source_catalogue
from services.reference_registry import (
    parse_dataset_bytes,
    deduplicate_records,
    build_dataset_summary,
    set_data_quality_review_status,
    source_catalogue_status,
    validate_records_for_purpose,
    find_duplicate_conflicts,
    find_interaction_matches,
)
from services.pmbi_catalogue import (
    parse_catalogue_bytes,
    detect_duplicates,
    build_catalogue_quality_report,
    update_review_status,
    export_catalogue_json,
)
from services.medicine_catalogue import (
    parse_medicine_catalogue_bytes,
    deduplicate_medicine_records,
    find_medicine_duplicate_conflicts,
    build_medicine_catalogue_quality_report,
    update_medicine_review_status,
    export_medicine_catalogue_json,
    search_medicine_records,
)


def run_prescription_analysis(
    report,
    interaction_records,
    catalogue_records,
    pmbi_records=None,
):
    """Run source matching and aggregate explicit profile evidence only."""
    medicines = report.get("medicines", []) if isinstance(report, dict) else []
    pmbi_records = pmbi_records or []

    interaction_result = find_interaction_matches(medicines, interaction_records)

    # Combine medicine catalogue and PMBI source records. PMBI rows remain
    # source listings and are never treated as approved or interchangeable.
    combined_catalogue_records = list(catalogue_records or []) + list(pmbi_records)
    catalogue_result = _find_catalogue_identity_matches(
        medicines, combined_catalogue_records
    )

    candidate_count = sum(
        len(item.get("candidates", []))
        for item in catalogue_result.get("matches", [])
    )
    priced_count = sum(
        1
        for item in catalogue_result.get("matches", [])
        for candidate in item.get("candidates", [])
        if candidate.get("source_price") not in (None, "")
    )

    profile = report.get("patient_profile") if isinstance(report, dict) else None
    profile = profile if isinstance(profile, dict) else {}

    # Only accept explicit profile finding objects included in imported source
    # records. Do not infer a clinical rule from general descriptions.
    profile_source_findings = []
    for record in list(interaction_records or []) + list(pmbi_records):
        if not isinstance(record, dict):
            continue
        source_record = record.get("source_record") or record.get("original_record") or {}
        if not isinstance(source_record, dict):
            continue
        if source_record.get("profile_field") and source_record.get("finding_status"):
            finding = dict(source_record)
            finding.setdefault("source_name", record.get("source_name"))
            finding.setdefault("source_url", record.get("source_url"))
            finding.setdefault("source_reference_id", record.get("external_id") or record.get("product_code"))
            profile_source_findings.append(finding)

    profile_findings = assess_patient_profile_evidence(
        profile, profile_source_findings
    ) if profile else []

    return {
        "medicine_count": len(medicines),
        "interaction_match_count": interaction_result.get(
            "matched_count", len(interaction_result.get("matches", []))
        ),
        "catalogue_match_count": candidate_count,
        "priced_candidate_count": priced_count,
        "interaction_result": interaction_result,
        "catalogue_result": catalogue_result,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "patient_profile_context": profile or None,
        "patient_profile_findings": profile_findings,
        "profile_evidence_count": len(profile_source_findings),
        "scope_note": (
            "Source-evidence review only. Interaction labels are shown only when "
            "supplied by imported sources. Patient-profile findings are aggregated "
            "only from explicitly structured source evidence; missing evidence is "
            "not interpreted as absence of risk. Catalogue matches are identity "
            "comparisons, not approval or substitution decisions."
        ),
    }


st.set_page_config(
    page_title="MediAssist AI",
    page_icon="🩺",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .block-container {
        padding-top: 1.8rem;
        padding-bottom: 3rem;
        max-width: 1250px;
    }

    .hero-card {
        padding: 28px;
        border-radius: 16px;
        background: linear-gradient(120deg, #123b63, #176b87);
        color: white;
        margin-bottom: 24px;
    }

    .hero-card h1 {
        color: white;
        font-size: 34px;
        margin-bottom: 8px;
    }

    .hero-card p {
        color: #e4f1f8;
        font-size: 16px;
        margin-bottom: 0;
    }

    .feature-card {
        padding: 18px;
        border: 1px solid rgba(128, 128, 128, 0.25);
        border-radius: 12px;
        min-height: 150px;
    }

    .feature-card h3 {
        font-size: 18px;
        margin-bottom: 8px;
    }

    .feature-card p {
        font-size: 14px;
        color: var(--text-color);
    }

    .section-caption {
        color: gray;
        font-size: 14px;
    }

    div[data-testid="stMetric"] {
        border: 1px solid rgba(128, 128, 128, 0.2);
        padding: 14px;
        border-radius: 12px;
    }

    </style>
    """,
    unsafe_allow_html=True,
)

DEFAULTS = {
    "extracted_text": "",
    "verified_text": "",
    "extraction_report": None,
    "analysis_result": None,
    "editor_id": str(uuid.uuid4()),
    "last_upload_signature": None,
    "extraction_method": "",
    "extraction_warning": None,
    "patient_profile": None,
    "reference_sources": [],
    "reference_dataset_records": [],
    "reference_import_log": [],
    "reference_quality_reports": [],
    "reference_duplicate_conflicts": [],
    "pmbi_catalogue_records": [],
    "pmbi_import_history": [],
    "medicine_catalogue_records": [],
    "medicine_catalogue_import_history": [],
    "medicine_catalogue_conflicts": [],
    "assistant_messages": [],
}

for key, value in DEFAULTS.items():
    if key not in st.session_state:
        st.session_state[key] = value

with st.sidebar:

    st.markdown("## 🩺 MediAssist AI")

    st.caption("Prescription Understanding System")

    st.divider()

    page = st.radio(
        "MAIN MENU",
        [
            "Dashboard",
            "Prescription Reader",
            "Medicine References",
            "Medicine Catalogue",
            "PMBI Catalogue",
            "AI Assistant",
            "About",
        ],
        label_visibility="visible",
    )

    st.divider()

    st.markdown("### Workflow")

    st.markdown(
        """
        1. Upload prescription
        2. Extract document text
        3. Review extracted text
        4. Process with AI agent
        5. Correct medicine fields
        6. Download PDF report
        """
    )

    st.divider()

    if st.session_state.verified_text:
        st.success("Prescription text ready")
    else:
        st.caption("No prescription currently processed")

    st.caption("MediAssist AI | Prototype")

if page == "Dashboard":

    st.markdown(
        """
        <div class="hero-card">
            <h1>Welcome to MediAssist AI</h1>
            <p>
                Understand, organize and review prescription
                information using OCR and structured extraction.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.subheader("Project Overview")

    col1, col2, col3, col4 = st.columns(4)

    col1.metric("Document Processing", "OCR")
    col2.metric("Structured Data", "Pydantic")
    col3.metric("AI Workflow", "Agent")
    col4.metric("Report Format", "PDF")

    st.divider()

    st.subheader("Application Features")

    feature_col1, feature_col2, feature_col3 = st.columns(3)

    with feature_col1:
        st.markdown(
            """
            <div class="feature-card">
                <h3>📄 Document OCR</h3>
                <p>
                    Extract text from prescription images,
                    scanned PDFs and selectable-text PDFs.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with feature_col2:
        st.markdown(
            """
            <div class="feature-card">
                <h3>💊 Medicine Extraction</h3>
                <p>
                    Identify medicine candidates, strengths,
                    dosage forms and available instructions.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with feature_col3:
        st.markdown(
            """
            <div class="feature-card">
                <h3>📑 PDF Reports</h3>
                <p>
                    Review extracted information and
                    generate downloadable PDF reports.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.write("")

    feature_col4, feature_col5, feature_col6 = st.columns(3)

    with feature_col4:
        st.markdown(
            """
            <div class="feature-card">
                <h3>👤 Patient Profile</h3>
                <p>
                    Store optional user-provided profile
                    context with the extraction report.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with feature_col5:
        st.markdown(
            """
            <div class="feature-card">
                <h3>✏️ Manual Review</h3>
                <p>
                    Correct extracted text and edit medicine
                    candidate fields before reporting.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with feature_col6:
        st.markdown(
            """
            <div class="feature-card">
                <h3>💬 AI Assistant</h3>
                <p>
                    Understand general prescription
                    terminology and common medical abbreviations.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.divider()

    st.subheader("Processing Workflow")

    st.markdown(
        """
        <div class="feature-card">
            <b>Document Upload</b>
            &nbsp; → &nbsp;
            <b>OCR Extraction</b>
            &nbsp; → &nbsp;
            <b>Agent Processing</b>
            &nbsp; → &nbsp;
            <b>Manual Review</b>
            &nbsp; → &nbsp;
            <b>PDF Report</b>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.write("")

    st.subheader("Current Session")

    col1, col2 = st.columns(2)

    with col1:
        if st.session_state.last_upload_signature:
            st.success("A document has been uploaded.")
            st.caption(
                f"Extraction method: "
                f"{st.session_state.extraction_method}"
            )
        else:
            st.info("No document uploaded in this session.")

    with col2:
        if st.session_state.extraction_report:
            candidate_count = len(
                st.session_state.extraction_report.get(
                    "medicines", []
                )
            )
            st.success("Agent processing completed.")
            st.metric("Medicine candidates", candidate_count)
        else:
            st.info("No extraction report generated yet.")

    st.divider()

    st.subheader("Important Safety Information")

    st.warning(
        "MediAssist AI is an information organization prototype. "
        "It displays source-provided interaction classifications when available, "
        "but does not independently validate clinical severity or calculate "
        "patient-specific risk. Catalogue identity matches are not approval or "
        "interchangeability determinations. All results require professional review."
    )
elif page == "Prescription Reader":

    st.header("📄 Prescription Reader")

    st.caption(
        "Upload a prescription document to extract and organize "
        "its text. Use fictional or appropriately de-identified "
        "information while testing."
    )

    st.subheader("Step 1 - Upload Document")

    uploaded = st.file_uploader(
        "Choose prescription file",
        type=["png", "jpg", "jpeg", "pdf"],
        help="Supported formats: PNG, JPG, JPEG and PDF. Maximum size: 5 MB.",
        max_upload_size=5,
    )

    if uploaded:

        signature = f"{uploaded.name}:{uploaded.size}"

        if (
            st.session_state.last_upload_signature != signature
        ):

            try:

                with st.spinner("Extracting document text..."):

                    result = extract_text(
                        uploaded.getvalue(),
                        uploaded.name,
                    )

                st.session_state.last_upload_signature = signature
                st.session_state.extracted_text = result.text
                st.session_state.extraction_method = result.method
                st.session_state.extraction_warning = result.warning
                st.session_state.verified_text = ""
                st.session_state.extraction_report = None
                st.session_state.editor_id = str(uuid.uuid4())

            except Exception as error:

                st.error(
                    f"Document extraction failed: {error}"
                )

        if st.session_state.extracted_text:

            st.success(
                f"Extraction completed: "
                f"{st.session_state.extraction_method}"
            )

            if st.session_state.extraction_warning:
                st.warning(
                    st.session_state.extraction_warning
                )

            st.subheader("Step 2 - Review Extracted Text")

            st.text_area(
                "Extracted document text",
                key="extracted_text",
                height=240,
            )

            if st.button(
                "Save Reviewed OCR Text",
                use_container_width=True,
            ):

                st.session_state.verified_text = (
                    st.session_state.extracted_text.strip()
                )

                st.session_state.extraction_report = None
                st.session_state.editor_id = str(uuid.uuid4())

                st.success(
                    "Reviewed OCR text saved successfully."
                )

        else:

            st.warning(
                "No text was extracted. You can enter the text "
                "manually below."
            )

    st.divider()

    st.subheader("Manual Entry / Correction")

    manual_text = st.text_area(
        "Enter or correct prescription text",
        value=st.session_state.verified_text,
        height=150,
        key="manual_prescription_text",
        placeholder=(
            "Enter prescription text here if OCR is unavailable..."
        ),
    )

    if st.button(
        "Save Manual Text",
        use_container_width=True,
    ):

        st.session_state.verified_text = manual_text.strip()
        st.session_state.extraction_report = None
        st.session_state.editor_id = str(uuid.uuid4())

        st.success("Manual text saved successfully.")

    if st.session_state.verified_text:

        st.caption(
            f"Reviewed text length: "
            f"{len(st.session_state.verified_text)} characters"
        )

    st.divider()

    st.subheader("Optional Patient Profile")

    st.caption(
        "Profile information is stored as user-provided context "
        "only. It is not used to make clinical decisions."
    )

    with st.expander("Enter optional profile information"):

        age_value = st.number_input(
            "Age",
            min_value=0,
            max_value=120,
            value=0,
            step=1,
            help="Enter 0 if age is not provided.",
        )

        kidney_status = st.selectbox(
            "Kidney status",
            [
                "Not provided",
                "Unknown",
                "Known condition",
                "No known condition",
            ],
        )

        liver_status = st.selectbox(
            "Liver status",
            [
                "Not provided",
                "Unknown",
                "Known condition",
                "No known condition",
            ],
        )

        pregnancy_status = st.selectbox(
            "Pregnancy status",
            [
                "Not provided",
                "Unknown",
                "Pregnant",
                "Not pregnant",
                "Not applicable",
            ],
        )

        if st.button("Save Patient Profile"):

            profile_data = {}

            if age_value > 0:
                profile_data["age"] = int(age_value)

            if kidney_status != "Not provided":
                profile_data["kidney_status"] = kidney_status

            if liver_status != "Not provided":
                profile_data["liver_status"] = liver_status

            if pregnancy_status != "Not provided":
                profile_data["pregnancy_status"] = pregnancy_status

            try:

                if profile_data:

                    profile = PatientProfile(**profile_data)

                    st.session_state.patient_profile = (
                        profile.model_dump(exclude_none=True)
                    )

                else:

                    st.session_state.patient_profile = None

                st.success("Patient profile saved.")

            except Exception as error:

                st.error(
                    f"Profile validation failed: {error}"
                )

        if st.session_state.patient_profile:

            st.write("Saved profile fields:")

            st.json(st.session_state.patient_profile)

        else:

            st.caption("No patient profile saved.")

    st.divider()

    st.subheader("Step 3 - Process with AI Agent")

    st.write(
        "The agent extracts medicine candidates and validates "
        "the availability of information."
    )

    if st.button(
        "🚀 Process with MediAssist Agent",
        disabled=not bool(
            st.session_state.verified_text.strip()
        ),
        type="primary",
        use_container_width=True,
    ):

        try:

            patient_profile = None

            if st.session_state.patient_profile:

                patient_profile = PatientProfile(
                    **st.session_state.patient_profile
                )

            with st.spinner(
                "MediAssist Agent is processing..."
            ):

                result = process_prescription_text(
                    st.session_state.verified_text,
                    patient_profile=patient_profile,
                )

            if not result.get("success", False):

                st.error(
                    result.get(
                        "message",
                        "Agent processing was unsuccessful.",
                    )
                )

            else:

                report = result.get("extraction_report")

                if hasattr(report, "model_dump"):
                    report = report.model_dump()

                if not isinstance(report, dict):

                    raise ValueError(
                        "The agent did not return a valid report."
                    )

                st.session_state.extraction_report = report
                st.session_state.analysis_result = None
                st.session_state.reference_sources = result.get(
                    "reference_sources", []
                )
                st.success("Agent processing completed.")

        except Exception as error:

            st.error(f"Processing failed: {error}")
    report_data = st.session_state.extraction_report

    if report_data:

        st.divider()

        st.subheader("Step 4 - Extraction Results")

        st.info(
            report_data.get("disclaimer", "")
        )

        if report_data.get("patient_profile"):

            st.caption(
                "Patient-profile information was included as "
                "user-provided context. No clinical assessment "
                "was performed."
            )

        medicines = report_data.get("medicines", [])

        col1, col2 = st.columns(2)

        col1.metric(
            "Medicine Candidates",
            len(medicines),
        )

        col2.metric(
            "Review Status",
            "Needs Review" if medicines else "No Candidates",
        )

        if not medicines:

            st.warning(
                "No medicine-like records detected. "
                "Review or correct the prescription text."
            )

        else:

            st.write(
                "Compare every field with the original document. "
                "Correct the extracted information where necessary."
            )

            edited_medicines = []

            for index, medicine in enumerate(medicines):

                editor_prefix = (
                    f"{st.session_state.editor_id}_{index}"
                )

                with st.expander(
                    f"Medicine Candidate {index + 1}",
                    expanded=True,
                ):

                    source_text = st.text_area(
                        "Original extracted text",
                        value=medicine.get("source_text") or "",
                        height=80,
                        key=f"{editor_prefix}_source",
                    )

                    st.markdown("#### Medicine identity")

                    col1, col2 = st.columns(2)

                    with col1:
                        brand_name = st.text_input(
                            "Medicine / Brand name",
                            value=medicine.get("brand_name") or "",
                            key=f"{editor_prefix}_brand",
                        )

                        existing_ingredients = medicine.get("active_ingredients") or []
                        if not existing_ingredients and medicine.get("active_ingredient"):
                            existing_ingredients = [medicine.get("active_ingredient")]

                        active_ingredient = st.text_area(
                            "Active ingredient(s) — compare with prescription",
                            value="\n".join(existing_ingredients),
                            height=90,
                            key=f"{editor_prefix}_ingredients",
                        )

                        ingredient_source = st.text_input(
                            "Ingredient source",
                            value=medicine.get("ingredient_source") or "",
                            key=f"{editor_prefix}_ingredient_source",
                        )

                    with col2:
                        strength = st.text_input(
                            "Product strength",
                            value=medicine.get("strength") or "",
                            key=f"{editor_prefix}_strength",
                        )

                        dosage_form = st.text_input(
                            "Dosage form",
                            value=medicine.get("dosage_form") or "",
                            key=f"{editor_prefix}_form",
                        )

                    st.markdown("#### Explicitly extracted dosage details")

                    dose_col1, dose_col2 = st.columns(2)

                    with dose_col1:
                        dose_quantity = st.text_input(
                            "Dose quantity",
                            value=medicine.get("dose_quantity") or "",
                            key=f"{editor_prefix}_dose_quantity",
                        )

                        frequency = st.text_input(
                            "Frequency",
                            value=medicine.get("frequency") or "",
                            key=f"{editor_prefix}_frequency",
                        )

                    with dose_col2:
                        duration = st.text_input(
                            "Duration",
                            value=medicine.get("duration") or "",
                            key=f"{editor_prefix}_duration",
                        )

                        food_instruction = st.text_input(
                            "Food instruction",
                            value=medicine.get("food_instruction") or "",
                            key=f"{editor_prefix}_food_instruction",
                        )

                    instructions = st.text_area(
                        "Original prescription instructions",
                        value=medicine.get("instructions") or "",
                        height=90,
                        key=f"{editor_prefix}_instructions",
                    )

                    st.warning(
                        "Status: NEEDS REVIEW. Extracted or manually corrected "
                        "text is not clinically verified. Check every field "
                        "against the original prescription."
                    )

                    for note in medicine.get("uncertainty_notes", []):
                        st.caption(f"• {note}")

                    edited_ingredients = [
                        value.strip()
                        for value in active_ingredient.splitlines()
                        if value.strip()
                    ]

                    edited_medicines.append(
                        {
                            "source_text": source_text.strip(),
                            "brand_name": brand_name.strip() or None,
                            "active_ingredient": (
                                "; ".join(edited_ingredients)
                                if edited_ingredients else None
                            ),
                            "active_ingredients": edited_ingredients,
                            "strength": strength.strip() or None,
                            "dosage_form": dosage_form.strip() or None,
                            "dose_quantity": dose_quantity.strip() or None,
                            "frequency": frequency.strip() or None,
                            "duration": duration.strip() or None,
                            "food_instruction": food_instruction.strip() or None,
                            "instructions": instructions.strip() or None,
                            "ingredient_source": ingredient_source.strip() or None,
                            "extraction_method": medicine.get("extraction_method"),
                            "reference_matches": medicine.get("reference_matches", []),
                            "verification_status": "needs_review",
                            "uncertainty_notes": medicine.get("uncertainty_notes", []),
                        }
                    )

            st.divider()

            if st.button(
                "Save Corrected Medicine Details",
                type="primary",
                use_container_width=True,
            ):

                report_data["medicines"] = edited_medicines

                st.session_state.extraction_report = report_data
                st.session_state.analysis_result = None

                st.success(
                    "Corrected medicine details saved."
                )

                st.rerun()

            st.divider()
            st.subheader("Complete Agent Analysis")
            st.write(
                "Run the extraction results through the imported interaction-reference "
                "and medicine-catalogue datasets in one workflow."
            )
            st.caption(
                "This is a source-evidence review prototype. Severity is shown only when "
                "the imported source explicitly supplies a recognized label. Patient-profile "
                "fields are displayed as context, not interpreted into clinical decisions."
            )
            if st.button("Run Complete Analysis", type="primary", use_container_width=True):
                try:
                    interaction_records_for_run = [
                        item for item in st.session_state.reference_dataset_records
                        if item.get("dataset_purpose") == "interaction_reference"
                    ]
                    st.session_state.analysis_result = run_prescription_analysis(
                        st.session_state.extraction_report,
                        interaction_records_for_run,
                        st.session_state.medicine_catalogue_records,
                        st.session_state.pmbi_catalogue_records,
                    )
                    st.success("Analysis workflow completed. Review the source matches below.")
                except Exception as error:
                    st.session_state.analysis_result = None
                    st.error(f"Analysis workflow failed: {error}")

            analysis_result = st.session_state.get("analysis_result")
            if analysis_result:
                a1, a2, a3, a4 = st.columns(4)
                a1.metric("Medicine candidates", analysis_result["medicine_count"])
                a2.metric("Interaction reference matches", analysis_result["interaction_match_count"])
                a3.metric("Catalogue identity matches", analysis_result["catalogue_match_count"])
                a4.metric("Candidates with source price", analysis_result["priced_candidate_count"])
                st.caption(f"Workflow run: {analysis_result['generated_at']}")
                st.info(analysis_result["scope_note"])
                profile_context = analysis_result.get("patient_profile_context")
                if profile_context:
                    with st.expander("Patient-profile evidence review"):
                        st.json(profile_context)
                        findings = analysis_result.get("patient_profile_findings", [])
                        if findings:
                            st.dataframe(
                                [
                                    {
                                        "Profile field": item.get("profile_field"),
                                        "Evidence status": item.get("finding_status"),
                                        "Explanation": item.get("explanation"),
                                        "Professional review required": item.get("requires_professional_review"),
                                    }
                                    for item in findings
                                ],
                                use_container_width=True,
                                hide_index=True,
                            )
                            st.caption(
                                f"Explicit structured source findings supplied: "
                                f"{analysis_result.get('profile_evidence_count', 0)}. "
                                "A source's lack of a warning is not proof of safety."
                            )
                        else:
                            st.warning(
                                "No structured profile-specific source findings were imported. "
                                "All profile fields remain not assessed; no clinical conclusion is made."
                            )
                else:
                    st.caption("No patient profile was supplied for this analysis run.")
                st.caption(
                    "A missing match means only that the imported dataset did not return "
                    "a supported match; it does not establish safety or non-availability."
                )

            st.divider()
            st.subheader("Step 5 - Interaction Reference Matching")

            st.caption(
                "Matches reviewed medicine names and ingredients against explicitly "
                "structured imported reference pairs. Results are source lookups, "
                "not clinical assessments."
            )

            interaction_records = [
                item
                for item in st.session_state.reference_dataset_records
                if item.get("dataset_purpose") == "interaction_reference"
            ]

            if not interaction_records:
                st.info(
                    "No interaction reference dataset has been imported. "
                    "Import a dataset from the Medicine References page."
                )
            else:
                try:
                    interaction_result = find_interaction_matches(
                        report_data.get("medicines", []),
                        interaction_records,
                    )

                    st.metric(
                        "Matching reference records",
                        interaction_result["matched_count"],
                    )

                    if interaction_result["matches"]:
                        st.warning(
                            "Reference matches were found. Severity labels below are "
                            "normalized from source-provided classifications only; "
                            "they are not an independent clinical assessment."
                        )

                        for index, match in enumerate(
                            interaction_result["matches"], start=1
                        ):
                            with st.expander(
                                f"Reference match {index}: "
                                f"{match['medicine_a']} + {match['medicine_b']}"
                            ):
                                st.write(
                                    "**Source title:**",
                                    match.get("source_title") or "Not supplied",
                                )
                                st.write(
                                    "**Source description:**",
                                    match.get("source_description") or "Not supplied",
                                )
                                severity_label, raw_severity = _source_severity_label(match)
                                st.write("**Source-backed severity label:**", severity_label)
                                st.write(
                                    "**Original source classification:**",
                                    raw_severity or match.get("source_classification") or "Not supplied",
                                )
                                st.write(
                                    "**Source:**",
                                    match.get("source_name") or "Unknown",
                                )
                                st.write(
                                    "**Reference ID:**",
                                    match.get("external_id") or "Not supplied",
                                )

                                if match.get("source_url"):
                                    st.markdown(
                                        f"[Open source reference]({match['source_url']})"
                                    )

                                st.caption(
                                    "The displayed category is a conservative label mapping "
                                    "of the source's own wording. If no recognized source label "
                                    "exists, the result remains Unclassified. Professional review "
                                    "is required; patient-specific risk is not calculated."
                                )
                    else:
                        st.info(interaction_result["message"])

                    if interaction_result["skipped_unstructured_records"]:
                        st.warning(
                            f"{interaction_result['skipped_unstructured_records']} "
                            "reference record(s) could not be matched because "
                            "they did not contain a recognized structured medicine pair."
                        )

                except Exception as error:
                    st.error(
                        f"Interaction reference matching failed: {error}"
                    )

            st.divider()
            st.subheader("Step 6 - Generic Catalogue Identity Matches")
            st.caption(
                "Shows catalogue entries only when source-provided composition, "
                "strength and dosage form match exactly. Source-provided price fields "
                "are displayed for comparison when available; they are not live prices. "
                "Regulatory evidence fields are displayed when supplied by the catalogue; "
                "they are not independently verified here. These are identity matches, "
                "not approved or interchangeable substitutes."
            )

            medicine_catalogue_records = st.session_state.medicine_catalogue_records
            if not medicine_catalogue_records:
                st.info(
                    "No medicine catalogue has been imported. Import a catalogue "
                    "from the Medicine Catalogue page to enable identity matching."
                )
            else:
                try:
                    catalogue_result = _find_catalogue_identity_matches(
                        report_data.get("medicines", []),
                        medicine_catalogue_records,
                    )
                    candidate_count = sum(
                        len(item["candidates"]) for item in catalogue_result["matches"]
                    )
                    st.metric("Exact catalogue identity matches", candidate_count)

                    for item in catalogue_result["matches"]:
                        with st.expander(
                            f"{item['prescription_medicine']} — "
                            f"{item['strength'] or 'Strength unavailable'}"
                        ):
                            st.write("**Composition compared:**", item["composition"])
                            st.write("**Strength:**", item["strength"])
                            st.write("**Dosage form:**", item["dosage_form"])
                            if item["candidates"]:
                                st.dataframe(item["candidates"], use_container_width=True, hide_index=True)
                                priced = []
                                for candidate in item["candidates"]:
                                    raw_price = candidate.get("source_price")
                                    try:
                                        numeric_price = float(str(raw_price).replace(",", "").replace("₹", "").strip())
                                    except (TypeError, ValueError):
                                        continue
                                    if numeric_price >= 0:
                                        priced.append((numeric_price, candidate))
                                if priced:
                                    lowest_price, lowest_candidate = min(priced, key=lambda pair: pair[0])
                                    st.info(
                                        f"Lowest source-listed price among these exact identity matches: "
                                        f"₹{lowest_price:.2f} — "
                                        f"{lowest_candidate.get('product_name') or lowest_candidate.get('brand_name') or 'Catalogue entry'}. "
                                        "Compare pack sizes and price basis before interpreting this figure."
                                    )
                                else:
                                    st.caption(
                                        "No usable source price was supplied for these records; "
                                        "price comparison is unavailable."
                                    )
                            else:
                                st.info(
                                    "No exact catalogue identity match was found. "
                                    "This does not establish that no alternative exists."
                                )

                    if catalogue_result["skipped_incomplete"]:
                        st.warning(
                            f"{catalogue_result['skipped_incomplete']} medicine "
                            "candidate(s) lacked composition, strength or dosage form "
                            "and were not compared."
                        )
                    st.warning(
                        "Do not use this list to change or replace a medicine. "
                        "A pharmacist or prescriber must verify product equivalence, "
                        "availability, suitability and current official information."
                    )
                except Exception as error:
                    st.error(f"Catalogue identity matching failed: {error}")

            st.divider()

            st.subheader("Step 7 - Download PDF Report")

            st.write(
                "Generate a downloadable report containing "
                "the latest saved medicine candidate details."
            )

            try:

                pdf_bytes = generate_report(
                    st.session_state.extraction_report,
                    analysis_result=st.session_state.get("analysis_result"),
                )

                st.download_button(
                    label="📑 Download Prescription Review Report",
                    data=pdf_bytes,
                    file_name="MediAssist_Prescription_Report.pdf",
                    mime="application/pdf",
                    type="primary",
                    use_container_width=True,
                )

            except Exception as error:

                st.error(
                    f"PDF generation failed: {error}"
                )

            st.divider()
            st.subheader("Step 7 - Food Instruction Review Slip")

            food_instruction_count = sum(
                1
                for item in st.session_state.extraction_report.get("medicines", [])
                if str(item.get("food_instruction") or "").strip()
            )

            st.caption(
                "This separate slip reproduces food instructions explicitly "
                "present in the prescription or manually entered during review. "
                "It does not generate or validate clinical food-drug warnings."
            )

            try:
                food_slip_bytes = generate_food_instruction_slip(
                    st.session_state.extraction_report
                )

                st.download_button(
                    label="🍽️ Download Food Instruction Review Slip",
                    data=food_slip_bytes,
                    file_name="MediAssist_Food_Instruction_Slip.pdf",
                    mime="application/pdf",
                    disabled=food_instruction_count == 0,
                    use_container_width=True,
                )

                if food_instruction_count == 0:
                    st.info(
                        "No explicit food instructions were found "
                        "in the reviewed records."
                    )

            except Exception as error:
                st.error(
                    f"Food instruction slip generation failed: {error}"
                )      
elif page == "Medicine References":

    st.header("Medicine Reference Data Management")

    st.caption(
        "Import, organize and audit source-provided reference records. "
        "Imported content is stored as supplied and is not clinically interpreted."
    )
    st.info(
        "This module supports dataset administration only. It does not identify "
        "medicines for a patient, assess interactions or severity, explain clinical "
        "risks, recommend substitutions, or compare medicine prices. "
        "A data-quality review is not clinical validation."
    )

    st.subheader("1. Configured Reference Sources")

    try:
        catalogue = get_reference_source_catalogue()
        catalogue_dict = {
            item["source_name"]: {
                "url": item.get("source_url", ""),
                "description": item.get("description", ""),
            }
            for item in catalogue
        }
        source_statuses = source_catalogue_status(catalogue_dict)

        for source in source_statuses:
            with st.container(border=True):
                st.subheader(source["source_name"])
                st.write(source.get("description", ""))
                if source.get("source_url"):
                    st.markdown(f"[Open official source]({source['source_url']})")
                col1, col2, col3 = st.columns(3)
                col1.metric("Configuration", source["configuration_status"].replace("_", " ").title())
                col2.metric("Connectivity", source["connectivity_status"].replace("_", " ").title())
                col3.metric("Lookup", source["lookup_status"].replace("_", " ").title())
                st.caption("Connectivity is not tested by this page. No live medicine lookup is performed.")
    except Exception as error:
        st.error(f"Could not load source catalogue: {error}")

    st.divider()
    st.subheader("2. Import a Reference Dataset")
    st.caption("Supported formats: CSV and JSON. Maximum upload size: 5 MB. Use public, non-sensitive reference data only.")

    source_names = ["RxNorm", "openFDA", "PMBI", "Other"]
    selected_source = st.selectbox("Dataset source", source_names, key="reference_source_select")

    dataset_purposes = {
        "Interaction reference records (source data only)": "interaction_reference",
        "Source-provided classification labels (display only)": "source_classification",
        "General terminology glossary": "terminology_glossary",
        "Medicine catalogue records (identity fields only)": "medicine_catalogue",
        "PMBI published catalogue records (source values only)": "pmbi_catalogue",
        "Other reference data": "other",
    }
    selected_purpose_label = st.selectbox(
        "Dataset category",
        list(dataset_purposes.keys()),
        key="reference_dataset_purpose",
        help="This labels the imported dataset. It does not perform clinical analysis or validate medicine equivalence.",
    )
    selected_purpose = dataset_purposes[selected_purpose_label]

    custom_source = ""
    if selected_source == "Other":
        custom_source = st.text_input("Enter source name", key="reference_custom_source")
    effective_source = custom_source.strip() if selected_source == "Other" else selected_source

    source_url = st.text_input(
        "Dataset source URL (optional)",
        placeholder="https://example.org/reference-data",
        key="reference_dataset_source_url",
    )
    dataset_file = st.file_uploader(
        "Upload CSV or JSON dataset",
        type=["csv", "json"],
        key="reference_dataset_upload",
        help="CSV requires a header row. JSON must be a list of records or an object containing a 'records' list.",
    )

    with st.expander("Expected dataset fields and example"):
        st.markdown(
            """
            Each record must contain at least one identity field:
            `external_id`, `record_id`, `id`, `title`, `name`, or `label`.

            Optional fields include `category`, `description`, `summary`,
            `source_classification`, `classification`, `source_url`,
            `source_updated_at`, and `updated_at`.
            """
        )
        st.code(
            """[
  {
    "external_id": "REF-001",
    "title": "Example reference record",
    "category": "catalogue",
    "description": "Source-provided description"
  }
]""",
            language="json",
        )

    if st.button(
        "Import and Validate Dataset",
        type="primary",
        use_container_width=True,
        disabled=(dataset_file is None or not effective_source),
    ):
        try:
            parsed_records = parse_dataset_bytes(
                dataset_file.getvalue(),
                dataset_file.name,
                source_name=effective_source,
                source_url=source_url.strip() or None,
                dataset_name=dataset_file.name,
            )
            for record in parsed_records:
                record["dataset_purpose"] = selected_purpose
                record["dataset_purpose_label"] = selected_purpose_label

            # Administrative completeness checks for the selected dataset purpose.
            quality_report = validate_records_for_purpose(
                parsed_records, selected_purpose
            )
            quality_report["filename"] = dataset_file.name
            quality_report["source_name"] = effective_source
            quality_report["checked_at"] = build_dataset_summary([])["generated_at"]
            st.session_state.reference_quality_reports.append(quality_report)

            unique_records, duplicate_count = deduplicate_records(parsed_records)
            existing = st.session_state.reference_dataset_records

            # Report same-identity records whose original source content differs.
            conflicts = find_duplicate_conflicts(existing + parsed_records)
            if conflicts:
                known_conflict_keys = {
                    item["record_key"]
                    for item in st.session_state.reference_duplicate_conflicts
                }
                st.session_state.reference_duplicate_conflicts.extend(
                    item for item in conflicts
                    if item["record_key"] not in known_conflict_keys
                )

            existing_keys = {item["record_key"] for item in existing}
            new_records = [
                item for item in unique_records
                if item["record_key"] not in existing_keys
            ]
            st.session_state.reference_dataset_records = existing + new_records
            st.session_state.reference_import_log.append(
                {
                    "filename": dataset_file.name,
                    "source_name": effective_source,
                    "dataset_purpose": selected_purpose_label,
                    "parsed": len(parsed_records),
                    "duplicates_in_file": duplicate_count,
                    "already_imported": len(unique_records) - len(new_records),
                    "added": len(new_records),
                    "quality_warnings": quality_report["warning_count"],
                    "imported_at": build_dataset_summary([])["generated_at"],
                }
            )
            st.success(
                f"Dataset imported. {len(new_records)} new records added; "
                f"{duplicate_count} duplicate(s) within the file and "
                f"{len(unique_records) - len(new_records)} previously imported record(s) skipped."
            )
            if quality_report["warnings"]:
                st.warning(
                    f"Data-quality review identified "
                    f"{quality_report['warning_count']} warning(s). "
                    "These are completeness/provenance warnings, not clinical findings."
                )
                for warning in quality_report["warnings"][:20]:
                    st.caption(f"• {warning}")
            if conflicts:
                st.warning(
                    f"{len(conflicts)} duplicate identity conflict(s) need administrative review."
                )
        except Exception as error:
            st.error(f"Dataset import rejected: {error}")

    st.divider()
    st.subheader("3. Imported Dataset Overview")

    records = st.session_state.reference_dataset_records
    if records:
        summary = build_dataset_summary(records)
        metric1, metric2, metric3 = st.columns(3)
        metric1.metric("Imported Records", summary["record_count"])
        metric2.metric("Sources", summary["source_count"])
        metric3.metric("Not Reviewed", summary["records_by_review_status"].get("not_reviewed", 0))

        st.write("**Records by source**")
        st.json(summary["records_by_source"])
        st.write("**Administrative review statuses**")
        st.json(summary["records_by_review_status"])

        display_rows = []
        for item in records:
            display_rows.append(
                {
                    "Record key": item.get("record_key"),
                    "Title": item.get("title"),
                    "External ID": item.get("external_id"),
                    "Category": item.get("category"),
                    "Dataset purpose": item.get("dataset_purpose_label", "Other reference data"),
                    "Source": item.get("source_name"),
                    "Review status": item.get("review_status"),
                    "Imported at": item.get("imported_at"),
                }
            )
        st.dataframe(display_rows, use_container_width=True, hide_index=True)

        st.subheader("3A. Reference Dataset Views")
        st.caption(
            "These views display imported source fields only. The application does not "
            "calculate interaction risk, interpret severity labels, establish equivalence, "
            "recommend substitutions, or rank catalogue prices."
        )
        purpose_options = sorted({
            item.get("dataset_purpose_label", "Other reference data")
            for item in records
        })
        selected_view = st.selectbox(
            "Choose an imported dataset view",
            purpose_options,
            key="reference_dataset_view",
        )
        view_records = [
            item for item in records
            if item.get("dataset_purpose_label", "Other reference data") == selected_view
        ]
        view_rows = []
        for item in view_records:
            source_record = item.get("source_record") or {}
            view_rows.append({
                "Title": item.get("title"),
                "External ID": item.get("external_id"),
                "Source category": item.get("category"),
                "Source classification (uninterpreted)": item.get("source_classification"),
                "Source description": item.get("description"),
                "Source URL": item.get("source_url"),
                "Source updated at": item.get("source_updated_at"),
                "Original fields": json.dumps(source_record, ensure_ascii=False),
            })
        st.dataframe(view_rows, use_container_width=True, hide_index=True)

        st.divider()
        st.subheader("3B. Interaction Reference Explorer")
        st.caption(
            "Searches imported source records by text and identifiers. "
            "This is a reference lookup only; it does not match a patient's "
            "medicines or determine whether a combination is harmful."
        )

        interaction_records = [
            item for item in records
            if item.get("dataset_purpose") == "interaction_reference"
        ]

        if not interaction_records:
            st.info(
                "No interaction reference records have been imported yet. "
                "Import a dataset using the 'Interaction reference records' category."
            )
        else:
            search_query = st.text_input(
                "Search medicine name, ingredient, composition or reference ID",
                key="interaction_reference_search",
                placeholder="Enter a medicine name, ingredient or source identifier",
            )

            explorer_sources = sorted({
                item.get("source_name") or "Unknown"
                for item in interaction_records
            })
            selected_explorer_source = st.selectbox(
                "Filter by source",
                ["All sources"] + explorer_sources,
                key="interaction_reference_source_filter",
            )

            filtered_records = []
            query = search_query.strip().casefold()

            for item in interaction_records:
                if (
                    selected_explorer_source != "All sources"
                    and (item.get("source_name") or "Unknown") != selected_explorer_source
                ):
                    continue

                original = item.get("source_record") or {}
                searchable_text = " ".join([
                    str(item.get("title") or ""),
                    str(item.get("external_id") or ""),
                    str(item.get("category") or ""),
                    str(item.get("description") or ""),
                    str(item.get("source_classification") or ""),
                    json.dumps(original, ensure_ascii=False, default=str),
                ]).casefold()

                if not query or query in searchable_text:
                    filtered_records.append(item)

            st.caption(
                f"{len(filtered_records)} matching reference record(s) "
                f"out of {len(interaction_records)} imported interaction reference record(s)."
            )

            if filtered_records:
                explorer_rows = []
                for item in filtered_records:
                    original = item.get("source_record") or {}
                    source_label_values = {
                        key: value
                        for key, value in original.items()
                        if any(
                            term in str(key).casefold()
                            for term in ("severity", "classification", "risk_level")
                        )
                    }
                    explorer_rows.append({
                        "Reference title": item.get("title"),
                        "Reference ID": item.get("external_id"),
                        "Source classification (uninterpreted)": item.get("source_classification"),
                        "Source label fields (uninterpreted)": json.dumps(
                            source_label_values, ensure_ascii=False, default=str
                        ),
                        "Source": item.get("source_name"),
                        "Source updated": item.get("source_updated_at"),
                    })

                st.dataframe(
                    explorer_rows,
                    use_container_width=True,
                    hide_index=True,
                )

                selected_explorer_record = st.selectbox(
                    "Open reference record",
                    range(len(filtered_records)),
                    format_func=lambda index: (
                        f"{filtered_records[index].get('title') or 'Untitled'} "
                        f"— {filtered_records[index].get('external_id') or 'No ID'}"
                    ),
                    key="interaction_reference_record_detail",
                )
                detail = filtered_records[selected_explorer_record]
                st.markdown("**Original source description**")
                st.write(detail.get("description") or "No description supplied.")
                st.markdown("**Source information**")
                st.write(f"Source: {detail.get('source_name') or 'Unknown'}")
                st.write(f"Source updated: {detail.get('source_updated_at') or 'Not supplied'}")
                st.write(f"Imported: {detail.get('imported_at') or 'Unknown'}")
                if detail.get("source_url"):
                    st.markdown(f"[Open source record]({detail['source_url']})")
                st.markdown("**Original source fields**")
                st.json(detail.get("source_record") or {})
                st.caption(
                    "Any source-provided classification or severity-like label is shown "
                    "verbatim and is not interpreted as an assessment of an individual patient."
                )
            else:
                st.info("No reference records match the current search and source filter.")

        if st.session_state.reference_quality_reports:
            st.subheader("3C. Dataset Quality Reports")
            quality_rows = [
                {
                    "Dataset": report.get("filename"),
                    "Source": report.get("source_name"),
                    "Purpose": report.get("dataset_purpose"),
                    "Records checked": report.get("record_count"),
                    "Warnings": report.get("warning_count"),
                    "Checked at": report.get("checked_at"),
                }
                for report in st.session_state.reference_quality_reports
            ]
            st.dataframe(quality_rows, use_container_width=True, hide_index=True)

        if st.session_state.reference_duplicate_conflicts:
            st.subheader("3D. Duplicate Identity Conflicts")
            st.warning(
                "Some records share an identity key but contain different original source content. "
                "Review these records before relying on the imported reference data."
            )
            st.dataframe(
                [
                    {
                        "Reference ID": conflict.get("external_id"),
                        "Title": conflict.get("title"),
                        "Record key": conflict.get("record_key"),
                        "Review required": conflict.get("review_required"),
                    }
                    for conflict in st.session_state.reference_duplicate_conflicts
                ],
                use_container_width=True,
                hide_index=True,
            )

        st.subheader("4. Data-Quality Review")
        st.caption(
            "This status records administrative checks such as source attribution "
            "and completeness only. It must not be treated as clinical approval."
        )
        record_options = {
            f"{item.get('title') or item.get('external_id') or item['record_key']} — {item['record_key']}": index
            for index, item in enumerate(records)
        }
        selected_record_label = st.selectbox(
            "Select a record",
            list(record_options.keys()),
            key="reference_review_record",
        )
        selected_index = record_options[selected_record_label]
        selected_record = records[selected_index]
        st.json(
            {
                "source_name": selected_record.get("source_name"),
                "source_url": selected_record.get("source_url"),
                "dataset_name": selected_record.get("dataset_name"),
                "source_updated_at": selected_record.get("source_updated_at"),
                "source_record": selected_record.get("source_record"),
            }
        )
        review_status = st.selectbox(
            "Administrative review status",
            [
                "not_reviewed",
                "needs_professional_review",
                "reviewed_for_data_quality",
            ],
            index=[
                "not_reviewed",
                "needs_professional_review",
                "reviewed_for_data_quality",
            ].index(selected_record.get("review_status", "not_reviewed")),
            key="reference_review_status",
            format_func=lambda value: value.replace("_", " ").title(),
        )
        reviewer_note = st.text_area(
            "Data-quality reviewer note (optional)",
            key="reference_reviewer_note",
            placeholder="For example: source URL and required fields checked.",
        )
        if st.button("Save Data-Quality Review", use_container_width=True):
            try:
                st.session_state.reference_dataset_records[selected_index] = (
                    set_data_quality_review_status(
                        selected_record,
                        review_status,
                        reviewer_note,
                    )
                )
                st.success("Administrative review status saved.")
                st.rerun()
            except Exception as error:
                st.error(f"Could not save review status: {error}")

        st.subheader("5. Export Imported Records")
        export_json = json.dumps(records, ensure_ascii=False, indent=2).encode("utf-8")
        st.download_button(
            "Download imported records (JSON)",
            data=export_json,
            file_name="MediAssist_Reference_Records.json",
            mime="application/json",
            use_container_width=True,
        )
    else:
        st.info("No reference records have been imported in this session yet.")

    if st.session_state.reference_import_log:
        st.divider()
        st.subheader("Import History")
        st.dataframe(
            st.session_state.reference_import_log,
            use_container_width=True,
            hide_index=True,
        )

    st.divider()
    st.warning(
        "Imported data remains in the current Streamlit session and may be lost "
        "when the session resets. No clinical matching, interaction assessment, "
        "severity classification, clinical explanation, generic recommendation "
        "or price comparison is performed. Dataset categories are administrative labels only; "
        "source-provided labels and values are displayed without clinical interpretation."
    )


elif page == "Medicine Catalogue":

    st.header("Medicine Catalogue Management")
    st.caption(
        "Import, search and audit source-provided medicine identity records. "
        "Brand names, compositions, strengths and forms are displayed as supplied."
    )
    st.info(
        "This is an administrative catalogue only. It does not verify clinical "
        "equivalence, identify a suitable substitute, recommend medicines or "
        "provide patient-specific advice. A data-quality review is not clinical approval."
    )

    st.subheader("1. Import a medicine catalogue")
    col_source, col_url = st.columns(2)
    with col_source:
        medicine_source = st.text_input(
            "Source name", value="Other", key="medicine_catalogue_source"
        )
    with col_url:
        medicine_source_url = st.text_input(
            "Source URL (optional)", key="medicine_catalogue_source_url",
            placeholder="https://example.org/catalogue"
        )
    medicine_file = st.file_uploader(
        "Upload medicine catalogue (CSV or JSON)",
        type=["csv", "json"], key="medicine_catalogue_upload",
        help="Maximum 5 MB. Include source-provided product identity fields only."
    )
    with st.expander("Expected fields"):
        st.markdown(
            "`product_code`, `product_name`, `brand_name`, `generic_name` or "
            "`active_ingredient`, `strength`, `dosage_form`, `manufacturer`, "
            "`pack_size`, `source_url`, `source_updated_at`. A product name is required."
        )
        st.caption("Field names are mapped from common alternatives such as medicine_name, composition, form and marketer.")

    if st.button(
        "Import and Validate Medicine Records", type="primary",
        use_container_width=True,
        disabled=(medicine_file is None or not medicine_source.strip()),
    ):
        try:
            imported = parse_medicine_catalogue_bytes(
                medicine_file.getvalue(), medicine_file.name,
                source_name=medicine_source.strip(),
                source_url=medicine_source_url.strip() or None,
            )
            unique, duplicate_count = deduplicate_medicine_records(imported)
            existing = st.session_state.medicine_catalogue_records
            conflicts = find_medicine_duplicate_conflicts(existing + imported)
            known = {item["record_key"] for item in st.session_state.medicine_catalogue_conflicts}
            st.session_state.medicine_catalogue_conflicts.extend(
                item for item in conflicts if item["record_key"] not in known
            )
            existing_keys = {item["record_key"] for item in existing}
            new_records = [item for item in unique if item["record_key"] not in existing_keys]
            st.session_state.medicine_catalogue_records = existing + new_records
            already_imported = len(unique) - len(new_records)
            st.session_state.medicine_catalogue_import_history.append({
                "filename": medicine_file.name,
                "source": medicine_source.strip(),
                "parsed": len(imported),
                "duplicates_in_file": duplicate_count,
                "already_imported": already_imported,
                "added": len(new_records),
                "imported_at": datetime.now().isoformat(),
            })
            st.success(f"Imported {len(new_records)} new medicine record(s).")
            st.caption(f"Duplicates in file: {duplicate_count} | Previously imported: {already_imported}")
            if conflicts:
                st.warning(f"{len(conflicts)} duplicate identity conflict(s) need administrative review.")
        except Exception as error:
            st.error(f"Medicine catalogue import failed: {error}")

    st.divider()
    medicine_records = st.session_state.medicine_catalogue_records

    if medicine_records:
        quality = build_medicine_catalogue_quality_report(medicine_records)

        m1, m2, m3 = st.columns(3)
        m1.metric("Total records", quality["total_records"])
        m2.metric("Complete records", quality["complete_records"])
        m3.metric("Incomplete records", quality["incomplete_records"])

        st.subheader("2. Search catalogue records")

        search_text = st.text_input(
            "Search product, brand, composition, strength, code or manufacturer",
            key="medicine_catalogue_search"
        ).strip().casefold()

        source_options = sorted({
            item.get("source_name") or "Unknown"
            for item in medicine_records
        })

        source_filter = st.selectbox(
            "Filter by source",
            ["All sources"] + source_options,
            key="medicine_catalogue_source_filter"
        )

        filtered = search_medicine_records(
            medicine_records,
            query=search_text,
            source_filter=source_filter,
        )

        st.caption(f"{len(filtered)} matching record(s) out of {len(medicine_records)}.")
        st.dataframe([
            {
                "Product code": item.get("product_code"),
                "Product / brand name": item.get("product_name"),
                "Source-provided composition": item.get("generic_name"),
                "Strength": item.get("strength"),
                "Dosage form": item.get("dosage_form"),
                "Manufacturer": item.get("manufacturer"),
                "Pack size": item.get("pack_size"),
                "Source": item.get("source_name"),
                "Review status": item.get("review_status"),
            } for item in filtered
        ], use_container_width=True, hide_index=True)

        st.subheader("3. Record details and administrative review")
        if filtered:
            labels = [
                f"{item.get('product_name') or 'Unnamed'} — {item.get('product_code') or 'No code'} — {item['record_key']}"
                for item in filtered
            ]
            selected_label = st.selectbox("Select a record", labels, key="medicine_catalogue_detail")
            selected = filtered[labels.index(selected_label)]
            selected_index = next(i for i, item in enumerate(medicine_records) if item["record_key"] == selected["record_key"])
            st.json({
                "product_code": selected.get("product_code"),
                "product_name": selected.get("product_name"),
                "brand_name": selected.get("brand_name"),
                "source_provided_composition": selected.get("generic_name"),
                "strength": selected.get("strength"),
                "dosage_form": selected.get("dosage_form"),
                "manufacturer": selected.get("manufacturer"),
                "pack_size": selected.get("pack_size"),
            })
            st.write("**Source and provenance**")
            st.json({
                "source_name": selected.get("source_name"),
                "source_url": selected.get("source_url"),
                "dataset_name": selected.get("dataset_name"),
                "source_updated_at": selected.get("source_updated_at"),
                "source_timestamp_valid": selected.get("source_timestamp_valid"),
                "imported_at": selected.get("imported_at"),
                "original_record": selected.get("original_record"),
            })
            review_status = st.selectbox(
                "Administrative review status",
                ["not_reviewed", "reviewed_for_data_quality", "needs_correction"],
                index=["not_reviewed", "reviewed_for_data_quality", "needs_correction"].index(selected.get("review_status", "not_reviewed")),
                key="medicine_catalogue_review_status",
            )
            review_note = st.text_area("Review note", key="medicine_catalogue_review_note")
            if st.button("Save catalogue data-quality review", use_container_width=True):
                st.session_state.medicine_catalogue_records[selected_index] = update_medicine_review_status(selected, review_status, review_note)
                st.success("Administrative review status saved.")
                st.rerun()
        else:
            st.info("No records match the current search and source filter.")

        st.subheader("4. Data-quality report")
        st.json(quality)
        if st.session_state.medicine_catalogue_conflicts:
            st.subheader("5. Duplicate identity conflicts")
            st.warning("Same-identity records contain different source payloads. Review them before relying on the catalogue fields.")
            st.dataframe(st.session_state.medicine_catalogue_conflicts, use_container_width=True, hide_index=True)

        st.subheader("6. Export")
        st.download_button(
            "Download medicine catalogue (JSON)",
            data=export_medicine_catalogue_json(medicine_records),
            file_name="MediAssist_Medicine_Catalogue.json",
            mime="application/json", use_container_width=True,
        )
        st.download_button(
            "Download catalogue quality report (JSON)",
            data=json.dumps(quality, ensure_ascii=False, indent=2).encode("utf-8"),
            file_name="MediAssist_Medicine_Catalogue_Quality.json",
            mime="application/json", use_container_width=True,
        )
    else:
        st.info("No medicine catalogue records imported yet. Upload a CSV or JSON file to begin.")

    if st.session_state.medicine_catalogue_import_history:
        st.subheader("7. Import history")
        st.dataframe(st.session_state.medicine_catalogue_import_history, use_container_width=True, hide_index=True)

    st.warning(
        "Records and review statuses are held in the current Streamlit session and may be lost when it resets. "
        "Composition, strength and dosage-form fields are source-provided values only. "
        "This catalogue does not establish medicine equivalence or recommend substitutions."
    )

elif page == "AI Assistant":

    st.header("💬 MediAssist AI Assistant")
    st.caption(
        "General prescription terminology and formatting help. "
        "This assistant does not interpret an individual prescription or make treatment decisions."
    )

    with st.expander("What can I ask?", expanded=True):
        st.markdown("""
        - What does **mg** mean?
        - What is the difference between **mg** and **mL**?
        - What does **PRN** commonly stand for?
        - Explain the general meaning of **tablet**, **capsule** or **syrup**.
        """)

    st.warning(
        "Do not enter names, dates of birth, phone numbers, addresses, prescription photos, "
        "or other identifying patient information. For personal medication questions, "
        "contact a qualified healthcare professional."
    )

    for message in st.session_state.assistant_messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    prompt = st.chat_input("Ask about a general prescription term…")
    if prompt:
        st.session_state.assistant_messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):
            try:
                with st.spinner("Preparing a general explanation..."):
                    response = answer_general_question(prompt)
                st.markdown(response)
                st.session_state.assistant_messages.append(
                    {"role": "assistant", "content": response}
                )
            except Exception:
                safe_error = (
                    "I couldn't prepare an explanation just now. "
                    "Please try a general terminology question."
                )
                st.error(safe_error)
                st.session_state.assistant_messages.append(
                    {"role": "assistant", "content": safe_error}
                )

    if st.session_state.assistant_messages:
        if st.button("Clear conversation", use_container_width=False):
            st.session_state.assistant_messages = []
            st.rerun()


elif page == "PMBI Catalogue":

    st.header("PMBI Catalogue Data Management")

    st.caption(
        "Import, organize and validate source-provided "
        "PMBI catalogue records."
    )

    st.info(
        "This module stores published catalogue information "
        "for administrative review. It does not recommend "
        "medicine substitutions or make purchasing decisions."
    )

    st.subheader("1. Upload Catalogue")

    uploaded_file = st.file_uploader(
        "Upload PMBI catalogue",
        type=["csv", "json"],
        key="pmbi_catalogue_upload",
    )

    source_url = st.text_input(
        "Source URL",
        placeholder="Enter the URL of the catalogue source",
        key="pmbi_source_url",
    )

    if uploaded_file:

        st.write("Selected file:", uploaded_file.name)

        if st.button(
            "Import and Validate Catalogue",
            type="primary",
            use_container_width=True,
        ):

            try:

                imported_records = parse_catalogue_bytes(
                    uploaded_file.getvalue(),
                    uploaded_file.name,
                    source_name="PMBI",
                    source_url=source_url.strip() or None,
                )

                unique_records, duplicate_records = (
                    detect_duplicates(imported_records)
                )

                existing_records = (
                    st.session_state.pmbi_catalogue_records
                )

                existing_keys = {
                    item["record_key"]
                    for item in existing_records
                }

                new_records = [
                    item for item in unique_records
                    if item["record_key"] not in existing_keys
                ]

                already_imported = (
                    len(unique_records) - len(new_records)
                )

                st.session_state.pmbi_catalogue_records = (
                    existing_records + new_records
                )

                st.session_state.pmbi_import_history.append(
                    {
                        "filename": uploaded_file.name,
                        "imported_records": len(new_records),
                        "duplicates_in_file": len(duplicate_records),
                        "already_imported": already_imported,
                        "imported_at": datetime.now().isoformat(),
                    }
                )

                st.success(
                    f"{len(new_records)} new records imported."
                )

                st.info(
                    f"Duplicates in file: {len(duplicate_records)} | "
                    f"Previously imported: {already_imported}"
                )

            except Exception as error:

                st.error(
                    f"Catalogue import failed: {error}"
                )

    st.divider()

    records = st.session_state.pmbi_catalogue_records

    st.subheader("2. Catalogue Overview")

    if records:

        quality = build_catalogue_quality_report(records)

        col1, col2, col3 = st.columns(3)

        col1.metric(
            "Total Records",
            quality["total_records"],
        )

        col2.metric(
            "Complete Records",
            quality["complete_records"],
        )

        col3.metric(
            "Incomplete Records",
            quality["incomplete_records"],
        )

        st.subheader("3. Imported Catalogue Records")

        display_records = []

        for item in records:

            display_records.append(
                {
                    "Product Code": item.get("product_code"),
                    "Product Name": item.get("product_name"),
                    "Pack Size": item.get("pack_size"),
                    "Published Price": item.get("published_price"),
                    "Currency": item.get("currency"),
                    "Source": item.get("source_name"),
                    "Source Updated": item.get("source_updated_at"),
                    "Review Status": item.get("review_status"),
                }
            )

        st.dataframe(
            display_records,
            use_container_width=True,
            hide_index=True,
        )

        st.divider()

        st.subheader("4. Missing Field Analysis")

        missing_fields = quality.get("missing_fields", {})

        if missing_fields:

            st.dataframe(
                [
                    {
                        "Missing Field": field,
                        "Affected Records": count,
                    }
                    for field, count in missing_fields.items()
                ],
                use_container_width=True,
                hide_index=True,
            )

        else:

            st.success(
                "No missing fields detected in imported records."
            )

        st.divider()

        st.subheader("5. Administrative Data-Quality Review")

        record_labels = {
            (
                f"{item.get('product_name') or 'Unnamed'} "
                f"({item.get('product_code') or 'No code'})"
            ): index
            for index, item in enumerate(records)
        }

        selected_label = st.selectbox(
            "Select catalogue record",
            list(record_labels.keys()),
            key="pmbi_review_record",
        )

        selected_index = record_labels[selected_label]
        selected_record = records[selected_index]

        st.write("Original source record")
        st.json(selected_record.get("original_record", {}))

        st.write("Source information")

        st.json(
            {
                "source_name": selected_record.get("source_name"),
                "source_url": selected_record.get("source_url"),
                "dataset_name": selected_record.get("dataset_name"),
                "source_updated_at": selected_record.get("source_updated_at"),
                "imported_at": selected_record.get("imported_at"),
            }
        )

        review_status = st.selectbox(
            "Review status",
            [
                "not_reviewed",
                "reviewed_for_data_quality",
                "needs_correction",
            ],
            key="pmbi_review_status",
        )

        review_note = st.text_area(
            "Review note",
            key="pmbi_review_note",
        )

        if st.button(
            "Save Review Status",
            use_container_width=True,
        ):

            st.session_state.pmbi_catalogue_records[
                selected_index
            ] = update_review_status(
                selected_record,
                review_status,
                review_note,
            )

            st.success("Review status saved.")

            st.rerun()

        st.divider()

        st.subheader("6. Download Catalogue")

        catalogue_json = export_catalogue_json(records)

        st.download_button(
            "Download Catalogue JSON",
            data=catalogue_json,
            file_name="PMBI_Catalogue_Records.json",
            mime="application/json",
            use_container_width=True,
        )

        quality_json = json.dumps(
            quality,
            indent=2,
            ensure_ascii=False,
        ).encode("utf-8")

        st.download_button(
            "Download Data-Quality Report",
            data=quality_json,
            file_name="PMBI_Data_Quality_Report.json",
            mime="application/json",
            use_container_width=True,
        )

    else:

        st.info(
            "No PMBI catalogue records imported yet. "
            "Upload a CSV or JSON file to begin."
        )

    if st.session_state.pmbi_import_history:

        st.divider()

        st.subheader("7. Import History")

        st.dataframe(
            st.session_state.pmbi_import_history,
            use_container_width=True,
            hide_index=True,
        )

    st.warning(
        "Catalogue records and review statuses are held in the "
        "current Streamlit session. Data-quality review does not "
        "establish clinical accuracy or medicine equivalence."
    )


elif page == "About":

    st.header("About MediAssist AI")

    st.markdown(
        """
        MediAssist AI is a prescription understanding and
        organization prototype.

        It combines document OCR, structured extraction,
        manual review and PDF report generation to organize
        information found in prescription documents.
        """
    )

    st.divider()

    st.subheader("Technology Stack")

    tech_col1, tech_col2 = st.columns(2)

    with tech_col1:

        st.markdown(
            """
            - Python
            - Streamlit
            - Tesseract OCR
            - Pydantic
            - Pytest
            """
        )

    with tech_col2:

        st.markdown(
            """
            - pypdf
            - pypdfium2
            - Pillow
            - ReportLab
            - Modular agent architecture
            """
        )

    st.divider()

    st.subheader("Safety and Limitations")

    st.warning(
        """
        This application does not diagnose, prescribe,
        independently validate drug combinations, rank
        clinical interaction severity or recommend
        generic substitutions.

        Extracted information is not a verified medication list.
        All medicine-related decisions must be reviewed by
        a qualified healthcare professional.
        """
    )

    st.subheader("Prototype Capabilities")

    st.markdown(
        """
        - Prescription image and PDF upload
        - OCR and document text extraction
        - Manual text correction
        - Structured medicine candidate extraction
        - Optional patient-profile context
        - Editable extracted fields
        - Missing-field validation
        - Downloadable PDF review reports
        - General prescription terminology assistance
        """
    )

    st.divider()

    st.caption(
        "MediAssist AI | Prescription Understanding and Organization"
    ) 