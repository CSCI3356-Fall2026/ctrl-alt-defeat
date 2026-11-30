"""Tests for the Google login flow (Critical Requirements 1 and 2).

Google itself is replaced with a fake ("mock") so these tests run offline and
we can pretend to be any Google account: a BC student, a personal Gmail, etc.
"""
from unittest.mock import MagicMock, patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from clubs.models import Club

from .models import UserProfile
from .views import is_bc_email


class ProfileGroupsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='groups@bc.edu')
        self.profile = UserProfile.objects.create(
            user=self.user, google_id='groups-test',
            class_year='2027', major='Computer Science',
        )
        self.client.force_login(self.user)

    def test_picker_options_only_include_created_clubs_in_their_category(self):
        other_user = User.objects.create_user(username='club-creator@bc.edu')
        for name, category in [('Robotics Society', 'academic'), ('Running Team', 'sports')]:
            Club.objects.create(name=name, category=category, creator=other_user)

        response = self.client.get(reverse('profile'))
        self.assertEqual(response.context['club_options'], ['Robotics Society'])
        self.assertEqual(response.context['sport_options'], ['Running Team'])
        self.assertContains(response, 'Robotics Society')
        self.assertContains(response, 'Running Team')
        self.assertNotContains(response, 'Coding Club')
        self.assertNotContains(response, 'Basketball')

        Club.objects.filter(name='Running Team').delete()
        response = self.client.get(reverse('profile'))
        self.assertEqual(response.context['sport_options'], [])

    def test_picker_options_are_empty_when_no_clubs_exist(self):
        response = self.client.get(reverse('profile'))
        self.assertEqual(response.context['club_options'], [])
        self.assertEqual(response.context['sport_options'], [])

    def test_groups_survive_save_and_reopen_and_can_be_cleared(self):
        response = self.client.post(reverse('profile'), {
            'class_year': '2027', 'major': 'Computer Science',
            'clubs': 'Coding Club,Art Club', 'sports': 'Soccer,Tennis',
        })
        self.assertEqual(response.status_code, 302)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.clubs, 'Coding Club,Art Club')
        self.assertEqual(self.profile.sports, 'Soccer,Tennis')
        response = self.client.get(reverse('profile'))
        self.assertContains(response, 'value="Coding Club,Art Club"')
        self.assertContains(response, 'value="Soccer,Tennis"')

        self.client.post(reverse('profile'), {
            'class_year': '2027', 'major': 'Computer Science',
            'clubs': '', 'sports': '',
        })
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.clubs, '')
        self.assertEqual(self.profile.sports, '')


def google_account(email, sub="google-123", verified=True):
    """What Google's ID token would say about the signed-in account."""
    return {
        "sub": sub,
        "email": email,
        "email_verified": verified,
        "given_name": "Test",
        "family_name": "Student",
        "picture": "https://example.com/photo.jpg",
    }


class GoogleCallbackTestCase(TestCase):
    """Simulates coming back from Google's sign-in screen."""

    def sign_in_as(self, account):
        session = self.client.session
        session["state"] = "fake-state"
        session["code_verifier"] = "fake-verifier"
        session.save()

        with patch("landing.views.Flow") as flow_cls, \
                patch("landing.views.id_token.verify_oauth2_token", return_value=account):
            flow_cls.from_client_secrets_file.return_value = MagicMock()
            return self.client.get(reverse("google_callback"), {"code": "fake", "state": "fake-state"})

    def make_student(self, email="eagle@bc.edu", sub="google-123", complete=False):
        user = User.objects.create_user(username=email, email=email)
        profile = UserProfile.objects.create(user=user, google_id=sub)
        if complete:
            profile.class_year = "2027"
            profile.major = "Computer Science"
            profile.save()
        return user, profile


class BcEmailOnlyTests(GoogleCallbackTestCase):
    """Critical Requirement 1: login is restricted to bc.edu accounts."""

    def test_personal_gmail_is_rejected(self):
        response = self.sign_in_as(google_account("someone@gmail.com"))
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "Boston College accounts only", status_code=403)

    def test_rejected_account_is_not_created_or_signed_in(self):
        self.sign_in_as(google_account("someone@gmail.com"))
        self.assertFalse(User.objects.exists())
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_lookalike_domain_is_rejected(self):
        response = self.sign_in_as(google_account("someone@notbc.edu"))
        self.assertEqual(response.status_code, 403)

    def test_unverified_bc_email_is_rejected(self):
        response = self.sign_in_as(google_account("eagle@bc.edu", verified=False))
        self.assertEqual(response.status_code, 403)

    def test_bc_email_check(self):
        self.assertTrue(is_bc_email("Eagle@BC.EDU"))
        self.assertFalse(is_bc_email("eagle@bc.edu.evil.com"))
        self.assertFalse(is_bc_email(""))
        self.assertFalse(is_bc_email(None))


class FirstLoginRedirectTests(GoogleCallbackTestCase):
    """Critical Requirement 2: first login -> profile, later logins -> home feed."""

    def test_first_login_creates_account_and_goes_to_profile(self):
        response = self.sign_in_as(google_account("eagle@bc.edu"))
        self.assertRedirects(response, reverse("profile"), fetch_redirect_response=False)
        self.assertTrue(UserProfile.objects.filter(user__email="eagle@bc.edu").exists())

    def test_returning_with_unfinished_profile_goes_to_profile(self):
        self.make_student(complete=False)
        response = self.sign_in_as(google_account("eagle@bc.edu"))
        self.assertRedirects(response, reverse("profile"), fetch_redirect_response=False)

    def test_returning_with_complete_profile_goes_to_home_feed(self):
        self.make_student(complete=True)
        response = self.sign_in_as(google_account("eagle@bc.edu"))
        self.assertEqual(response.status_code, 302)
        self.assertNotEqual(response.url, reverse("profile"))

    def test_returning_login_does_not_create_duplicate_account(self):
        self.make_student(complete=True)
        self.sign_in_as(google_account("eagle@bc.edu"))
        self.assertEqual(User.objects.count(), 1)


