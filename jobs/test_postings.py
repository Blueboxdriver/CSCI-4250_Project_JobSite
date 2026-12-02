"""Tests for job posting browsing, department filtering, creation and the model."""
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import Faculty, User
from .forms import JobPostingForm
from .models import JobPosting


class JobPostingTestData(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.student = User.objects.create_user("student@example.test", role=User.Role.STUDENT)
        cls.faculty = User.objects.create_user("faculty@example.test", role=User.Role.FACULTY)
        Faculty.objects.create(user=cls.faculty, is_approved=True)

    @classmethod
    def make_posting(cls, title, department="Sherrod Library", offset=0):
        today = timezone.localdate()
        return JobPosting.objects.create(
            faculty=cls.faculty, title=title, description=f"{title} description",
            department=department, start_date=today + timedelta(days=offset),
            end_date=today + timedelta(days=offset + 30),
        )


class DepartmentFilterTests(JobPostingTestData):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.library = cls.make_posting("Library aide", "Sherrod Library")
        cls.rec = cls.make_posting("Rec desk", "Campus Recreation")
        cls.museum = cls.make_posting("Museum guide", "Reece Museum")

    def titles(self, response):
        return set(response.context["job_postings"].values_list("title", flat=True))

    def setUp(self):
        self.client.force_login(self.student)

    def test_no_filter_lists_every_posting(self):
        response = self.client.get(reverse("jobs:list"))
        self.assertEqual(self.titles(response), {"Library aide", "Rec desk", "Museum guide"})
        self.assertEqual(response.context["selected_department"], "")

    def test_valid_department_limits_results(self):
        response = self.client.get(reverse("jobs:list"), {"department": "Campus Recreation"})
        self.assertEqual(self.titles(response), {"Rec desk"})
        self.assertEqual(response.context["selected_department"], "Campus Recreation")

    def test_department_with_no_postings_returns_empty_list(self):
        response = self.client.get(reverse("jobs:list"), {"department": "Athletics Department"})
        self.assertEqual(self.titles(response), set())
        self.assertEqual(response.context["selected_department"], "Athletics Department")

    def test_unknown_department_is_ignored(self):
        for value in ("Not a department", "campus recreation", "' OR 1=1 --"):
            with self.subTest(value=value):
                response = self.client.get(reverse("jobs:list"), {"department": value})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(self.titles(response), {"Library aide", "Rec desk", "Museum guide"})
                self.assertEqual(response.context["selected_department"], "")

    def test_department_choices_are_supplied_to_template(self):
        response = self.client.get(reverse("jobs:list"))
        self.assertEqual(response.context["department_choices"], JobPosting.DEPARTMENT_CHOICES)


class JobPostingCreateTests(JobPostingTestData):
    def test_approved_faculty_can_open_blank_form(self):
        self.client.force_login(self.faculty)
        response = self.client.get(reverse("jobs:create"))
        self.assertEqual(response.status_code, 200)
        self.assertIsInstance(response.context["form"], JobPostingForm)
        self.assertFalse(response.context["form"].is_bound)

    def test_anonymous_is_sent_to_login_and_student_gets_explanatory_message(self):
        response = self.client.get(reverse("jobs:create"))
        self.assertRedirects(
            response, f"{reverse('accounts:login')}?next={reverse('jobs:create')}",
            fetch_redirect_response=False,
        )
        self.client.force_login(self.student)
        response = self.client.get(reverse("jobs:create"))
        self.assertContains(response, "Only faculty users can create job postings.", status_code=403)

    def test_unapproved_faculty_gets_approval_message(self):
        pending = User.objects.create_user("pending@example.test", role=User.Role.FACULTY)
        Faculty.objects.create(user=pending, is_approved=False)
        self.client.force_login(pending)
        response = self.client.get(reverse("jobs:create"))
        self.assertContains(response, "Faculty access requires administrator approval.", status_code=403)

    def test_same_day_start_and_end_is_accepted(self):
        self.client.force_login(self.faculty)
        today = timezone.localdate().isoformat()
        response = self.client.post(reverse("jobs:create"), {
            "title": "One-day event", "department": "Reece Museum",
            "description": "Help for a day.",
            "start_date": today, "end_date": today,
        })
        self.assertRedirects(response, reverse("jobs:list"))
        self.assertEqual(JobPosting.objects.get().title, "One-day event")

    def test_form_saves_chosen_department_so_postings_can_be_filtered(self):
        self.client.force_login(self.faculty)
        today = timezone.localdate().isoformat()
        self.client.post(reverse("jobs:create"), {
            "title": "Library aide", "department": "Sherrod Library",
            "description": "Shelve books.", "start_date": today, "end_date": today,
        })
        self.assertEqual(JobPosting.objects.get().department, "Sherrod Library")
        response = self.client.get(reverse("jobs:list"), {"department": "Sherrod Library"})
        self.assertEqual(
            list(response.context["job_postings"].values_list("title", flat=True)),
            ["Library aide"],
        )

    def test_create_page_shows_department_field(self):
        self.client.force_login(self.faculty)
        response = self.client.get(reverse("jobs:create"))
        self.assertContains(response, 'name="department"')
        self.assertContains(response, "Sherrod Library")

    def test_form_does_not_let_client_choose_owner(self):
        self.assertNotIn("faculty", JobPostingForm().fields)


class JobPostingModelTests(JobPostingTestData):
    def test_str_is_title_and_department(self):
        self.assertEqual(
            str(self.make_posting("Library aide", "Sherrod Library")), "Library aide (Sherrod Library)"
        )

    def test_postings_are_deleted_with_their_faculty(self):
        self.make_posting("Library aide")
        self.faculty.delete()
        self.assertFalse(JobPosting.objects.exists())

    def test_reverse_relation_from_faculty(self):
        posting = self.make_posting("Library aide")
        self.assertQuerySetEqual(self.faculty.job_postings.all(), [posting])

    def test_created_at_is_set_automatically(self):
        before = timezone.now()
        posting = self.make_posting("Library aide")
        self.assertGreaterEqual(posting.created_at, before)

    def test_database_rejects_end_date_before_start_date(self):
        today = timezone.localdate()
        with self.assertRaises(IntegrityError), transaction.atomic():
            JobPosting.objects.create(
                faculty=self.faculty, title="Bad dates", description="x",
                department="Sherrod Library", start_date=today,
                end_date=today - timedelta(days=1),
            )
        self.assertFalse(JobPosting.objects.exists())

    def test_faculty_choices_limited_to_faculty_role(self):
        self.assertEqual(JobPosting._meta.get_field("faculty").get_limit_choices_to(), {"role": "faculty"})
