from django.shortcuts import render
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
import os
from django.conf import settings
from django.shortcuts import redirect
from django.urls import NoReverseMatch, reverse
from django.contrib.auth.decorators import login_required
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token
from .models import UserProfile
from .navigation import remember_destination, consume_destination
from django.contrib.auth import login, logout
from django.contrib.auth.models import User
from events.models import Event
from events.services import with_unseen_updates
from clubs.models import Club, ClubMembership
from marketplace.models import Listing
from django.utils import timezone
from messaging.services import conversations_for, visible_messages
from django.db import transaction

CLIENT_SECRETS_FILE = os.environ.get('GOOGLE_CLIENT_SECRETS_FILE', os.path.join(settings.BASE_DIR, 'credentials.json'))
SCOPES = [
    'openid',
    'https://www.googleapis.com/auth/userinfo.profile',
    'https://www.googleapis.com/auth/userinfo.email',
]

REDIRECT_URI = os.environ.get('GOOGLE_REDIRECT_URI', 'http://127.0.0.1:8000/google/callback/')

# Only Boston College Google accounts may sign in (Critical Requirement 1).
ALLOWED_EMAIL_DOMAIN = 'bc.edu'

# Where students go once they're signed in with a complete profile.
# The first URL name that exists is used, so the home feed takes over
# automatically once it's added (e.g. path("home/", ..., name="feed")).
POST_LOGIN_URL_NAMES = ['feed', 'test']


def is_bc_email(email):
    """True only for addresses ending in exactly @bc.edu (not e.g. @notbc.edu)."""
    if not email or '@' not in email:
        return False
    return email.rsplit('@', 1)[1].lower() == ALLOWED_EMAIL_DOMAIN


def home_feed_url():
    for name in POST_LOGIN_URL_NAMES:
        try:
            return reverse(name)
        except NoReverseMatch:
            continue
    return '/'


def redirect_after_login(profile, request=None):
    """First-time (or unfinished) profiles go to the profile form; everyone else to the feed."""
    if profile is None or not profile.is_complete:
        return redirect('profile')
    target = consume_destination(request) if request is not None else None
    return redirect(target or home_feed_url())


def login_error(request, title, message, status=400):
    return render(
        request,
        'landing/login_error.html',
        {'title': title, 'message': message},
        status=status,
    )


def google_login(request):
    remember_destination(request)
    flow = Flow.from_client_secrets_file(
        CLIENT_SECRETS_FILE,
        scopes=SCOPES,
        redirect_uri=REDIRECT_URI
    )
    # hd= tells Google to suggest bc.edu accounts. It is only a hint,
    # so the real check happens in google_callback.
    authorization_url, state = flow.authorization_url(
        access_type='offline',
        prompt='select_account',
        hd=ALLOWED_EMAIL_DOMAIN,
    )

    request.session['code_verifier'] = flow.code_verifier
    request.session['state'] = state
    return redirect(authorization_url)


def google_callback(request):
    # The student clicked "Cancel" on Google's screen (or Google reported an error).
    if request.GET.get('error'):
        return login_error(
            request,
            'Sign-in cancelled',
            'You cancelled signing in with Google. You can try again whenever you are ready.',
        )

    state = request.session.pop('state', None)
    code_verifier = request.session.pop('code_verifier', None)
    if state is None or code_verifier is None:
        return redirect('google_login')

    flow = Flow.from_client_secrets_file(
        CLIENT_SECRETS_FILE,
        scopes=SCOPES,
        redirect_uri=REDIRECT_URI,
        state=state,
        code_verifier=code_verifier
    )

    try:
        flow.fetch_token(authorization_response=request.build_absolute_uri())
        credentials = flow.credentials
        id_info = id_token.verify_oauth2_token(
            credentials._id_token,
            google_requests.Request(),
            credentials.client_id,
        )
    except Exception:
        return login_error(
            request,
            'Sign-in failed',
            'We could not verify your Google sign-in. Please try again.',
        )

    google_id = id_info['sub']
    email = id_info.get('email')
    first_name = id_info.get('given_name', '')
    last_name = id_info.get('family_name', '')
    picture = id_info.get('picture', '')

    # Critical Requirement 1: only verified @bc.edu accounts. No account is created otherwise.
    if not id_info.get('email_verified') or not is_bc_email(email):
        return login_error(
            request,
            'Boston College accounts only',
            f'{email or "This account"} is not a Boston College account. '
            'Eagle Bridge is only for students signed in with an @bc.edu Google account.',
            status=403,
        )

    profile = UserProfile.objects.filter(google_id=google_id).first()

    if profile:
        user = profile.user
    else:
        user = User.objects.create_user(
            username=email,
            email=email,
            first_name=first_name,
            last_name=last_name,
        )

        user.set_unusable_password()
        user.save()

        profile, _ = UserProfile.objects.get_or_create(user=user, google_id=google_id, defaults={'picture': picture})

    if profile.picture != picture:
        profile.picture = picture
        profile.save(update_fields=['picture'])

    login(request, user)

    # Critical Requirement 2: unfinished profile -> profile form, otherwise -> home feed.
    return redirect_after_login(profile, request)


