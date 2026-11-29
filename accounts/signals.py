from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver
from django.utils import timezone

from .models import Student


@receiver(pre_save, sender=Student)
def track_resume_changes(sender, instance, **kwargs):
    """Remember the previously stored file and record metadata for new uploads."""
    previous_name = ""
    if instance.pk:
        previous_name = (
            Student.objects.filter(pk=instance.pk).values_list("resume", flat=True).first() or ""
        )
    instance._previous_resume_name = previous_name

    current_name = instance.resume.name if instance.resume else ""
    if not current_name:
        instance.resume_original_name = ""
        instance.resume_uploaded_at = None
    elif not getattr(instance.resume, "_committed", True):
        # A new file is about to be written to storage.
        instance.resume_original_name = current_name.rsplit("/", 1)[-1][:255]
        instance.resume_uploaded_at = timezone.now()


@receiver(post_save, sender=Student)
def remove_replaced_resume(sender, instance, **kwargs):
    """Delete the old file from storage once it has been replaced or cleared."""
    previous_name = getattr(instance, "_previous_resume_name", "")
    current_name = instance.resume.name if instance.resume else ""
    if previous_name and previous_name != current_name:
        instance.resume.storage.delete(previous_name)
    instance._previous_resume_name = current_name


@receiver(post_delete, sender=Student)
def remove_resume_with_profile(sender, instance, **kwargs):
    if instance.resume:
        instance.resume.storage.delete(instance.resume.name)
