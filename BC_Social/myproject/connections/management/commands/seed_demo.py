"""Fill Eagle Bridge with made-up students and activity for demos.

Usage (from BC_Social/myproject):

    python3 manage.py seed_demo --email you@bc.edu
        Creates 10 demo students and, around your account:
        - Connections: 3 connections, 2 requests waiting for you
        - Messaging: chats in all three tabs (Connections, Marketplace, Coffee Chats)
        - Marketplace: 8 listings from other students, with photos
        - Clubs: 6 clubs with members (you're in 2 of them)
        - Coffee Chats: 4 demo mentors; one of your requests pending, one accepted;
          if you're a mentor, 2 students asking you for a chat
        - Events: 6 upcoming campus events with RSVPs (some from your connections),
          one you're going to, and one you're hosting

    python3 manage.py seed_demo --email you@bc.edu --accept
        Demo students can't log in, so this plays their side: they accept any
        connection or coffee chat requests you've sent them and say hi.

    python3 manage.py seed_demo --clear
        Deletes every demo student and everything they created.

Safe to run more than once. Everything it creates lives only in the database of
whoever runs it (db.sqlite3 is not shared through GitHub). All names are made up.
"""
from datetime import datetime, time, timedelta
from decimal import Decimal
from io import BytesIO
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q
from django.utils import timezone

from clubs.models import Club, ClubMembership
from coffeechats.models import CoffeeChatRequest, Experience, Industry, MentorProfile
from coffeechats.services import CoffeeChatRuleError, request_chat, respond_to_request
from connections import services as connections
from connections.models import Connection
from events.models import RSVP, Event
from landing.models import UserProfile
from marketplace.models import Category, Listing, ListingPhoto
from messaging.models import Conversation
from messaging.services import get_conversation, send_message

DEMO_PREFIX = "demo-"

