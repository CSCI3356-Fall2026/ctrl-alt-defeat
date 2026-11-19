from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.urls import reverse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import CoffeeChatRequestForm
from .models import CoffeeChatRequest
from .services import CoffeeChatRuleError, request_chat, respond_to_request

from .models import Industry, MentorProfile, current_senior_class_year


def mentor_list(request):
    """Coffee Chats home: opted-in upperclassmen, filterable by industry and major."""
    mentors = (
        MentorProfile.objects.filter(
            is_opted_in=True,
            user__is_active=True,
            class_year__gte=current_senior_class_year(),
            class_year__lte=current_senior_class_year() + 1,  # juniors + seniors
        )
        .select_related("user")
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
            messages.success(request, "Coffee chat request sent. Messaging opens once the mentor accepts.")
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
    return redirect("coffeechats:requests")
