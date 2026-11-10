from django import forms
from django.contrib.auth import get_user_model

from connections.services import connections_of
from marketplace.models import Listing

from .services import MAX_MESSAGE_LENGTH


class MessageForm(forms.Form):
    recipient = forms.ModelChoiceField(
        queryset=get_user_model().objects.none(),
        empty_label="Choose a connection",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    content = forms.CharField(
        label="Message",
        max_length=MAX_MESSAGE_LENGTH,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
    )

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        # Only students you're connected with (Critical Requirement 7).
        self.fields["recipient"].queryset = (
            connections_of(user).exclude(pk=user.pk).order_by("first_name", "last_name", "username")
        )


class ReplyForm(forms.Form):
    content = forms.CharField(
        label="Message",
        max_length=MAX_MESSAGE_LENGTH,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3, "placeholder": "Write a message"}),
    )
    listing = forms.ModelChoiceField(
        queryset=Listing.objects.all(),
        required=False,
        widget=forms.HiddenInput,
    )
