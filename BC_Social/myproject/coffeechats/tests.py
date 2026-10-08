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