class ProfileCannotBeSkippedTests(GoogleCallbackTestCase):
    """The profile step can't be skipped by typing another page's URL."""

    def test_unfinished_profile_is_sent_back_to_profile(self):
        user, _ = self.make_student(complete=False)
        self.client.force_login(user)
        for url in ["/coffee-chats/", "/messaging/", "/test/"]:
            response = self.client.get(url)
            self.assertRedirects(response, reverse("profile"), fetch_redirect_response=False)

    def test_complete_profile_can_use_the_site(self):
        user, _ = self.make_student(complete=True)
        self.client.force_login(user)
        self.assertEqual(self.client.get("/coffee-chats/").status_code, 200)

    def test_saving_a_complete_profile_leaves_the_profile_page(self):
        user, _ = self.make_student(complete=False)
        self.client.force_login(user)
        response = self.client.post(reverse("profile"), {"class_year": "2028", "major": "Biology"})
        self.assertEqual(response.status_code, 302)
        self.assertNotEqual(response.url, reverse("profile"))

    def test_saving_without_class_year_or_major_stays_on_profile(self):
        user, _ = self.make_student(complete=False)
        self.client.force_login(user)
        self.client.post(reverse("profile"), {"class_year": "", "major": ""})
        response = self.client.get("/coffee-chats/")
        self.assertRedirects(response, reverse("profile"), fetch_redirect_response=False)

    def test_profile_page_requires_sign_in(self):
        response = self.client.get(reverse("profile"))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse("home")))


class CancelAndLogoutTests(GoogleCallbackTestCase):
    def test_cancelling_on_google_shows_message_instead_of_crashing(self):
        response = self.client.get(reverse("google_callback"), {"error": "access_denied"})
        self.assertContains(response, "Sign-in cancelled", status_code=400)

    def test_logout_signs_the_student_out(self):
        user, _ = self.make_student(complete=True)
        self.client.force_login(user)
        response = self.client.get(reverse("logout"))
        self.assertRedirects(response, reverse("home"), fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)


class ReturnToListingTests(GoogleCallbackTestCase):
    def setUp(self):
        from marketplace.models import Category, Listing
        self.seller = User.objects.create_user(username="return-seller")
        self.listing = Listing.objects.create(
            title="Shared desk", price=10, category=Category.objects.first(),
            seller=self.seller, description="Shared listing",
        )
        self.destination = reverse("listing_detail", args=[self.listing.pk]) + "?source=shared"

    def test_signed_out_listing_reaches_real_login_page(self):
        response = self.client.get(self.destination, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Sign in with your BC Google account")
        self.assertEqual(self.client.session["post_login_next"], self.destination)

    def test_returning_student_signs_in_and_returns_to_exact_listing(self):
        self.make_student(complete=True)
        self.client.get(self.destination, follow=True)
        response = self.sign_in_as(google_account("eagle@bc.edu"))
        self.assertRedirects(response, self.destination)
        self.assertNotIn("post_login_next", self.client.session)

    def test_new_student_returns_after_profile_completion(self):
        self.client.get(self.destination, follow=True)
        response = self.sign_in_as(google_account("new@bc.edu", sub="new-student"))
        self.assertRedirects(response, reverse("profile"))
        response = self.client.post(reverse("profile"), {"class_year": "2028", "major": "Biology"})
        self.assertRedirects(response, self.destination)
        self.assertNotIn("post_login_next", self.client.session)

    def test_invalid_profile_keeps_original_destination(self):
        self.client.get(self.destination, follow=True)
        self.sign_in_as(google_account("new@bc.edu", sub="new-student"))
        response = self.client.post(reverse("profile"), {"class_year": "", "major": ""})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.session["post_login_next"], self.destination)

    def test_already_signed_in_incomplete_student_keeps_original_task(self):
        student, _ = self.make_student(complete=False)
        self.client.force_login(student)
        self.assertRedirects(self.client.get(self.destination), reverse("profile"))
        self.client.get(reverse("feed"))
        response = self.client.post(reverse("profile"), {"class_year": "2028", "major": "Biology"})
        self.assertRedirects(response, self.destination)

    def test_external_or_auth_loop_destinations_are_ignored(self):
        self.make_student(complete=True)
        for target in ["https://evil.example/", "//evil.example/", "/\\evil.example/", "/logout/", "/google/login/", "/profile/", "/"]:
            with self.subTest(target=target):
                self.client.get(reverse("home"), {"next": target})
                response = self.sign_in_as(google_account("eagle@bc.edu"))
                self.assertRedirects(response, reverse("feed"))
                self.client.logout()

    def test_session_destination_is_revalidated(self):
        self.make_student(complete=True)
        session = self.client.session
        session["post_login_next"] = "https://evil.example/"
        session.save()
        self.assertRedirects(self.sign_in_as(google_account("eagle@bc.edu")), reverse("feed"))

    def test_google_login_preserves_direct_next_parameter(self):
        with patch("landing.views.Flow") as flow_cls:
            flow = flow_cls.from_client_secrets_file.return_value
            flow.authorization_url.return_value = ("https://accounts.google.com/", "fake-state")
            flow.code_verifier = "fake-verifier"
            self.client.get(reverse("google_login"), {"next": self.destination})
        self.assertEqual(self.client.session["post_login_next"], self.destination)
