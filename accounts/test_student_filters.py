from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from .filters import StudentFilterForm, apply_student_filters
from .models import Faculty, Student, User

import shutil
import tempfile

MEDIA_ROOT = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class StudentFilterTests(TestCase):
    list_url = reverse("accounts:student_list")
    api_url = reverse("accounts:student_search_api")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    @classmethod
    def make_student(cls, username, first, last, **fields):
        user = User.objects.create_user(
            username, email=username, first_name=first, last_name=last,
            role=User.Role.STUDENT,
        )
        defaults = {"seeking_employment": True, "level": "undergrad", "classification": "junior"}
        defaults.update(fields)
        return Student.objects.create(user=user, **defaults)

    @classmethod
    def setUpTestData(cls):
        cls.ada = cls.make_student(
            "ada@example.test", "Ada", "Lovelace",
            fields_of_study="Computer Science", credentials="Python, SQL, Django",
            classification="senior", experience="Teaching assistant",
        )
        cls.grace = cls.make_student(
            "grace@example.test", "Grace", "Hopper",
            fields_of_study="Computer Science, Mathematics", credentials="COBOL, Python",
            classification="graduate", level="grad",
            resume=SimpleUploadedFile("grace.pdf", b"%PDF-1.4 resume", content_type="application/pdf"),
        )
        cls.frida = cls.make_student(
            "frida@example.test", "Frida", "Kahlo",
            fields_of_study="Art", credentials="Painting, Photoshop",
            classification="sophomore", advertisement="Looking for gallery work",
        )
        # Never visible to faculty, regardless of filters.
        cls.hidden = cls.make_student(
            "hidden@example.test", "Hidden", "Python",
            fields_of_study="Computer Science", credentials="Python", seeking_employment=False,
        )
        inactive = cls.make_student(
            "inactive@example.test", "Inactive", "Python",
            fields_of_study="Computer Science", credentials="Python",
        )
        inactive.user.is_active = False
        inactive.user.save()

        cls.faculty = User.objects.create_user("faculty@example.test", role=User.Role.FACULTY)
        Faculty.objects.create(user=cls.faculty, faculty_id="F1", title="Professor", is_approved=True)

    def setUp(self):
        self.client.force_login(self.faculty)

    def list_students(self, **params):
        response = self.client.get(self.list_url, params)
        self.assertEqual(response.status_code, 200)
        return list(response.context["students"])

    def api_names(self, **params):
        response = self.client.get(self.api_url, params)
        self.assertEqual(response.status_code, 200)
        return [row["name"] for row in response.json()["results"]]

    # --- HTML list view -------------------------------------------------

    def test_no_filters_lists_all_visible_students(self):
        self.assertEqual(self.list_students(), [self.ada, self.frida, self.grace])

    def test_filter_by_major_is_case_insensitive_substring(self):
        self.assertEqual(self.list_students(major="computer science"), [self.ada, self.grace])
        self.assertEqual(self.list_students(major="MATH"), [self.grace])
        self.assertEqual(self.list_students(major="  art  "), [self.frida])
        self.assertEqual(self.list_students(major="Biology"), [])

    def test_filter_by_skills_requires_every_listed_skill(self):
        self.assertEqual(self.list_students(skills="python"), [self.ada, self.grace])
        self.assertEqual(self.list_students(skills="Python, SQL"), [self.ada])
        self.assertEqual(self.list_students(skills="python,cobol"), [self.grace])
        self.assertEqual(self.list_students(skills="python,painting"), [])
        self.assertEqual(self.list_students(skills=" , "), [self.ada, self.frida, self.grace])

    def test_filter_by_classification_accepts_repeated_or_comma_values(self):
        self.assertEqual(self.list_students(classification="senior"), [self.ada])
        response = self.client.get(self.list_url + "?classification=senior&classification=sophomore")
        self.assertEqual(list(response.context["students"]), [self.ada, self.frida])
        self.assertEqual(self.list_students(classification="Graduate,senior"), [self.ada, self.grace])

    def test_filter_by_level(self):
        self.assertEqual(self.list_students(level="grad"), [self.grace])
        self.assertEqual(self.list_students(level="undergrad"), [self.ada, self.frida])

    def test_filter_by_resume_presence(self):
        self.assertEqual(self.list_students(has_resume="true"), [self.grace])
        self.assertEqual(self.list_students(has_resume="false"), [self.ada, self.frida])
        self.assertEqual(self.list_students(has_resume=""), [self.ada, self.frida, self.grace])

    def test_keyword_search_covers_name_email_and_profile_text(self):
        self.assertEqual(self.list_students(q="hopper"), [self.grace])
        self.assertEqual(self.list_students(q="ada@example"), [self.ada])
        self.assertEqual(self.list_students(q="gallery"), [self.frida])
        self.assertEqual(self.list_students(q="teaching"), [self.ada])
        # Every word must match somewhere.
        self.assertEqual(self.list_students(q="python sql"), [self.ada])
        self.assertEqual(self.list_students(q="python"), [self.ada, self.grace])

    def test_filters_combine_with_and(self):
        self.assertEqual(self.list_students(major="computer", skills="python", level="grad"), [self.grace])
        self.assertEqual(self.list_students(major="computer", classification="sophomore"), [])

    def test_hidden_and_inactive_students_never_match(self):
        self.assertNotIn(self.hidden, self.list_students(skills="python"))
        self.assertEqual(self.list_students(q="Hidden"), [])
        self.assertEqual(self.list_students(q="Inactive"), [])

    def test_sorting(self):
        self.assertEqual(self.list_students(sort="name"), [self.grace, self.frida, self.ada])
        self.assertEqual(self.list_students(sort="-name"), [self.ada, self.frida, self.grace])
        self.assertEqual(self.list_students(sort="major"), [self.frida, self.ada, self.grace])
        self.assertEqual(self.list_students(sort="classification"), [self.grace, self.ada, self.frida])

    def test_invalid_filters_report_errors_and_do_not_filter(self):
        response = self.client.get(self.list_url, {"level": "phd", "classification": "alumni"})
        self.assertEqual(response.status_code, 200)
        form = response.context["filter_form"]
        self.assertIn("level", form.errors)
        self.assertIn("classification", form.errors)
        self.assertEqual(list(response.context["students"]), [self.ada, self.frida, self.grace])

    def test_filter_form_is_in_context_with_submitted_values(self):
        response = self.client.get(self.list_url, {"major": "Art"})
        self.assertEqual(response.context["filter_form"].cleaned_data["major"], "Art")

    def test_filter_ui_renders_and_keeps_submitted_values(self):
        response = self.client.get(self.list_url, {
            "q": "teaching", "major": "Computer", "skills": "Python, SQL",
            "classification": "senior", "level": "undergrad", "has_resume": "false", "sort": "-name",
        })
        for name in ("q", "major", "skills", "classification", "level", "has_resume", "sort"):
            self.assertContains(response, f'name="{name}"')
        self.assertContains(response, 'value="teaching"')
        self.assertContains(response, 'value="Computer"')
        self.assertContains(response, 'value="Python, SQL"')
        self.assertContains(response, '<option value="senior" selected>', html=False)
        self.assertContains(response, '<option value="undergrad" selected>', html=False)
        self.assertContains(response, '<option value="false" selected>', html=False)
        self.assertContains(response, '<option value="-name" selected>', html=False)
        self.assertContains(response, "Clear")

    def test_filter_ui_explains_when_nothing_matches(self):
        response = self.client.get(self.list_url, {"major": "Biology"})
        self.assertContains(response, "No students match your filters.")
        self.assertNotContains(response, "No students have published their profiles yet.")

    def test_list_links_to_profile_and_faculty_resume_download(self):
        response = self.client.get(self.list_url)
        self.assertContains(response, reverse("accounts:student_detail", args=[self.ada.pk]))
        self.assertContains(
            response, reverse("accounts:student_resume_download", args=[self.grace.pk])
        )
        self.assertNotContains(
            response, reverse("accounts:student_resume_download", args=[self.ada.pk])
        )

    def test_student_detail_shows_skills_and_resume_link(self):
        response = self.client.get(reverse("accounts:student_detail", args=[self.grace.pk]))
        self.assertContains(response, "<li>COBOL</li>", html=True)
        self.assertContains(response, "<li>Python</li>", html=True)
        self.assertContains(
            response, reverse("accounts:student_resume_download", args=[self.grace.pk])
        )
        self.assertContains(response, "<style>")

    # --- JSON API -------------------------------------------------------

    def test_api_returns_serialized_matches(self):
        response = self.client.get(self.api_url, {"skills": "cobol"})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["count"], 1)
        row = body["results"][0]
        self.assertEqual(row["id"], self.grace.pk)
        self.assertEqual(row["name"], "Grace Hopper")
        self.assertEqual(row["email"], "grace@example.test")
        self.assertEqual(row["major"], "Computer Science, Mathematics")
        self.assertEqual(row["skills"], ["COBOL", "Python"])
        self.assertEqual(row["classification"], "graduate")
        self.assertEqual(row["level"], "grad")
        self.assertTrue(row["has_resume"])
        self.assertTrue(row["detail_url"].endswith(
            reverse("accounts:student_detail", args=[self.grace.pk])
        ))

    def test_api_supports_the_same_filters_as_the_list(self):
        self.assertEqual(self.api_names(major="computer", skills="python"), ["Ada Lovelace", "Grace Hopper"])
        self.assertEqual(self.api_names(q="painting"), ["Frida Kahlo"])
        self.assertEqual(self.api_names(has_resume="false", sort="-name"), ["Ada Lovelace", "Frida Kahlo"])

    def test_api_rejects_invalid_filters_with_400(self):
        response = self.client.get(self.api_url, {"level": "phd"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("level", response.json()["errors"])

    def test_api_requires_approved_faculty(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.api_url).status_code, 302)
        self.client.force_login(self.ada.user)
        self.assertEqual(self.client.get(self.api_url).status_code, 403)
        self.faculty.faculty_profile.is_approved = False
        self.faculty.faculty_profile.save()
        self.client.force_login(self.faculty)
        self.assertEqual(self.client.get(self.api_url).status_code, 403)

    def test_api_rejects_non_get_methods(self):
        self.assertEqual(self.client.post(self.api_url).status_code, 405)


class StudentFilterFormTests(TestCase):
    def test_skills_are_split_and_trimmed(self):
        form = StudentFilterForm({"skills": " Python ,, SQL ,"})
        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data["skills"], ["Python", "SQL"])

    def test_empty_form_is_valid_and_applies_no_filters(self):
        form = StudentFilterForm({})
        self.assertTrue(form.is_valid())
        queryset = Student.objects.all()
        self.assertQuerySetEqual(apply_student_filters(queryset, form.cleaned_data), queryset, ordered=False)

    def test_unknown_sort_is_rejected(self):
        self.assertIn("sort", StudentFilterForm({"sort": "password"}).errors)
