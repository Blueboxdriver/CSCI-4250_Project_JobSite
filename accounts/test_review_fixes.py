"""Tests for account fixes: login case, staff in the directory, filters and the admin resume link."""
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Faculty, Student, User

PASSWORD = "Campus-test-password-475!"


class MixedCaseLoginTests(TestCase):
    def test_user_stored_with_capitals_can_log_in(self):
        User.objects.create_user("Mixed.Case@Example.edu", email="Mixed.Case@Example.edu", password=PASSWORD)
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "mixed.case@example.edu", "password": PASSWORD},
        )
        self.assertEqual(response.status_code, 302)

    def test_lowercase_user_logs_in_with_capitals_typed(self):
        User.objects.create_user("lower@example.edu", email="lower@example.edu", password=PASSWORD)
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "LOWER@Example.edu", "password": PASSWORD},
        )
        self.assertEqual(response.status_code, 302)

    def test_wrong_password_still_fails(self):
        User.objects.create_user("lower@example.edu", password=PASSWORD)
        response = self.client.post(
            reverse("accounts:login"), {"username": "lower@example.edu", "password": "nope"},
        )
        self.assertEqual(response.status_code, 200)


class DirectoryTests(TestCase):
    def setUp(self):
        self.faculty = User.objects.create_user("prof@example.test", role=User.Role.FACULTY)
        Faculty.objects.create(user=self.faculty, is_approved=True)
        self.client.force_login(self.faculty)
        self.student = User.objects.create_user("stud@example.test", role=User.Role.STUDENT)
        self.student_profile = Student.objects.create(user=self.student, seeking_employment=True)
        self.admin = User.objects.create_superuser("admin", "admin@example.test", PASSWORD)
        self.admin_profile = Student.objects.create(user=self.admin, seeking_employment=True)

    def api_ids(self, **params):
        response = self.client.get(reverse("accounts:student_search_api"), params)
        self.assertEqual(response.status_code, 200)
        return [row["id"] for row in response.json()["results"]]

    def test_staff_are_hidden_from_directory(self):
        self.assertEqual(self.api_ids(), [self.student_profile.pk])
        detail = reverse("accounts:student_detail", args=[self.admin_profile.pk])
        self.assertEqual(self.client.get(detail).status_code, 404)
        download = reverse("accounts:student_resume_download", args=[self.admin_profile.pk])
        self.assertEqual(self.client.get(download).status_code, 404)

    def test_unknown_has_resume_value_is_rejected(self):
        response = self.client.get(reverse("accounts:student_search_api"), {"has_resume": "maybe"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("has_resume", response.json()["errors"])

    def test_sort_alone_does_not_count_as_a_filter(self):
        response = self.client.get(reverse("accounts:student_list"), {"sort": "name"})
        self.assertFalse(response.context["filters_active"])
        response = self.client.get(reverse("accounts:student_list"), {"major": "x"})
        self.assertTrue(response.context["filters_active"])


class AdminResumeLinkTests(TestCase):
    def setUp(self):
        media_root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media_root, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=media_root)
        override.enable()
        self.addCleanup(override.disable)
        user = User.objects.create_user("stud@example.test", role=User.Role.STUDENT)
        self.profile = Student.objects.create(
            user=user,
            resume=SimpleUploadedFile("cv.pdf", b"%PDF-1.4 test", content_type="application/pdf"),
        )
        self.admin = User.objects.create_superuser("admin", "admin@example.test", PASSWORD)
        self.download_url = reverse("admin:accounts_student_resume", args=[self.profile.pk])

    def test_change_page_links_to_admin_download(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("admin:accounts_student_change", args=[self.profile.pk]))
        self.assertContains(response, f'href="{self.download_url}"')
        self.assertContains(response, ">cv.pdf</a>")

    def test_staff_can_download(self):
        self.client.force_login(self.admin)
        response = self.client.get(self.download_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), b"%PDF-1.4 test")
        self.assertIn("no-store", response["Cache-Control"])

    def test_non_staff_cannot_download(self):
        self.client.force_login(self.profile.user)
        response = self.client.get(self.download_url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("admin:login"), response["Location"])
