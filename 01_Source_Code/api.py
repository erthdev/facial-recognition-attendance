"""FaceTrack HTTP API.

Run from the project root:
    python -m uvicorn api:app --app-dir 01_Source_Code --reload

The API is an adapter: it calls the existing services/backend modules and does
not contain SQL, facial-recognition algorithms, or attendance decision rules.
"""

from datetime import date
from pathlib import Path
from typing import List, Optional, Literal

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import config
import db
import validation
import vision
from services import attendance, enrollment, reporting


app = FastAPI(
    title="FaceTrack Attendance API",
    version="1.0.0",
    description="HTTP interface for the existing FaceTrack Python backend.",
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)


# ---------- Request models ----------

class StudentCreateRequest(BaseModel):
    student_id: str = Field(min_length=1, max_length=20)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    section: Optional[str] = Field(default=None, max_length=100)
    consent_given: bool


# ---------- Consistent error responses ----------

def _error_response(status_code: int, detail: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"detail": detail},
    )


@app.exception_handler(db.DuplicateStudentError)
async def duplicate_student_handler(request, exc):
    return _error_response(409, str(exc))

@app.exception_handler(db.PersonNotFoundError)
async def person_not_found_handler(request, exc):
    return _error_response(404, str(exc))

@app.exception_handler(enrollment.StudentNotFoundError)
async def student_not_found_handler(request, exc):
    return _error_response(404, str(exc))


@app.exception_handler(validation.ValidationError)
async def validation_error_handler(request, exc):
    return _error_response(422, str(exc))


@app.exception_handler(vision.VisionUnavailableError)
async def vision_unavailable_handler(request, exc):
    return _error_response(503, str(exc))


@app.exception_handler(db.DatabaseError)
async def database_error_handler(request, exc):
    return _error_response(503, str(exc))


@app.exception_handler(ValueError)
async def value_error_handler(request, exc):
    return _error_response(422, str(exc))


# ---------- Health ----------

@app.get("/api/health", tags=["system"])
def health_check():
    """Check API process and SQLite availability without exposing DB details."""
    db.health_check()
    return {
        "status": "ok",
        "service": "facetrack-api",
        "database": "ok",
    }


# ---------- Dashboard ----------

@app.get("/api/dashboard", tags=["dashboard"])
def get_dashboard():
    return reporting.get_dashboard()
@app.get("/api/dashboard/attendance-overview", tags=["dashboard"])
def get_dashboard_attendance_overview(
    start_date: date,
    end_date: date
):
    if start_date > end_date:
        raise HTTPException(
            status_code=422,
            detail="Start date cannot be later than end date."
        )

    return reporting.get_attendance_overview(
        start_date=start_date.isoformat(),
        end_date=end_date.isoformat()
    )


# ---------- Students / enrollment ----------

@app.get("/api/students", tags=["students"])
def get_students():
    return enrollment.list_students()


@app.post("/api/students", status_code=201, tags=["students"])
def create_student(payload: StudentCreateRequest):
    return enrollment.create_student(
        student_id=payload.student_id,
        first_name=payload.first_name,
        last_name=payload.last_name,
        section=payload.section,
        consent_given=payload.consent_given,
    )


@app.get("/api/students/{person_id}/biometric-status", tags=["students"])
def get_biometric_status(person_id: int):
    return enrollment.get_biometric_status(person_id)


@app.post("/api/students/{person_id}/enroll-face", tags=["students"])
async def enroll_face(
    person_id: int,
    images: List[UploadFile] = File(..., description="Between MIN_SAMPLES and MAX_SAMPLES images."),
):
    # Read files at the HTTP boundary. The service receives ordinary bytes and
    # knows nothing about FastAPI's UploadFile implementation.
    image_bytes = []
    try:
        for image in images:
            raw = await image.read()
            image_bytes.append(raw)
    finally:
        for image in images:
            await image.close()

    return enrollment.enroll_face_samples(person_id, image_bytes)


@app.delete("/api/students/{person_id}", tags=["students"])
def delete_student(person_id: int):
    return enrollment.delete_student(person_id)


def _normalize_status(status: Optional[str]) -> Optional[str]:
    """Treat blank/All as no filter; accept only the schema's two statuses."""
    if status is None or status.strip().lower() in ("", "all", "any"):
        return None

    normalized = status.strip().title()
    if normalized not in ("Present", "Late"):
        raise HTTPException(
            status_code=422,
            detail="status must be Present, Late, or All.",
        )
    return normalized


# ---------- Attendance ----------

@app.post("/api/attendance/recognize", tags=["attendance"])
async def recognize_attendance(
    image: UploadFile = File(...),
    session_label: str = Form(default="Default"),
):
    try:
        image_bytes = await image.read()
    finally:
        await image.close()

    return attendance.recognize(
        image_bytes=image_bytes,
        session_label=session_label,
    )


@app.get("/api/attendance", tags=["attendance"])
def get_attendance(
    date_value: Optional[date] = Query(default=None, alias="date"),
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    section: Optional[str] = None,
    session: Optional[str] = None,
    status: Optional[str] = None,
):
    if start_date and end_date and start_date > end_date:
        raise HTTPException(
            status_code=422,
            detail="start_date cannot be later than end_date.",
        )

    return reporting.get_attendance_records(
        date_value=date_value.isoformat() if date_value else None,
        start_date=start_date.isoformat() if start_date else None,
        end_date=end_date.isoformat() if end_date else None,
        section=section,
        session=session,
        status=_normalize_status(status),
    )


# ---------- Reports ----------

@app.get("/api/reports", tags=["reports"])
def get_reports(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    status: Optional[str] = None,
    section: Optional[str] = None,
    session: Optional[str] = None,
    group_by: Literal["daily", "weekly", "monthly"] = "daily",
):
    if start_date and end_date and start_date > end_date:
        raise HTTPException(
            status_code=422,
            detail="start_date cannot be later than end_date.",
        )

    return reporting.get_report(
        start_date=start_date.isoformat() if start_date else None,
        end_date=end_date.isoformat() if end_date else None,
        status=_normalize_status(status),
        section=section,
        session=session,
        group_by=group_by,
    )


@app.get("/api/reports/absent", tags=["reports"])
def get_absent_students(
    date_value: Optional[date] = Query(default=None, alias="date"),
    section: Optional[str] = None,
    session: Optional[str] = None,
):
    return reporting.get_absent_students(
        date_value=date_value.isoformat() if date_value else None,
        section=section,
        session=session,
    )


@app.get("/api/reports/export", tags=["reports"])
def export_report(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    status: Optional[str] = None,
    section: Optional[str] = None,
    session: Optional[str] = None,
):
    if start_date and end_date and start_date > end_date:
        raise HTTPException(
            status_code=422,
            detail="start_date cannot be later than end_date.",
        )

    csv_bytes, filename = reporting.export_report_csv(
        start_date=start_date.isoformat() if start_date else None,
        end_date=end_date.isoformat() if end_date else None,
        status=_normalize_status(status),
        section=section,
        session=session,
    )

    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )


# ---------- Static frontend ----------

FRONTEND_DIR = Path(config.PROJECT_ROOT) / "03_Frontend"

if not FRONTEND_DIR.is_dir():
    raise RuntimeError(
        f"Frontend directory not found: {FRONTEND_DIR}"
    )

if not (FRONTEND_DIR / "index.html").is_file():
    raise RuntimeError(
        f"Frontend index.html not found: {FRONTEND_DIR / 'index.html'}"
    )

app.mount(
    "/",
    StaticFiles(
        directory=str(FRONTEND_DIR),
        html=True
    ),
    name="frontend"
)
