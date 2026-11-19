from django import forms

from .models import CoffeeChatRequest


class CoffeeChatRequestForm(forms.ModelForm):
    class Meta:
        model = CoffeeChatRequest
        fields = ["note"]
        widgets = {
            "note": forms.Textarea(attrs={"class": "form-control", "rows": 4}),
        }
        labels = {"note": "What would you like to talk about?"}
