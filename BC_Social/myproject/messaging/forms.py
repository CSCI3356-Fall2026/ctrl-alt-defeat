from django import forms
from django.contrib.auth import get_user_model


class MessageForm(forms.Form):
    recipient = forms.ModelChoiceField(
        queryset=get_user_model().objects.none(),
        empty_label="Choose a person",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    content = forms.CharField(
        label="Message",
        max_length=5000,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
    )

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        # Only allow active accounts other than the person sending the message.
        self.fields["recipient"].queryset = (
            get_user_model().objects.filter(is_active=True)
            .exclude(pk=user.pk).order_by("username")
        )
