"""Fill Eagle Bridge with made-up students so connections and messaging can be demoed.

Usage (from BC_Social/myproject):

    python3 manage.py seed_demo --email you@bc.edu
        Creates 10 demo students. For you: 3 connections (2 with chat history,
        some unread), 2 connection requests waiting for you, and the rest
        are strangers you can send requests to.

    python3 manage.py seed_demo --email you@bc.edu --accept
        Demo students accept any requests you've sent them and send a hello
        message, since they can't log in to click "Accept" themselves.

    python3 manage.py seed_demo --clear
        Deletes every demo student and everything they sent.

Safe to run more than once. Demo students can't log in (no Google account);
they're marked with google_id "demo-...".
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from connections import services as connections
from connections.models import Connection
from landing.models import UserProfile
from marketplace.models import Listing
from messaging.services import send_message

DEMO_PREFIX = "demo-"

STUDENTS = [
    # username, first, last, class year, major, second major, interests
    ("liam.oconnor", "Liam", "O'Connor", "2027", "Computer Science", "", "Hackathons, intramural soccer"),
    ("ava.patel", "Ava", "Patel", "2028", "Biology", "", "Pre-med, research, running"),
    ("mateo.garcia", "Mateo", "Garcia", "2026", "Finance", "Economics", "Investing club, skiing"),
    ("chloe.nguyen", "Chloe", "Nguyen", "2027", "Psychology", "", "Peer mentoring, photography"),
    ("henry.walsh", "Henry", "Walsh", "2029", "History", "", "Model UN, debate"),
    ("zoe.kim", "Zoe", "Kim", "2028", "Computer Science", "Mathematics", "Robotics, chess"),
    ("lucas.brennan", "Lucas", "Brennan", "2027", "Marketing", "", "Club hockey, startups"),
    ("isabella.rossi", "Isabella", "Rossi", "2026", "Nursing", "", "Volunteering, a cappella"),
    ("ethan.murphy", "Ethan", "Murphy", "2029", "Economics", "", "Consulting club, basketball"),
    ("grace.liu", "Grace", "Liu", "2028", "Communication", "", "WZBC radio, film"),
]

CHATS = {
    "liam.oconnor": [
        ("them", "Hey! Are you going to the CS career fair on Thursday?"),
        ("you", "Yeah, planning to go around 2. Want to meet up?"),
        ("them", "Perfect, let's meet outside Fulton."),
    ],
    "ava.patel": [
        ("them", "Thanks for the bio notes! Do you still have the ones for chapter 6?"),
    ],
}

REPLIES = [
    "Thanks for connecting! Great to meet you.",
    "Hey! Glad we're connected.",
]


class Command(BaseCommand):
    help = "Create demo students, connections and messages for demos."

    def add_arguments(self, parser):
        parser.add_argument("--email", help="Your @bc.edu email, so the demo data is set up around you.")
        parser.add_argument("--accept", action="store_true", help="Demo students accept your pending requests.")
        parser.add_argument("--clear", action="store_true", help="Delete all demo students.")

    def handle(self, *args, email=None, accept=False, clear=False, **options):
        User = get_user_model()

        if clear:
            count, _ = User.objects.filter(profile__google_id__startswith=DEMO_PREFIX).delete()
            self.stdout.write(self.style.SUCCESS(f"Removed demo students ({count} rows)."))
            return

        students = {row[0]: self._student(User, *row) for row in STUDENTS}
        self.stdout.write(self.style.SUCCESS(f"{len(students)} demo students ready."))

        if not email:
            self.stdout.write("Add --email you@bc.edu to set up connections and messages for your account.")
            return

        you = User.objects.filter(email__iexact=email).first()
        if you is None:
            raise CommandError(f"No account with email {email}. Sign in with Google once first.")

        if accept:
            self._accept_requests(you, students)
            return

        # Connected, with chat history.
        for username in ("liam.oconnor", "ava.patel", "mateo.garcia"):
            connections.connect_users(you, students[username])
        for username, lines in CHATS.items():
            if not you.received_messages.filter(sender=students[username]).exists():
                for who, text in lines:
                    sender, recipient = (students[username], you) if who == "them" else (you, students[username])
                    send_message(sender, recipient, text)

        # Requests waiting for you (one about your listing, if you have one).
        your_listing = Listing.objects.filter(seller=you, is_sold=False).first()
        connections.send_request(
            students["chloe.nguyen"], you, note="Hi! We're in the same psych lecture.",
        )
        connections.send_request(
            students["lucas.brennan"], you, listing=your_listing,
            note="Is this still available?" if your_listing else "Want to grab coffee sometime?",
        )

        self.stdout.write(self.style.SUCCESS(
            f"Set up for {you.email}: 3 connections, 2 conversations, 2 requests waiting for you. "
            "Search the Connections page to send requests to the others."
        ))

    def _student(self, User, username, first, last, year, major, major2, interests):
        email = f"{username.replace('.', '')}@bc.edu"
        user, _ = User.objects.get_or_create(
            username=email,
            defaults={"email": email, "first_name": first, "last_name": last},
        )
        user.set_unusable_password()
        user.save()
        UserProfile.objects.update_or_create(
            user=user,
            defaults={
                "google_id": f"{DEMO_PREFIX}{username}",
                "class_year": year,
                "major": major,
                "major2": major2,
                "interests": interests,
            },
        )
        return user

    def _accept_requests(self, you, students):
        demo_ids = {student.pk for student in students.values()}
        pending = Connection.objects.filter(
            from_user=you, to_user_id__in=demo_ids,
        ).exclude(status=Connection.Status.ACCEPTED)
        accepted = 0
        for i, connection in enumerate(pending.select_related("to_user")):
            connections.connect_users(connection.to_user, you)
            send_message(connection.to_user, you, REPLIES[i % len(REPLIES)])
            accepted += 1
        self.stdout.write(self.style.SUCCESS(
            f"{accepted} demo student(s) accepted your request and said hi." if accepted
            else "No pending requests to demo students. Send one from the Connections page first."
        ))
