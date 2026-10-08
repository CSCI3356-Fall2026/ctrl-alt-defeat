from django.shortcuts import render

from .models import Industry, MentorProfile, current_senior_class_year


def mentor_list(request):
    """Coffee Chats home: opted-in upperclassmen, filterable by industry and major."""
    mentors = (
        MentorProfile.objects.filter(
            is_opted_in=True,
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
