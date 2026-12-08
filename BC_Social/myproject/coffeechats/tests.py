from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse

from .models import (
    CoffeeChatRequest,
    Experience,
    Industry,
    MentorProfile,
    current_senior_class_year,
)

SENIOR = current_senior_class_year()


def make_mentor(username, year=SENIOR, majors="Finance", industry=Industry.FINANCE, **kwargs):
    user = get_user_model().objects.create(username=username, first_name=username.title())
    mentor = MentorProfile.objects.create(user=user, class_year=year, majors=majors, **kwargs)
    Experience.objects.create(
        mentor=mentor, company="Acme", role="Intern", industry=industry, term="Summer 2026"
    )
    return mentor


class MentorListTests(TestCase):
    def setUp(self):
        self.finance = make_mentor("fin", majors="Finance, Economics", industry=Industry.FINANCE)
        self.tech = make_mentor("tech", year=SENIOR + 1, majors="Computer Science", industry=Industry.TECH)
        self.url = reverse("coffeechats:mentor_list")
        self.client.force_login(get_user_model().objects.create(username="viewer"))

    def test_mentor_list_requires_sign_in(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse("home")))

    def names(self, response):
        return [m.user.username for m in response.context["mentors"]]

    def test_lists_opted_in_upperclassmen(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertCountEqual(self.names(response), ["fin", "tech"])

    def test_hides_mentors_who_opted_out(self):
        make_mentor("gone", is_opted_in=False)
        self.assertNotIn("gone", self.names(self.client.get(self.url)))

    def test_hides_underclassmen(self):
        make_mentor("soph", year=SENIOR + 2)
        self.assertNotIn("soph", self.names(self.client.get(self.url)))

    def test_filter_by_industry(self):
        response = self.client.get(self.url, {"industry": Industry.TECH})
        self.assertEqual(self.names(response), ["tech"])

    def test_filter_by_major(self):
        response = self.client.get(self.url, {"major": "Economics"})
        self.assertEqual(self.names(response), ["fin"])

    def test_unknown_industry_is_ignored(self):
        response = self.client.get(self.url, {"industry": "not-real"})
        self.assertEqual(len(self.names(response)), 2)

    def test_paused_mentor_still_listed_but_cannot_be_requested(self):
        make_mentor("busy", accepting_requests=False)
        response = self.client.get(self.url)
        self.assertIn("busy", self.names(response))
        self.assertContains(response, "Not taking requests right now")


class CoffeeChatRequestTests(TestCase):
    def test_only_one_pending_request_per_mentor(self):
        mentor = make_mentor("mentor")
        student = get_user_model().objects.create(username="student")
        CoffeeChatRequest.objects.create(student=student, mentor=mentor, note="Hi!")
        with self.assertRaises(IntegrityError):
            CoffeeChatRequest.objects.create(student=student, mentor=mentor, note="Hi again!")

    def test_can_request_again_after_a_decline(self):
        mentor = make_mentor("mentor")
        student = get_user_model().objects.create(username="student")
        CoffeeChatRequest.objects.create(
            student=student, mentor=mentor, note="Hi!", status=CoffeeChatRequest.Status.DECLINED
        )
        CoffeeChatRequest.objects.create(student=student, mentor=mentor, note="Trying again")
        self.assertEqual(mentor.requests_received.count(), 2)


class CoffeeChatWorkflowTests(TestCase):
    def setUp(self):
        self.mentor = make_mentor("mentor")
        self.student = get_user_model().objects.create(username="student")
        self.stranger = get_user_model().objects.create(username="stranger")
        self.client.force_login(self.student)
        self.create_url = reverse("coffeechats:create_request", args=[self.mentor.pk])

    def send_request(self):
        from .services import request_chat
        return request_chat(self.student, self.mentor, "Could we discuss internships?")

    def test_request_does_not_allow_messaging_before_acceptance(self):
        from messaging.models import Message
        from messaging.services import can_message
        response = self.client.post(self.create_url, {"note": "Could we discuss internships?"})
        self.assertRedirects(response, reverse("coffeechats:requests"))
        self.assertEqual(CoffeeChatRequest.objects.get().status, "pending")
        self.assertFalse(can_message(self.student, self.mentor.user))
        # The note shows straight away as a pending request card, not a normal message.
        card = Message.objects.get()
        self.assertEqual(card.coffee_chat_request, CoffeeChatRequest.objects.get())
        self.assertEqual(card.conversation.category, "coffee_chats")
        self.assertContains(self.client.get(reverse("coffeechats:mentor_list")), "Request pending")

    def test_acceptance_connects_students_and_starts_shared_chat(self):
        from connections.services import are_connected
        from messaging.models import Message
        from messaging.services import send_message
        item = self.send_request()
        self.client.force_login(self.mentor.user)
        response = self.client.post(reverse("coffeechats:respond", args=[item.pk, "accept"]))
        self.assertRedirects(response, reverse("messaging_conversation", args=[self.student.pk]) + "?category=coffee_chats")
        item.refresh_from_db()
        self.assertEqual(item.status, "accepted")
        self.assertIsNotNone(item.responded_at)
        self.assertTrue(are_connected(self.student, self.mentor.user))
        initial = Message.objects.get()
        self.assertIn(item.note, initial.content)
        reply = send_message(self.mentor.user, self.student, "Happy to chat!", category="coffee_chats")
        self.assertEqual(initial.conversation_id, reply.conversation_id)
        self.client.force_login(self.student)
        self.assertContains(self.client.get(reverse("coffeechats:requests")), "Message mentor")
        self.assertContains(self.client.get(reverse("coffeechats:mentor_list")), "Message mentor")
        self.assertEqual(self.client.get(reverse("notifications:index")).status_code, 200)

    def test_decline_does_not_connect_or_send_messages(self):
        from connections.services import are_connected
        from messaging.models import Message
        item = self.send_request()
        self.client.force_login(self.mentor.user)
        self.client.post(reverse("coffeechats:respond", args=[item.pk, "decline"]))
        item.refresh_from_db()
        self.assertEqual(item.status, "declined")
        self.assertFalse(are_connected(self.student, self.mentor.user))
        # Only the original request card exists; declining sends nothing new.
        self.assertEqual(list(Message.objects.values_list("coffee_chat_request", flat=True)), [item.pk])

    def test_only_requested_mentor_can_answer(self):
        item = self.send_request()
        for user in [self.student, self.stranger]:
            self.client.force_login(user)
            response = self.client.post(reverse("coffeechats:respond", args=[item.pk, "accept"]))
            self.assertEqual(response.status_code, 404)
        item.refresh_from_db()
        self.assertEqual(item.status, "pending")

    def test_acceptance_cannot_be_replayed_or_triggered_by_get(self):
        from messaging.models import Message
        item = self.send_request()
        self.client.force_login(self.mentor.user)
        url = reverse("coffeechats:respond", args=[item.pk, "accept"])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.post(url)
        self.client.post(url)
        self.assertEqual(Message.objects.count(), 1)

    def test_duplicate_request_is_rejected(self):
        self.send_request()
        response = self.client.post(self.create_url, {"note": "Again"})
        self.assertContains(response, "already have a pending or accepted request")
        self.assertEqual(CoffeeChatRequest.objects.count(), 1)

    def test_invalid_notes_do_not_create_requests(self):
        for note in ["", "   ", "x" * 501]:
            response = self.client.post(self.create_url, {"note": note})
            self.assertEqual(response.status_code, 200)
        self.assertFalse(CoffeeChatRequest.objects.exists())

    def test_unavailable_or_self_requests_are_rejected(self):
        from .services import CoffeeChatRuleError, request_chat
        with self.assertRaises(CoffeeChatRuleError):
            request_chat(self.mentor.user, self.mentor, "Hello")
        for field, value in [("accepting_requests", False), ("is_opted_in", False), ("class_year", SENIOR + 2)]:
            original = getattr(self.mentor, field)
            setattr(self.mentor, field, value)
            self.mentor.save()
            with self.assertRaises(CoffeeChatRuleError):
                request_chat(self.student, self.mentor, "Hello")
            setattr(self.mentor, field, original)
            self.mentor.save()

    def test_requests_page_is_private(self):
        self.send_request()
        self.client.force_login(self.stranger)
        response = self.client.get(reverse("coffeechats:requests"))
        self.assertNotContains(response, "Could we discuss internships?")
        self.client.logout()
        self.assertEqual(self.client.get(reverse("coffeechats:requests")).status_code, 302)
        self.assertEqual(self.client.post(self.create_url, {"note": "Hello"}).status_code, 302)

    def test_request_rolls_back_if_card_cannot_be_posted(self):
        from unittest.mock import patch
        from .services import CoffeeChatRuleError  # noqa: F401
        with patch("coffeechats.services.post_coffee_chat_request", side_effect=RuntimeError("failed")):
            with self.assertRaises(RuntimeError):
                self.send_request()
        self.assertFalse(CoffeeChatRequest.objects.exists())


class MentorSelfServiceTests(TestCase):
    def setUp(self):
        from landing.models import UserProfile
        self.user = get_user_model().objects.create_user(username="self-mentor", first_name="Taylor")
        self.account = UserProfile.objects.create(user=self.user, google_id="self-mentor", class_year=str(SENIOR), major="Computer Science", major2="Mathematics")
        self.client.force_login(self.user)
        self.url = reverse("coffeechats:mentor_settings")

    def data(self):
        return {
            "happy_to_talk_about": "Technical interviews and research",
            "availability": "Tuesdays after 3 PM",
            "is_opted_in": "on", "accepting_requests": "on",
            "experiences-TOTAL_FORMS": "1", "experiences-INITIAL_FORMS": "0",
            "experiences-MIN_NUM_FORMS": "1", "experiences-MAX_NUM_FORMS": "10",
            "experiences-0-company": "Campus Lab", "experiences-0-role": "Research assistant",
            "experiences-0-industry": Industry.RESEARCH, "experiences-0-term": "Fall 2026",
        }

    def test_coffee_chats_page_offers_become_mentor_and_saves_experience(self):
        self.assertContains(self.client.get(reverse("coffeechats:mentor_list")), "Become a mentor")
        self.assertNotContains(self.client.get(reverse("profile")), "Become a mentor")
        response = self.client.post(self.url, self.data())
        self.assertRedirects(response, self.url)
        mentor = MentorProfile.objects.get(user=self.user)
        self.assertEqual(mentor.class_year, SENIOR)
        self.assertEqual(mentor.majors, "Computer Science, Mathematics")
        self.assertEqual(mentor.availability, "Tuesdays after 3 PM")
        self.assertEqual(mentor.experiences.get().company, "Campus Lab")
        response = self.client.get(reverse("coffeechats:mentor_list"))
        self.assertContains(response, "Taylor")
        self.assertContains(response, "Tuesdays after 3 PM")
        self.assertContains(self.client.get(reverse("coffeechats:mentor_list")), "Manage mentoring")

    def test_editing_updates_existing_profile_and_experience(self):
        self.client.post(self.url, self.data())
        mentor = MentorProfile.objects.get(user=self.user)
        experience = mentor.experiences.get()
        data = self.data()
        data.update({"experiences-INITIAL_FORMS": "1", "experiences-0-id": str(experience.pk), "experiences-0-role": "Lead researcher", "availability": "Fridays"})
        self.assertRedirects(self.client.post(self.url, data), self.url)
        self.assertEqual(MentorProfile.objects.filter(user=self.user).count(), 1)
        experience.refresh_from_db()
        self.assertEqual(experience.role, "Lead researcher")
        self.assertEqual(mentor.experiences.count(), 1)

    def test_can_pause_requests_and_hide_directory_profile(self):
        data = self.data()
        data.pop("accepting_requests")
        self.client.post(self.url, data)
        mentor = MentorProfile.objects.get(user=self.user)
        self.assertFalse(mentor.accepting_requests)
        self.client.force_login(get_user_model().objects.create(username="another-student"))
        self.assertContains(self.client.get(reverse("coffeechats:mentor_list")), "Not taking requests right now")
        self.client.force_login(self.user)
        experience = mentor.experiences.get()
        data.update({"experiences-INITIAL_FORMS": "1", "experiences-0-id": str(experience.pk)})
        data.pop("is_opted_in")
        self.client.post(self.url, data)
        mentor.refresh_from_db()
        self.assertFalse(mentor.is_opted_in)
        self.assertNotIn(mentor, self.client.get(reverse("coffeechats:mentor_list")).context["mentors"])

    def test_invalid_experience_does_not_partially_create_profile(self):
        data = self.data()
        data["experiences-0-company"] = ""
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(MentorProfile.objects.filter(user=self.user).exists())
        self.assertContains(response, "Your changes have not been saved")

    def test_requires_login_and_current_junior_or_senior(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.client.force_login(self.user)
        for year in (SENIOR - 1, SENIOR + 2):
            self.account.class_year = str(year)
            self.account.save()
            self.assertEqual(self.client.post(self.url, self.data()).status_code, 403)
        self.assertFalse(MentorProfile.objects.filter(user=self.user).exists())

    def test_submitted_identity_is_ignored_and_account_edits_sync(self):
        other = get_user_model().objects.create_user(username="another-mentor")
        data = self.data()
        data.update({"user": other.pk, "class_year": SENIOR + 2, "majors": "Forged major"})
        self.client.post(self.url, data)
        mentor = MentorProfile.objects.get(user=self.user)
        self.assertFalse(MentorProfile.objects.filter(user=other).exists())
        self.assertEqual(mentor.class_year, SENIOR)
        self.client.post(reverse("profile"), {"class_year": str(SENIOR + 1), "major": "Biology"})
        mentor.refresh_from_db()
        self.assertEqual(mentor.class_year, SENIOR + 1)
        self.assertEqual(mentor.majors, "Biology")

    def test_cannot_edit_another_mentors_experience(self):
        other = make_mentor("other-mentor")
        experience = other.experiences.get()
        data = self.data()
        data.update({"experiences-INITIAL_FORMS": "1", "experiences-0-id": str(experience.pk), "experiences-0-company": "Tampered"})
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(MentorProfile.objects.filter(user=self.user).exists())
        experience.refresh_from_db()
        self.assertEqual(experience.company, "Acme")
        self.assertEqual(experience.mentor, other)

    def test_junior_can_create_mentor_profile(self):
        self.account.class_year = str(SENIOR + 1)
        self.account.save()
        self.assertRedirects(self.client.post(self.url, self.data()), self.url)

    def test_coffee_chats_page_lets_a_mentor_delete_their_profile(self):
        listing = self.client.get(reverse("coffeechats:mentor_list"))
        self.assertNotContains(listing, "Delete mentor profile")
        self.client.post(self.url, self.data())
        mentor = MentorProfile.objects.get(user=self.user)
        CoffeeChatRequest.objects.create(
            student=get_user_model().objects.create(username="asking-student"),
            mentor=mentor,
            note="Can I ask about interviews?",
        )
        other = make_mentor("kept-mentor")
        listing = self.client.get(reverse("coffeechats:mentor_list"))
        self.assertContains(listing, "Delete mentor profile")
        self.assertContains(self.client.get(self.url), "Delete mentor profile")

        response = self.client.post(reverse("coffeechats:delete_mentor"))
        self.assertRedirects(response, reverse("coffeechats:mentor_list"))
        self.assertFalse(MentorProfile.objects.filter(user=self.user).exists())
        self.assertFalse(Experience.objects.filter(mentor__user=self.user).exists())
        self.assertFalse(CoffeeChatRequest.objects.filter(mentor__user=self.user).exists())
        self.assertTrue(MentorProfile.objects.filter(pk=other.pk).exists())

        listing = self.client.get(reverse("coffeechats:mentor_list"))
        self.assertContains(listing, "Become a mentor")
        self.assertNotContains(listing, "Delete mentor profile")

    def test_delete_requires_login_and_does_nothing_without_a_profile(self):
        self.client.logout()
        response = self.client.post(reverse("coffeechats:delete_mentor"))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse("home")))
        self.client.force_login(self.user)
        response = self.client.post(reverse("coffeechats:delete_mentor"))
        self.assertRedirects(response, reverse("coffeechats:mentor_list"))
        self.assertEqual(self.client.get(reverse("coffeechats:delete_mentor")).status_code, 405)
