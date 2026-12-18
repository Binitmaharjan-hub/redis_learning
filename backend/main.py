"""Job application and interview management API backed by MySQL."""

from contextlib import asynccontextmanager
from datetime import date, datetime
import os
from typing import Literal
from redis_client import redis_client

import mysql.connector
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

STATUSES = ("Saved", "Applied", "Interview", "Offer", "Rejected")


def connect():
    return mysql.connector.connect(
        host=os.getenv("MYSQL_HOST"),
        port=int(os.getenv("MYSQL_PORT")),
        user=os.getenv("MYSQL_USER"),
        password=os.getenv("MYSQL_PASSWORD"),
        database=os.getenv("MYSQL_DATABASE",),
        autocommit=False,
    )


def initialize():
    db = connect()
    try:
        cursor = db.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS applications (
                id INT AUTO_INCREMENT PRIMARY KEY,
                company VARCHAR(120) NOT NULL,
                role VARCHAR(160) NOT NULL,
                location VARCHAR(255) DEFAULT '',
                job_url TEXT,
                salary VARCHAR(120) DEFAULT '',
                status VARCHAR(20) NOT NULL DEFAULT 'Saved',
                applied_on DATE NULL,
                notes TEXT,
                contact VARCHAR(255) DEFAULT '',
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                INDEX idx_applications_status (status)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS interviews (
                id INT AUTO_INCREMENT PRIMARY KEY,
                application_id INT NOT NULL,
                interview_type VARCHAR(100) NOT NULL DEFAULT 'Technical',
                scheduled_at DATETIME NOT NULL,
                interviewer VARCHAR(255) DEFAULT '',
                location VARCHAR(500) DEFAULT '',
                notes TEXT,
                outcome VARCHAR(20) DEFAULT 'Upcoming',
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_interviews_date (scheduled_at),
                CONSTRAINT fk_interviews_application FOREIGN KEY (application_id)
                    REFERENCES applications(id) ON DELETE CASCADE
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """)
        db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_app):
    initialize()
    yield


app = FastAPI(title="Careerly API", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


class ApplicationIn(BaseModel):
    company: str = Field(min_length=1, max_length=120)
    role: str = Field(min_length=1, max_length=160)
    location: str = ""
    job_url: str = ""
    salary: str = ""
    status: Literal["Saved", "Applied", "Interview", "Offer", "Rejected"] = "Saved"
    applied_on: date | None = None
    notes: str = ""
    contact: str = ""


class InterviewIn(BaseModel):
    application_id: int
    interview_type: str = "Technical"
    scheduled_at: datetime
    interviewer: str = ""
    location: str = ""
    notes: str = ""
    outcome: str = "Upcoming"


def rows(query, args=()):
    db = connect()
    try:
        cursor = db.cursor(dictionary=True)
        cursor.execute(query, args)
        return cursor.fetchall()
    finally:
        db.close()


def one(query, args=()):
    result = rows(query, args)
    return result[0] if result else None


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "Careerly API"}


@app.get("/api/dashboard")
def dashboard():
    total = one("SELECT COUNT(*) AS count FROM applications")["count"]
    counts = {r["status"]: r["count"] for r in rows(
        "SELECT status, COUNT(*) AS count FROM applications GROUP BY status")}
    upcoming = rows("""SELECT i.*, a.company, a.role FROM interviews i
        JOIN applications a ON a.id=i.application_id
        WHERE i.scheduled_at >= %s AND i.outcome='Upcoming' ORDER BY i.scheduled_at LIMIT 5""",
        (datetime.now(),))
    recent = rows("SELECT * FROM applications ORDER BY updated_at DESC LIMIT 6")
    return {"total": total, "status_counts": {s: counts.get(s, 0) for s in STATUSES},
            "interview_count": counts.get("Interview", 0), "upcoming_interviews": upcoming,
            "recent_applications": recent}


@app.get("/api/applications")
def list_applications(status: str | None = None, q: str | None = None,
                      sort: Literal["updated", "company", "applied_on"] = "updated"):
    order = {"updated": "updated_at DESC", "company": "company", "applied_on": "applied_on DESC"}[sort]
    where, args = [], []
    if status and status in STATUSES:
        where.append("status=%s")
        args.append(status)
    if q:
        where.append("(company LIKE %s OR role LIKE %s OR location LIKE %s)")
        args.extend([f"%{q}%"] * 3)
    clause = " WHERE " + " AND ".join(where) if where else ""
    return rows(f"SELECT * FROM applications{clause} ORDER BY {order}", args)


@app.post("/api/applications", status_code=201)
def create_application(data: ApplicationIn):
    values = data.model_dump()
    fields = list(values)
    db = connect()
    try:
        cursor = db.cursor(dictionary=True)
        cursor.execute(f"INSERT INTO applications ({','.join(fields)}) VALUES ({','.join(['%s'] * len(fields))})",
                       [values[key] for key in fields])
        db.commit()
        cursor.execute("SELECT * FROM applications WHERE id=%s", (cursor.lastrowid,))
        return cursor.fetchone()
    finally:
        db.close()


@app.get("/api/applications/{application_id}")
def get_application(application_id: int):
    result = one("SELECT * FROM applications WHERE id=%s", (application_id,))
    if not result:
        raise HTTPException(404, "Application not found")
    result["interviews"] = rows("SELECT * FROM interviews WHERE application_id=%s ORDER BY scheduled_at", (application_id,))
    return result


@app.patch("/api/applications/{application_id}")
def update_application(application_id: int, data: ApplicationIn):
    values = data.model_dump()
    fields = list(values)
    db = connect()
    try:
        cursor = db.cursor(dictionary=True)
        cursor.execute("UPDATE applications SET " + ",".join(f"{key}=%s" for key in fields) +
                       " WHERE id=%s", [*values.values(), application_id])
        if not cursor.rowcount:
            exists = one("SELECT id FROM applications WHERE id=%s", (application_id,))
            if not exists:
                raise HTTPException(404, "Application not found")
        db.commit()
        cursor.execute("SELECT * FROM applications WHERE id=%s", (application_id,))
        return cursor.fetchone()
    finally:
        db.close()


@app.delete("/api/applications/{application_id}", status_code=204)
def delete_application(application_id: int):
    db = connect()
    try:
        cursor = db.cursor()
        cursor.execute("DELETE FROM applications WHERE id=%s", (application_id,))
        if not cursor.rowcount:
            raise HTTPException(404, "Application not found")
        db.commit()
    finally:
        db.close()


@app.get("/api/interviews")
def list_interviews(upcoming: bool = False):
    condition = "WHERE i.scheduled_at >= %s AND i.outcome='Upcoming'" if upcoming else ""
    args = (datetime.now(),) if upcoming else ()
    return rows(f"""SELECT i.*, a.company, a.role FROM interviews i JOIN applications a
        ON a.id=i.application_id {condition} ORDER BY i.scheduled_at""", args)


@app.post("/api/interviews", status_code=201)
def create_interview(data: InterviewIn):
    values = data.model_dump()
    fields = list(values)
    db = connect()
    try:
        cursor = db.cursor(dictionary=True)
        cursor.execute("SELECT id FROM applications WHERE id=%s", (data.application_id,))
        if not cursor.fetchone():
            raise HTTPException(404, "Application not found")
        cursor.execute(f"INSERT INTO interviews ({','.join(fields)}) VALUES ({','.join(['%s'] * len(fields))})",
                       [values[key] for key in fields])
        interview_id = cursor.lastrowid
        cursor.execute("UPDATE applications SET status='Interview' WHERE id=%s", (data.application_id,))
        db.commit()
        cursor.execute("SELECT * FROM interviews WHERE id=%s", (interview_id,))
        return cursor.fetchone()
    finally:
        db.close()


@app.patch("/api/interviews/{interview_id}")
def update_interview(interview_id: int,
                     outcome: str = Query(..., pattern="^(Upcoming|Completed|Cancelled)$"),
                     notes: str | None = None):
    db = connect()
    try:
        cursor = db.cursor(dictionary=True)
        cursor.execute("UPDATE interviews SET outcome=%s, notes=COALESCE(%s,notes) WHERE id=%s",
                       (outcome, notes, interview_id))
        if not cursor.rowcount:
            result = one("SELECT id FROM interviews WHERE id=%s", (interview_id,))
            if not result:
                raise HTTPException(404, "Interview not found")
        db.commit()
        cursor.execute("SELECT * FROM interviews WHERE id=%s", (interview_id,))
        return cursor.fetchone()
    finally:
        db.close()


@app.delete("/api/interviews/{interview_id}", status_code=204)
def delete_interview(interview_id: int):
    db = connect()
    try:
        cursor = db.cursor()
        cursor.execute("DELETE FROM interviews WHERE id=%s", (interview_id,))
        if not cursor.rowcount:
            raise HTTPException(404, "Interview not found")
        db.commit()
    finally:
        db.close()


@app.get("/api/jobs")
def get_jobs():

    # Check Redis first
    cached_jobs = get_cache("all_jobs")

    if cached_jobs is not None:
        return cached_jobs

    # If cache is empty, fetch from MySQL
    connection = connect()
    cursor = connection.cursor(dictionary=True)

    cursor.execute("SELECT * FROM jobs")
    jobs = cursor.fetchall()

    cursor.close()
    connection.close()

    # Store the result in Redis
    set_cache("all_jobs", jobs, 60)

    return jobs
