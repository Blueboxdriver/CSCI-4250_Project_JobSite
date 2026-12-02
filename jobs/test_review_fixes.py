"""Tests for job posting fixes: department field, dates, ordering and the create button."""
from datetime import date, timedelta
from importlib import import_module

from django.apps import apps as django_apps
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import Faculty, User
from .forms import JobPostingForm
from .models import JobPosting

blank_departments_to_other = import_module(
    "jobs.migrations.0004_department_other_choice_and_ordering"
).blank_departments_to_other


class JobPostingFixTests(TestCase):
    def setUp(self):
        self.faculty = User.objects.create_user("prof@example.test", role=User.Role.FACULTY)
        Faculty.objects.create(user=self.faculty, is_approved=True)
        self.student = User.objects.create_user("stud@example.test", role=User.Role.STUDENT)

    def make_posting(self, title, **extra):
        values = {
            "faculty": self.faculty,
            "title": title,
            "department": "Sherrod Library",
            "description": "Help out.",
            "start_date": date(2027, 1, 1),
            "end_date": date(2027, 2, 1),
        }
        values.update(extra)
        return JobPosting.objects.create(**values)

    def test_department_is_required_on_the_model(self):
        posting = JobPosting(
            faculty=self.faculty, title="T", description="D",
            start_date=date(2027, 1, 1), end_date=date(2027, 2, 1),
        )
        with self.assertRaises(Exception) as caught:
            posting.full_clean()
        self.assertIn("department", caught.exception.message_dict)

    def test_other_is_a_valid_department(self):
        self.make_posting("Old", department="other").full_clean()

    @override_settings(DEBUG=True)
    def test_seed_command_creates_a_valid_posting(self):
        call_command("seed_sample_data", verbosity=0)
        posting = JobPosting.objects.get(title__startswith="[DEMO]")
        posting.full_clean()
        self.assertEqual(posting.department, "Sherrod Library")

    def test_blank_departments_are_migrated_to_other(self):
        posting = self.make_posting("Blank")
        JobPosting.objects.filter(pk=posting.pk).update(department="")
        blank_departments_to_other(django_apps, None)
        posting.refresh_from_db()
        self.assertEqual(posting.department, "other")

    def test_str_includes_title(self):
        self.assertEqual(str(self.make_posting("Library Aide")), "Library Aide (Sherrod Library)")

    def test_newest_postings_come_first(self):
        first = self.make_posting("First")
        second = self.make_posting("Second")
        self.assertEqual(list(JobPosting.objects.all()), [second, first])

    def test_end_before_start_gives_readable_field_error(self):
        form = JobPostingForm(data={
            "title": "T", "department": "Sherrod Library", "description": "D",
            "start_date": "2027-02-01", "end_date": "2027-01-01",
        })
        self.assertFalse(form.is_valid())
        self.assertEqual(form.errors["end_date"], ["The end date must be on or after the start date."])
        self.assertNotIn("job_end_Date", str(form.errors))

    def test_constraint_has_readable_message(self):
        posting = JobPosting(
            faculty=self.faculty, title="T", department="Sherrod Library", description="D",
            start_date=date(2027, 2, 1), end_date=date(2027, 2, 1) - timedelta(days=1),
        )
        with self.assertRaises(Exception) as caught:
            posting.validate_constraints()
        self.assertIn("The end date must be on or after the start date.", str(caught.exception))

    def test_anonymous_create_redirects_to_login(self):
        response = self.client.get(reverse("jobs:create"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])

    def test_create_button_only_for_approved_faculty(self):
        create_url = reverse("jobs:create")
        self.client.force_login(self.student)
        self.assertNotContains(self.client.get(reverse("jobs:list")), create_url)

        pending = User.objects.create_user("pending@example.test", role=User.Role.FACULTY)
        Faculty.objects.create(user=pending, is_approved=False)
        self.client.force_login(pending)
        self.assertNotContains(self.client.get(reverse("jobs:list")), create_url)

        self.client.force_login(self.faculty)
        self.assertContains(self.client.get(reverse("jobs:list")), create_url)