def logout_view(request):
    logout(request)
    return redirect('home')


# Create your views here.
def home(request):
    remember_destination(request)
    return render(request, "landing/home.html")


def sync_club_memberships(user, selected_ids, original_ids):

    # Find newly selected clubs
    added_ids = selected_ids - original_ids

    # Find removed clubs
    removed_ids = original_ids - selected_ids

    # Join newly selected clubs
    for club in Club.objects.filter(id__in=added_ids):
        ClubMembership.objects.get_or_create(
            user=user,
            club=club,
            defaults={"role": "member"}
        )

    # Leave removed clubs (regular members only)
    ClubMembership.objects.filter(
        user=user,
        club_id__in=removed_ids,
        role="member"
    ).delete()

@login_required(login_url='home')
def profile(request):
    profile = request.user.profile
    remember_destination(request)
    from coffeechats.models import MentorProfile, current_senior_class_year
    mentor = MentorProfile.objects.filter(user=request.user).first()
    eligible = str(profile.class_year) in {str(current_senior_class_year()), str(current_senior_class_year() + 1)}
    context = {"profile": profile, "user": request.user, "mentor": mentor, "mentor_eligible": eligible}
    # Get all available clubs and sports teams
    groups = list(Club.objects.order_by('name').values('id', 'name', 'category'))
    context['club_options'] = [
        group for group in groups
        if group['category'] != 'sports'
    ]
    context['sport_options'] = [
        group for group in groups
        if group['category'] == 'sports'
    ]

    # Get the current user's club memberships
    memberships = ClubMembership.objects.filter(
        user=request.user
    ).select_related('club')

    # Get joined clubs
    context['joined_club_ids'] = [
        membership.club_id
        for membership in memberships
        if membership.club.category != 'sports'
    ]

    # Get joined sports teams
    context['joined_sport_ids'] = [
        membership.club_id
        for membership in memberships
        if membership.club.category == 'sports'
    ]

    # Get clubs managed by the current user
    context['admin_club_ids'] = [
        membership.club_id
        for membership in memberships
        if membership.role == 'admin'
    ]

    # Clubs the student chose to hide from their profile
    context['hidden_group_ids'] = [
        membership.club_id
        for membership in memberships
        if not membership.show_on_profile
    ]

    if request.method == 'POST':
        profile.class_year = request.POST.get('class_year')
        profile.major = request.POST.get('major', '').strip()
        profile.major2 = request.POST.get('major2', '').strip()
        profile.minor = request.POST.get('minor', '').strip()
        profile.interests = request.POST.get('interests', '').strip()
        profile.bio = request.POST.get('bio', '').strip()
        # The checkbox only posts when ticked, so a marker field says the
        # visibility section was on the submitted form.
        if 'profile_visible_shown' in request.POST:
            profile.profile_visible = request.POST.get('profile_visible') == 'on'
        

        uploaded_picture = request.FILES.get('profile_picture')
        if uploaded_picture:
            profile.profile_picture = uploaded_picture
        if not profile.is_complete:
            context["error"] = "Please select your class year and enter your major."
            return render(request, "landing/profile.html", context)
        with transaction.atomic():

            profile.save()

            # Synchronize club memberships
            if all(
                field in request.POST
                for field in ("clubs", "sports", "original_memberships")
            ):

                selected_ids = {
                    int(value)
                    for field in ("clubs", "sports")
                    for value in request.POST.get(field, "").split(",")
                    if value.strip().isascii() and value.strip().isdigit()
                }

                original_ids = {
                    int(value)
                    for value in request.POST.get(
                        "original_memberships", ""
                    ).split(",")
                    if value.strip().isascii() and value.strip().isdigit()
                }

                sync_club_memberships(
                    request.user,
                    selected_ids,
                    original_ids
                )

            # Show or hide each joined club on the profile
            if "hidden_groups" in request.POST:
                hidden_ids = {
                    int(value)
                    for value in request.POST.get("hidden_groups", "").split(",")
                    if value.strip().isascii() and value.strip().isdigit()
                }
                mine = ClubMembership.objects.filter(user=request.user)
                mine.filter(club_id__in=hidden_ids).update(show_on_profile=False)
                mine.exclude(club_id__in=hidden_ids).update(show_on_profile=True)
        if mentor:
            try:
                mentor.class_year = int(profile.class_year)
                mentor.majors = ", ".join(value for value in (profile.major, profile.major2) if value)
                mentor.save(update_fields=["class_year", "majors"])
            except (TypeError, ValueError):
                pass
        return redirect_after_login(profile, request)

    return render(request, "landing/profile.html", context)

