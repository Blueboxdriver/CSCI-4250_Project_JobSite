"""Tests for the "Email the Professor" button on job postings."""
from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import Faculty, User
from .models import JobPosting


class ContactButtonTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.student = User.objects.create_user(
            "student@example.test", email="student@example.test", role=User.Role.STUDENT)
        cls.faculty = User.objects.create_user(
            "prof@example.test", email="prof@example.test", role=User.Role.FACULTY)
        Faculty.objects.create(user=cls.faculty, is_approved=True)
        today = timezone.localdate()
        cls.posting = JobPosting.objects.create(
            faculty=cls.faculty, title="Library & Desk Aide", description="Help out",
            department="Sherrod Library", start_date=today,
            end_date=today + timedelta(days=30),
        )

    expected_href = (
        "mailto:prof@example.test?subject="
        "Question%20about%20job%20posting%3A%20Library%20%26%20Desk%20Aide"
    )

    def test_student_sees_mailto_on_postings_page(self):
        self.client.force_login(self.student)
        response = self.client.get(reverse("jobs:list"))
        self.assertContains(response, f'data-contact-href="{self.expected_href}"')
        self.assertContains(response, 'id="ContactButton"')

    def test_student_sees_button_on_home_page(self):
        self.client.force_login(self.student)
        response = self.client.get(reverse("home"))
        self.assertContains(response, f'href="{self.expected_href}"')
        self.assertContains(response, "Email the Professor")

    def test_faculty_does_not_get_contact_link(self):
        self.client.force_login(self.faculty)
        self.assertNotContains(self.client.get(reverse("jobs:list")), "mailto:")
        self.assertNotContains(self.client.get(reverse("home")), "mailto:")

    def test_anonymous_home_page_has_no_contact_link(self):
        self.assertNotContains(self.client.get(reverse("home")), "mailto:")

    def test_contact_email_prefers_email_field(self):
        self.assertEqual(self.posting.contact_email, "prof@example.test")

    def test_contact_email_falls_back_to_email_username(self):
        self.faculty.email = ""
        self.assertEqual(self.posting.contact_email, "prof@example.test")

    def test_contact_email_blank_when_no_address_known(self):
        self.faculty.email = ""
        self.faculty.username = "profsmith"
        self.assertEqual(self.posting.contact_email, "")

    def test_no_button_when_faculty_has_no_email(self):
        User.objects.filter(pk=self.faculty.pk).update(email="", username="profsmith")
        self.client.force_login(self.student)
        self.assertNotContains(self.client.get(reverse("jobs:list")), "mailto:")
        self.assertNotContains(self.client.get(reverse("home")), "mailto:")
