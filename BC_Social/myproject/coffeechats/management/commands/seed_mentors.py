"""Fill the Coffee Chats page with sample mentors for demos.

Usage:  python manage.py seed_mentors
Safe to run more than once (it won't create duplicates).
All names are made up.
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from coffeechats.models import Experience, Industry, MentorProfile, current_senior_class_year


SENIOR = current_senior_class_year()
JUNIOR = SENIOR + 1
SOPHOMORE = SENIOR + 2

SAMPLE_MENTORS = [
    {
        "username": "ethan.chen", "first": "Ethan", "last": "Chen", "year": SENIOR,
        "majors": "Finance, Economics",
        "topics": "Recruiting for investment banking, networking with alumni, Carroll School classes",
        "experiences": [
            ("Investment Banking Summer Analyst", "Boston regional bank", Industry.FINANCE, "Summer 2026"),
            ("Equity Research Intern", "Local asset manager", Industry.FINANCE, "Summer 2025"),
        ],
    },
    {
        "username": "maya.rodriguez", "first": "Maya", "last": "Rodriguez", "year": SENIOR,
        "majors": "Biology",
        "topics": "Pre-med path, getting into a research lab, MCAT timing",
        "experiences": [
            ("Clinical Research Assistant", "Boston teaching hospital", Industry.HEALTHCARE, "Summer 2026"),
            ("Undergraduate Researcher", "BC Biology Department", Industry.RESEARCH, "2025–present"),
        ],
    },
    {
        "username": "james.kim", "first": "James", "last": "Kim", "year": JUNIOR,
        "majors": "Computer Science, Mathematics",
        "topics": "Software engineering internships, technical interviews, CS electives",
        "experiences": [
            ("Software Engineering Intern", "Fintech startup", Industry.TECH, "Summer 2026"),
        ],
    },
    {
        "username": "priya.nair", "first": "Priya", "last": "Nair", "year": SENIOR,
        "majors": "Economics, Political Science",
        "topics": "Consulting case interviews, BC consulting clubs, choosing between offers",
        "experiences": [
            ("Business Analyst Intern", "Management consulting firm", Industry.CONSULTING, "Summer 2026"),
            ("Policy Intern", "City of Boston", Industry.NONPROFIT, "Summer 2025"),
        ],
    },
    {
        "username": "sofia.ortiz", "first": "Sofia", "last": "Ortiz", "year": JUNIOR,
        "majors": "Communication, Marketing",
        "topics": "Marketing internships, building a portfolio, social media roles",
        "experiences": [
            ("Marketing Intern", "Consumer brand agency", Industry.MARKETING, "Summer 2026"),
        ],
    },
    {
        "username": "daniel.park", "first": "Daniel", "last": "Park", "year": SENIOR,
        "majors": "Computer Science",
        "topics": "Data science, grad school vs. industry",
        "experiences": [
            ("Data Science Intern", "Health tech company", Industry.TECH, "Summer 2026"),
            ("Research Assistant", "BC Computer Science Department", Industry.RESEARCH, "Summer 2025"),
        ],
        "accepting": False,  # shows the "paused" state
    },
    {
        # Sophomores can't be mentors, so this one should NOT appear on the page.
        "username": "noah.brooks", "first": "Noah", "last": "Brooks", "year": SOPHOMORE,
        "majors": "Chemistry",
        "topics": "Chem labs",
        "experiences": [],
    },
]


class Command(BaseCommand):
    help = "Create sample Coffee Chats mentors for demos."

    def handle(self, *args, **options):
        User = get_user_model()
        created = 0
        for data in SAMPLE_MENTORS:
            user, _ = User.objects.get_or_create(
                username=data["username"],
                defaults={
                    "first_name": data["first"],
                    "last_name": data["last"],
                    "email": f'{data["username"].replace(".", "")}@bc.edu',
                },
            )
            mentor, was_created = MentorProfile.objects.get_or_create(
                user=user,
                defaults={
                    "class_year": data["year"],
                    "majors": data["majors"],
                    "happy_to_talk_about": data["topics"],
                    "accepting_requests": data.get("accepting", True),
                },
            )
            if was_created:
                created += 1
                for role, company, industry, term in data["experiences"]:
                    Experience.objects.create(
                        mentor=mentor, role=role, company=company, industry=industry, term=term
                    )
        self.stdout.write(self.style.SUCCESS(f"Added {created} sample mentors."))
