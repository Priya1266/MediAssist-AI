from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    KeepTogether,
)


def safe_text(value):
    """Return escaped text that is safe to place inside a ReportLab Paragraph."""
    if value is None:
        return "Not provided"

    if isinstance(value, (list, tuple)):
        value = "; ".join(str(item) for item in value if item is not None)

    value = str(value).strip()
    if not value:
        return "Not provided"

    return escape(value).replace("\n", "<br/>")


def _as_dict(value):
    """Accept dictionaries and Pydantic models."""
    if hasattr(value, "model_dump"):
        return value.model_dump(exclude_none=True)
    return value if isinstance(value, dict) else {}


def _field_row(label, value, label_style, value_style):
    return [
        Paragraph(f"<b>{safe_text(label)}</b>", label_style),
        Paragraph(safe_text(value), value_style),
    ]


def generate_report(report_data):
    """Generate a PDF review report from an extraction report dictionary/model."""
    report_data = _as_dict(report_data)

    buffer = BytesIO()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=15 * mm,
        leftMargin=15 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title="MediAssist AI - Prescription Review Report",
        author="MediAssist AI",
    )

    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=17,
        leading=22,
        alignment=TA_CENTER,
        textColor=colors.HexColor("#183B56"),
        spaceAfter=8,
    )

    section_style = ParagraphStyle(
        "SectionHeading",
        parent=styles["Heading2"],
        fontSize=12,
        leading=16,
        textColor=colors.HexColor("#183B56"),
        spaceBefore=8,
        spaceAfter=8,
    )

    normal_style = ParagraphStyle(
        "ReportNormal",
        parent=styles["Normal"],
        fontSize=9,
        leading=13,
        spaceAfter=5,
    )

    label_style = ParagraphStyle(
        "FieldLabel",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8,
        leading=11,
        textColor=colors.HexColor("#183B56"),
        spaceAfter=0,
    )

    value_style = ParagraphStyle(
        "FieldValue",
        parent=styles["Normal"],
        fontSize=8,
        leading=11,
        spaceAfter=0,
        splitLongWords=1,
    )

    status_style = ParagraphStyle(
        "StatusValue",
        parent=value_style,
        fontName="Helvetica-Bold",
        textColor=colors.HexColor("#9A6700"),
    )

    elements = []

    # Report title and summary
    elements.append(
        Paragraph("MediAssist AI - Prescription Review Report", title_style)
    )
    elements.append(Spacer(1, 8))
    elements.append(
        Paragraph(
            "Automated extraction report. This is not a medical diagnosis "
            "or a verified medication list.",
            normal_style,
        )
    )
    elements.append(Spacer(1, 10))

    # Document information
    document_filename = report_data.get("document_filename")
    extraction_method = report_data.get("extraction_method")
    document_warning = report_data.get("document_warning")

    if document_filename or extraction_method or document_warning:
        elements.append(Paragraph("Document Information", section_style))

        info_rows = []
        if document_filename:
            info_rows.append(
                _field_row("Document", document_filename, label_style, value_style)
            )
        if extraction_method:
            info_rows.append(
                _field_row(
                    "Extraction method",
                    extraction_method,
                    label_style,
                    value_style,
                )
            )
        if document_warning:
            info_rows.append(
                _field_row(
                    "Extraction warning",
                    document_warning,
                    label_style,
                    value_style,
                )
            )

        info_table = Table(info_rows, colWidths=[42 * mm, 123 * mm], hAlign="LEFT")
        info_table.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D0D7DE")),
                    ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F2F6FA")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        elements.append(info_table)
        elements.append(Spacer(1, 8))

    # Optional user-provided patient profile
    patient_profile = _as_dict(report_data.get("patient_profile"))
    if patient_profile:
        elements.append(
            Paragraph("User-Provided Patient Profile", section_style)
        )

        profile_rows = []
        for field, value in patient_profile.items():
            if value is not None and str(value).strip():
                profile_rows.append(
                    _field_row(
                        field.replace("_", " ").title(),
                        value,
                        label_style,
                        value_style,
                    )
                )

        if profile_rows:
            profile_table = Table(
                profile_rows,
                colWidths=[55 * mm, 110 * mm],
                hAlign="LEFT",
            )
            profile_table.setStyle(
                TableStyle(
                    [
                        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D0D7DE")),
                        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F2F6FA")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 6),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                        ("TOPPADDING", (0, 0), (-1, -1), 6),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                    ]
                )
            )
            elements.append(profile_table)
            elements.append(Spacer(1, 6))

        elements.append(
            Paragraph(
                "<b>Note:</b> This profile is user-provided context only. "
                "No clinical assessment or treatment recommendation was performed.",
                normal_style,
            )
        )

    # Medicine candidate details
    elements.append(Paragraph("Extracted Medicine Candidates", section_style))

    medicines = report_data.get("medicines") or []

    if not medicines:
        elements.append(
            Paragraph("No medicine candidates detected.", normal_style)
        )
    else:
        elements.append(
            Paragraph(
                "Review each entry against the original prescription. "
                "Blank fields mean the information was not available in the "
                "extracted report; do not infer missing details.",
                normal_style,
            )
        )

        for index, medicine in enumerate(medicines, start=1):
            medicine = _as_dict(medicine)

            ingredients = medicine.get("active_ingredients")
            if not ingredients:
                single_ingredient = medicine.get("active_ingredient")
                ingredients = [single_ingredient] if single_ingredient else []

            status = medicine.get("verification_status") or "needs_review"

            rows = [
                _field_row(
                    "Medicine / brand name",
                    medicine.get("brand_name"),
                    label_style,
                    value_style,
                ),
                _field_row(
                    "Active ingredient(s)",
                    ingredients,
                    label_style,
                    value_style,
                ),
                _field_row(
                    "Ingredient source",
                    medicine.get("ingredient_source"),
                    label_style,
                    value_style,
                ),
                _field_row(
                    "Strength",
                    medicine.get("strength"),
                    label_style,
                    value_style,
                ),
                _field_row(
                    "Dosage form",
                    medicine.get("dosage_form"),
                    label_style,
                    value_style,
                ),
                _field_row(
                    "Dose quantity",
                    medicine.get("dose_quantity"),
                    label_style,
                    value_style,
                ),
                _field_row(
                    "Frequency",
                    medicine.get("frequency"),
                    label_style,
                    value_style,
                ),
                _field_row(
                    "Duration",
                    medicine.get("duration"),
                    label_style,
                    value_style,
                ),
                _field_row(
                    "Food instruction",
                    medicine.get("food_instruction"),
                    label_style,
                    value_style,
                ),
                _field_row(
                    "Original instructions",
                    medicine.get("instructions"),
                    label_style,
                    value_style,
                ),
                _field_row(
                    "Original source text",
                    medicine.get("source_text"),
                    label_style,
                    value_style,
                ),
                [
                    Paragraph("<b>Review status</b>", label_style),
                    Paragraph(safe_text(status), status_style),
                ],
            ]

            candidate_table = Table(
                rows,
                colWidths=[43 * mm, 122 * mm],
                hAlign="LEFT",
            )
            candidate_table.setStyle(
                TableStyle(
                    [
                        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D0D7DE")),
                        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F2F6FA")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 6),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                        ("TOPPADDING", (0, 0), (-1, -1), 5),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                    ]
                )
            )

            block = [
                Paragraph(f"Candidate {index}", section_style),
                candidate_table,
            ]

            uncertainty_notes = medicine.get("uncertainty_notes") or []
            if uncertainty_notes:
                note_text = "<br/>".join(
                    f"• {safe_text(note)}" for note in uncertainty_notes
                )
                block.extend(
                    [
                        Spacer(1, 4),
                        Paragraph(
                            f"<b>Uncertainty notes:</b><br/>{note_text}",
                            normal_style,
                        ),
                    ]
                )

            elements.append(KeepTogether(block))
            elements.append(Spacer(1, 10))

    # Report-level disclaimer
    disclaimer = report_data.get("disclaimer")
    if disclaimer:
        elements.append(Paragraph("Extraction Disclaimer", section_style))
        elements.append(Paragraph(safe_text(disclaimer), normal_style))

    elements.append(Spacer(1, 8))
    elements.append(
        Paragraph(
            "<b>Important safety notice:</b> Verify every extracted field "
            "against the original prescription. OCR output and manual edits "
            "do not establish clinical accuracy. Consult a qualified "
            "doctor or pharmacist for medicine-related decisions.",
            normal_style,
        )
    )
    elements.append(
        Paragraph(
            "This report organizes text only. It does not assess medicine "
            "interactions, determine clinical severity, recommend dosages, "
            "or suggest medicine substitutions.",
            normal_style,
        )
    )

    doc.build(elements)
    buffer.seek(0)
    return buffer.getvalue()


def generate_food_instruction_slip(report_data):
    """
    Generate a separate PDF containing only explicit food instructions
    present in the reviewed extraction report. No interaction is inferred.
    """
    report_data = _as_dict(report_data)
    medicines = report_data.get("medicines") or []

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=15 * mm,
        leftMargin=15 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title="MediAssist AI - Food Instruction Review Slip",
        author="MediAssist AI",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "FoodSlipTitle",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=17,
        leading=22,
        alignment=TA_CENTER,
        textColor=colors.HexColor("#183B56"),
        spaceAfter=10,
    )
    heading_style = ParagraphStyle(
        "FoodSlipHeading",
        parent=styles["Heading2"],
        fontSize=11,
        leading=14,
        textColor=colors.HexColor("#183B56"),
        spaceBefore=8,
        spaceAfter=6,
    )
    body_style = ParagraphStyle(
        "FoodSlipBody",
        parent=styles["Normal"],
        fontSize=9,
        leading=13,
        spaceAfter=6,
    )
    label_style = ParagraphStyle(
        "FoodSlipLabel",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8,
        leading=11,
        textColor=colors.HexColor("#183B56"),
    )
    value_style = ParagraphStyle(
        "FoodSlipValue",
        parent=styles["Normal"],
        fontSize=8,
        leading=11,
        splitLongWords=1,
    )

    elements = [
        Paragraph("MediAssist AI - Food Instruction Review Slip", title_style),
        Paragraph(
            "A transcription of food-related instructions found in the "
            "prescription or entered during manual review.",
            body_style,
        ),
        Spacer(1, 8),
    ]

    explicit_items = []
    for index, medicine in enumerate(medicines, start=1):
        medicine = _as_dict(medicine)
        instruction = str(medicine.get("food_instruction") or "").strip()
        if instruction:
            explicit_items.append((index, medicine, instruction))

    if not explicit_items:
        elements.append(
            Paragraph(
                "No explicit food instruction was available in the reviewed "
                "medicine records.",
                body_style,
            )
        )
    else:
        for index, medicine, instruction in explicit_items:
            name = medicine.get("brand_name") or f"Medicine candidate {index}"
            source_text = medicine.get("source_text")
            rows = [
                [
                    Paragraph("<b>Medicine candidate</b>", label_style),
                    Paragraph(safe_text(name), value_style),
                ],
                [
                    Paragraph("<b>Extracted food instruction</b>", label_style),
                    Paragraph(safe_text(instruction), value_style),
                ],
                [
                    Paragraph("<b>Original source text</b>", label_style),
                    Paragraph(safe_text(source_text), value_style),
                ],
                [
                    Paragraph("<b>Review status</b>", label_style),
                    Paragraph("Needs review", value_style),
                ],
            ]
            table = Table(rows, colWidths=[48 * mm, 117 * mm], hAlign="LEFT")
            table.setStyle(
                TableStyle(
                    [
                        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D0D7DE")),
                        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F2F6FA")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 6),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                        ("TOPPADDING", (0, 0), (-1, -1), 6),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                    ]
                )
            )
            elements.extend(
                [
                    Paragraph(f"Entry {index}", heading_style),
                    table,
                    Spacer(1, 10),
                ]
            )

    elements.extend(
        [
            Spacer(1, 10),
            Paragraph(
                "<b>Important:</b> This slip only reproduces text explicitly "
                "recorded in the prescription or entered during review. "
                "It does not identify food-drug interactions, decide whether "
                "an instruction is medically appropriate, or provide dietary "
                "or medication advice. Confirm unclear instructions with a "
                "qualified doctor or pharmacist.",
                body_style,
            ),
            Paragraph(
                "All entries remain unverified until checked against the "
                "original prescription.",
                body_style,
            ),
        ]
    )

    doc.build(elements)
    buffer.seek(0)
    return buffer.getvalue()


if __name__ == "__main__":
    # Minimal local smoke test: python services/report_generator.py
    sample = {
        "medicines": [
            {
                "brand_name": "Sample medicine",
                "active_ingredients": ["Example ingredient"],
                "strength": "500 mg",
                "dosage_form": "Tablet",
                "dose_quantity": "1 tablet",
                "frequency": "As written on sample prescription",
                "duration": "Not specified",
                "food_instruction": None,
                "instructions": "Sample text only",
                "source_text": "Sample medicine 500 mg tablet",
                "verification_status": "needs_review",
            }
        ],
        "disclaimer": (
            "Automated extraction is not a verified medication list. "
            "Compare all fields with the original prescription."
        ),
    }
    pdf = generate_report(sample)
    with open("sample_review_report.pdf", "wb") as output:
        output.write(pdf)
    print("Created sample_review_report.pdf")