STUDENTS = [
    # username, first, last, class year, major, second major, interests
    ("liam.oconnor", "Liam", "O'Connor", "2027", "Computer Science", "", "Hackathons, intramural soccer"),
    ("ava.patel", "Ava", "Patel", "2028", "Biology", "", "Pre-med, research, running"),
    ("mateo.garcia", "Mateo", "Garcia", "2027", "Finance", "Economics", "Investing club, skiing"),
    ("chloe.nguyen", "Chloe", "Nguyen", "2027", "Psychology", "", "Peer mentoring, photography"),
    ("henry.walsh", "Henry", "Walsh", "2029", "History", "", "Model UN, debate"),
    ("zoe.kim", "Zoe", "Kim", "2028", "Computer Science", "Mathematics", "Robotics, chess"),
    ("lucas.brennan", "Lucas", "Brennan", "2027", "Marketing", "", "Club hockey, startups"),
    ("isabella.rossi", "Isabella", "Rossi", "2027", "Nursing", "", "Volunteering, a cappella"),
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

# Demo mentors: username -> (topics, availability, [(role, company, industry, term)])
MENTORS = {
    "chloe.nguyen": (
        "Research assistant roles, applying to psych PhD programs, balancing a lab job with classes",
        "Wednesday afternoons in O'Neill, or Zoom",
        [("Research Assistant", "BC Psychology Department", Industry.RESEARCH, "2025–present"),
         ("Clinical Intern", "Boston children's hospital", Industry.HEALTHCARE, "Summer 2026")],
    ),
    "lucas.brennan": (
        "Marketing internships, building a portfolio, starting a club business",
        "Mornings before 11, usually at Hillside",
        [("Brand Marketing Intern", "Consumer goods company", Industry.MARKETING, "Summer 2026"),
         ("Social Media Lead", "Student-run startup", Industry.MARKETING, "2025–present")],
    ),
    "ava.patel": (
        "Pre-med course planning, finding a research lab as a sophomore",
        "Tuesday and Thursday evenings",
        [("Undergraduate Researcher", "BC Biology Department", Industry.RESEARCH, "Fall 2025–present")],
    ),
    "zoe.kim": (
        "Software engineering internships, technical interviews, robotics club",
        "Fridays after 2 PM, or by video",
        [("Software Engineering Intern", "Fintech startup", Industry.TECH, "Summer 2026"),
         ("Teaching Assistant", "BC Computer Science Department", Industry.EDUCATION, "Spring 2026")],
    ),
}

# seller username, title, price, category slug, condition, description, photo color
LISTINGS = [
    ("liam.oconnor", "24\" Dell monitor", "60", "electronics", "GOOD",
     "Works perfectly, HDMI cable included. Great second screen for your dorm desk.", (45, 62, 80)),
    ("ava.patel", "Organic Chemistry textbook (Klein, 4th ed.)", "35", "textbooks", "LIKE_NEW",
     "Barely highlighted. Comes with the solutions manual.", (120, 60, 140)),
    ("mateo.garcia", "Mini fridge", "45", "dorm-essentials", "GOOD",
     "3.2 cu ft, fits under a lofted bed. Pick up from Walsh Hall.", (70, 130, 160)),
    ("zoe.kim", "TI-84 Plus calculator", "50", "electronics", "GOOD",
     "Needed for MATH 1102. New batteries.", (60, 60, 60)),
    ("grace.liu", "Desk lamp with USB port", "12", "dorm-essentials", "LIKE_NEW",
     "Three brightness settings. Moving off campus so it has to go.", (210, 160, 60)),
    ("lucas.brennan", "BC Eagles hoodie (M)", "20", "clothing", "GOOD",
     "Maroon, worn a handful of times.", (152, 27, 30)),
    ("isabella.rossi", "Twin XL sheet set", "15", "dorm-essentials", "NEW",
     "Still in the packaging. Gray.", (130, 140, 150)),
    ("henry.walsh", "Small bookshelf", "25", "furniture", "FAIR",
     "Three shelves, some scuffs on the side. You carry it out.", (140, 100, 70)),
]

# name, category, description, creator, members
CLUBS = [
    ("BC Hackers", "academic",
     "Weekly build nights, hackathon teams and workshops for every skill level. No experience needed.",
     "liam.oconnor", ["zoe.kim", "ethan.murphy", "grace.liu"]),
    ("Outing Club", "sports",
     "Day hikes in the White Mountains, gear library, and a ski trip every January.",
     "mateo.garcia", ["ava.patel", "lucas.brennan", "isabella.rossi", "henry.walsh"]),
    ("Photography Society", "arts",
     "Photo walks around Boston, darkroom access, and an end-of-semester gallery show.",
     "chloe.nguyen", ["grace.liu", "zoe.kim"]),
    ("Finance Club", "academic",
     "Stock pitch competitions, alumni speaker series and recruiting prep.",
     "mateo.garcia", ["ethan.murphy", "lucas.brennan"]),
    ("A Cappella: The Heightsmen", "arts",
     "Auditions each September. Concerts in Robsham and around campus.",
     "isabella.rossi", ["henry.walsh"]),
    ("Philosophy Discussion Group", "social",
     "Informal Thursday night discussions over coffee. Everyone welcome.",
     "henry.walsh", ["ava.patel", "chloe.nguyen"]),
]
YOUR_CLUBS = ["BC Hackers", "Outing Club"]  # clubs you're a member of

# title, days from today, hour (Boston time), location, description, host, RSVPs, photo color
EVENTS = [
    ("CS Career Fair Prep Night", 3, 18, "Fulton Hall 511",
     "Resume reviews, mock interviews and pizza. Bring a printed resume if you have one.",
     "liam.oconnor", ["zoe.kim", "ava.patel", "ethan.murphy", "grace.liu"], (44, 90, 143)),
    ("Sunrise Hike at Blue Hills", 5, 6, "Meet at the Commonwealth Ave gate",
     "Carpool leaves at 6 AM. About 3 miles round trip, back by 11. Wear real shoes!",
     "mateo.garcia", ["lucas.brennan", "isabella.rossi", "henry.walsh"], (47, 107, 58)),
    ("Heightsmen Winter Concert", 8, 19, "Robsham Theater",
     "Our end-of-semester show, with a few surprise alumni joining for the finale.",
     "isabella.rossi", ["henry.walsh", "chloe.nguyen", "ava.patel", "mateo.garcia", "grace.liu"], (122, 58, 135)),
    ("Stock Pitch Competition", 10, 17, "Fulton Honors Library",
     "Teams of two pitch one stock in five minutes. Judges from the Carroll School.",
     "mateo.garcia", ["ethan.murphy", "lucas.brennan"], (138, 101, 18)),
    ("Photo Walk: Boston Common at Golden Hour", 12, 15, "Park Street T stop",
     "Any camera works, including your phone. We'll grab hot chocolate after.",
     "chloe.nguyen", ["grace.liu", "zoe.kim"], (152, 27, 30)),
]
# An event you host, so you can see RSVPs from the organizer's side.
YOUR_EVENT = ("Finals Study Session", 6, 19, "O'Neill Library, 3rd floor",
              "Quiet group study with snacks. Drop in for as long as you like.",
              ["liam.oconnor", "ava.patel", "henry.walsh"], (85, 85, 85))
EVENT_YOU_ATTEND = "Sunrise Hike at Blue Hills"
EVENT_TIME_ZONE = ZoneInfo("America/New_York")


def _event_time(days, hour):
    """A date `days` from today at `hour` o'clock, Boston time, so events are always upcoming."""
    day = timezone.now().astimezone(EVENT_TIME_ZONE).date() + timedelta(days=days)
    return datetime.combine(day, time(hour), tzinfo=EVENT_TIME_ZONE)


def _picture(text, color, size=(800, 600)):
    """A simple placeholder photo: solid color with the item name."""
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", size, color)
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=44)
    words, lines, line = text.split(), [], ""
    for word in words:
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=font) > size[0] - 120 and line:
            lines.append(line)
            line = word
        else:
            line = trial
    lines.append(line)
    y = size[1] / 2 - len(lines) * 30
    for line in lines:
        draw.text((size[0] / 2, y), line, font=font, fill="white", anchor="ma")
        y += 60
    buffer = BytesIO()
    image.save(buffer, format="JPEG", quality=85)
    return ContentFile(buffer.getvalue())


