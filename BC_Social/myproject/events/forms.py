from django import forms
from django.utils import timezone

from .models import Event


class EventForm(forms.ModelForm):
    """Create or edit an event. The creator always comes from the signed-in user."""

    date_time = forms.DateTimeField(
        label="Date and time (UTC)",
        input_formats=["%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S"],
        widget=forms.DateTimeInput(
            attrs={"type": "datetime-local", "class": "form-control"},
            format="%Y-%m-%dT%H:%M",
        ),
    )

    class Meta:
        model = Event
        fields = ["title", "date_time", "location", "description"]
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control", "maxlength": 200}),
            "location": forms.TextInput(attrs={"class": "form-control", "maxlength": 255}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 4}),
        }

    def __init__(self, *args, require_future=True, **kwargs):
        self.require_future = require_future
        super().__init__(*args, **kwargs)

    def clean_title(self):
        return self._required_text("title", "title")

    def clean_location(self):
        return self._required_text("location", "location")

    def clean_description(self):
        return self._required_text("description", "description")

    def clean_date_time(self):
        value = self.cleaned_data["date_time"]
        if self.require_future and value <= timezone.now():
            raise forms.ValidationError("Choose a start time in the future. Times are saved in UTC.")
        return value

    def _required_text(self, field_name, label):
        value = (self.cleaned_data.get(field_name) or "").strip()
        if not value:
            raise forms.ValidationError(f"Enter a {label}.")
        return value
