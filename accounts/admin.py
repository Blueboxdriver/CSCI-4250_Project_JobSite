from django.contrib import admin
from django.contrib.admin.widgets import AdminFileWidget
from django.contrib.auth.admin import UserAdmin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404
from django.urls import path, reverse

from .forms import _ResumeLink
from .models import Faculty, Student, User
from .views import _resume_response


@admin.register(User)
class CampusUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ("Campus Role", {"fields": ("role",)}),
    )


class AdminResumeInput(AdminFileWidget):
    """Admin file input whose "Currently:" link goes through the staff download view.

    Resumes are private and have no public media URL, so the default link 404s.
    """

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        instance = getattr(value, "instance", None)
        if self.is_initial(value) and instance is not None and instance.pk:
            display_name = instance.resume_original_name or value.name.rsplit("/", 1)[-1]
            context["widget"]["value"] = _ResumeLink(
                reverse("admin:accounts_student_resume", args=[instance.pk]),
                display_name,
            )
        return context


@admin.register(Student)
class StudentAdmin(admin.ModelAdmin):
    list_display = ("__str__", "fields_of_study", "classification", "level", "seeking_employment")
    list_filter = ("seeking_employment", "classification", "level")
    list_select_related = ("user",)
    search_fields = ("user__username", "user__first_name", "user__last_name", "fields_of_study")

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.name == "resume":
            kwargs["widget"] = AdminResumeInput
        return super().formfield_for_dbfield(db_field, request, **kwargs)

    def get_urls(self):
        custom = [
            path(
                "<int:student_id>/resume/",
                self.admin_site.admin_view(self.resume_download),
                name="accounts_student_resume",
            ),
        ]
        return custom + super().get_urls()

    def resume_download(self, request, student_id):
        if not self.has_view_permission(request):
            raise PermissionDenied
        return _resume_response(get_object_or_404(Student, pk=student_id))


@admin.register(Faculty)
class FacultyAdmin(admin.ModelAdmin):
    list_display = ("user", "faculty_id", "department", "title", "is_approved")
    list_filter = ("is_approved",)
    list_editable = ("is_approved",)
    list_select_related = ("user",)
