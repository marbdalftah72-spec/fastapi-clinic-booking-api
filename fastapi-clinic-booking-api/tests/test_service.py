"""Unit tests for the booking core. Standard library only:

    python -m unittest discover -s tests -v
"""

import sys
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.errors import ConflictError, NotFoundError, ValidationError
from app.service import BookingService

# Monday 2026-12-21, 08:00 - before Dr. Nasser's 09:00 opening.
NOW = datetime(2026, 12, 21, 8, 0)
MONDAY = date(2026, 12, 21)
SATURDAY = date(2026, 12, 26)


def make_service() -> BookingService:
    return BookingService(clock=lambda: NOW)


def book(service, starts_at, doctor_id=1, name="Mona Ali", phone="+201012345678"):
    return service.book(
        doctor_id=doctor_id,
        patient_name=name,
        patient_phone=phone,
        starts_at=starts_at,
        reason="checkup",
    )


class BookingRulesTest(unittest.TestCase):
    def setUp(self):
        self.service = make_service()

    def test_book_happy_path_sets_end_from_slot_length(self):
        appt = book(self.service, datetime(2026, 12, 21, 10, 0))
        self.assertEqual(appt.status, "booked")
        self.assertEqual(appt.ends_at, datetime(2026, 12, 21, 10, 30))

    def test_double_booking_same_slot_conflicts(self):
        book(self.service, datetime(2026, 12, 21, 10, 0))
        with self.assertRaises(ConflictError):
            book(self.service, datetime(2026, 12, 21, 10, 0), name="Other Patient")

    def test_back_to_back_slots_do_not_conflict(self):
        book(self.service, datetime(2026, 12, 21, 10, 0))
        appt = book(self.service, datetime(2026, 12, 21, 10, 30))
        self.assertEqual(appt.starts_at, datetime(2026, 12, 21, 10, 30))

    def test_same_slot_different_doctor_is_fine(self):
        book(self.service, datetime(2026, 12, 21, 10, 0), doctor_id=1)
        # Dr. Farouk (Pediatrics) works Mondays 10:00-16:00.
        appt = book(self.service, datetime(2026, 12, 21, 10, 0), doctor_id=2)
        self.assertEqual(appt.doctor_id, 2)

    def test_past_slot_rejected(self):
        with self.assertRaises(ValidationError):
            book(self.service, datetime(2026, 12, 21, 7, 30))

    def test_unaligned_slot_rejected(self):
        with self.assertRaises(ValidationError):
            book(self.service, datetime(2026, 12, 21, 10, 15))

    def test_outside_working_hours_rejected(self):
        with self.assertRaises(ValidationError):  # ends 17:30, closes 17:00
            book(self.service, datetime(2026, 12, 21, 17, 0))
        with self.assertRaises(ValidationError):  # before 09:00 opening
            book(self.service, datetime(2026, 12, 22, 8, 30))

    def test_non_working_weekday_rejected(self):
        with self.assertRaises(ValidationError):  # Saturday
            book(self.service, datetime(2026, 12, 26, 10, 0))

    def test_timezone_aware_input_rejected(self):
        with self.assertRaises(ValidationError):
            book(
                self.service,
                datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc),
            )

    def test_bad_phone_and_short_name_rejected(self):
        with self.assertRaises(ValidationError):
            book(self.service, datetime(2026, 12, 21, 10, 0), phone="abc")
        with self.assertRaises(ValidationError):
            book(self.service, datetime(2026, 12, 21, 10, 0), name="M")

    def test_unknown_doctor_is_not_found(self):
        with self.assertRaises(NotFoundError):
            book(self.service, datetime(2026, 12, 21, 10, 0), doctor_id=999)


class AvailabilityTest(unittest.TestCase):
    def setUp(self):
        self.service = make_service()

    def test_full_day_has_sixteen_half_hour_slots(self):
        slots = self.service.availability(1, MONDAY)  # 09:00-17:00
        self.assertEqual(len(slots), 16)
        self.assertEqual(slots[0], datetime(2026, 12, 21, 9, 0))
        self.assertEqual(slots[-1], datetime(2026, 12, 21, 16, 30))

    def test_booked_slot_disappears_and_cancel_restores_it(self):
        appt = book(self.service, datetime(2026, 12, 21, 10, 0))
        self.assertNotIn(
            datetime(2026, 12, 21, 10, 0), self.service.availability(1, MONDAY)
        )
        self.service.cancel(appt.id)
        self.assertIn(
            datetime(2026, 12, 21, 10, 0), self.service.availability(1, MONDAY)
        )

    def test_day_off_returns_no_slots(self):
        self.assertEqual(self.service.availability(1, SATURDAY), [])

    def test_45_minute_slots_for_cardiology(self):
        slots = self.service.availability(4, MONDAY)  # 09:00-15:00, 45 min
        self.assertEqual(len(slots), 8)
        self.assertEqual(slots[1], datetime(2026, 12, 21, 9, 45))


class CancelRescheduleListTest(unittest.TestCase):
    def setUp(self):
        self.service = make_service()
        self.appt = book(self.service, datetime(2026, 12, 21, 10, 0))

    def test_double_cancel_conflicts(self):
        self.service.cancel(self.appt.id)
        with self.assertRaises(ConflictError):
            self.service.cancel(self.appt.id)

    def test_cancelled_slot_can_be_rebooked(self):
        self.service.cancel(self.appt.id)
        again = book(self.service, datetime(2026, 12, 21, 10, 0))
        self.assertEqual(again.status, "booked")

    def test_reschedule_moves_appointment(self):
        moved = self.service.reschedule(self.appt.id, datetime(2026, 12, 21, 11, 0))
        self.assertEqual(moved.starts_at, datetime(2026, 12, 21, 11, 0))
        self.assertEqual(moved.ends_at, datetime(2026, 12, 21, 11, 30))

    def test_reschedule_onto_taken_slot_conflicts(self):
        book(self.service, datetime(2026, 12, 21, 11, 0), name="Other Patient")
        with self.assertRaises(ConflictError):
            self.service.reschedule(self.appt.id, datetime(2026, 12, 21, 11, 0))

    def test_reschedule_cancelled_conflicts(self):
        self.service.cancel(self.appt.id)
        with self.assertRaises(ConflictError):
            self.service.reschedule(self.appt.id, datetime(2026, 12, 21, 11, 0))

    def test_unknown_appointment_is_not_found(self):
        with self.assertRaises(NotFoundError):
            self.service.get_appointment(999)

    def test_list_filters(self):
        book(self.service, datetime(2026, 12, 21, 12, 0), name="Second Patient")
        self.service.cancel(self.appt.id)
        self.assertEqual(len(self.service.list_appointments()), 2)
        self.assertEqual(
            len(self.service.list_appointments(status="booked")), 1
        )
        self.assertEqual(
            len(self.service.list_appointments(doctor_id=1, day=MONDAY)), 2
        )
        self.assertEqual(
            len(self.service.list_appointments(day=date(2026, 12, 22))), 0
        )
        with self.assertRaises(ValidationError):
            self.service.list_appointments(status="pending")


if __name__ == "__main__":
    unittest.main()
