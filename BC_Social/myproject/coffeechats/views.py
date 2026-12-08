from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.db import transaction
from django.urls import reverse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .forms import CoffeeChatRequestForm, MentorSettingsForm, ExperienceFormSet
from .models import CoffeeChatRequest
from .services import CoffeeChatRuleError, request_chat, respond_to_request

from .models import Industry, MentorProfile, current_senior_class_year


def _mentor_status(user):
    """(is_mentor, can_become_mentor) for the signed-in student."""
    account = getattr(user, "profile", None)
    years = {str(current_senior_class_year()), str(current_senior_class_year() + 1)}
    is_mentor = MentorProfile.objects.filter(user=user).exists()
    return is_mentor, account is not None and str(account.class_year) in years


@login_required(login_url="home")
def mentor_list(request):
    """Coffee Chats home: opted-in upperclassmen, filterable by industry and major."""
    mentors = (
        MentorProfile.objects.filter(
            is_opted_in=True,
            user__is_active=True,
            class_year__gte=current_senior_class_year(),
            class_year__lte=current_senior_class_year() + 1,  # juniors + seniors
        )
        .select_related("user", "user__profile")
        .prefetch_related("experiences")
    )

    # Build the major dropdown from the majors mentors actually have.
    all_majors = sorted({m for mentor in mentors for m in mentor.major_list})

    industry = request.GET.get("industry", "")
    major = request.GET.get("major", "")

    if industry in Industry.values:
        mentors = mentors.filter(experiences__industry=industry).distinct()
    else:
        industry = ""
    if major:
        mentors = mentors.filter(majors__icontains=major)

    mentors = list(mentors)
    is_mentor, can_mentor = _mentor_status(request.user)
    if request.user.is_authenticated:
        requests = CoffeeChatRequest.objects.filter(student=request.user).order_by("-created_at", "-pk")
        latest = {}
        for item in requests:
            latest.setdefault(item.mentor_id, item)
        for mentor in mentors:
            mentor.chat_request = latest.get(mentor.pk)

    return render(
        request,
        "coffeechats/mentor_list.html",
        {
            "mentors": mentors,
            "industries": Industry.choices,
            "all_majors": all_majors,
            "selected_industry": industry,
            "selected_major": major,
            "is_filtered": bool(industry or major),
            "is_mentor": is_mentor,
            "can_mentor": can_mentor,
            "pending_for_me": CoffeeChatRequest.objects.filter(
                mentor__user=request.user, status=CoffeeChatRequest.Status.PENDING,
            ).count(),
        },
    )


@login_required(login_url="home")
def create_request(request, mentor_id):
    mentor = get_object_or_404(MentorProfile.objects.select_related("user"), pk=mentor_id)
    form = CoffeeChatRequestForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            request_chat(request.user, mentor, form.cleaned_data["note"])
        except CoffeeChatRuleError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Coffee chat request sent. It's in your Coffee Chats messages, marked pending until the mentor accepts.")
            return redirect("coffeechats:requests")
    return render(request, "coffeechats/request_form.html", {"mentor": mentor, "form": form})


@login_required(login_url="home")
def requests(request):
    return render(request, "coffeechats/requests.html", {
        "incoming": CoffeeChatRequest.objects.filter(mentor__user=request.user).select_related("student"),
        "outgoing": CoffeeChatRequest.objects.filter(student=request.user).select_related("mentor__user"),
    })


@login_required(login_url="home")
@require_POST
def respond(request, pk, action):
    chat_request = get_object_or_404(
        CoffeeChatRequest, pk=pk, mentor__user=request.user,
    )
    if action not in ("accept", "decline"):
        raise Http404
    try:
        chat_request = respond_to_request(chat_request, request.user, accept=action == "accept")
    except CoffeeChatRuleError as error:
        messages.error(request, str(error))
    else:
        if action == "accept":
            messages.success(request, "Coffee chat accepted. Message each other to arrange a time.")
            return redirect(reverse("messaging_conversation", args=[chat_request.student_id]) + "?category=coffee_chats")
        messages.success(request, "Coffee chat request declined.")
    target = request.POST.get("next")
    if target and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(target)
    return redirect("coffeechats:requests")


@login_required(login_url="home")
def mentor_settings(request):
    account = getattr(request.user, "profile", None)
    mentor = MentorProfile.objects.filter(user=request.user).first()
    years = (current_senior_class_year(), current_senior_class_year() + 1)
    eligible = account is not None and str(account.class_year) in {str(year) for year in years}
    if not eligible:
        return render(request, "coffeechats/mentor_settings.html", {"eligible": False}, status=403)

    instance = mentor or MentorProfile(user=request.user)
    # Identity comes from My Profile; mentor settings cannot change it or another user's profile.
    instance.class_year = int(account.class_year)
    instance.majors = ", ".join(value for value in (account.major, account.major2) if value)
    form = MentorSettingsForm(request.POST if request.method == "POST" else None, instance=instance)
    experiences = ExperienceFormSet(request.POST if request.method == "POST" else None, instance=instance)
    if request.method == "POST":
        valid_form = form.is_valid()
        valid_experiences = experiences.is_valid()
        if valid_form and valid_experiences:
            with transaction.atomic():
                mentor = form.save()
                experiences.instance = mentor
                experiences.save()
            messages.success(request, "Mentor settings saved. " + (
                "Your profile is visible in Coffee Chats." if mentor.is_opted_in else "Your mentor profile is hidden from the directory."
            ))
            return redirect("coffeechats:mentor_settings")
    return render(request, "coffeechats/mentor_settings.html", {
        "eligible": True, "mentor": mentor, "form": form, "experiences": experiences,
        "account": account,
    })


@login_required(login_url="home")
@require_POST
def delete_mentor(request):
    """Remove the signed-in student's mentor profile so they can sign up again."""
    mentor = MentorProfile.objects.filter(user=request.user).first()
    if mentor is None:
        messages.error(request, "You don't have a mentor profile to delete.")
        return redirect("coffeechats:mentor_list")
    mentor.delete()
    messages.success(
        request,
        "Your mentor profile has been deleted. You can become a mentor again whenever you want.",
    )
    return redirect("coffeechats:mentor_list")
