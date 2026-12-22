
"""
Database layer: this is the ONLY module that runs SQL.

Run from the project root:
    python 01_Source_Code/db.py init
    python 01_Source_Code/db.py reset
"""

import contextlib
import sqlite3
import sys
from datetime import datetime

import numpy as np
import pandas as pd

import config


log = config.get_logger("db")


# ============================================================
# CUSTOM EXCEPTIONS
# ============================================================

class DatabaseError(Exception):
    """Database missing, locked, or failing."""


class DuplicateStudentError(DatabaseError):
    """Student number already enrolled."""


class PersonNotFoundError(DatabaseError):
    """The requested student does not exist."""


# ============================================================
# DATABASE CONNECTION MANAGEMENT
# ============================================================

@contextlib.contextmanager
def connection(create: bool = False):
    """
    Manage a short-lived SQLite connection.

    Successful operations are committed.
    Failed operations are rolled back.
    Connections are always closed.
    """

    path = config.DB_PATH
    conn = None

    if not create and not path.is_file():
        log.error("Database file not found: %s", path)
        raise DatabaseError("Database file not found.")

    # Open and configure the connection.
    try:
        conn = sqlite3.connect(
            path,
            timeout=config.DB_TIMEOUT_SECONDS
        )

        # SQLite requires foreign-key enforcement on every connection.
        conn.execute("PRAGMA foreign_keys = ON")

    except sqlite3.Error as exc:
        if conn is not None:
            conn.close()

        log.exception("Cannot open or configure database: %s", exc)
        raise DatabaseError("Unable to open the database.") from exc

    # Execute database operations.
    try:
        yield conn
        conn.commit()

    except (sqlite3.Error, pd.errors.DatabaseError) as exc:
        conn.rollback()
        log.exception("Database operation failed: %s", exc)
        raise DatabaseError("Database operation failed.") from exc

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def init_db() -> None:
    """Create the database directory and initialize its schema."""

    config.DB_PATH.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    schema = config.SCHEMA_PATH.read_text(encoding="utf-8")

    with connection(create=True) as conn:
        conn.executescript(schema)

    log.info("Database initialized: %s", config.DB_PATH)


def health_check() -> None:
    """Raise DatabaseError if SQLite is unavailable."""

    with connection() as conn:
        conn.execute("SELECT 1").fetchone()


# ============================================================
# FACIAL ENCODING <-> BLOB CONVERSION
# ============================================================

def to_blob(encoding) -> bytes:
    """
    Convert a 128-dimensional float64 facial encoding into bytes.

    The expected BLOB size is defined in config.ENCODING_BYTES.
    """

    array = np.asarray(
        encoding,
        dtype=np.float64
    )

    itemsize = np.dtype(np.float64).itemsize

    if config.ENCODING_BYTES % itemsize != 0:
        raise RuntimeError(
            "ENCODING_BYTES must be divisible by the float64 item size."
        )

    expected_values = config.ENCODING_BYTES // itemsize

    if array.shape != (expected_values,):
        raise ValueError(
            f"Invalid encoding shape: expected ({expected_values},), "
            f"received {array.shape}."
        )

    if not np.isfinite(array).all():
        raise ValueError(
            "Facial encoding contains invalid numerical values."
        )

    return np.ascontiguousarray(array).tobytes()


def from_blob(blob: bytes) -> np.ndarray:
    """
    Convert a stored BLOB back into a NumPy facial encoding.

    Raises ValueError if the stored encoding is corrupted.
    """

    if blob is None or len(blob) != config.ENCODING_BYTES:
        raise ValueError(
            f"Corrupt encoding: expected {config.ENCODING_BYTES} bytes."
        )

    encoding = np.frombuffer(
        blob,
        dtype=np.float64
    )

    if not np.isfinite(encoding).all():
        raise ValueError(
            "Corrupt encoding: contains invalid numerical values."
        )

    return encoding.copy()


# ============================================================
# PERSON / STUDENT MANAGEMENT
# ============================================================

def student_exists(student_no: str) -> bool:
    """Check whether a student number is already registered."""

    with connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM persons WHERE student_no = ?",
            (student_no,)
        ).fetchone()

    return row is not None


