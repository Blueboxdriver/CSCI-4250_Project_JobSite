"""Search and filtering for the faculty-facing student directory.

Faculty can narrow the list of students who are seeking employment by
query-string parameters, for example::

    /accounts/students/?major=computer+science&skills=python,sql&classification=senior

Supported parameters (all optional, combined with AND):

``q``
    Free-text search across name, email, major, skills, experience and
    the student's self-description.
``major``
    Case-insensitive substring match on ``fields_of_study``.
``skills``
    Comma-separated list of skills. A student must list *every* skill
    (case-insensitive substring match on ``credentials``).
``classification``
    One or more of freshman/sophomore/junior/senior/graduate. Repeat the
    parameter or comma-separate values to match any of them.
``level``
    ``undergrad`` or ``grad``.
``has_resume``
    ``true``/``false`` to keep only students with (or without) a resume.
``sort``
    ``name`` (default), ``-name``, ``classification`` or ``major``.
"""

from django import forms
from django.db.models import Q

from .models import Student

CLASSIFICATION_CHOICES = Student._meta.get_field("classification").choices
LEVEL_CHOICES = Student._meta.get_field("level").choices

SORT_FIELDS = {
    "name": ("user__last_name", "user__first_name", "user__username"),
    "-name": ("-user__last_name", "-user__first_name", "-user__username"),
    "major": ("fields_of_study", "user__username"),
    "classification": ("classification", "user__username"),
}
DEFAULT_SORT = ("user__username",)


def _split_terms(value):
    """Split a comma-separated string into trimmed, non-empty terms."""
    return [term.strip() for term in (value or "").split(",") if term.strip()]


class _CommaSeparatedMultipleChoiceField(forms.MultipleChoiceField):
    """Accepts ``?x=a&x=b`` as well as ``?x=a,b``."""

    def to_python(self, value):
        values = super().to_python(value)
        expanded = []
        for item in values:
            expanded.extend(term.lower() for term in _split_terms(item))
        return expanded


class StudentFilterForm(forms.Form):
    q = forms.CharField(required=False, max_length=200)
    major = forms.CharField(required=False, max_length=200)
    skills = forms.CharField(required=False, max_length=500)
    classification = _CommaSeparatedMultipleChoiceField(
        required=False, choices=CLASSIFICATION_CHOICES
    )
    level = forms.ChoiceField(
        required=False, choices=[("", "Any")] + list(LEVEL_CHOICES)
    )
    has_resume = forms.NullBooleanField(required=False)
    sort = forms.ChoiceField(
        required=False,
        choices=[("", "Default")] + [(key, key) for key in SORT_FIELDS],
    )

    def clean_skills(self):
        return _split_terms(self.cleaned_data.get("skills"))

    def clean_major(self):
        return (self.cleaned_data.get("major") or "").strip()

    def clean_q(self):
        return (self.cleaned_data.get("q") or "").strip()

    def clean_has_resume(self):
        raw = str(self.data.get("has_resume", "") or "").strip().lower()
        if raw not in ("", "true", "false", "1", "0"):
            raise forms.ValidationError('Use "true" or "false".')
        return self.cleaned_data.get("has_resume")


def apply_student_filters(queryset, cleaned_data):
    """Return ``queryset`` narrowed by validated ``StudentFilterForm`` data."""
    query = cleaned_data.get("q")
    if query:
        for word in query.split():
            queryset = queryset.filter(
                Q(user__first_name__icontains=word)
                | Q(user__last_name__icontains=word)
                | Q(user__username__icontains=word)
                | Q(fields_of_study__icontains=word)
                | Q(credentials__icontains=word)
                | Q(experience__icontains=word)
                | Q(advertisement__icontains=word)
            )

    major = cleaned_data.get("major")
    if major:
        queryset = queryset.filter(fields_of_study__icontains=major)

    for skill in cleaned_data.get("skills") or []:
        queryset = queryset.filter(credentials__icontains=skill)

    classifications = cleaned_data.get("classification")
    if classifications:
        queryset = queryset.filter(classification__in=classifications)

    level = cleaned_data.get("level")
    if level:
        queryset = queryset.filter(level=level)

    has_resume = cleaned_data.get("has_resume")
    if has_resume is True:
        queryset = queryset.exclude(resume__isnull=True).exclude(resume="")
    elif has_resume is False:
        queryset = queryset.filter(Q(resume__isnull=True) | Q(resume=""))

    sort = cleaned_data.get("sort")
    return queryset.order_by(*SORT_FIELDS.get(sort, DEFAULT_SORT))


def filter_students(queryset, params):
    """Validate ``params`` (e.g. ``request.GET``) and filter ``queryset``.

    Returns ``(queryset, form)``. When the parameters are invalid the
    queryset is returned unfiltered (default ordering) and ``form.errors``
    describes the problem.
    """
    form = StudentFilterForm(params)
    if form.is_valid():
        return apply_student_filters(queryset, form.cleaned_data), form
    return queryset.order_by(*DEFAULT_SORT), form