@login_required(login_url='home')
def student_profile(request, user_id):
    """Another student's profile, for their accepted connections only.

    The page shows only when the two students are connected and the student
    has "Make my profile visible to my connections" turned on. Everyone else
    sees the same private notice, so the page does not reveal which one failed.
    Opening your own page shows the view your connections get.
    """
    from django.contrib.auth.models import User
    from django.shortcuts import get_object_or_404
    from connections.services import are_connected

    person = get_object_or_404(User, pk=user_id, is_active=True)
    is_me = person.pk == request.user.pk
    person_profile = UserProfile.objects.filter(user=person).first()
    connected = not is_me and are_connected(request.user, person)
    visible = bool(person_profile) and (
        is_me or (connected and person_profile.profile_visible)
    )
    context = {"person": person, "is_me": is_me, "connected": connected, "visible": visible}
    if visible:
        context["person_profile"] = person_profile
        context["majors"] = [m for m in (person_profile.major, person_profile.major2) if m]
        context["interest_list"] = [
            item.strip() for item in (person_profile.interests or "").split(",") if item.strip()
        ]
        context["groups"] = [
            membership.club
            for membership in ClubMembership.objects.filter(user=person, show_on_profile=True)
            .select_related("club")
            .order_by("club__name")
        ]
    return render(request, "landing/student_profile.html", context)


@login_required(login_url='home')
def test(request):
    """Show upcoming events and available marketplace items."""
    upcoming_events = with_unseen_updates(
        Event.objects.filter(date_time__gt=timezone.now()),
        request.user,
    )[:3]
    marketplace_highlights = (
        Listing.objects.filter(is_sold=False).select_related("category").prefetch_related("photos")[:3]
    )
    chats = conversations_for(request.user)
    recent_messages = [chat for chat in chats if chat.category != "coffee_chats"][:3]
    coffee_messages = [chat for chat in chats if chat.category == "coffee_chats"][:3]
    for chat in recent_messages + coffee_messages:
        chat.unread = visible_messages(chat, request.user).filter(recipient=request.user, is_read=False).count()
    return render(
        request,
        "landing/test.html",
        {
            "recent_messages": recent_messages,
            "coffee_messages": coffee_messages,
            "attending_events": set(request.user.event_rsvps.values_list("event_id", flat=True)),
            "upcoming_events": upcoming_events,
            "recent_clubs": Club.objects.order_by("-created_at", "-pk")[:3],
            "marketplace_highlights": marketplace_highlights,
        },
    )
