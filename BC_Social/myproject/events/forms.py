
from django import forms
from django.core.files.uploadedfile import UploadedFile
from django.utils import timezone

from .models import Event
from clubs.models import Club


class EventForm(forms.ModelForm):
    """Create and edit Boston College events."""

    event_type = forms.ChoiceField(
    choices=[
        ("individual", "Individual Event"),
        ("club", "Club Event"),
    ],
    initial="individual",
    widget=forms.Select(attrs={"class": "form-control"}),
    )

    club = forms.ModelChoiceField(
        queryset=Club.objects.none(),
        required=False,
        empty_label="Select a club",
        widget=forms.Select(attrs={"class": "form-control"}),
    )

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
            "event_type",
            "club",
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

    def __init__(self, *args, require_future=True, user=None, **kwargs):
        self.require_future = require_future
        super().__init__(*args, **kwargs)

        self.fields["image"].required = False
        self.fields["image"].help_text = (
            "Optional event flyer or photo. JPEG, PNG, or WebP, up to 5 MB."
        )

        # Only show clubs managed by the current user
        if user is not None and user.is_authenticated:
            self.fields["club"].queryset = Club.objects.filter(
                memberships__user=user,
                memberships__role="admin",
            ).order_by("name")

        # Prevent changing event type or club when editing
        if self.instance.pk:
            self.fields.pop("event_type")
            self.fields.pop("club")

        # Users without admin permissions can only create Individual Events
        elif not self.fields["club"].queryset.exists():
            self.fields["event_type"].choices = [
                ("individual", "Individual Event"),
            ]
    def clean(self):
        cleaned_data = super().clean()

        # Event type and club cannot be changed when editing
        if self.instance.pk:
            return cleaned_data

        event_type = cleaned_data.get("event_type")
        club = cleaned_data.get("club")

        if event_type == "club" and not club:
            self.add_error("club", "Please select a club.")

        elif event_type == "individual":
            cleaned_data["club"] = None

        return cleaned_data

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
