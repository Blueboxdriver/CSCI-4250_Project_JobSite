"""Tests for role routing, signup/login forms, models and admin registration."""
from django.contrib import admin
from django.test import TestCase
from django.urls import reverse

from jobs.models import JobPosting
from .forms import EmailAuthenticationForm, FacultyProfileForm, StudentProfileForm, StudentSignUpForm
from .models import Faculty, Student, User

PASSWORD = "Campus-test-password-475!"


class PostLoginRoutingTests(TestCase):
    def test_student_goes_to_job_list(self):
        self.client.force_login(User.objects.create_user("s@example.test", role=User.Role.STUDENT))
        self.assertRedirects(self.client.get(reverse("accounts:post_login")), reverse("jobs:list"))

    def test_faculty_without_profile_or_approval_goes_to_pending(self):
        no_profile = User.objects.create_user("np@example.test", role=User.Role.FACULTY)
        unapproved = User.objects.create_user("ua@example.test", role=User.Role.FACULTY)
        Faculty.objects.create(user=unapproved)
        for user in (no_profile, unapproved):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                response = self.client.get(reverse("accounts:post_login"))
                self.assertRedirects(response, reverse("accounts:faculty_pending"), fetch_redirect_response=False)

    def test_anonymous_users_are_sent_to_login(self):
        for route in ("accounts:post_login", "accounts:faculty_pending"):
            with self.subTest(route=route):
                url = reverse(route)
                self.assertRedirects(self.client.get(url), f"{reverse('accounts:login')}?next={url}")


class FacultyPendingTests(TestCase):
    def test_student_is_forbidden(self):
        self.client.force_login(User.objects.create_user("s@example.test", role=User.Role.STUDENT))
        self.assertEqual(self.client.get(reverse("accounts:faculty_pending")).status_code, 403)

    def test_faculty_without_profile_sees_pending_page(self):
        self.client.force_login(User.objects.create_user("f@example.test", role=User.Role.FACULTY))
        response = self.client.get(reverse("accounts:faculty_pending"))
        self.assertEqual(response.status_code, 403)
        self.assertTemplateUsed(response, "faculty_pending.html")

    def test_approved_faculty_is_redirected_to_jobs(self):
        user = User.objects.create_user("f@example.test", role=User.Role.FACULTY)
        Faculty.objects.create(user=user, is_approved=True)
        self.client.force_login(user)
        self.assertRedirects(self.client.get(reverse("accounts:faculty_pending")), reverse("jobs:list"))