def add_person(
    student_no,
    full_name,
    section,
    consent,
    encodings=()
) -> int:
    """
    Create a student record and optionally save facial encodings.

    Encodings may be empty to support the frontend's two-step
    enrollment process:

        1. Register student information.
        2. Upload facial samples separately.

    All provided encodings and the student record are committed
    in one transaction.
    """

    if not consent:
        raise ValueError("Consent is required to enroll.")

    student_no = (student_no or "").strip()
    full_name = (full_name or "").strip()
    section = (section or "").strip() or None

    if not student_no:
        raise ValueError("Student number is required.")

    if not full_name:
        raise ValueError("Full name is required.")

    # Validate and convert encodings before opening the transaction.
    encoding_blobs = [
        to_blob(encoding)
        for encoding in encodings
    ]

    now = datetime.now().isoformat(timespec="seconds")

    with connection() as conn:
        try:
            cur = conn.execute(
                """
                INSERT INTO persons (
                    student_no,
                    full_name,
                    section,
                    consent_given,
                    consent_date
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    student_no,
                    full_name,
                    section,
                    1,
                    now
                )
            )

        except sqlite3.IntegrityError as exc:
            if "UNIQUE constraint failed: persons.student_no" in str(exc):
                raise DuplicateStudentError(
                    "This student number is already enrolled."
                ) from exc

            raise

        person_id = cur.lastrowid

        if encoding_blobs:
            conn.executemany(
                """
                INSERT INTO face_encodings (
                    person_id,
                    encoding
                )
                VALUES (?, ?)
                """,
                [
                    (person_id, blob)
                    for blob in encoding_blobs
                ]
            )

    return person_id


def get_person(person_id: int):
    """Retrieve one student's basic information."""

    with connection() as conn:
        row = conn.execute(
            """
            SELECT
                person_id,
                student_no,
                full_name,
                section
            FROM persons
            WHERE person_id = ?
            """,
            (person_id,)
        ).fetchone()

    if row is None:
        return None

    return dict(
        zip(
            (
                "person_id",
                "student_no",
                "full_name",
                "section"
            ),
            row
        )
    )


def list_persons() -> pd.DataFrame:
    """
    Retrieve enrolled students and their facial sample counts.

    Students without facial encodings are still included.
    """

    sql = """
        SELECT
            p.person_id,
            p.student_no,
            p.full_name,
            p.section,
            p.created_at,
            COUNT(e.encoding_id) AS samples
        FROM persons p
        LEFT JOIN face_encodings e
            ON e.person_id = p.person_id
        GROUP BY
            p.person_id,
            p.student_no,
            p.full_name,
            p.section,
            p.created_at
        ORDER BY p.full_name
    """

    with connection() as conn:
        return pd.read_sql_query(sql, conn)


def list_sections() -> list:
    """Retrieve distinct non-empty student sections."""

    with connection() as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT section
            FROM persons
            WHERE section IS NOT NULL
              AND section <> ''
            ORDER BY section
            """
        ).fetchall()

    return [row[0] for row in rows]


def delete_person(person_id: int) -> None:
    """
    Delete a student's attendance records and student record.

    Facial encodings are automatically deleted through
    ON DELETE CASCADE in the database schema.
    """

    with connection() as conn:
        conn.execute(
            "DELETE FROM attendance WHERE person_id = ?",
            (person_id,)
        )

        conn.execute(
            "DELETE FROM persons WHERE person_id = ?",
            (person_id,)
        )


# ============================================================
# FACIAL ENCODING MANAGEMENT
# ============================================================

def load_all_encodings() -> list:
    """
    Load all valid facial encodings.

    Returns:
        [
            (person_id, numpy_encoding),
            ...
        ]

    Corrupted encodings are skipped and logged.
    """

    with connection() as conn:
        rows = conn.execute(
            """
            SELECT
                encoding_id,
                person_id,
                encoding
            FROM face_encodings
            """
        ).fetchall()

    known = []

    for encoding_id, person_id, blob in rows:
        try:
            known.append(
                (person_id, from_blob(blob))
            )

        except ValueError as exc:
            log.warning(
                "Skipping encoding_id=%s (person_id=%s): %s",
                encoding_id,
                person_id,
                exc
            )

    return known


def count_face_encodings(person_id: int) -> int:
    """Return the number of facial samples belonging to a student."""

    with connection() as conn:
        row = conn.execute(
            """
            SELECT COUNT(*)
            FROM face_encodings
            WHERE person_id = ?
            """,
            (person_id,)
        ).fetchone()

    return int(row[0])


def replace_face_encodings(person_id: int, encodings) -> None:
    """
    Replace all facial encodings for an existing student.

    The replacement is transactional:
    either every new encoding is stored, or the old encodings
    remain untouched.

    The number of samples must respect config.MIN_SAMPLES
    and config.MAX_SAMPLES.
    """

    # Convert and validate before modifying the database.
    encoding_blobs = [
        to_blob(encoding)
        for encoding in encodings
    ]

    sample_count = len(encoding_blobs)

    if not (
        config.MIN_SAMPLES
        <= sample_count
        <= config.MAX_SAMPLES
    ):
        raise ValueError(
            f"Enrollment requires between "
            f"{config.MIN_SAMPLES} and "
            f"{config.MAX_SAMPLES} facial samples."
        )

    with connection() as conn:
        exists = conn.execute(
            """
            SELECT 1
            FROM persons
            WHERE person_id = ?
            """,
            (person_id,)
        ).fetchone()

        if exists is None:
            raise PersonNotFoundError(
                "Student not found."
            )

        conn.execute(
            """
            DELETE FROM face_encodings
            WHERE person_id = ?
            """,
            (person_id,)
        )

        conn.executemany(
            """
            INSERT INTO face_encodings (
                person_id,
                encoding
            )
            VALUES (?, ?)
            """,
            [
                (person_id, blob)
                for blob in encoding_blobs
            ]
        )


# ============================================================
# ATTENDANCE MANAGEMENT
# ============================================================

def last_scan(person_id: int, session_label):
    """
    Retrieve the latest scan timestamp for a student
    in a particular session.

    Returns an ISO timestamp string or None.
    """

    with connection() as conn:
        row = conn.execute(
            """
            SELECT MAX(scanned_at)
            FROM attendance
            WHERE person_id = ?
              AND session_label IS ?
            """,
            (person_id, session_label)
        ).fetchone()

    return row[0]


def add_attendance(
    person_id,
    scanned_at,
    status,
    distance,
    session_label
) -> None:
    """
    Insert one attendance record.

    Only Present and Late are valid database statuses.
    """

    if status not in ("Present", "Late"):
        raise ValueError(
            "Attendance status must be Present or Late."
        )

    distance = float(distance)

    if not np.isfinite(distance):
        raise ValueError(
            "Attendance distance must be a finite number."
        )

    with connection() as conn:
        conn.execute(
            """
            INSERT INTO attendance (
                person_id,
                scanned_at,
                status,
                distance,
                session_label
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                person_id,
                scanned_at,
                status,
                distance,
                session_label
            )
        )


