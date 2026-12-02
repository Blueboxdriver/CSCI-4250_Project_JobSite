import shutil
import tempfile
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import RESUME_MAX_UPLOAD_BYTES, Faculty, Student, User

PDF_BYTES = b"%PDF-1.4\n% test resume\n"
DOCX_BYTES = b"PK\x03\x04 docx test resume"
DOC_BYTES = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1 doc test resume"


def pdf(name="resume.pdf", content=PDF_BYTES):
    return SimpleUploadedFile(name, content, content_type="application/pdf")


class ResumeStorageTestCase(TestCase):
    password = "Campus-test-password-475!"

    def setUp(self):
        # Each test gets its own empty storage folder so files never leak between tests.
        self.media_root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media_root, ignore_errors=True)
        media_override = override_settings(MEDIA_ROOT=self.media_root)
        media_override.enable()
        self.addCleanup(media_override.disable)
        self.student = User.objects.create_user("student@example.test", role=User.Role.STUDENT)
        self.profile = Student.objects.create(
            user=self.student, student_id="S1", fields_of_study="Computing",
            classification="junior", level="undergrad", seeking_employment=True,
        )
        self.faculty = User.objects.create_user("faculty@example.test", role=User.Role.FACULTY)
        self.faculty_profile = Faculty.objects.create(user=self.faculty, is_approved=True)

    def stored_path(self, student=None):
        student = student or self.profile
        student.refresh_from_db()
        return Path(self.media_root) / student.resume.name

    def upload(self, file):
        self.client.force_login(self.student)
        return self.client.post(reverse("accounts:student_resume"), {"resume": file})

    def download_body(self, response):
        return b"".join(response.streaming_content)


class ResumeUploadTests(ResumeStorageTestCase):
    def test_student_uploads_pdf_and_metadata_is_recorded(self):
        response = self.upload(pdf("My Resume.pdf"))
        self.assertRedirects(response, reverse("accounts:student_profile_edit"))
        path = self.stored_path()
        self.assertTrue(path.is_file())
        self.assertEqual(path.read_bytes(), PDF_BYTES)
        self.assertTrue(self.profile.resume.name.startswith(f"resumes/{self.student.pk}/"))
        self.assertNotIn("My Resume", self.profile.resume.name)
        self.assertEqual(self.profile.resume_original_name, "My Resume.pdf")
        self.assertIsNotNone(self.profile.resume_uploaded_at)
        self.assertTrue(self.profile.has_resume)

    def test_doc_and_docx_are_accepted(self):
        for name, content in (("cv.docx", DOCX_BYTES), ("cv.doc", DOC_BYTES)):
            with self.subTest(name=name):
                self.assertEqual(self.upload(SimpleUploadedFile(name, content)).status_code, 302)
                self.assertEqual(self.stored_path().read_bytes(), content)

    def test_invalid_files_are_rejected_and_nothing_is_stored(self):
        too_big = PDF_BYTES + b"0" * RESUME_MAX_UPLOAD_BYTES
        cases = {
            "wrong extension": SimpleUploadedFile("resume.exe", b"MZ binary"),
            "spoofed content": SimpleUploadedFile("resume.pdf", b"<html>not a pdf</html>"),
            "too large": pdf(content=too_big),
        }
        for label, file in cases.items():
            with self.subTest(label):
                response = self.upload(file)
                self.assertEqual(response.status_code, 400)
                self.assertTrue(response.context["resume_form"].errors["resume"])
                self.profile.refresh_from_db()
                self.assertFalse(self.profile.resume)
        self.assertEqual(list(Path(self.media_root).rglob("*.*")), [])

    def test_upload_requires_a_file(self):
        response = self.upload("")
        self.assertEqual(response.status_code, 400)
        self.assertIn("resume", response.context["resume_form"].errors)

    def test_replacing_resume_removes_old_file(self):
        self.upload(pdf("first.pdf"))
        first = self.stored_path()
        self.upload(pdf("second.pdf", PDF_BYTES + b"v2"))
        second = self.stored_path()
        self.assertNotEqual(first, second)
        self.assertFalse(first.exists())
        self.assertEqual(second.read_bytes(), PDF_BYTES + b"v2")
        self.assertEqual(self.profile.resume_original_name, "second.pdf")

    def test_failed_replacement_keeps_existing_resume(self):
        self.upload(pdf())
        original = self.stored_path()
        self.upload(SimpleUploadedFile("bad.txt", b"text"))
        self.assertEqual(self.stored_path(), original)
        self.assertTrue(original.is_file())

    def test_upload_via_profile_form_saves_resume(self):
        self.client.force_login(self.student)
        response = self.client.post(reverse("accounts:student_profile_edit"), {
            "student_id": "S1", "fields_of_study": "Computing", "classification": "junior",
            "level": "undergrad", "seeking_employment": "on", "resume": pdf("profile.pdf"),
        })
        self.assertRedirects(response, reverse("accounts:student_profile_edit"))
        self.assertTrue(self.stored_path().is_file())
        self.assertEqual(self.profile.resume_original_name, "profile.pdf")

    def test_clearing_resume_on_profile_form_removes_file(self):
        self.upload(pdf())
        path = self.stored_path()
        self.client.post(reverse("accounts:student_profile_edit"), {
            "student_id": "S1", "fields_of_study": "Computing", "classification": "junior",
            "level": "undergrad", "resume-clear": "on",
        })
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.resume)
        self.assertEqual(self.profile.resume_original_name, "")
        self.assertFalse(path.exists())

    def test_saving_profile_without_new_file_keeps_resume(self):
        self.upload(pdf())
        path = self.stored_path()
        self.client.post(reverse("accounts:student_profile_edit"), {
            "student_id": "S1", "fields_of_study": "Mathematics", "classification": "junior",
            "level": "undergrad",
        })
        self.assertEqual(self.stored_path(), path)
        self.assertTrue(path.is_file())
        self.assertEqual(self.profile.fields_of_study, "Mathematics")

    def test_profile_page_links_resume_through_download_view(self):
        # Resumes are private, so no page may link to the raw media path.
        self.upload(pdf("My Resume.pdf"))
        response = self.client.get(reverse("accounts:student_profile_edit"))
        download_url = reverse("accounts:student_resume")
        self.assertContains(response, f'href="{download_url}"')
        self.assertContains(response, "My Resume.pdf")
        self.assertNotContains(response, self.profile.resume.name)
        self.assertNotContains(response, 'href="/resumes/')
        self.assertEqual(self.client.get(download_url).status_code, 200)

    def test_rejected_upload_page_also_uses_download_view(self):
        self.upload(pdf("My Resume.pdf"))
        response = self.upload(SimpleUploadedFile("notes.txt", b"plain text", content_type="text/plain"))
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, f'href="{reverse("accounts:student_resume")}"', status_code=400)
        self.assertNotContains(response, 'href="/resumes/', status_code=400)


