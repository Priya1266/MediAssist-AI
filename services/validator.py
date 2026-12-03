
from models.medicine import MedicineRecord


def validate_record(record: MedicineRecord) -> MedicineRecord:
    """
    Flag missing or uncertain extracted fields.
    Never invent medicine information or dosage instructions.
    """

    notes = list(record.uncertainty_notes)

    if not record.strength:
        notes.append("Strength not confidently detected.")

    if not record.instructions:
        notes.append("Instructions not confidently detected.")

    if not record.brand_name:
        notes.append("Brand name requires manual confirmation.")

    if not record.active_ingredient:
        notes.append(
            "Active ingredient requires authoritative verification."
        )

    if record.instructions and not record.dose_quantity:
        notes.append(
            "Dose quantity was not explicitly identified."
        )

    if record.instructions and not record.frequency:
        notes.append(
            "Frequency was not explicitly identified."
        )

    # Duration and food instructions are optional.
    # Their absence does not mean the prescription is incorrect.

    return record.model_copy(
        update={
            "verification_status": "needs_review",
            "uncertainty_notes": list(dict.fromkeys(notes))
        }
    )
