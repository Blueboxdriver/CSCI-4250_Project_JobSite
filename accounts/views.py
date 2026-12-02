from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from .filters import filter_students
from .forms import (
    FacultyProfileForm,
    FacultySignUpForm,
    ResumeUploadForm,
    StudentProfileForm,
    StudentSignUpForm,
)
from .models import Faculty, Student, User


def student_signup(request):
    if request.method == "POST":
        user_form = StudentSignUpForm(request.POST)
        profile_form = StudentProfileForm(request.POST, request.FILES)
        if user_form.is_valid() and profile_form.is_valid():
            with transaction.atomic():
                user = user_form.save(commit=False)
                user.role = User.Role.STUDENT
                user.save()
                profile = profile_form.save(commit=False)
                profile.user = user
                profile.save()

            login(request, user)
            return redirect("accounts:student_profile_edit")
    else:
        user_form = StudentSignUpForm()
        profile_form = StudentProfileForm()

    return render(request, "signup.html", {
        "user_form": user_form,
        "profile_form": profile_form,
        "student_user_form": user_form,
        "student_profile_form": profile_form,
        "faculty_user_form": FacultySignUpForm(prefix="user"),
        "faculty_profile_form": FacultyProfileForm(prefix="profile"),
        "signup_type": "student",
    })


def faculty_signup(request):
    if request.method == "POST":
        user_form = FacultySignUpForm(request.POST, prefix="user")
        profile_form = FacultyProfileForm(request.POST, prefix="profile")
        if user_form.is_valid() and profile_form.is_valid():
            with transaction.atomic():
                user = user_form.save(commit=False)
                user.role = User.Role.FACULTY
                user.save()
                profile = profile_form.save(commit=False)
                profile.user = user
                profile.save()

            login(request, user)
            return redirect("accounts:faculty_pending")
    else:
        user_form = FacultySignUpForm(prefix="user")
        profile_form = FacultyProfileForm(prefix="profile")

    return render(request, "signup.html", {
        "user_form": user_form,
        "profile_form": profile_form,
        "student_user_form": StudentSignUpForm(),
        "student_profile_form": StudentProfileForm(),
        "faculty_user_form": user_form,
        "faculty_profile_form": profile_form,
        "signup_type": "faculty",
    })


@login_required
def faculty_pending(request):
    if request.user.role != User.Role.FACULTY:
        raise PermissionDenied
    profile = Faculty.objects.filter(user=request.user).first()
    if profile and profile.is_approved:
        return redirect("jobs:list")
    return render(request, "faculty_pending.html", status=403)


@login_required
def post_login(request):
    if request.user.role == User.Role.FACULTY:
        faculty = Faculty.objects.filter(user=request.user).first()
        if not faculty or not faculty.is_approved:
            return redirect("accounts:faculty_pending")
    return redirect("jobs:list")


@login_required
@require_http_methods(["GET", "POST"])
def student_profile_edit(request):
    if request.user.role != User.Role.STUDENT:
        raise PermissionDenied
    profile = Student.objects.filter(user=request.user).first()
    if request.method == "POST":
        form = StudentProfileForm(request.POST, request.FILES, instance=profile)
        if form.is_valid():
            profile = form.save(commit=False)
            profile.user = request.user
            profile.save()
            return redirect("accounts:student_profile_edit")
    else:
        form = StudentProfileForm(instance=profile)
    return render(request, "accounts/student_profile_form.html", {"form": form})


@login_required
@require_http_methods(["GET", "POST"])
def faculty_profile_edit(request):
    _require_approved_faculty(request.user)
    profile = Faculty.objects.filter(user=request.user).first()
    if request.method == "POST":
        form = FacultyProfileForm(request.POST, instance=profile)
        if form.is_valid():
            profile = form.save(commit=False)
            profile.user = request.user
            profile.save()
            return redirect("accounts:faculty_profile_edit")
    else:
        form = FacultyProfileForm(instance=profile)
    return render(request, "accounts/faculty_profile_form.html", {"form": form})


