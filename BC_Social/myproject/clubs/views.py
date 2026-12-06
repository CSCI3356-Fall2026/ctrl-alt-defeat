from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.db import transaction

from .models import Club, ClubMembership
from django.db.models import Q, Count
from .forms import ClubForm

from django.views.decorators.http import require_POST
from django.core.exceptions import PermissionDenied

from django.utils import timezone

def check_club_admin(user, club):

    is_admin = ClubMembership.objects.filter(
        user=user,
        club=club,
        role="admin"
    ).exists()

    if not is_admin:
        raise PermissionDenied(
            "Only club administrators can perform this action."
        )

@login_required(login_url="home")
def home(request):

    memberships = ClubMembership.objects.filter(
        user=request.user
    )

    joined_club_ids = memberships.values_list(
        "club_id", flat=True
    )

    clubs = Club.objects.filter(
        id__in=joined_club_ids
    ).annotate(
        member_count=Count("memberships")
    ).order_by("-created_at")

    admin_club_ids = memberships.filter(
        role="admin"
    ).values_list("club_id", flat=True)

    return render(request, "clubs/home.html", {
        "clubs": clubs,
        "admin_club_ids": set(admin_club_ids),
    })


@login_required(login_url="home")
def explore(request):

    search = request.GET.get("search", "").strip()
    category = request.GET.get("category", "")

    clubs = Club.objects.annotate(
        member_count=Count("memberships")
    ).order_by("-created_at")

    # Search clubs
    if search:
        clubs = clubs.filter(
            Q(name__icontains=search) |
            Q(description__icontains=search)
        )

    # Filter clubs by category
    if category:
        clubs = clubs.filter(category=category)

    # Get joined clubs
    joined_club_ids = ClubMembership.objects.filter(
        user=request.user
    ).values_list("club_id", flat=True)

    # Get clubs managed by the current user
    admin_club_ids = ClubMembership.objects.filter(
        user=request.user,
        role="admin"
    ).values_list("club_id", flat=True)

    return render(request, "clubs/explore.html", {
        "clubs": clubs,
        "search": search,
        "category": category,
        "categories": Club.CATEGORY_CHOICES,
        "joined_club_ids": set(joined_club_ids),
        "admin_club_ids": set(admin_club_ids),
    })

@login_required(login_url="home")
def create(request):

    if request.method == "POST":

        form = ClubForm(request.POST, request.FILES)

        if form.is_valid():

            with transaction.atomic():

                club = form.save(commit=False)

                club.creator = request.user

                club.save()

                ClubMembership.objects.create(
                    user=request.user,
                    club=club,
                    role="admin"
                )

            return redirect("clubs_detail", club_id=club.id)

    else:
        form = ClubForm()

    return render(request, "clubs/create.html", {
        "form": form,
    })


@login_required(login_url="home")
def detail(request, club_id):

    club = get_object_or_404(Club, id=club_id)

    memberships = club.memberships.select_related(
        "user"
    ).order_by("role", "joined_at")

    current_membership = memberships.filter(
        user=request.user
    ).first()

    is_member = current_membership is not None

    is_admin = (
        is_member and current_membership.role == "admin"
    )

    upcoming_events = club.events.filter(
        date_time__gt=timezone.now()
    ).order_by("date_time")

    return render(request, "clubs/detail.html", {
        "club": club,
        "memberships": memberships,
        "member_count": memberships.count(),
        "is_member": is_member,
        "is_admin": is_admin,
        "upcoming_events": upcoming_events,
    })

@login_required(login_url="home")
@require_POST
def join_club(request, club_id):

    club = get_object_or_404(Club, id=club_id)

    ClubMembership.objects.get_or_create(
        user=request.user,
        club=club,
        defaults={"role": "member"}
    )

    if request.POST.get("source") == "detail":
        return redirect("clubs_detail", club_id=club.id)

    return redirect("clubs_explore")


@login_required(login_url="home")
@require_POST
def leave_club(request, club_id):

    club = get_object_or_404(Club, id=club_id)

    membership = ClubMembership.objects.filter(
        user=request.user,
        club=club
    ).first()

    if membership is not None:

        if membership.role == "admin":
            raise PermissionDenied(
                "Club administrators cannot leave their club."
            )

        membership.delete()

    if request.POST.get("source") == "detail":
        return redirect("clubs_detail", club_id=club.id)

    return redirect("clubs_explore")

@login_required(login_url="home")
def edit_club(request, club_id):

    club = get_object_or_404(Club, id=club_id)

    check_club_admin(request.user, club)

    if request.method == "POST":

        form = ClubForm(
            request.POST,
            request.FILES,
            instance=club
        )

        if form.is_valid():

            form.save()

            return redirect(
                "clubs_detail",
                club_id=club.id
            )

    else:

        form = ClubForm(instance=club)

    return render(request, "clubs/edit.html", {
        "club": club,
        "form": form,
    })

@login_required(login_url="home")
@require_POST
def remove_member(request, club_id, membership_id):

    club = get_object_or_404(Club, id=club_id)

    check_club_admin(request.user, club)

    membership = get_object_or_404(
        ClubMembership,
        id=membership_id,
        club=club
    )

    if membership.role == "admin":

        raise PermissionDenied(
            "Club administrators cannot be removed."
        )

    membership.delete()

    return redirect(
        "clubs_detail",
        club_id=club.id
    )


@login_required(login_url="home")
def delete_club(request, club_id):

    club = get_object_or_404(Club, id=club_id)

    check_club_admin(request.user, club)

    if request.method == "POST":

        club.delete()

        return redirect("clubs_home")

    return render(request, "clubs/delete.html", {
        "club": club,
        "member_count": club.memberships.count(),
    })


@login_required(login_url="home")
@require_POST
def make_admin(request, club_id, membership_id):

    with transaction.atomic():

        club = get_object_or_404(
            Club.objects.select_for_update(),
            id=club_id
        )

        check_club_admin(request.user, club)

        membership = get_object_or_404(
            ClubMembership,
            id=membership_id,
            club=club,
            role="member"
        )

        membership.role = "admin"
        membership.save(update_fields=["role"])

    return redirect("clubs_detail", club_id=club.id)



@login_required(login_url="home")
@require_POST
def transfer_admin(request, club_id, membership_id):

    with transaction.atomic():

        club = get_object_or_404(
            Club.objects.select_for_update(),
            id=club_id
        )

        check_club_admin(request.user, club)

        current_admin = get_object_or_404(
            ClubMembership,
            user=request.user,
            club=club,
            role="admin"
        )

        new_admin = get_object_or_404(
            ClubMembership,
            id=membership_id,
            club=club,
            role="member"
        )

        # Promote the selected member
        new_admin.role = "admin"
        new_admin.save(update_fields=["role"])

        # Demote the current administrator
        current_admin.role = "member"
        current_admin.save(update_fields=["role"])

    return redirect("clubs_detail", club_id=club.id)