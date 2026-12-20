"""Domain models for the Clinic Booking API.

Original code by Ammar. The booking core is pure Python (no web framework),
so every rule can be unit-tested without starting a server.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class Doctor:
    """A doctor with a weekly schedule expressed in clinic-local time."""

    id: int
    name: str
    specialty: str
    # Python weekday numbers: Monday=0 ... Sunday=6
    weekdays: frozenset[int]
    start_hour: int  # first appointment may start at this hour
    end_hour: int  # last appointment must end by this hour
    slot_minutes: int = 30

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "specialty": self.specialty,
            "weekdays": sorted(self.weekdays),
            "start_hour": self.start_hour,
            "end_hour": self.end_hour,
            "slot_minutes": self.slot_minutes,
        }


@dataclass
class Appointment:
    id: int
    doctor_id: int
    patient_name: str
    patient_phone: str
    starts_at: datetime
    ends_at: datetime
    reason: str = ""
    status: str = "booked"  # "booked" | "cancelled"
    created_at: datetime = field(default_factory=datetime.now)

    def overlaps(self, start: datetime, end: datetime) -> bool:
        """Half-open interval overlap: back-to-back slots do not clash."""
        return self.starts_at < end and start < self.ends_at

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "doctor_id": self.doctor_id,
            "patient_name": self.patient_name,
            "patient_phone": self.patient_phone,
            "starts_at": self.starts_at.isoformat(),
            "ends_at": self.ends_at.isoformat(),
            "reason": self.reason,
            "status": self.status,
            "created_at": self.created_at.isoformat(),
        }
