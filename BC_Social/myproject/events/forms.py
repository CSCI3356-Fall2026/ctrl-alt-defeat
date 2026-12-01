
from django import forms
from django.core.files.uploadedfile import UploadedFile
from django.utils import timezone

from .models import Event


class EventForm(forms.ModelForm):
    """Create and edit Boston College events."""

    date_time = forms.DateTimeField(
        label="Event date and time (Eastern Time)",
        input_formats=[
            "%Y-%m-%dT%H:%M",
            "%Y-%m-%dT%H:%M:%S",
        ],
        widget=forms.DateTimeInput(
            attrs={
                "type": "datetime-local",
                "class": "form-control",
            },
            format="%Y-%m-%dT%H:%M",
        ),
    )

    class Meta:
        model = Event

        fields = [
            "title",
            "date_time",
            "location",
            "description",
            "image",
        ]

        widgets = {
            "title": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "maxlength": 200,
                }
            ),
            "location": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "maxlength": 255,
                }
            ),
            "description": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 4,
                }
            ),
            "image": forms.ClearableFileInput(
                attrs={
                    "class": "form-control",
                    "accept": "image/jpeg,image/png,image/webp",
                }
            ),
        }

    def __init__(
        self,
        *args,
        require_future=True,
        **kwargs
    ):
        self.require_future = require_future
        super().__init__(*args, **kwargs)

        self.fields["image"].required = False
        self.fields["image"].help_text = (
            "Optional event flyer or photo. "
            "JPEG, PNG, or WebP, up to 5 MB."
        )

    def clean_title(self):
        return self._required_text("title", "title")

    def clean_location(self):
        return self._required_text("location", "location")

    def clean_description(self):
        return self._required_text(
            "description",
            "description"
        )

    def clean_date_time(self):
        value = self.cleaned_data["date_time"]

        if self.require_future and value <= timezone.now():
            raise forms.ValidationError(
                "Choose a start time in the future."
            )

        return value

    def clean_image(self):
        image = self.cleaned_data.get("image")
        # An unchanged photo is the saved file, not a new upload.
        if not isinstance(image, UploadedFile):
            return image

        if image.size > 5 * 1024 * 1024:
            raise forms.ValidationError(
                "The event photo must be 5 MB or smaller."
            )

        image_format = getattr(getattr(image, "image", None), "format", None)
        if image_format not in {"JPEG", "PNG", "WEBP"}:
            raise forms.ValidationError(
                "Please upload a JPEG, PNG, or WebP image."
            )

        return image

    def _required_text(self, field_name, label):
        value = (
            self.cleaned_data.get(field_name) or ""
        ).strip()

        if not value:
            raise forms.ValidationError(
                f"Enter a {label}."
            )

        return value
