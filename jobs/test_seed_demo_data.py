"""Tests for the seed_demo_data management command."""
import shutil
import tempfile
from io import StringIO

from django.core.management import call_command
from django.test import TestCase, override_settings

from accounts.models import Faculty, Student, User, validate_resume_content
from jobs.management.commands.seed_demo_data import JOBS, build_resume_pdf
from jobs.models import JobPosting


class SeedDemoDataTests(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        override = override_settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(override.disable)
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)

    def run_command(self, *args):
        out = StringIO()
        call_command("seed_demo_data", *args, stdout=out)
        return out.getvalue()

    def test_creates_students_faculty_and_jobs(self):
        output = self.run_command("--students", "12")
        self.assertIn("Example data ready", output)
        self.assertEqual(Student.objects.count(), 12)
        self.assertEqual(JobPosting.objects.count(), len(JOBS))
        self.assertTrue(Faculty.objects.filter(is_approved=True).exists())
        self.assertTrue(Student.objects.exclude(resume="").exists())
        for student in Student.objects.select_related("user"):
            self.assertTrue(student.user.email.endswith("@students.example.edu"))
            self.assertTrue(student.fields_of_study)
            self.assertTrue(student.credentials)
        for posting in JobPosting.objects.all():
            self.assertLessEqual(posting.start_date, posting.end_date)
            self.assertEqual(posting.faculty.role, User.Role.FACULTY)

    def test_example_accounts_cannot_log_in(self):
        self.run_command("--students", "3")
        for user in User.objects.all():
            self.assertFalse(user.has_usable_password())

    def test_running_twice_adds_nothing(self):
        self.run_command("--students", "8")
        counts = (User.objects.count(), Student.objects.count(), JobPosting.objects.count())
        resumes = Student.objects.exclude(resume="").count()
        self.run_command("--students", "8")
        self.assertEqual(
            (User.objects.count(), Student.objects.count(), JobPosting.objects.count()), counts)
        self.assertEqual(Student.objects.exclude(resume="").count(), resumes)

    def test_resumes_are_valid_pdfs(self):
        self.run_command("--students", "6")
        student = Student.objects.exclude(resume="").first()
        with student.resume.open("rb") as file:
            data = file.read()
            validate_resume_content(file)
        self.assertTrue(data.startswith(b"%PDF-"))
        self.assertIn(student.user.last_name.encode(), data)
        self.assertTrue(student.resume_original_name.endswith("_Resume.pdf"))

    def test_remove_deletes_only_example_data(self):
        real = User.objects.create_user(username="real@etsu.edu", email="real@etsu.edu",
                                        password="x-Strong-pass-1")
        self.run_command("--students", "5")
        self.run_command("--remove")
        self.assertEqual(list(User.objects.all()), [real])
        self.assertEqual(JobPosting.objects.count(), 0)

    def test_pdf_builder_escapes_parentheses(self):
        pdf = build_resume_pdf([(11, "Skills (advanced)")])
        self.assertIn(b"Skills \\(advanced\\)", pdf)
        self.assertTrue(pdf.rstrip().endswith(b"%%EOF"))
