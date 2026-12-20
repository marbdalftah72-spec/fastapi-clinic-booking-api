"""Booking rules: validation, availability, conflicts, cancel, reschedule.

All datetimes are clinic-local and timezone-naive by design; the API rejects
timezone-aware input instead of silently guessing a conversion. The clock is
injectable so tests can pin "now" and exercise past-slot rules deterministically.
"""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from typing import Callable

from .errors import ConflictError, NotFoundError, ValidationError
from .models import Appointment, Doctor
from .store import InMemoryStore

_PHONE_RE = re.compile(r"^\+?[0-9][0-9 \-]{6,14}$")


class BookingService:
    def __init__(
        self,
        store: InMemoryStore | None = None,
        clock: Callable[[], datetime] = datetime.now,
    ) -> None:
        self.store = store or InMemoryStore()
        self.clock = clock

    # -- doctors ---------------------------------------------------------
    def list_doctors(self) -> list[Doctor]:
        return [self.store.doctors[k] for k in sorted(self.store.doctors)]

    def get_doctor(self, doctor_id: int) -> Doctor:
        try:
            return self.store.doctors[doctor_id]
        except KeyError:
            raise NotFoundError(f"doctor {doctor_id} not found") from None

    # -- availability ----------------------------------------------------
    def availability(self, doctor_id: int, day: date) -> list[datetime]:
        """Free slot start times for one doctor on one day."""
        doctor = self.get_doctor(doctor_id)
        if day.weekday() not in doctor.weekdays:
            return []
        now = self.clock()
        slots: list[datetime] = []
        cursor = datetime.combine(day, time(doctor.start_hour))
        closing = datetime.combine(day, time(doctor.end_hour))
        step = timedelta(minutes=doctor.slot_minutes)
        with self.store.lock:
            booked = [
                a for a in self.store.appointments.values()
                if a.doctor_id == doctor_id and a.status == "booked"
            ]
            while cursor + step <= closing:
                if cursor > now and not any(
                    a.overlaps(cursor, cursor + step) for a in booked
                ):
                    slots.append(cursor)
                cursor += step
        return slots

    # -- appointments ----------------------------------------------------
    def book(
        self,
        *,
        doctor_id: int,
        patient_name: str,
        patient_phone: str,
        starts_at: datetime,
        reason: str = "",
    ) -> Appointment:
        doctor = self.get_doctor(doctor_id)
        name = (patient_name or "").strip()
        if len(name) < 2:
            raise ValidationError("patient_name must be at least 2 characters")
        phone = (patient_phone or "").strip()
        if not _PHONE_RE.match(phone):
            raise ValidationError("patient_phone is not a valid phone number")
        reason = (reason or "").strip()
        if len(reason) > 500:
            raise ValidationError("reason must be at most 500 characters")
        ends_at = self._validate_slot(doctor, starts_at)
        with self.store.lock:
            self._assert_no_conflict(doctor_id, starts_at, ends_at)
            appointment = Appointment(
                id=self.store.allocate_id(),
                doctor_id=doctor_id,
                patient_name=name,
                patient_phone=phone,
                starts_at=starts_at,
                ends_at=ends_at,
                reason=reason,
                created_at=self.clock(),
            )
            self.store.appointments[appointment.id] = appointment
            return appointment

    def get_appointment(self, appointment_id: int) -> Appointment:
        try:
            return self.store.appointments[appointment_id]
        except KeyError:
            raise NotFoundError(
                f"appointment {appointment_id} not found"
            ) from None

    def list_appointments(
        self,
        *,
        doctor_id: int | None = None,
        day: date | None = None,
        status: str | None = None,
    ) -> list[Appointment]:
        if status is not None and status not in ("booked", "cancelled"):
            raise ValidationError("status must be 'booked' or 'cancelled'")
        if doctor_id is not None:
            self.get_doctor(doctor_id)
        with self.store.lock:
            items = list(self.store.appointments.values())
        items = [
            a for a in items
            if (doctor_id is None or a.doctor_id == doctor_id)
            and (day is None or a.starts_at.date() == day)
            and (status is None or a.status == status)
        ]
        return sorted(items, key=lambda a: (a.starts_at, a.id))

    def cancel(self, appointment_id: int) -> Appointment:
        with self.store.lock:
            appointment = self.get_appointment(appointment_id)
            if appointment.status == "cancelled":
                raise ConflictError("appointment is already cancelled")
            appointment.status = "cancelled"
            return appointment

    def reschedule(
        self, appointment_id: int, new_starts_at: datetime
    ) -> Appointment:
        with self.store.lock:
            appointment = self.get_appointment(appointment_id)
            if appointment.status == "cancelled":
                raise ConflictError("cannot reschedule a cancelled appointment")
            doctor = self.get_doctor(appointment.doctor_id)
            ends_at = self._validate_slot(doctor, new_starts_at)
            self._assert_no_conflict(
                appointment.doctor_id, new_starts_at, ends_at,
                exclude_id=appointment_id,
            )
            appointment.starts_at = new_starts_at
            appointment.ends_at = ends_at
            return appointment

    # -- internals -------------------------------------------------------
    def _validate_slot(self, doctor: Doctor, starts_at: datetime) -> datetime:
        """Return the slot end, or raise ValidationError with the reason."""
        if not isinstance(starts_at, datetime):
            raise ValidationError("starts_at must be a datetime")
        if starts_at.tzinfo is not None:
            raise ValidationError(
                "starts_at must be clinic-local time without a timezone offset"
            )
        if starts_at <= self.clock():
            raise ValidationError("starts_at must be in the future")
        if starts_at.weekday() not in doctor.weekdays:
            raise ValidationError(
                f"{doctor.name} does not work on that weekday"
            )
        minutes_from_midnight = starts_at.hour * 60 + starts_at.minute
        if starts_at.second or starts_at.microsecond or (
            minutes_from_midnight % doctor.slot_minutes != 0
        ):
            raise ValidationError(
                f"starts_at must align to a {doctor.slot_minutes}-minute slot"
            )
        ends_at = starts_at + timedelta(minutes=doctor.slot_minutes)
        opening = datetime.combine(starts_at.date(), time(doctor.start_hour))
        closing = datetime.combine(starts_at.date(), time(doctor.end_hour))
        if starts_at < opening or ends_at > closing:
            raise ValidationError(
                f"slot is outside working hours "
                f"({doctor.start_hour:02d}:00-{doctor.end_hour:02d}:00)"
            )
        return ends_at

    def _assert_no_conflict(
        self,
        doctor_id: int,
        start: datetime,
        end: datetime,
        exclude_id: int | None = None,
    ) -> None:
        for other in self.store.appointments.values():
            if (
                other.doctor_id == doctor_id
                and other.status == "booked"
                and other.id != exclude_id
                and other.overlaps(start, end)
            ):
                raise ConflictError(
                    "that slot is already booked for this doctor"
                )
