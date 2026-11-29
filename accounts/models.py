import uuid
from pathlib import PurePath

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import models

RESUME_ALLOWED_EXTENSIONS = ("pdf", "doc", "docx")
RESUME_MAX_UPLOAD_BYTES = 5 * 1024 * 1024


def resume_upload_to(instance, filename):
    """Store each resume under the owner's folder with an unguessable name."""
    extension = PurePath(filename).suffix.lower()
    return f"resumes/{instance.user_id}/{uuid.uuid4().hex}{extension}"


def validate_resume_size(file):
    if file.size > RESUME_MAX_UPLOAD_BYTES:
        limit_mb = RESUME_MAX_UPLOAD_BYTES // (1024 * 1024)
        raise ValidationError(f"Resume files must be {limit_mb} MB or smaller.")


# Leading bytes for each allowed format, so a renamed file of another type is rejected.
_RESUME_SIGNATURES = {
    "pdf": (b"%PDF-",),
    "docx": (b"PK\x03\x04",),
    "doc": (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",),
}


def validate_resume_content(file):
    extension = PurePath(file.name).suffix.lower().lstrip(".")
    signatures = _RESUME_SIGNATURES.get(extension)
    if not signatures:
        return  # FileExtensionValidator reports unsupported extensions.
    position = file.tell() if hasattr(file, "tell") else 0
    file.seek(0)
    header = file.read(8)
    file.seek(position)
    if not any(header.startswith(signature) for signature in signatures):
        raise ValidationError("The resume file's contents do not match its file type.")


# for DB
class User(AbstractUser):

    class Role(models.TextChoices):
        STUDENT = "student", "Student"
        FACULTY = "faculty", "Faculty"

    role = models.CharField(
        max_length=50,
        choices=Role.choices,
        default=Role.STUDENT
    )


class Student(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="student_profile"
    )
    student_id = models.CharField(max_length=30, blank=True, default="")
    credentials = models.TextField(blank=True, default="")
    experience = models.TextField(blank=True, default="")
    advertisement = models.TextField(blank=True, default="")
    seeking_employment = models.BooleanField(default=False)
    resume = models.FileField(
        upload_to=resume_upload_to,
        blank=True,
        null=True,
        validators=[
            FileExtensionValidator(allowed_extensions=RESUME_ALLOWED_EXTENSIONS),
            validate_resume_size,
            validate_resume_content,
        ],
    )
    resume_original_name = models.CharField(max_length=255, blank=True, default="")
    resume_uploaded_at = models.DateTimeField(blank=True, null=True)

    fields_of_study = models.CharField(max_length=500)

    classification = models.CharField(
        max_length=10,
        choices=[
            ("freshman", "Freshman"),
            ("sophomore", "Sophomore"),
            ("junior", "Junior"),
            ("senior", "Senior"),
            ("graduate", "Graduate"),
        ],
    )

    level = models.CharField(
        max_length=12,
        choices=[
            ("undergrad", "Undergraduate"),
            ("grad", "Graduate"),
        ],
    )

    def __str__(self):
        return self.user.username

    @property
    def has_resume(self):
        return bool(self.resume)

    def delete_resume(self):
        """Clear the resume; the post_save signal removes the stored file."""
        self.resume = None
        self.save(update_fields=["resume", "resume_original_name", "resume_uploaded_at"])


class Faculty(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="faculty_profile",
    )
    faculty_id = models.CharField(max_length=30, blank=True, default="")
    department = models.CharField(max_length=100, blank=True, default="")
    title = models.CharField(max_length=100, blank=True, default="")
    is_approved = models.BooleanField(default=False)

    def __str__(self):
        return self.user.get_full_name() or self.user.username
# Create your models here.