class SignupPageTests(TestCase):
    def test_student_signup_page_renders_both_forms(self):
        response = self.client.get(reverse("accounts:signup"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["signup_type"], "student")
        self.assertIs(response.context["user_form"], response.context["student_user_form"])
        self.assertEqual(response.context["faculty_user_form"].prefix, "user")

    def test_faculty_signup_page_renders_both_forms(self):
        response = self.client.get(reverse("accounts:faculty_signup"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["signup_type"], "faculty")
        self.assertIs(response.context["user_form"], response.context["faculty_user_form"])
        self.assertEqual(response.context["faculty_profile_form"].prefix, "profile")

    def test_invalid_faculty_signup_creates_nothing(self):
        response = self.client.post(reverse("accounts:faculty_signup"), {
            "user-username": "faculty@example.test", "user-password1": PASSWORD,
            "user-password2": PASSWORD, "profile-faculty_id": "", "profile-title": "Professor",
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn("faculty_id", response.context["profile_form"].errors)
        self.assertFalse(User.objects.exists())
        self.assertFalse(Faculty.objects.exists())

    def test_faculty_signup_rejects_email_used_by_student(self):
        User.objects.create_user("taken@example.test", email="taken@example.test")
        response = self.client.post(reverse("accounts:faculty_signup"), {
            "user-username": "TAKEN@example.test", "user-password1": PASSWORD,
            "user-password2": PASSWORD, "profile-faculty_id": "F1", "profile-title": "Professor",
        })
        self.assertIn("username", response.context["user_form"].errors)
        self.assertEqual(User.objects.count(), 1)


class SignUpFormTests(TestCase):
    def form(self, **overrides):
        data = {"username": "New.User@Example.TEST", "password1": PASSWORD, "password2": PASSWORD}
        data.update(overrides)
        return StudentSignUpForm(data)

    def test_email_is_lowercased_and_copied_to_email_field(self):
        form = self.form()
        self.assertTrue(form.is_valid(), form.errors)
        user = form.save()
        self.assertEqual(user.username, "new.user@example.test")
        self.assertEqual(user.email, "new.user@example.test")
        self.assertTrue(user.check_password(PASSWORD))

    def test_save_without_commit_does_not_hit_database(self):
        form = self.form()
        self.assertTrue(form.is_valid(), form.errors)
        user = form.save(commit=False)
        self.assertIsNone(user.pk)
        self.assertEqual(user.email, "new.user@example.test")
        self.assertFalse(User.objects.exists())

    def test_weak_passwords_are_rejected(self):
        for password in ("short", "12345678901", "password123"):
            with self.subTest(password=password):
                form = self.form(password1=password, password2=password)
                self.assertIn("password2", form.errors)

    def test_missing_username_is_reported(self):
        form = self.form(username="")
        self.assertIn("username", form.errors)


class EmailAuthenticationFormTests(TestCase):
    def test_login_is_case_insensitive(self):
        user = User.objects.create_user("person@example.test", email="person@example.test", password=PASSWORD)
        form = EmailAuthenticationForm(data={"username": "PERSON@Example.Test", "password": PASSWORD})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.get_user(), user)

    def test_inactive_user_cannot_log_in(self):
        User.objects.create_user("person@example.test", password=PASSWORD, is_active=False)
        form = EmailAuthenticationForm(data={"username": "person@example.test", "password": PASSWORD})
        self.assertFalse(form.is_valid())


class ProfileFormTests(TestCase):
    def test_student_profile_form_requires_core_fields(self):
        form = StudentProfileForm(data={})
        for field in ("student_id", "fields_of_study", "classification", "level"):
            self.assertIn(field, form.errors)
        for field in ("credentials", "experience", "advertisement", "seeking_employment"):
            self.assertNotIn(field, form.errors)

    def test_student_profile_form_enforces_length_limits(self):
        form = StudentProfileForm(data={
            "student_id": "x" * 31, "fields_of_study": "y" * 501,
            "classification": "junior", "level": "grad",
        })
        self.assertIn("student_id", form.errors)
        self.assertIn("fields_of_study", form.errors)

    def test_profile_forms_never_expose_owner_or_approval(self):
        self.assertNotIn("user", StudentProfileForm().fields)
        self.assertNotIn("user", FacultyProfileForm().fields)
        self.assertNotIn("is_approved", FacultyProfileForm().fields)

    def test_faculty_profile_form_requires_id_and_title_only(self):
        form = FacultyProfileForm(data={})
        self.assertEqual(set(form.errors), {"faculty_id", "title"})


class ProfileEditEdgeCaseTests(TestCase):
    def test_student_without_profile_can_create_one(self):
        user = User.objects.create_user("s@example.test", role=User.Role.STUDENT)
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("accounts:student_profile_edit")).status_code, 200)
        response = self.client.post(reverse("accounts:student_profile_edit"), {
            "student_id": "S9", "fields_of_study": "History",
            "classification": "freshman", "level": "undergrad",
        })
        self.assertRedirects(response, reverse("accounts:student_profile_edit"))
        self.assertEqual(Student.objects.get(user=user).fields_of_study, "History")

    def test_invalid_faculty_profile_edit_keeps_saved_values(self):
        user = User.objects.create_user("f@example.test", role=User.Role.FACULTY)
        profile = Faculty.objects.create(user=user, faculty_id="F1", title="Professor", is_approved=True)
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("accounts:faculty_profile_edit")).status_code, 200)
        response = self.client.post(reverse("accounts:faculty_profile_edit"), {"faculty_id": "", "title": ""})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        profile.refresh_from_db()
        self.assertEqual(profile.faculty_id, "F1")

    def test_unsupported_http_methods_are_rejected(self):
        student = User.objects.create_user("s@example.test", role=User.Role.STUDENT)
        self.client.force_login(student)
        self.assertEqual(self.client.put(reverse("accounts:student_profile_edit")).status_code, 405)
        faculty = User.objects.create_user("f@example.test", role=User.Role.FACULTY)
        Faculty.objects.create(user=faculty, is_approved=True)
        self.client.force_login(faculty)
        self.assertEqual(self.client.post(reverse("accounts:student_list")).status_code, 405)
        self.assertEqual(self.client.delete(reverse("accounts:faculty_profile_edit")).status_code, 405)

    def test_student_list_is_ordered_by_username(self):
        faculty = User.objects.create_user("f@example.test", role=User.Role.FACULTY)
        Faculty.objects.create(user=faculty, is_approved=True)
        for name in ("zed@example.test", "amy@example.test", "mo@example.test"):
            Student.objects.create(user=User.objects.create_user(name), fields_of_study="CS",
                                   classification="junior", level="undergrad", seeking_employment=True)
        self.client.force_login(faculty)
        students = self.client.get(reverse("accounts:student_list")).context["students"]
        self.assertEqual([s.user.username for s in students],
                         ["amy@example.test", "mo@example.test", "zed@example.test"])

    def test_faculty_accounts_with_student_profiles_are_hidden(self):
        faculty = User.objects.create_user("f@example.test", role=User.Role.FACULTY)
        Faculty.objects.create(user=faculty, is_approved=True)
        odd = Student.objects.create(user=faculty, fields_of_study="CS", classification="junior",
                                     level="undergrad", seeking_employment=True)
        self.client.force_login(faculty)
        self.assertQuerySetEqual(self.client.get(reverse("accounts:student_list")).context["students"], [])
        self.assertEqual(self.client.get(reverse("accounts:student_detail", args=[odd.pk])).status_code, 404)

    def test_nonexistent_student_returns_404(self):
        faculty = User.objects.create_user("f@example.test", role=User.Role.FACULTY)
        Faculty.objects.create(user=faculty, is_approved=True)
        self.client.force_login(faculty)
        self.assertEqual(self.client.get(reverse("accounts:student_detail", args=[999999])).status_code, 404)


