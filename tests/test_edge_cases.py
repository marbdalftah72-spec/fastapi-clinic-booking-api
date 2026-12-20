"""Edge-case tests for the booking core. Standard library only:

    python -m unittest tests.test_edge_cases -v

These complement tests/test_service.py: boundary slots, input trimming,
phone formats, reschedule-to-self, partially-elapsed days, ordering,
and concurrent booking of the same slot.
"""

import sys
import threading
import unittest
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.errors import ConflictError, NotFoundError, ValidationError
from app.models import Appointment
from app.service import BookingService

# Monday 2026-12-21, 08:00 - before Dr. Nasser's 09:00 opening.
NOW = datetime(2026, 12, 21, 8, 0)
MONDAY = date(2026, 12, 21)


def make_service(now=NOW):
    return BookingService(clock=lambda: now)


def book(service, starts_at, doctor_id=1, name="Mona Ali",
         phone="+201012345678", reason="checkup"):
    return service.book(
        doctor_id=doctor_id,
        patient_name=name,
        patient_phone=phone,
        starts_at=starts_at,
        reason=reason,
    )


class BoundarySlotTest(unittest.TestCase):
    def setUp(self):
        self.service = make_service()

    def test_first_and_last_slot_of_the_day(self):
        first = book(self.service, datetime(2026, 12, 21, 9, 0))
        self.assertEqual(first.ends_at, datetime(2026, 12, 21, 9, 30))
        # Last bookable slot ends exactly at closing time (17:00).
        last = book(self.service, datetime(2026, 12, 21, 16, 30))
        self.assertEqual(last.ends_at, datetime(2026, 12, 21, 17, 0))

    def test_slot_starting_exactly_now_is_rejected(self):
        service = make_service(now=datetime(2026, 12, 21, 10, 0))
        with self.assertRaises(ValidationError):
            book(service, datetime(2026, 12, 21, 10, 0))

    def test_seconds_and_microseconds_break_alignment(self):
        with self.assertRaises(ValidationError):
            book(self.service, datetime(2026, 12, 21, 10, 0, 1))
        with self.assertRaises(ValidationError):
            book(self.service, datetime(2026, 12, 21, 10, 0, 0, 1))

    def test_cardiology_45_minute_alignment(self):
        # Doctor 4 works 09:00-15:00 in 45-minute slots: 09:45 is valid,
        # 10:00 is not on the grid.
        appt = book(self.service, datetime(2026, 12, 21, 9, 45), doctor_id=4)
        self.assertEqual(appt.ends_at, datetime(2026, 12, 21, 10, 30))
        with self.assertRaises(ValidationError):
            book(self.service, datetime(2026, 12, 21, 10, 0), doctor_id=4)

    def test_non_datetime_starts_at_rejected(self):
        with self.assertRaises(ValidationError):
            book(self.service, "2026-12-21T10:00:00")


class InputValidationTest(unittest.TestCase):
    def setUp(self):
        self.service = make_service()

    def test_name_and_phone_are_trimmed(self):
        appt = book(self.service, datetime(2026, 12, 21, 10, 0),
                    name="  Mona Ali  ", phone="  +201012345678  ")
        self.assertEqual(appt.patient_name, "Mona Ali")
        self.assertEqual(appt.patient_phone, "+201012345678")

    def test_whitespace_only_name_rejected(self):
        with self.assertRaises(ValidationError):
            book(self.service, datetime(2026, 12, 21, 10, 0), name="   ")

    def test_reason_is_trimmed_and_length_capped(self):
        appt = book(self.service, datetime(2026, 12, 21, 10, 0),
                    reason="  annual checkup  ")
        self.assertEqual(appt.reason, "annual checkup")
        with self.assertRaises(ValidationError):
            book(self.service, datetime(2026, 12, 21, 11, 0),
                 reason="x" * 501)

    def test_accepted_phone_formats(self):
        for i, phone in enumerate(
            ["01012345678", "+20 101 234 5678", "010-1234-5678", "+14155552671"]
        ):
            appt = book(self.service, datetime(2026, 12, 21, 9 + i, 0),
                        phone=phone)
            self.assertEqual(appt.patient_phone, phone)

    def test_rejected_phone_formats(self):
        for phone in ["", "123", "+20abc1234567", "phone-number", "++201012345678"]:
            with self.assertRaises(ValidationError, msg=phone):
                book(self.service, datetime(2026, 12, 21, 10, 0), phone=phone)


