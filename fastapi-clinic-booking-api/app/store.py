"""Thread-safe in-memory store.

Deliberately dependency-free: swapping this class for a SQLAlchemy-backed
repository only requires keeping the same small interface, because the
service layer never touches the dicts directly.
"""

from __future__ import annotations

import threading

from .models import Appointment, Doctor


def seed_doctors() -> list[Doctor]:
    """Demo roster (fictional names) so the API is usable out of the box."""
    return [
        Doctor(1, "Dr. Sara Nasser", "Internal Medicine",
               frozenset({0, 1, 2, 3, 4}), 9, 17),
        Doctor(2, "Dr. Omar Farouk", "Pediatrics",
               frozenset({0, 2, 4}), 10, 16),
        Doctor(3, "Dr. Laila Hassan", "Dermatology",
               frozenset({1, 3}), 12, 20),
        Doctor(4, "Dr. Karim Adel", "Cardiology",
               frozenset({0, 1, 2, 3}), 9, 15, slot_minutes=45),
    ]


class InMemoryStore:
    def __init__(self, doctors: list[Doctor] | None = None) -> None:
        self.lock = threading.RLock()
        self.doctors: dict[int, Doctor] = {
            d.id: d for d in (doctors if doctors is not None else seed_doctors())
        }
        self.appointments: dict[int, Appointment] = {}
        self._next_id = 1

    def allocate_id(self) -> int:
        """Call while holding `self.lock`."""
        appointment_id = self._next_id
        self._next_id += 1
        return appointment_id
