from django import forms

from .models import JobPosting


class JobPostingForm(forms.ModelForm):
    """Form for faculty to create postings; ownership is assigned by the view."""

    class Meta:
        model = JobPosting
        fields = ("title", "department", "description", "start_date", "end_date")
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateInput(attrs={"type": "date"}),
        }

    def clean(self):
        cleaned_data = super().clean()
        start_date = cleaned_data.get("start_date")
        end_date = cleaned_data.get("end_date")
        if start_date and end_date and end_date < start_date:
            self.add_error("end_date", "The end date must be on or after the start date.")
        return cleaned_data
