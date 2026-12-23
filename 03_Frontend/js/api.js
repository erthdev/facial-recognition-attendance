/**
 * FaceTrack API Client
 *
 * Central communication layer between the frontend
 * and the Python FastAPI backend.
 *
 * All frontend API requests should go through this file.
 */

const API_BASE = "/api";

/* =====================================================
   INTERNAL HELPERS
===================================================== */

/**
 * Convert filter objects into URL query parameters.
 */
function buildQuery(params = {}) {
    const query = new URLSearchParams();

    for (const [key, value] of Object.entries(params)) {
        if (value === undefined || value === null || value === "") {
            continue;
        }

        if (Array.isArray(value)) {
            value.forEach(item => query.append(key, item));
        } else {
            query.append(key, value);
        }
    }

    const result = query.toString();
    return result ? `?${result}` : "";
}


/**
 * Extract a useful error message from FastAPI responses.
 */
function getErrorMessage(data, response) {
    if (typeof data?.detail === "string") {
        return data.detail;
    }

    if (Array.isArray(data?.detail)) {
        return data.detail
            .map(error => {
                const location = Array.isArray(error.loc)
                    ? error.loc.join(".")
                    : "";

                return location
                    ? `${location}: ${error.msg}`
                    : error.msg;
            })
            .join("; ");
    }

    return data?.message ||
        `Request failed (${response.status} ${response.statusText})`;
}


/**
 * Central HTTP request handler.
 *
 * Automatically handles:
 * - JSON requests
 * - FormData uploads
 * - JSON responses
 * - Blob responses
 * - HTTP errors
 * - Network errors
 */
async function request(endpoint, options = {}) {

    const {
        responseType = "json",
        headers = {},
        body,
        ...fetchOptions
    } = options;

    const requestHeaders = new Headers(headers);

    let requestBody = body;

    // Automatically serialize ordinary JavaScript objects.
    // Do not set Content-Type manually for FormData.
    if (
        body !== undefined &&
        body !== null &&
        !(body instanceof FormData) &&
        !(body instanceof Blob) &&
        typeof body !== "string"
    ) {
        requestBody = JSON.stringify(body);

        requestHeaders.set(
            "Content-Type",
            "application/json"
        );
    }

    let response;

    try {
        response = await fetch(
            `${API_BASE}${endpoint}`,
            {
                ...fetchOptions,
                headers: requestHeaders,
                body: requestBody
            }
        );
    } catch (error) {
        console.error("API connection failed:", error);

        throw new Error(
            "Unable to connect to the attendance server. Please check whether the backend is running."
        );
    }

    if (!response.ok) {
        let errorData = {};

        try {
            errorData = await response.json();
        } catch {
            // Response was not valid JSON.
        }

        throw new Error(
            getErrorMessage(errorData, response)
        );
    }

    if (responseType === "blob") {
        return {
            blob: await response.blob(),
            response
        };
    }

    if (response.status === 204) {
        return null;
    }

    const contentType = response.headers.get("content-type") || "";

    if (!contentType.includes("application/json")) {
        return null;
    }

    return response.json();
}


/**
 * Encode an ID for safe use in URL paths.
 */
function safeId(id) {
    if (id === undefined || id === null || id === "") {
        throw new Error("A valid student ID is required.");
    }

    return encodeURIComponent(String(id));
}


/* =====================================================
   API METHODS
===================================================== */

const FaceTrackAPI = {

    /* ---------------------------------------------
       HEALTH
    --------------------------------------------- */

    /**
     * Check whether the backend and database are available.
     */
    health() {
        return request("/health");
    },


    
/* ---------------------------------------------
   DASHBOARD
--------------------------------------------- */

/**
 * Retrieve dashboard statistics and recent activity.
 */
getDashboard() {
    return request("/dashboard");
},


/**
 * Retrieve actual attendance overview for a date range.
 */
getAttendanceOverview(filters = {}) {
    return request(
        `/dashboard/attendance-overview${buildQuery(filters)}`
    );
},



    /* ---------------------------------------------
       STUDENTS
    --------------------------------------------- */

    /**
     * Retrieve all enrolled students.
     */
    getStudents() {
        return request("/students");
    },


    /**
     * Register a new student.
     *
     * Expected data:
     * {
     *   student_id,
     *   first_name,
     *   last_name,
     *   section,
     *   consent_given
     * }
     */
    createStudent(studentData) {
        return request("/students", {
            method: "POST",
            body: studentData
        });
    },


    /**
     * Retrieve a student's facial enrollment status.
     */
    getBiometricStatus(studentId) {
        return request(
            `/students/${safeId(studentId)}/biometric-status`
        );
    },


    /**
     * Upload multiple facial samples for a student.
     *
     * images can be a FileList or an array of File objects.
     */
    enrollFace(studentId, images) {

        const formData = new FormData();

        Array.from(images).forEach(image => {
            formData.append(
                "images",
                image,
                image.name || "face-sample.jpg"
            );
        });

        return request(
            `/students/${safeId(studentId)}/enroll-face`,
            {
                method: "POST",
                body: formData
            }
        );
    },


    /**
     * Delete a student and their associated records.
     */
    deleteStudent(studentId) {
        return request(
            `/students/${safeId(studentId)}`,
            {
                method: "DELETE"
            }
        );
    },


    /* ---------------------------------------------
       ATTENDANCE
    --------------------------------------------- */

    /**
     * Retrieve attendance records.
     *
     * Supported filters may include:
     * date, start_date, end_date,
     * section, session, status
     */
    getAttendance(filters = {}) {
        return request(
            `/attendance${buildQuery(filters)}`
        );
    },


    /**
     * Submit a captured face for recognition.
     *
     * imageBlob: captured webcam image
     * sessionLabel: attendance session identifier
     */
    recognize(imageBlob, sessionLabel = "Default") {

        if (!(imageBlob instanceof Blob)) {
            throw new Error("A valid captured image is required.");
        }

        const formData = new FormData();

        formData.append(
            "image",
            imageBlob,
            "capture.jpg"
        );

        formData.append(
            "session_label",
            sessionLabel
        );

        return request("/attendance/recognize", {
            method: "POST",
            body: formData
        });
    },


    /* ---------------------------------------------
       REPORTS
    --------------------------------------------- */

    /**
     * Retrieve attendance reports and summaries.
     */
    getReports(filters = {}) {
        return request(
            `/reports${buildQuery(filters)}`
        );
    },


    /**
     * Retrieve absent students.
     */
    getAbsent(filters = {}) {
        return request(
            `/reports/absent${buildQuery(filters)}`
        );
    },


    /**
     * Download attendance CSV generated by Python.
     */
    async downloadReport(filters = {}) {

        const { blob, response } = await request(
            `/reports/export${buildQuery(filters)}`,
            {
                responseType: "blob"
            }
        );

        const disposition = response.headers.get(
            "Content-Disposition"
        ) || "";

        const match = disposition.match(
            /filename="?([^";]+)"?/i
        );

        const filename = match
            ? match[1]
            : "attendance-report.csv";

        const url = URL.createObjectURL(blob);

        const link = document.createElement("a");

        link.href = url;
        link.download = filename;

        document.body.appendChild(link);
        link.click();
        link.remove();

        URL.revokeObjectURL(url);
    }

};


/* =====================================================
   GLOBAL EXPORT
===================================================== */

// Makes the API available to your other frontend scripts.
window.FaceTrackAPI = Object.freeze(FaceTrackAPI);