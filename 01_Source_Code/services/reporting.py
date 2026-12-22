"""Reporting services that reuse db.py and reports.py.

The service adapts DataFrames into JSON-friendly structures for the browser.
"""

from datetime import date
from typing import Any, Dict, List, Optional

import pandas as pd

import db
import reports


def _load_attendance(
    date_value: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    section: Optional[str] = None,
    session: Optional[str] = None,
    status: Optional[str] = None,
) -> pd.DataFrame:
    """Load records through the database/reporting layer, then apply API filters."""
    # For a single-day lookup, reuse reports.py's reporting entry point.
    if date_value and not start_date and not end_date:
        frame = reports.get_attendance(
            date=date_value,
            section=section,
            session=session,
        )
    else:
        frame = db.fetch_attendance(
            date=None,
            section=section,
            session=session,
        )

    if frame.empty:
        return frame

    scanned_dates = pd.to_datetime(
        frame["scanned_at"],
        errors="coerce",
    ).dt.strftime("%Y-%m-%d")

    if date_value:
        frame = frame.loc[scanned_dates == date_value].copy()
        scanned_dates = scanned_dates.loc[frame.index]

    if start_date:
        frame = frame.loc[scanned_dates >= start_date].copy()
        scanned_dates = scanned_dates.loc[frame.index]

    if end_date:
        frame = frame.loc[scanned_dates <= end_date].copy()

    if status:
        frame = frame.loc[frame["status"] == status].copy()

    return frame.sort_values("scanned_at").reset_index(drop=True)


def _json_records(frame: pd.DataFrame) -> List[Dict[str, Any]]:
    """Convert a DataFrame to records while replacing NaN/NaT with JSON null."""
    if frame.empty:
        return []

    safe = frame.astype(object).where(pd.notna(frame), None)
    return safe.to_dict(orient="records")


def get_attendance_records(
    date_value: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    section: Optional[str] = None,
    session: Optional[str] = None,
    status: Optional[str] = None,
) -> List[Dict[str, Any]]:
    frame = _load_attendance(
        date_value=date_value,
        start_date=start_date,
        end_date=end_date,
        section=section,
        session=session,
        status=status,
    )
    return _json_records(frame.sort_values("scanned_at", ascending=False).reset_index(drop=True))


def get_dashboard(date_value: Optional[str] = None) -> Dict[str, int]:
    """Return the exact statistic names expected by dashboard.js."""
    selected_date = date_value or date.today().isoformat()
    persons = db.list_persons()
    attendance = reports.get_attendance(date=selected_date)

    # Reuse the established summary logic for present/late/absent counts.
    summary = reports.summary(attendance, persons)

    return {
        "total_students": int(summary["Enrolled"]),
        "present_today": int(summary["Present"]),
        "late_today": int(summary["Late"]),
        "absent_today": int(summary["Absent"]),
    }


def _build_trend(frame: pd.DataFrame, group_by: str) -> List[Dict[str, Any]]:
    """Build daily, weekly, or monthly chart points for reports.js."""
    if frame.empty:
        return []

    # Use reports.py's daily aggregation for daily charts.
    if group_by == "daily":
        daily = reports.daily_counts(frame)
        trend = []
        for day, row in daily.iterrows():
            present = int(row.get("Present", 0))
            late = int(row.get("Late", 0))
            trend.append({
                "label": pd.Timestamp(day).strftime("%b %d"),
                "total": present + late,
                "present": present,
                "late": late,
            })
        return trend

    dates = pd.to_datetime(frame["scanned_at"], errors="coerce")
    valid = frame.loc[dates.notna()].copy()
    if valid.empty:
        return []

    parsed_dates = pd.to_datetime(valid["scanned_at"], errors="coerce")

    if group_by == "weekly":
        buckets = parsed_dates.dt.to_period("W-SUN")
    else:  # monthly
        buckets = parsed_dates.dt.to_period("M")

    valid = valid.assign(_bucket=buckets)
    trend = []

    for bucket, group in valid.groupby("_bucket", sort=True):
        present = int((group["status"] == "Present").sum())
        late = int((group["status"] == "Late").sum())

        if group_by == "weekly":
            label = (
                f"{bucket.start_time.strftime('%b %d')}–"
                f"{bucket.end_time.strftime('%b %d')}"
            )
        else:
            label = bucket.start_time.strftime("%b %Y")

        trend.append({
            "label": label,
            "total": present + late,
            "present": present,
            "late": late,
        })

    return trend


def get_report(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    status: Optional[str] = None,
    section: Optional[str] = None,
    session: Optional[str] = None,
    group_by: str = "daily",
) -> Dict[str, Any]:
    """Return report records, summary cards, and chart trend."""
    frame = _load_attendance(
        start_date=start_date,
        end_date=end_date,
        section=section,
        session=session,
        status=status,
    )

    unique_students = (
        int(frame["person_id"].nunique())
        if not frame.empty and "person_id" in frame.columns
        else int(frame["student_no"].nunique()) if not frame.empty else 0
    )

    summary = {
        "total_check_ins": int(len(frame)),
        "present": int((frame["status"] == "Present").sum()) if not frame.empty else 0,
        "late": int((frame["status"] == "Late").sum()) if not frame.empty else 0,
        "unique_students": unique_students,
    }

    return {
        "records": _json_records(frame),
        "summary": summary,
        "trend": _build_trend(frame, group_by),
        "group_by": group_by,
    }


def get_absent_students(
    date_value: Optional[str] = None,
    section: Optional[str] = None,
    session: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return enrolled students without an attendance record in the chosen period."""
    selected_date = date_value or date.today().isoformat()
    attendance = _load_attendance(
        date_value=selected_date,
        section=section,
        session=session,
    )
    persons = db.list_persons()
    absent = reports.absent_list(attendance, persons, section=section)
    return _json_records(absent)


def export_report_csv(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    status: Optional[str] = None,
    section: Optional[str] = None,
    session: Optional[str] = None,
) -> tuple[bytes, str]:
    """Use reports.py's canonical CSV serializer and return bytes + filename."""
    frame = _load_attendance(
        start_date=start_date,
        end_date=end_date,
        section=section,
        session=session,
        status=status,
    )
    csv_bytes = reports.to_csv_bytes(frame)

    if start_date and end_date and start_date == end_date:
        filename = reports.csv_filename(start_date)
    elif start_date or end_date:
        filename = f"attendance_{start_date or 'all'}_to_{end_date or 'all'}.csv"
    else:
        filename = reports.csv_filename(date.today().isoformat())

    return csv_bytes, filename