class ResumeDeleteTests(ResumeStorageTestCase):
    def test_student_deletes_resume(self):
        self.upload(pdf())
        path = self.stored_path()
        response = self.client.post(reverse("accounts:student_resume_delete"))
        self.assertRedirects(response, reverse("accounts:student_profile_edit"))
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.resume)
        self.assertIsNone(self.profile.resume_uploaded_at)
        self.assertFalse(path.exists())
        self.assertEqual(self.client.get(reverse("accounts:student_resume")).status_code, 404)

    def test_delete_requires_post(self):
        self.upload(pdf())
        self.assertEqual(self.client.get(reverse("accounts:student_resume_delete")).status_code, 405)
        self.assertTrue(self.stored_path().is_file())

    def test_deleting_profile_or_user_removes_file(self):
        self.upload(pdf())
        path = self.stored_path()
        self.student.delete()
        self.assertFalse(path.exists())


class ResumeAccessTests(ResumeStorageTestCase):
    def setUp(self):
        super().setUp()
        self.upload(pdf("Student CV.pdf"))
        self.client.logout()
        self.download_url = reverse("accounts:student_resume_download", args=[self.profile.pk])

    def test_student_downloads_own_resume(self):
        self.client.force_login(self.student)
        response = self.client.get(reverse("accounts:student_resume"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.download_body(response), PDF_BYTES)
        self.assertIn('attachment; filename="Student CV.pdf"', response["Content-Disposition"])
        self.assertEqual(response["Cache-Control"], "private, no-store")

    def test_approved_faculty_downloads_visible_student_resume(self):
        self.client.force_login(self.faculty)
        response = self.client.get(self.download_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.download_body(response), PDF_BYTES)

    def test_anonymous_users_are_sent_to_login(self):
        for url in (reverse("accounts:student_resume"), self.download_url,
                    reverse("accounts:student_resume_delete")):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertIn(reverse("accounts:login"), response["Location"])

    def test_other_students_and_unapproved_faculty_are_denied(self):
        other = User.objects.create_user("other@example.test", role=User.Role.STUDENT)
        Student.objects.create(user=other, fields_of_study="Art")
        self.client.force_login(other)
        self.assertEqual(self.client.get(self.download_url).status_code, 403)
        self.faculty_profile.is_approved = False
        self.faculty_profile.save()
        self.client.force_login(self.faculty)
        self.assertEqual(self.client.get(self.download_url).status_code, 403)
        self.assertEqual(self.client.get(reverse("accounts:student_resume")).status_code, 403)
        self.assertEqual(self.client.post(reverse("accounts:student_resume"), {"resume": pdf()}).status_code, 403)

    def test_hidden_or_inactive_students_resumes_are_not_served(self):
        self.client.force_login(self.faculty)
        self.profile.seeking_employment = False
        self.profile.save()
        self.assertEqual(self.client.get(self.download_url).status_code, 404)
        self.profile.seeking_employment = True
        self.profile.save()
        self.student.is_active = False
        self.student.save()
        self.assertEqual(self.client.get(self.download_url).status_code, 404)

    def test_missing_resume_returns_404(self):
        self.client.force_login(self.student)
        self.client.post(reverse("accounts:student_resume_delete"))
        self.client.force_login(self.faculty)
        self.assertEqual(self.client.get(self.download_url).status_code, 404)

    def test_file_missing_from_storage_returns_404(self):
        self.stored_path().unlink()
        self.client.force_login(self.faculty)
        self.assertEqual(self.client.get(self.download_url).status_code, 404)

    def test_student_without_profile_gets_404(self):
        lone = User.objects.create_user("lone@example.test", role=User.Role.STUDENT)
        self.client.force_login(lone)
        self.assertEqual(self.client.get(reverse("accounts:student_resume")).status_code, 404)
