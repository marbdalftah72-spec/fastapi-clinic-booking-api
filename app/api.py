"""FastAPI HTTP layer for the Clinic Booking API.

Original application code by Ammar, built using FastAPI (MIT licence;
attribution in NOTICE.txt). This module is intentionally thin: it validates
request shapes with Pydantic and delegates every booking rule to
`app.service.BookingService`, which is testable without HTTP.
"""

from __future__ import annotations

from datetime import date, datetime

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .errors import BookingError
from .service import BookingService


class BookRequest(BaseModel):
    doctor_id: int
    # Length/format rules live in the service layer so every validation
    # failure returns the same {"error", "detail"} shape.
    patient_name: str = Field(min_length=1, max_length=120)
    patient_phone: str = Field(min_length=1, max_length=20)
    starts_at: datetime  # clinic-local, e.g. "2026-12-21T10:00:00"
    reason: str = Field(default="", max_length=500)


class RescheduleRequest(BaseModel):
    starts_at: datetime


def create_app(service: BookingService | None = None) -> FastAPI:
    service = service or BookingService()
    app = FastAPI(
        title="Clinic Booking API",
        description=(
            "Book, cancel, reschedule and check availability for clinic "
            "appointments. Times are clinic-local and timezone-naive."
        ),
        version="1.0.0",
    )

    @app.exception_handler(BookingError)
    async def booking_error_handler(_: Request, exc: BookingError):
        return JSONResponse(
            status_code=exc.http_status,
            content={"error": exc.code, "detail": str(exc)},
        )

    @app.get("/")
    def root() -> dict:
        return {
            "service": "Clinic Booking API",
            "version": "1.0.0",
            "docs": "/docs",
            "endpoints": [
                "GET /health",
                "GET /doctors",
                "GET /doctors/{doctor_id}",
                "GET /doctors/{doctor_id}/availability?day=YYYY-MM-DD",
                "POST /appointments",
                "GET /appointments?doctor_id=&day=&status=",
                "GET /appointments/{appointment_id}",
                "POST /appointments/{appointment_id}/cancel",
                "POST /appointments/{appointment_id}/reschedule",
            ],
        }

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/doctors")
    def list_doctors() -> list[dict]:
        return [d.to_dict() for d in service.list_doctors()]

    @app.get("/doctors/{doctor_id}")
    def get_doctor(doctor_id: int) -> dict:
        return service.get_doctor(doctor_id).to_dict()

    @app.get("/doctors/{doctor_id}/availability")
    def availability(doctor_id: int, day: date = Query(...)) -> dict:
        slots = service.availability(doctor_id, day)
        return {
            "doctor_id": doctor_id,
            "day": day.isoformat(),
            "free_slots": [s.isoformat() for s in slots],
        }

    @app.post("/appointments", status_code=201)
    def book(payload: BookRequest) -> dict:
        appointment = service.book(
            doctor_id=payload.doctor_id,
            patient_name=payload.patient_name,
            patient_phone=payload.patient_phone,
            starts_at=payload.starts_at,
            reason=payload.reason,
        )
        return appointment.to_dict()

    @app.get("/appointments")
    def list_appointments(
        doctor_id: int | None = None,
        day: date | None = None,
        status: str | None = None,
    ) -> list[dict]:
        return [
            a.to_dict()
            for a in service.list_appointments(
                doctor_id=doctor_id, day=day, status=status
            )
        ]

    @app.get("/appointments/{appointment_id}")
    def get_appointment(appointment_id: int) -> dict:
        return service.get_appointment(appointment_id).to_dict()

    @app.post("/appointments/{appointment_id}/cancel")
    def cancel(appointment_id: int) -> dict:
        return service.cancel(appointment_id).to_dict()

    @app.post("/appointments/{appointment_id}/reschedule")
    def reschedule(appointment_id: int, payload: RescheduleRequest) -> dict:
        return service.reschedule(appointment_id, payload.starts_at).to_dict()

    return app


app = create_app()
