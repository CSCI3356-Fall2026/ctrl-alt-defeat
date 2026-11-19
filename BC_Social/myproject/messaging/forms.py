from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Q

from connections.services import connections_of
from marketplace.models import Listing

from .services import MAX_MESSAGE_LENGTH
from .models import Conversation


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
    category = forms.ChoiceField(choices=Conversation.Category.choices, required=False, widget=forms.HiddenInput)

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


class MarketplaceMessageForm(MessageForm):
    listing = forms.ModelChoiceField(
        queryset=Listing.objects.none(),
        empty_label="Choose your listing or their listing",
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, user=user, **kwargs)
        self.user = user
        self.fields["listing"].queryset = Listing.objects.filter(
            Q(seller=user) | Q(seller__in=connections_of(user)), is_sold=False,
        ).select_related("seller")
        self.order_fields(["recipient", "listing", "content"])

    def clean(self):
        cleaned = super().clean()
        recipient, listing = cleaned.get("recipient"), cleaned.get("listing")
        if recipient and listing and listing.seller_id not in (self.user.pk, recipient.pk):
            self.add_error("listing", "Choose a listing owned by you or the person you are messaging.")
        return cleaned