def _require_approved_faculty(user):
    profile = Faculty.objects.filter(user=user).first()
    if user.role != User.Role.FACULTY or not profile or not profile.is_approved:
        raise PermissionDenied


@login_required
@require_http_methods(["GET"])
def student_list(request):
    _require_approved_faculty(request.user)
    students, filter_form = filter_students(_visible_students(), request.GET)
    return render(request, "accounts/student_list.html", {
        "students": students,
        "filter_form": filter_form,
        "filters_active": any(
            value.strip() for value in request.GET.values() if isinstance(value, str)
        ),
        "selected_classifications": [
            term.strip().lower()
            for value in request.GET.getlist("classification")
            for term in value.split(",")
            if term.strip()
        ],
    })


def _visible_students():
    """Students faculty may browse: active, student role, opted in."""
    return Student.objects.filter(
        seeking_employment=True,
        user__role=User.Role.STUDENT,
        user__is_active=True,
    ).select_related("user")


def _student_to_dict(request, student):
    return {
        "id": student.pk,
        "name": student.user.get_full_name() or student.user.username,
        "email": student.user.email,
        "major": student.fields_of_study,
        "skills": [s.strip() for s in student.credentials.split(",") if s.strip()],
        "classification": student.classification,
        "level": student.level,
        "has_resume": bool(student.resume),
        "detail_url": request.build_absolute_uri(
            reverse("accounts:student_detail", args=[student.pk])
        ),
    }


@login_required
@require_http_methods(["GET"])
def student_search_api(request):
    """JSON search over the student directory; same filters as student_list."""
    _require_approved_faculty(request.user)
    students, filter_form = filter_students(_visible_students(), request.GET)
    if filter_form.errors:
        return JsonResponse({"errors": filter_form.errors.get_json_data()}, status=400)
    results = [_student_to_dict(request, student) for student in students]
    return JsonResponse({"count": len(results), "results": results})


@login_required
@require_http_methods(["GET"])
def student_detail(request, student_id):
    _require_approved_faculty(request.user)
    student = get_object_or_404(
        Student.objects.select_related("user"),
        pk=student_id,
        seeking_employment=True,
        user__role=User.Role.STUDENT,
        user__is_active=True,
    )
    skills = [s.strip() for s in student.credentials.split(",") if s.strip()]
    return render(request, "accounts/student_detail.html", {"student": student, "skills": skills})


def _resume_response(student):
    if not student.resume:
        raise Http404("No resume has been uploaded.")
    try:
        handle = student.resume.open("rb")
    except FileNotFoundError:
        raise Http404("The resume file is missing.")
    download_name = student.resume_original_name or student.resume.name.rsplit("/", 1)[-1]
    response = FileResponse(handle, as_attachment=True, filename=download_name)
    response["Cache-Control"] = "private, no-store"
    return response


def _require_student(user):
    if user.role != User.Role.STUDENT:
        raise PermissionDenied


@login_required
@require_http_methods(["GET", "POST"])
def student_resume(request):
    """GET downloads the student's own resume; POST uploads or replaces it."""
    _require_student(request.user)
    profile = get_object_or_404(Student, user=request.user)
    if request.method == "GET":
        return _resume_response(profile)
    form = ResumeUploadForm(request.POST, request.FILES, instance=profile)
    if form.is_valid():
        form.save()
        return redirect("accounts:student_profile_edit")
    return render(
        request,
        "accounts/student_profile_form.html",
        {"form": StudentProfileForm(instance=profile), "resume_form": form},
        status=400,
    )


@login_required
@require_http_methods(["POST"])
def student_resume_delete(request):
    _require_student(request.user)
    profile = get_object_or_404(Student, user=request.user)
    profile.delete_resume()
    return redirect("accounts:student_profile_edit")


@login_required
@require_http_methods(["GET"])
def student_resume_download(request, student_id):
    """Approved faculty download the resume of a student who is seeking employment."""
    _require_approved_faculty(request.user)
    student = get_object_or_404(
        Student,
        pk=student_id,
        seeking_employment=True,
        user__role=User.Role.STUDENT,
        user__is_active=True,
    )
    return _resume_response(student)