class AvailabilityEdgeTest(unittest.TestCase):
    def test_partially_elapsed_day_hides_past_slots(self):
        service = make_service(now=datetime(2026, 12, 21, 10, 15))
        slots = service.availability(1, MONDAY)
        # 09:00, 09:30 and 10:00 have already started; first free is 10:30.
        self.assertEqual(slots[0], datetime(2026, 12, 21, 10, 30))
        self.assertEqual(len(slots), 13)

    def test_past_day_returns_no_slots(self):
        service = make_service()
        self.assertEqual(service.availability(1, date(2026, 12, 18)), [])

    def test_unknown_doctor_availability_is_not_found(self):
        with self.assertRaises(NotFoundError):
            make_service().availability(999, MONDAY)

    def test_fully_booked_day_returns_no_slots(self):
        service = make_service()
        for slot in service.availability(1, MONDAY):
            book(service, slot)
        self.assertEqual(service.availability(1, MONDAY), [])


class RescheduleEdgeTest(unittest.TestCase):
    def setUp(self):
        self.service = make_service()
        self.appt = book(self.service, datetime(2026, 12, 21, 10, 0))

    def test_reschedule_to_same_slot_is_allowed(self):
        moved = self.service.reschedule(
            self.appt.id, datetime(2026, 12, 21, 10, 0)
        )
        self.assertEqual(moved.starts_at, datetime(2026, 12, 21, 10, 0))

    def test_reschedule_to_past_or_unaligned_rejected(self):
        with self.assertRaises(ValidationError):
            self.service.reschedule(self.appt.id, datetime(2026, 12, 21, 7, 30))
        with self.assertRaises(ValidationError):
            self.service.reschedule(self.appt.id, datetime(2026, 12, 21, 11, 15))
        # The original booking is untouched by failed reschedules.
        self.assertEqual(
            self.service.get_appointment(self.appt.id).starts_at,
            datetime(2026, 12, 21, 10, 0),
        )

    def test_reschedule_frees_the_old_slot(self):
        self.service.reschedule(self.appt.id, datetime(2026, 12, 21, 11, 0))
        rebooked = book(self.service, datetime(2026, 12, 21, 10, 0),
                        name="Other Patient")
        self.assertEqual(rebooked.status, "booked")


class ListingAndModelTest(unittest.TestCase):
    def setUp(self):
        self.service = make_service()

    def test_list_is_sorted_by_start_then_id(self):
        book(self.service, datetime(2026, 12, 21, 12, 0), name="Later Patient")
        book(self.service, datetime(2026, 12, 21, 9, 0), name="Early Patient")
        starts = [a.starts_at for a in self.service.list_appointments()]
        self.assertEqual(starts, sorted(starts))

    def test_list_with_unknown_doctor_is_not_found(self):
        with self.assertRaises(NotFoundError):
            self.service.list_appointments(doctor_id=999)

    def test_ids_are_unique_and_sequential(self):
        ids = [
            book(self.service, datetime(2026, 12, 21, 9 + i, 0)).id
            for i in range(3)
        ]
        self.assertEqual(ids, [1, 2, 3])

    def test_doctor_roster_is_sorted_with_schedules(self):
        doctors = self.service.list_doctors()
        self.assertEqual([d.id for d in doctors], [1, 2, 3, 4])
        cardiology = doctors[3].to_dict()
        self.assertEqual(cardiology["specialty"], "Cardiology")
        self.assertEqual(cardiology["slot_minutes"], 45)
        self.assertEqual(cardiology["weekdays"], [0, 1, 2, 3])

    def test_appointment_to_dict_shape(self):
        appt = book(self.service, datetime(2026, 12, 21, 10, 0))
        data = appt.to_dict()
        self.assertEqual(
            set(data),
            {"id", "doctor_id", "patient_name", "patient_phone", "starts_at",
             "ends_at", "reason", "status", "created_at"},
        )
        self.assertEqual(data["starts_at"], "2026-12-21T10:00:00")
        self.assertEqual(data["ends_at"], "2026-12-21T10:30:00")

    def test_overlap_is_half_open(self):
        appt = Appointment(
            id=1, doctor_id=1, patient_name="Mona Ali",
            patient_phone="+201012345678",
            starts_at=datetime(2026, 12, 21, 10, 0),
            ends_at=datetime(2026, 12, 21, 10, 30),
        )
        # Back-to-back intervals do not overlap; partial ones do.
        self.assertFalse(appt.overlaps(datetime(2026, 12, 21, 10, 30),
                                       datetime(2026, 12, 21, 11, 0)))
        self.assertTrue(appt.overlaps(datetime(2026, 12, 21, 10, 15),
                                      datetime(2026, 12, 21, 10, 45)))


class ConcurrencyTest(unittest.TestCase):
    def test_concurrent_booking_of_same_slot_succeeds_once(self):
        service = make_service()
        slot = datetime(2026, 12, 21, 10, 0)
        results = []

        def attempt(n):
            try:
                book(service, slot, name=f"Patient {n}")
                results.append("booked")
            except ConflictError:
                results.append("conflict")

        threads = [threading.Thread(target=attempt, args=(i,))
                   for i in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(results.count("booked"), 1)
        self.assertEqual(results.count("conflict"), 9)


if __name__ == "__main__":
    unittest.main()
