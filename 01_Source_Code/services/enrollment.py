"""Enrollment workflows built on the existing validation, vision, and database layers.

The browser's current workflow creates a student first and uploads face samples second.
A student with zero saved encodings is therefore a valid, pending enrollment.
"""

from typing import Any, Dict, List, Sequence

import config
import db
import validation
import vision


class StudentNotFoundError(LookupError):
    """Raised when an enrollment operation references a missing student."""


def _student_dict(row: Dict[str, Any]) -> Dict[str, Any]:
    """Translate database naming into the fields expected by the frontend."""
    samples = int(row.get("samples", 0) or 0)
    student_no = row.get("student_no")

    return {
        "person_id": int(row["person_id"]),
        "student_id": student_no,       # Frontend alias for student_no
        "student_no": student_no,
        "full_name": row.get("full_name"),
        "section": row.get("section"),
        "created_at": row.get("created_at"),
        "samples": samples,
        "biometric_enrolled": samples >= config.MIN_SAMPLES,
    }


def list_students() -> List[Dict[str, Any]]:
    """Return students in the shape used by the frontend."""
    frame = db.list_persons()
    if frame.empty:
        return []

    records = frame.to_dict(orient="records")
    return [_student_dict(record) for record in records]


def create_student(
    student_id: str,
    first_name: str,
    last_name: str,
    section: str | None,
    consent_given: bool,
) -> Dict[str, Any]:
    """Create a pending student record; facial samples are uploaded separately."""
    student_no = (student_id or "").strip()
    first = (first_name or "").strip()
    last = (last_name or "").strip()
    full_name = " ".join(part for part in (first, last) if part)

    errors = validation.validate_enrollment_form(
        student_no=student_no,
        full_name=full_name,
        consent=consent_given,
    )
    if errors:
        raise ValueError(" ".join(errors))

    # The existing db.add_person() owns the SQL and consent timestamp.
    # An empty encoding list intentionally creates a pending enrollment.
    person_id = db.add_person(
        student_no=student_no,
        full_name=full_name,
        section=(section or "").strip() or None,
        consent=consent_given,
        encodings=[],
    )

    person = db.get_person(person_id)
    if person is None:
        raise db.DatabaseError("Student was created but could not be retrieved.")

    return {
        **person,
        "student_id": person["student_no"],
        "samples": 0,
        "biometric_enrolled": False,
    }


def get_biometric_status(person_id: int) -> Dict[str, Any]:
    """Return the saved facial-sample count and whether enrollment is complete."""
    person = db.get_person(person_id)
    if person is None:
        raise StudentNotFoundError(f"Student {person_id} was not found.")

    samples = db.count_face_encodings(person_id)
    return {
        "person_id": person_id,
        "samples": samples,
        "minimum_samples": config.MIN_SAMPLES,
        "maximum_samples": config.MAX_SAMPLES,
        "biometric_enrolled": samples >= config.MIN_SAMPLES,
    }


def enroll_face_samples(person_id: int, image_files: Sequence[bytes]) -> Dict[str, Any]:
    """Validate and encode each image, then replace the student's samples atomically."""
    person = db.get_person(person_id)
    if person is None:
        raise StudentNotFoundError(f"Student {person_id} was not found.")

    sample_count = len(image_files)
    if not config.MIN_SAMPLES <= sample_count <= config.MAX_SAMPLES:
        raise ValueError(
            f"Submit between {config.MIN_SAMPLES} and {config.MAX_SAMPLES} face samples."
        )

    encodings = []
    for index, raw_image in enumerate(image_files, start=1):
        if not raw_image:
            raise validation.ValidationError(f"Face sample {index} is empty.")

        # Reuse the same image checks used by the existing backend.
        rgb, face_location = validation.validate_image(raw_image)
        encoding = vision.encode_face(rgb, face_location)
        encodings.append(encoding)

    # All images are processed before touching the stored samples. The DB helper
    # replaces all encodings in one transaction, so a failed write does not leave
    # a half-updated biometric enrollment.
    db.replace_face_encodings(person_id, encodings)

    return {
        "person_id": person_id,
        "samples": len(encodings),
        "biometric_enrolled": True,
        "message": "Facial enrollment completed successfully.",
    }


def delete_student(person_id: int) -> Dict[str, Any]:
    """Delete the student and related records through the existing DB layer."""
    if db.get_person(person_id) is None:
        raise StudentNotFoundError(f"Student {person_id} was not found.")

    db.delete_person(person_id)
    return {"person_id": person_id, "deleted": True}
