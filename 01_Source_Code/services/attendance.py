"""Attendance recognition workflow.

This service coordinates existing validation, vision, rules, and database modules.
It contains no SQL and does not reimplement facial recognition or attendance rules.
"""

import math
from datetime import datetime
from typing import Any, Dict, Optional

import db
import rules
import validation
import vision


def recognize(
    image_bytes: bytes,
    session_label: Optional[str] = "Default",
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Recognize one face and record Present/Late results.

    Unknown and Duplicate are returned to the caller but are never inserted into
    attendance, whose schema only permits Present and Late.
    """
    if not image_bytes:
        raise validation.ValidationError("The uploaded image is empty.")

    # 1. Decode, quality-check, and require exactly one face.
    rgb, face_location = validation.validate_image(image_bytes)

    # 2. Generate the current face encoding.
    current_encoding = vision.encode_face(rgb, face_location)

    # 3. Find the nearest stored encoding. This function does not apply threshold.
    known_encodings = db.load_all_encodings()
    matched_person_id, distance = vision.best_match(
        current_encoding,
        known_encodings,
    )

    scan_time = now or datetime.now()
    session = (session_label or "").strip() or None

    # 4. Retrieve the last scan only for this person and this session.
    previous_scan = (
        db.last_scan(matched_person_id, session)
        if matched_person_id is not None
        else None
    )

    # 5. Let rules.py decide Unknown / Duplicate / Present / Late.
    decision = rules.decide(
        person_id=matched_person_id,
        distance=distance,
        last_scan_iso=previous_scan,
        now=scan_time,
    )

    person = (
        db.get_person(decision.person_id)
        if decision.person_id is not None
        else None
    )

    recorded = decision.outcome in ("Present", "Late")
    if recorded and person is None:
        raise db.DatabaseError("The matched student record no longer exists.")

    scanned_at = scan_time.isoformat(timespec="seconds")

    # 6. Persist only valid, non-duplicate attendance outcomes.
    if recorded:
        db.add_attendance(
            person_id=decision.person_id,
            scanned_at=scanned_at,
            status=decision.outcome,
            distance=float(decision.distance),
            session_label=session,
        )

    safe_distance = (
        float(decision.distance)
        if math.isfinite(float(decision.distance))
        else None
    )

    messages = {
        "Present": f"{person['full_name']} marked Present.",
        "Late": f"{person['full_name']} marked Late.",
        "Duplicate": "This student's attendance was already recorded in this session.",
        "Unknown": "No enrolled student matched this face.",
    }

    return {
        "outcome": decision.outcome,
        "recorded": recorded,
        "person": person,
        "distance": safe_distance,
        "message": messages[decision.outcome],
        "scanned_at": scanned_at,
        "session_label": session,
        "previous_scan": (
            decision.previous_scan.isoformat(timespec="seconds")
            if decision.previous_scan is not None
            else None
        ),
    }
