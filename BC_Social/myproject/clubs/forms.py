from django import forms
from .models import Club


class ClubForm(forms.ModelForm):

    class Meta:
        model = Club

        fields = [
            "name",
            "category",
            "description",
            "image",
        ]

        widgets = {
            "name": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Enter your club name",
            }),

            "category": forms.Select(attrs={
                "class": "form-select",
            }),

            "description": forms.Textarea(attrs={
                "class": "form-control",
                "rows": 5,
                "placeholder": "Describe your club and its purpose...",
            }),

            "image": forms.ClearableFileInput(attrs={
                "class": "form-control",
                "accept": "image/*",
            }),
        }
