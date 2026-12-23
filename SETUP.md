# FaceTrack Attendance System – Setup Guide

This guide explains how to install, start, and test FaceTrack on a local Fedora/Linux machine.

The application uses **FastAPI to run the Python backend and serve the vanilla HTML, CSS, and JavaScript frontend**. You do not need a separate frontend development server.

## 1. Project structure

Run the commands below from the project root. The relevant structure is:

```text
Facial-Recognition-Attendance/
├── 01_Source_Code/
│   ├── config.py
│   ├── db.py
│   ├── api.py
│   ├── reports.py
│   ├── rules.py
│   ├── validation.py
│   ├── vision.py
│   └── services/
│       ├── __init__.py
│       ├── enrollment.py
│       ├── attendance.py
│       └── reporting.py
├── 02_Data/
│   ├── attendance.db
│   └── schema.sql
├── 03_Frontend/
│   ├── index.html
│   ├── pages/
│   ├── css/
│   └── js/
├── tests/
├── venv/          # Or .venv/, depending on your local setup
├── requirements.txt
└── README.md
```

`api.py` serves the frontend from `PROJECT_ROOT / "03_Frontend"`. The folder name and `index.html` location must match this path.

## 2. Requirements

You need Python, the project's Python dependencies, a browser, and a webcam for enrollment and attendance recognition.

The project's `requirements.txt` should include the web-server dependencies (`fastapi`, `uvicorn`, and `python-multipart`) plus the dependencies used by the existing backend, such as OpenCV, `face_recognition`/dlib, NumPy, and pandas.

## 3. Open the project and activate its virtual environment

Open a terminal and change to the project root:

```bash
cd /path/to/Facial-Recognition-Attendance
```

The recent Uvicorn traceback showed a virtual-environment directory named `venv`, so the command for that setup is:

```bash
source venv/bin/activate
```

If your environment is actually named `.venv`, use:

```bash
source .venv/bin/activate
```

Verify that the active Python belongs to the environment:

```bash
which python
python --version
```

## 4. Install or update dependencies

With the virtual environment active:

```bash
python -m pip install -r requirements.txt
```

Check the API packages:

```bash
python -m pip show fastapi uvicorn python-multipart
```

If any are missing, install them into the active environment:

```bash
python -m pip install fastapi uvicorn python-multipart
```

## 5. Initialize the database

From the project root:

```bash
python 01_Source_Code/db.py init
```

This creates the database directory if needed and applies `02_Data/schema.sql`.

**Important:** Use `init` for normal setup. Do not run `reset` unless you deliberately want to delete the existing SQLite database and its student, biometric, and attendance records. The reset command removes the database file before recreating the schema.

## 6. Start the application

From the project root, with the virtual environment active:

```bash
python -m uvicorn api:app --app-dir 01_Source_Code --reload
```

- `python -m uvicorn` runs Uvicorn using the active virtual environment.
- `api:app` loads the FastAPI instance from `01_Source_Code/api.py`.
- `--app-dir 01_Source_Code` tells Uvicorn where to find the API and backend modules.
- `--reload` restarts the development server when Python files change.

Keep this terminal open while using the application. Uvicorn logs requests and Python errors here.

## 7. Open the website

Open these addresses in your browser:

- Main dashboard: <http://127.0.0.1:8000/>
- Dashboard file: <http://127.0.0.1:8000/index.html>
- Enrollment: <http://127.0.0.1:8000/pages/enrollment.html>
- Attendance: <http://127.0.0.1:8000/pages/attendance.html>
- Reports: <http://127.0.0.1:8000/pages/reports.html>

Useful backend URLs:

- Health check: <http://127.0.0.1:8000/api/health>
- Interactive API documentation: <http://127.0.0.1:8000/api/docs>

FastAPI serves both the frontend and `/api/...` endpoints. **Do not open HTML files with a `file://` URL or use a separate Live Server URL for normal integration testing.** Use `127.0.0.1:8000` so the browser and API share the same origin.

## 8. First-run checks