class ModelTests(TestCase):
    def test_new_users_default_to_student_role(self):
        self.assertEqual(User.objects.create_user("u@example.test").role, User.Role.STUDENT)

    def test_string_representations(self):
        user = User.objects.create_user("s@example.test")
        student = Student.objects.create(user=user, fields_of_study="CS", classification="junior", level="grad")
        self.assertEqual(str(student), "s@example.test")
        named = User.objects.create_user("f@example.test", first_name="Ada", last_name="Lovelace")
        self.assertEqual(str(Faculty.objects.create(user=named)), "Ada Lovelace")
        unnamed = User.objects.create_user("g@example.test")
        self.assertEqual(str(Faculty.objects.create(user=unnamed)), "g@example.test")

    def test_model_defaults(self):
        user = User.objects.create_user("s@example.test")
        student = Student.objects.create(user=user, fields_of_study="CS", classification="junior", level="grad")
        self.assertFalse(student.seeking_employment)
        self.assertEqual(student.student_id, "")
        faculty = Faculty.objects.create(user=User.objects.create_user("f@example.test"))
        self.assertFalse(faculty.is_approved)

    def test_profiles_are_deleted_with_user(self):
        user = User.objects.create_user("s@example.test")
        Student.objects.create(user=user, fields_of_study="CS", classification="junior", level="grad")
        Faculty.objects.create(user=user)
        user.delete()
        self.assertFalse(Student.objects.exists())
        self.assertFalse(Faculty.objects.exists())


class AdminTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser("admin", "admin@example.test", PASSWORD))

    def test_models_are_registered(self):
        for model in (User, Student, Faculty, JobPosting):
            self.assertTrue(admin.site.is_registered(model), model)

    def test_admin_changelists_load(self):
        for name in ("accounts_user", "accounts_student", "accounts_faculty", "jobs_jobposting"):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(f"admin:{name}_changelist")).status_code, 200)

    def test_user_admin_exposes_role_field(self):
        user = User.objects.create_user("s@example.test")
        response = self.client.get(reverse("admin:accounts_user_change", args=[user.pk]))
        self.assertContains(response, 'name="role"')

    def test_faculty_admin_can_filter_by_approval(self):
        Faculty.objects.create(user=User.objects.create_user("a@example.test"), is_approved=True)
        Faculty.objects.create(user=User.objects.create_user("b@example.test"))
        response = self.client.get(reverse("admin:accounts_faculty_changelist"), {"is_approved__exact": "0"})
        self.assertEqual(response.context["cl"].result_count, 1)

    def test_non_staff_cannot_open_admin(self):
        self.client.force_login(User.objects.create_user("s@example.test"))
        response = self.client.get(reverse("admin:accounts_faculty_changelist"))
        self.assertEqual(response.status_code, 302)
