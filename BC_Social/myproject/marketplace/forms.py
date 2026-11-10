
from django import forms

from .models import Listing


def validate_photo(photo):
    if photo is None:
        return photo

    if photo.size > 5 * 1024 * 1024:
        raise forms.ValidationError(
            "The photo must be 5 MB or smaller."
        )

    if photo.image.format not in {
        "JPEG", "MPO", "PNG", "WEBP"
    }:
        raise forms.ValidationError(
            "Please upload a JPEG, PNG, or WebP image."
        )

    # Some phone JPEG images are detected as MPO.
    if photo.image.format == "MPO":
        photo.name = (
            photo.name.rsplit(".", 1)[0] + ".jpg"
        )
        photo.content_type = "image/jpeg"

    return photo


class ListingForm(forms.ModelForm):
    condition = forms.ChoiceField(
        choices=[
            ("", "Select condition"),
            *Listing.Condition.choices
        ],
        required=True,
    )

    photo = forms.ImageField(
        required=True,
        help_text="JPEG, PNG, or WebP. Maximum 5 MB.",
    )

    class Meta:
        model = Listing
        fields = [
            "title",
            "description",
            "price",
            "category",
            "condition",
        ]

        widgets = {
            "description": forms.Textarea(
                attrs={"rows": 5}
            ),
            "price": forms.NumberInput(
                attrs={"min": "0", "step": "0.01"}
            ),
        }

    def clean_photo(self):
        return validate_photo(
            self.cleaned_data.get("photo")
        )


class EditListingForm(forms.ModelForm):
    photo = forms.ImageField(
        required=False,
        help_text=(
            "Optional: add another photo. "
            "Maximum 5 MB."
        ),
    )

    class Meta:
        model = Listing
        fields = [
            "title",
            "description",
            "price",
            "category",
            "condition",
        ]

        widgets = {
            "description": forms.Textarea(
                attrs={"rows": 5}
            ),
            "price": forms.NumberInput(
                attrs={"min": "0", "step": "0.01"}
            ),
        }

    def clean_photo(self):
        return validate_photo(
            self.cleaned_data.get("photo")
        )