1. Open <http://127.0.0.1:8000/api/health>.
2. Confirm the response reports `"status": "ok"` and `"database": "ok"`.
3. Open <http://127.0.0.1:8000/api/docs> and confirm the expected routes are listed.
4. Open the dashboard and check its statistics, attendance overview, and recent-attendance area.

If the database is new or empty, zero counts and empty-table messages are expected.

## 9. Typical application workflow

1. Open **Student Enrollment**.
2. Enter student details and provide the required consent.
3. Capture the required facial samples using the webcam.
4. Submit the samples and confirm biometric enrollment succeeds.
5. Open **Attendance** and start the camera.
6. Capture a face and review the recognition result.
7. Open the dashboard or reports page to verify that attendance was saved and the statistics updated.

The Python backend handles image validation, facial detection and encoding, matching, attendance decisions, database operations, and report calculations. JavaScript handles browser interactions and sends requests through `03_Frontend/js/api.js`.

## 10. Camera permissions

The browser camera API requires a secure context. `http://127.0.0.1:8000` is treated as a trustworthy localhost address by modern browsers and is suitable for local development.

When prompted, allow camera access. If the camera does not start:

- Check the browser's site-permission settings.
- Close other applications or tabs using the webcam.
- Confirm that Fedora detects the camera.
- Reload the page after changing permissions.

For access from another device on your network, do not assume plain HTTP to a LAN IP will permit camera access. Configure HTTPS before testing webcam access from another device.

## 11. Troubleshooting

### The website returns `{"detail":"Not Found"}`

Check that:

- The frontend directory is named exactly `03_Frontend`.
- `03_Frontend/index.html` exists.
- `api.py` mounts `Path(config.PROJECT_ROOT) / "03_Frontend"` after registering the API routes.
- Uvicorn was started from the project root with the command in Section 6.

### CSS or JavaScript does not load

Use Developer Tools → Network. Confirm HTTP 200 responses for:

```text
/css/style.css
/css/layout.css
/css/components.css
/js/app.js
/js/api.js
/js/dashboard.js
```

Make sure page scripts load in dependency order: `app.js`, then `api.js`, then the page-specific JavaScript.

### The dashboard or graph does not load

Check Developer Tools → Console and Network. The dashboard uses:

```text
/api/dashboard
/api/attendance
/api/dashboard/attendance-overview?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD
```

Inspect each request's status and response body. For HTTP 500 errors, read the traceback in the terminal running Uvicorn. After frontend changes, force-refresh with `Ctrl + Shift + R`. In Firefox, you can also enable **Disable Cache** in Developer Tools → Network while debugging.

### `FaceTrackAPI` is undefined or a method is not a function

Confirm that `api.js` loads before the page-specific JavaScript, that the required method exists on `window.FaceTrackAPI`, and that `/js/api.js` returns HTTP 200.

### The camera does not start

Check browser camera permissions, whether another application is using the webcam, and the browser console. Use the FastAPI localhost URL rather than opening the HTML file directly.

### Python changes do not take effect

Save the file first. With `--reload`, Uvicorn should reload after detecting Python changes. If it continues to use old code, stop it with `Ctrl + C` and start it again using the command in Section 6.

## 12. Stop the application

In the terminal running Uvicorn, press:

```text
Ctrl + C
```

To leave the virtual environment:

```bash
deactivate
```

## 13. Development architecture notes

Keep responsibilities in their existing modules:

- `config.py`: shared configuration and paths.
- `db.py`: SQL and database access.
- `vision.py`: facial detection, encoding, and matching.
- `rules.py`: recognition thresholds and attendance decisions.
- `validation.py`: image and form validation.
- `reports.py`: reporting calculations and CSV serialization.
- `services/`: enrollment, attendance, and reporting workflow orchestration.
- `api.py`: HTTP routes and request/response handling.
- `03_Frontend/js/api.js`: centralized browser-to-backend communication.

Avoid duplicating database paths, recognition thresholds, or attendance rules in JavaScript.

This guide describes the local development setup. Before exposing the application to a network or using it in production, implement authentication and authorization, protect biometric data, configure HTTPS, limit and validate uploads, and establish consent, retention, backup, and deletion procedures.