from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.urls import reverse

from .models import Faculty, Student, User


class _CampusSignUpForm(UserCreationForm):
    username = forms.EmailField(label="Email address")

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "first_name", "last_name")

    def clean_username(self):
        username = super().clean_username()
        if username is None:
            return username
        username = username.lower()
        if User.objects.filter(email__iexact=username).exists():
            raise forms.ValidationError("An account already uses this email address.")
        return username

    def save(self, commit=True):
        user = super().save(commit=False)
        user.username = self.cleaned_data["username"]
        user.email = self.cleaned_data["username"]
        if commit:
            user.save()
        return user


class StudentSignUpForm(_CampusSignUpForm):
    pass


class FacultySignUpForm(_CampusSignUpForm):
    pass


class EmailAuthenticationForm(AuthenticationForm):
    username = forms.EmailField(label="Email address")

    def clean(self):
        # Match the stored username case-insensitively, so accounts created in the
        # admin with capital letters in their email can still sign in.
        username = (self.cleaned_data.get("username") or "").strip()
        stored = (
            User.objects.filter(username__iexact=username)
            .values_list("username", flat=True)
            .first()
        )
        self.cleaned_data["username"] = stored or username.lower()
        return super().clean()


class _ResumeLink:
    """Stands in for the stored file so the widget links to the download view."""

    def __init__(self, url, name):
        self.url = url
        self.name = name

    def __str__(self):
        return self.name


class ProtectedResumeInput(forms.ClearableFileInput):
    """File input whose "Currently:" link uses the student's own download view.

    Resumes live in private storage with no public media URL, so the default
    link to ``resume.url`` would 404.
    """

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        if self.is_initial(value):
            instance = getattr(value, "instance", None)
            display_name = getattr(instance, "resume_original_name", "") or value.name.rsplit("/", 1)[-1]
            context["widget"]["value"] = _ResumeLink(reverse("accounts:student_resume"), display_name)
        return context


class StudentProfileForm(forms.ModelForm):
    student_id = forms.CharField(max_length=30, label="Student ID")

    class Meta:
        model = Student
        fields = (
            "student_id",
            "fields_of_study",
            "classification",
            "level",
            "credentials",
            "experience",
            "advertisement",
            "seeking_employment",
            "resume",
        )
        widgets = {"resume": ProtectedResumeInput}


class ResumeUploadForm(forms.ModelForm):
    """Upload or replace a student's resume without touching other profile fields."""

    class Meta:
        model = Student
        fields = ("resume",)
        widgets = {"resume": ProtectedResumeInput}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["resume"].required = True


class FacultyProfileForm(forms.ModelForm):
    faculty_id = forms.CharField(max_length=30, label="Faculty ID")
    title = forms.CharField(max_length=100, label="Position")

    class Meta:
        model = Faculty
        fields = ("faculty_id", "department", "title")