def fetch_attendance(
    date=None,
    section=None,
    session=None
) -> pd.DataFrame:
    """
    Retrieve attendance records joined with student information.

    date format: YYYY-MM-DD
    """

    sql = """
        SELECT
            a.attendance_id,
            a.person_id,
            p.student_no,
            p.full_name,
            p.section,
            a.scanned_at,
            a.status,
            a.distance,
            a.session_label
        FROM attendance a
        JOIN persons p
            ON p.person_id = a.person_id
        WHERE 1 = 1
    """

    params = []

    if date:
        sql += " AND substr(a.scanned_at, 1, 10) = ?"
        params.append(date)

    if section:
        sql += " AND p.section = ?"
        params.append(section)

    if session:
        sql += " AND a.session_label = ?"
        params.append(session)

    sql += " ORDER BY a.scanned_at"

    with connection() as conn:
        return pd.read_sql_query(
            sql,
            conn,
            params=params
        )


def list_sessions(date=None) -> list:
    """Retrieve distinct attendance sessions, optionally by date."""

    sql = """
        SELECT DISTINCT session_label
        FROM attendance
        WHERE session_label IS NOT NULL
    """

    params = []

    if date:
        sql += " AND substr(scanned_at, 1, 10) = ?"
        params.append(date)

    sql += " ORDER BY session_label"

    with connection() as conn:
        rows = conn.execute(
            sql,
            params
        ).fetchall()

    return [row[0] for row in rows]


# ============================================================
# COMMAND-LINE INTERFACE
# ============================================================

if __name__ == "__main__":

    cmd = sys.argv[1] if len(sys.argv) > 1 else "init"

    if cmd == "reset":
        if config.DB_PATH.exists():
            config.DB_PATH.unlink()

        init_db()
        print(f"Database reset successfully: {config.DB_PATH}")

    elif cmd == "init":
        init_db()
        print(f"Database ready: {config.DB_PATH}")

    else:
        print(
            "Usage: python 01_Source_Code/db.py [init|reset]"
        )