class Command(BaseCommand):
    help = "Create demo students and activity (connections, messages, listings, clubs, coffee chats)."

    def add_arguments(self, parser):
        parser.add_argument("--email", help="Your @bc.edu email, so the demo data is set up around you.")
        parser.add_argument("--accept", action="store_true", help="Demo students accept your pending requests.")
        parser.add_argument("--clear", action="store_true", help="Delete all demo students.")

    def handle(self, *args, email=None, accept=False, clear=False, **options):
        User = get_user_model()

        if clear:
            demo_users = User.objects.filter(profile__google_id__startswith=DEMO_PREFIX)
            # Clubs protect their creator from deletion, so remove demo clubs first.
            Club.objects.filter(creator__in=demo_users).delete()
            count, _ = demo_users.delete()
            self.stdout.write(self.style.SUCCESS(f"Removed demo students ({count} rows)."))
            return

        students = {row[0]: self._student(User, *row) for row in STUDENTS}
        mentors = {name: self._mentor(students[name], *details) for name, details in MENTORS.items()}
        listings = self._listings(students)
        clubs = self._clubs(students)
        events = self._events(students)
        self.stdout.write(self.style.SUCCESS(
            f"{len(students)} demo students, {len(mentors)} mentors, {len(listings)} listings, "
            f"{len(clubs)} clubs, {len(events)} events ready."
        ))

        if not email:
            self.stdout.write("Add --email you@bc.edu to set up connections, messages and coffee chats for your account.")
            return

        you = User.objects.filter(email__iexact=email).first()
        if you is None:
            raise CommandError(f"No account with email {email}. Sign in with Google once first.")

        if accept:
            self._accept_requests(you, students)
            return

        self._connections_and_chats(you, students)
        self._marketplace_chats(you, students)
        for name in YOUR_CLUBS:
            ClubMembership.objects.get_or_create(user=you, club=clubs[name])
        coffee_note = self._coffee_chats(you, students, mentors)
        self._your_events(you, students, events)

        self.stdout.write(self.style.SUCCESS(
            f"Set up for {you.email}: connections and requests, chats in all three Messaging tabs, "
            f"membership in {len(YOUR_CLUBS)} clubs, an RSVP to \"{EVENT_YOU_ATTEND}\" "
            f"and your own event \"{YOUR_EVENT[0]}\". {coffee_note}"
        ))

    # ---- demo people ----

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

    def _mentor(self, user, topics, availability, experiences):
        profile = user.profile
        mentor, created = MentorProfile.objects.update_or_create(
            user=user,
            defaults={
                "class_year": int(profile.class_year),
                "majors": ", ".join(m for m in (profile.major, profile.major2) if m),
                "happy_to_talk_about": topics,
                "availability": availability,
                "is_opted_in": True,
                "accepting_requests": True,
            },
        )
        if created or not mentor.experiences.exists():
            for role, company, industry, term in experiences:
                Experience.objects.create(mentor=mentor, role=role, company=company, industry=industry, term=term)
        return mentor

    def _listings(self, students):
        made = []
        for seller, title, price, slug, condition, description, color in LISTINGS:
            category = Category.objects.filter(slug=slug).first() or Category.objects.first()
            listing, created = Listing.objects.get_or_create(
                seller=students[seller], title=title,
                defaults={
                    "price": Decimal(price), "category": category, "condition": condition,
                    "description": description,
                },
            )
            if created or not listing.photos.exists():
                photo = ListingPhoto(listing=listing)
                photo.image.save(f"demo-{listing.pk}.jpg", _picture(title, color), save=True)
            made.append(listing)
        return made

    def _clubs(self, students):
        made = {}
        palette = [(152, 27, 30), (47, 107, 58), (44, 90, 143), (138, 101, 18), (122, 58, 135), (85, 85, 85)]
        for i, (name, category, description, creator, members) in enumerate(CLUBS):
            club, created = Club.objects.get_or_create(
                name=name,
                defaults={"category": category, "description": description, "creator": students[creator]},
            )
            if created:
                club.image.save(f"demo-club-{club.pk}.jpg", _picture(name, palette[i % len(palette)], (1200, 500)), save=True)
            ClubMembership.objects.get_or_create(user=students[creator], club=club, defaults={"role": "admin"})
            for member in members:
                ClubMembership.objects.get_or_create(user=students[member], club=club)
            made[name] = club
        return made

    def _event(self, title, days, hour, location, description, host, color):
        event = Event.objects.filter(title=title, creator=host).first()
        if event is None:
            event = Event.objects.create(
                title=title, date_time=_event_time(days, hour), location=location,
                description=description, creator=host,
            )
        elif event.date_time <= timezone.now():
            # Re-running later keeps demo events in the future.
            event.date_time = _event_time(days, hour)
            event.save(update_fields=["date_time"])
        if not event.image:
            event.image.save(f"demo-event-{event.pk}.jpg", _picture(title, color, (1200, 500)), save=True)
        return event

    def _events(self, students):
        made = {}
        for title, days, hour, location, description, host, guests, color in EVENTS:
            event = self._event(title, days, hour, location, description, students[host], color)
            for guest in guests:
                RSVP.objects.get_or_create(event=event, student=students[guest])
            made[title] = event
        return made

    # ---- activity around your account ----

    def _your_events(self, you, students, events):
        RSVP.objects.get_or_create(event=events[EVENT_YOU_ATTEND], student=you)
        title, days, hour, location, description, guests, color = YOUR_EVENT
        yours = self._event(title, days, hour, location, description, you, color)
        for guest in guests:
            RSVP.objects.get_or_create(event=yours, student=students[guest])

    def _connections_and_chats(self, you, students):
        for username in ("liam.oconnor", "ava.patel", "mateo.garcia"):
            connections.connect_users(you, students[username])
        for username, lines in CHATS.items():
            if not get_conversation(you, students[username]):
                for who, text in lines:
                    sender, recipient = (students[username], you) if who == "them" else (you, students[username])
                    send_message(sender, recipient, text)

        your_listing = Listing.objects.filter(seller=you, is_sold=False).first()
        connections.send_request(students["chloe.nguyen"], you, note="Hi! We're in the same psych lecture.")
        connections.send_request(
            students["isabella.rossi"], you, note="Hey, I think we met at the Outing Club hike!",
        )
        return your_listing

    def _marketplace_chats(self, you, students):
        market = Conversation.Category.MARKETPLACE
        # Someone asking about your listing, if you have one.
        your_listing = Listing.objects.filter(seller=you, is_sold=False).first()
        mateo = students["mateo.garcia"]
        if your_listing and not get_conversation(you, mateo, category=market):
            send_message(mateo, you, f"Hi! Is the {your_listing.title} still available? I could pick it up this weekend.",
                         listing=your_listing)
        # You asking about Liam's monitor.
        liam = students["liam.oconnor"]
        monitor = Listing.objects.filter(seller=liam, title__icontains="monitor").first()
        if monitor and not get_conversation(you, liam, category=market):
            send_message(you, liam, "Would you take $50 for the monitor?", listing=monitor)
            send_message(liam, you, "Could do $55 and I'll throw in the HDMI cable.", listing=monitor)

    def _coffee_chats(self, you, students, mentors):
        def has_request(student, mentor):
            return CoffeeChatRequest.objects.filter(student=student, mentor=mentor).exists()

        # Your request to Chloe: pending (shows a "waiting" card in your Coffee Chats tab).
        if not has_request(you, mentors["chloe.nguyen"]):
            self._try(request_chat, you, mentors["chloe.nguyen"],
                      "Hi Chloe! I'm thinking about applying for research assistant jobs next semester. "
                      "Could we talk about how you got started in your lab?")
        # Your request to Lucas: accepted, with a short conversation.
        lucas = mentors["lucas.brennan"]
        if not has_request(you, lucas):
            item = self._try(request_chat, you, lucas,
                             "Hey Lucas, I'd love to hear how you landed your marketing internship.")
            if item:
                respond_to_request(item, lucas.user, accept=True)
                send_message(lucas.user, you, "Happy to help! Does Thursday at 10 at Hillside work?", category="coffee_chats")
                send_message(you, lucas.user, "Thursday works. See you then!", category="coffee_chats")

        # Students asking you, if you're a mentor.
        your_mentor = MentorProfile.objects.filter(user=you, is_opted_in=True, accepting_requests=True).first()
        if your_mentor is None:
            return ("Coffee Chats: you're not an active mentor, so no one could request you. "
                    "Become one from the Coffee Chats page and run this again.")
        asks = [
            ("henry.walsh", "Hi! I'm a first-year thinking about finance. Could we chat about which classes to take?"),
            ("ethan.murphy", "Hey, I'm interested in recruiting for banking. Would you have 20 minutes sometime?"),
        ]
        for username, note in asks:
            if not has_request(students[username], your_mentor):
                self._try(request_chat, students[username], your_mentor, note)
        return "Coffee Chats: 2 students are waiting for you to accept or decline."

    def _try(self, action, *args):
        try:
            return action(*args)
        except CoffeeChatRuleError as error:
            self.stdout.write(self.style.WARNING(f"Skipped a coffee chat request: {error}"))
            return None

    def _accept_requests(self, you, students):
        demo_ids = {student.pk for student in students.values()}
        accepted = 0
        pending = Connection.objects.filter(from_user=you, to_user_id__in=demo_ids).exclude(
            status=Connection.Status.ACCEPTED,
        ).select_related("to_user")
        for i, connection in enumerate(pending):
            connections.connect_users(connection.to_user, you)
            send_message(connection.to_user, you, REPLIES[i % len(REPLIES)])
            accepted += 1

        chats = CoffeeChatRequest.objects.filter(
            Q(student=you) & Q(mentor__user_id__in=demo_ids), status=CoffeeChatRequest.Status.PENDING,
        ).select_related("mentor__user")
        for item in chats:
            respond_to_request(item, item.mentor.user, accept=True)
            send_message(item.mentor.user, you,
                         "Thanks for reaching out! When works for you this week?", category="coffee_chats")
            accepted += 1

        self.stdout.write(self.style.SUCCESS(
            f"{accepted} request(s) accepted by demo students, and they said hi." if accepted
            else "No pending requests to demo students. Send one from Connections or Coffee Chats first."
        ))
