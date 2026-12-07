from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponseForbidden
from django.views.decorators.http import require_http_methods, require_POST

from .models import Club, ClubMembership
from django.db.models import Q, Count
from .forms import ClubForm
from .chat import ClubChatError, mark_read, messages_for, post_message

from django.core.exceptions import PermissionDenied

from django.utils import timezone
from django.contrib import messages
from django.utils.http import url_has_allowed_host_and_scheme


def admin_count(club):
    return ClubMembership.objects.filter(club=club, role="admin").count()


def _back_to(request, club):
    """Return to the page the form was on (only within this site), else the club page."""
    target = request.POST.get("next")
    if target and url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(target)
    return redirect("clubs_detail", club_id=club.id)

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

    # Members who hid this club from their profile stay off the public list.
    # Admins still see everyone, since they manage the roster.
    if is_admin:
        visible_memberships = memberships
    else:
        visible_memberships = memberships.filter(
            Q(show_on_profile=True) | Q(user=request.user)
        )
    total_members = memberships.count()
    admins = admin_count(club)

    upcoming_events = club.events.filter(
        date_time__gt=timezone.now()
    ).order_by("date_time")

    return render(request, "clubs/detail.html", {
        "club": club,
        "memberships": visible_memberships,
        "member_count": total_members,
        "private_member_count": total_members - visible_memberships.count(),
        "current_membership": current_membership,
        "admin_count": admins,
        "can_step_down": is_admin and admins > 1,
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

        if membership.role == "admin" and admin_count(club) <= 1:
            messages.error(
                request,
                "You're the only admin. Make another member an admin "
                "(or transfer your role) before leaving the club.",
            )
            return redirect("clubs_detail", club_id=club.id)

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

    messages.success(request, "That member was removed from the club and its chat.")
    return _back_to(request, club)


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

@login_required(login_url="home")
@require_POST
def set_profile_visibility(request, club_id):
    """Show or hide one of your clubs on your profile (and the public member list)."""
    club = get_object_or_404(Club, id=club_id)
    membership = get_object_or_404(ClubMembership, user=request.user, club=club)
    membership.show_on_profile = request.POST.get("show") == "1"
    membership.save(update_fields=["show_on_profile"])
    if membership.show_on_profile:
        messages.success(request, f"{club.name} now shows on your profile.")
    else:
        messages.success(request, f"{club.name} is hidden from your profile and the public member list.")
    return _back_to(request, club)


@login_required(login_url="home")
@require_POST
def step_down(request, club_id):
    """An admin gives up the admin role. Allowed only while another admin remains."""
    with transaction.atomic():
        club = get_object_or_404(Club.objects.select_for_update(), id=club_id)
        membership = get_object_or_404(ClubMembership, user=request.user, club=club, role="admin")
        if admin_count(club) <= 1:
            messages.error(
                request,
                "You're the only admin. Make another member an admin before stepping down.",
            )
            return redirect("clubs_detail", club_id=club.id)
        membership.role = "member"
        membership.save(update_fields=["role"])
    messages.success(request, "You're now a regular member of this club.")
    return redirect("clubs_detail", club_id=club.id)


@login_required(login_url="home")
@require_POST
def remove_admin(request, club_id, membership_id):
    """An admin removes another admin's role. They stay in the club as a member."""
    with transaction.atomic():
        club = get_object_or_404(Club.objects.select_for_update(), id=club_id)
        check_club_admin(request.user, club)
        target = get_object_or_404(ClubMembership, id=membership_id, club=club, role="admin")
        if target.user_id == request.user.pk:
            return step_down(request, club_id)
        target.role = "member"
        target.save(update_fields=["role"])
    messages.success(request, f"{target.user.get_full_name() or target.user.username} is no longer an admin.")
    return redirect("clubs_detail", club_id=club.id)


@login_required(login_url="home")
@require_http_methods(["GET", "POST"])
def chat(request, club_id):
    """The club's group chat. Current members can read the history and post."""
    club = get_object_or_404(Club, id=club_id)
    membership = ClubMembership.objects.filter(user=request.user, club=club).first()
    if membership is None:
        return HttpResponseForbidden("Only club members can open this chat.")

    if request.method == "POST":
        try:
            post_message(request.user, club, request.POST.get("content", ""))
        except ClubChatError as error:
            messages.error(request, str(error))
        else:
            mark_read(request.user, club)
            return redirect("clubs_chat", club_id=club.id)

    mark_read(request.user, club)
    return render(request, "clubs/chat.html", {
        "club": club,
        "is_admin": membership.role == "admin",
        "chat_members": club.memberships.select_related("user").order_by("role", "user__first_name", "user__last_name"),
        "chat_messages": messages_for(club),
    })
