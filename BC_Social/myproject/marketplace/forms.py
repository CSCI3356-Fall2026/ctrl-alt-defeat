from django import forms

from .models import Listing


class ListingForm(forms.ModelForm):
    condition = forms.ChoiceField(
        choices=[("", "Select condition"), *Listing.Condition.choices],
        required=True,
    )
    photo = forms.ImageField(
        required=True,
        help_text="JPEG, PNG, or WebP. Maximum 5 MB.",
    )

    class Meta:
        model = Listing
        fields = ["title", "description", "price", "category", "condition"]
        widgets = {
            "description": forms.Textarea(
                attrs={"rows": 5}
            ),
            "price": forms.NumberInput(
                attrs={"min": "0", "step": "0.01"}
            ),
        }

    def clean_photo(self):
        photo = self.cleaned_data["photo"]

        if photo.size > 5 * 1024 * 1024:
            raise forms.ValidationError(
                "The photo must be 5 MB or smaller."
            )

        if photo.image.format not in {"JPEG", "PNG", "WEBP"}:
            raise forms.ValidationError(
                "Please upload a JPEG, PNG, or WebP image."
            )

        return photo
