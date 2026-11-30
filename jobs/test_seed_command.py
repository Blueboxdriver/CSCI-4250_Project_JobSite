"""Tests for the seed_sample_data management command."""
from io import StringIO

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from accounts.models import Student, User
from jobs.models import JobPosting


@override_settings(DEBUG=True)
class SeedSampleDataTests(TestCase):
    def run_command(self):
        out = StringIO()
        call_command("seed_sample_data", stdout=out)
        return out.getvalue()

    def test_creates_demo_users_profile_and_posting(self):
        output = self.run_command()
        self.assertIn("Sample data is ready", output)
        faculty = User.objects.get(username="demo_faculty")
        student = User.objects.get(username="demo_student")
        self.assertEqual(faculty.role, User.Role.FACULTY)
        self.assertEqual(student.role, User.Role.STUDENT)
        self.assertTrue(student.student_profile.seeking_employment)
        posting = JobPosting.objects.get()
        self.assertEqual(posting.faculty, faculty)
        self.assertLessEqual(posting.start_date, posting.end_date)

    def test_demo_users_cannot_log_in(self):
        self.run_command()
        for username in ("demo_faculty", "demo_student"):
            self.assertFalse(User.objects.get(username=username).has_usable_password())

    def test_running_twice_does_not_duplicate_data(self):
        self.run_command()
        self.run_command()
        self.assertEqual(User.objects.count(), 2)
        self.assertEqual(Student.objects.count(), 1)
        self.assertEqual(JobPosting.objects.count(), 1)

    def test_refuses_to_modify_conflicting_existing_user(self):
        User.objects.create_user("demo_faculty", email="someone@example.test", role=User.Role.STUDENT)
        with self.assertRaisesMessage(CommandError, "refusing to change it"):
            self.run_command()
        self.assertEqual(User.objects.get(username="demo_faculty").email, "someone@example.test")

    @override_settings(DEBUG=False)
    def test_refuses_to_run_without_debug(self):
        with self.assertRaisesMessage(CommandError, "DEBUG=True"):
            self.run_command()
        self.assertFalse(User.objects.exists())
