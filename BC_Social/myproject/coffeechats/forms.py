from django import forms

from .models import CoffeeChatRequest, MentorProfile, Experience


class CoffeeChatRequestForm(forms.ModelForm):
    class Meta:
        model = CoffeeChatRequest
        fields = ["note"]
        widgets = {
            "note": forms.Textarea(attrs={"class": "form-control", "rows": 4}),
        }
        labels = {"note": "What would you like to talk about?"}


class MentorSettingsForm(forms.ModelForm):
    class Meta:
        model = MentorProfile
        fields = ["happy_to_talk_about", "availability", "is_opted_in", "accepting_requests"]
        labels = {
            "happy_to_talk_about": "What can you help students with?",
            "availability": "When are you usually available?",
            "is_opted_in": "Show my mentor profile in Coffee Chats",
            "accepting_requests": "Accept new coffee chat requests",
        }
        widgets = {
            "happy_to_talk_about": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "availability": forms.Textarea(attrs={"class": "form-control", "rows": 2, "placeholder": "For example: Tuesdays after 3 PM, on campus or by video"}),
        }


class ExperienceForm(forms.ModelForm):
    class Meta:
        model = Experience
        fields = ["company", "role", "industry", "term"]
        labels = {"company": "Company or organization", "term": "When"}
        widgets = {
            "company": forms.TextInput(attrs={"class": "form-control"}),
            "role": forms.TextInput(attrs={"class": "form-control"}),
            "industry": forms.Select(attrs={"class": "form-select"}),
            "term": forms.TextInput(attrs={"class": "form-control", "placeholder": "Summer 2026"}),
        }


class OwnedExperienceFormSet(forms.BaseInlineFormSet):
    def add_fields(self, form, index):
        super().add_fields(form, index)
        form.fields["id"].queryset = self.get_queryset()


ExperienceFormSet = forms.inlineformset_factory(
    MentorProfile, Experience, form=ExperienceForm, formset=OwnedExperienceFormSet, extra=0,
    min_num=1, validate_min=True, max_num=10, validate_max=True, can_delete=True,
)
