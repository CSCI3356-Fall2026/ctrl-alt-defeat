from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from connections.models import Connection
from connections.services import connect_users
from landing.models import UserProfile
from messaging.models import Message
from messaging.services import send_message

from .services import counts_for


class NotificationPageTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.alice = User.objects.create_user(username="alice", first_name="Alice", last_name="A")
        self.bob = User.objects.create_user(username="bob", first_name="Bob", last_name="B")
        self.cara = User.objects.create_user(username="cara", first_name="Cara", last_name="C")
        connect_users(self.alice, self.bob)
        self.url = reverse("notifications:index")

    def test_anonymous_visitor_is_sent_to_the_login_page(self):
        response = self.client.get(self.url)
        self.assertRedirects(response, f"{reverse('home')}?next={self.url}")

    def test_incomplete_profile_is_still_sent_to_profile(self):
        UserProfile.objects.create(user=self.bob, google_id="bob-google", class_year="", major="")
        self.client.force_login(self.bob)
        response = self.client.get(self.url)
        self.assertRedirects(response, reverse("profile"), fetch_redirect_response=False)

    def test_lists_unread_messages_and_incoming_requests_only(self):
        send_message(self.alice, self.bob, "Hello from Alice")
        send_message(self.alice, self.bob, "Second note")
        send_message(self.bob, self.alice, "Bob already replied")
        Message.objects.create(sender=self.cara, recipient=self.alice, content="Not for Bob")
        Connection.objects.create(from_user=self.cara, to_user=self.bob, note="Study group")
        Connection.objects.create(from_user=self.bob, to_user=self.cara, note="Bob sent this")
        self.client.force_login(self.bob)

        response = self.client.get(self.url)

        self.assertContains(response, "Alice A")
        self.assertContains(response, "Second note")
        self.assertContains(response, "2 new")
        self.assertContains(response, "Cara C")
        self.assertContains(response, "Study group")
        self.assertNotContains(response, "Not for Bob")
        self.assertNotContains(response, "Bob sent this")
        self.assertNotContains(response, "Bob already replied")
        self.assertContains(response, 'href="/connections/"')
        self.assertContains(response, f'href="{reverse("messaging_conversation", args=[self.alice.pk])}"')

    def test_read_messages_and_answered_requests_are_not_listed(self):
        message = send_message(self.alice, self.bob, "Already opened")
        message.is_read = True
        message.save(update_fields=["is_read"])
        Connection.objects.create(
            from_user=self.cara, to_user=self.bob, status=Connection.Status.ACCEPTED,
        )
        self.client.force_login(self.bob)

        response = self.client.get(self.url)

        self.assertContains(response, "No unread messages.")
        self.assertContains(response, "No connection requests waiting for you.")
        self.assertNotContains(response, "Already opened")
        self.assertNotContains(response, "Mark messages as read")
        self.assertEqual(counts_for(self.bob)["notification_count"], 0)

    def test_mark_messages_read_clears_messages_and_leaves_requests(self):
        dana = get_user_model().objects.create_user(username="dana", first_name="Dana")
        connect_users(self.bob, dana)
        send_message(self.alice, self.bob, "Please read this")
        send_message(self.bob, dana, "Still unread for Dana")
        Connection.objects.create(from_user=self.cara, to_user=self.bob, note="Keep this request")
        self.client.force_login(self.bob)

        response = self.client.post(reverse("notifications:mark_read"))

        self.assertRedirects(response, self.url)
        self.assertFalse(Message.objects.filter(recipient=self.bob, is_read=False).exists())
        self.assertTrue(Message.objects.filter(recipient=dana, content="Still unread for Dana", is_read=False).exists())
        follow = self.client.get(self.url)
        self.assertNotContains(follow, "Please read this")
        self.assertContains(follow, "Keep this request")
        self.assertContains(follow, "Cara C")

    def test_mark_read_requires_post_and_csrf(self):
        send_message(self.alice, self.bob, "Stay unread")
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(reverse("notifications:mark_read")).status_code, 405)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.bob)
        response = client.post(reverse("notifications:mark_read"))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Message.objects.filter(recipient=self.bob, is_read=False).exists())

    def test_message_preview_is_escaped(self):
        send_message(self.alice, self.bob, "<script>alert(1)</script>")
        self.client.force_login(self.bob)
        response = self.client.get(self.url)
        self.assertContains(response, "&lt;script&gt;")
        self.assertNotContains(response, "<script>alert(1)</script>")

    def test_opening_a_conversation_clears_that_notification(self):
        send_message(self.alice, self.bob, "Open me")
        Connection.objects.create(from_user=self.cara, to_user=self.bob, note="Still pending")
        self.client.force_login(self.bob)
        self.client.get(reverse("messaging_conversation", args=[self.alice.pk]))
        response = self.client.get(self.url)
        self.assertNotContains(response, "Open me")
        self.assertContains(response, "Still pending")

    def test_sidebar_has_a_notifications_link_with_the_total(self):
        send_message(self.alice, self.bob, "One")
        send_message(self.alice, self.bob, "Two")
        Connection.objects.create(from_user=self.cara, to_user=self.bob)
        self.client.force_login(self.bob)
        response = self.client.get(reverse("messaging_inbox"))
        page = response.content.decode()
        sidebar = page.split('<aside class="eb-sidebar">')[1].split("</aside>")[0]
        # Notifications carries the total; Messaging counts only unread messages.
        notifications = sidebar.split('href="/notifications/"')[1].split("</a>")[0]
        messaging = sidebar.split('href="/messaging/"')[1].split("</a>")[0]
        connections = sidebar.split('href="/connections/"')[1].split("</a>")[0]
        self.assertIn(">3<", notifications)
        self.assertIn(">2<", messaging)
        self.assertNotIn("eb-badge", connections)

    def test_home_links_to_notifications_when_there_is_something_new(self):
        UserProfile.objects.create(
            user=self.bob, google_id="bob-complete", class_year="2027", major="Computer Science",
        )
        send_message(self.alice, self.bob, "Come see this")
        self.client.force_login(self.bob)
        response = self.client.get(reverse("feed"))
        self.assertContains(response, "Open notifications")
        self.assertContains(response, "1 new notification")
        self.assertNotContains(response, "does not send notifications")

    def test_home_without_notices_has_no_badge(self):
        UserProfile.objects.create(
            user=self.bob, google_id="bob-quiet", class_year="2027", major="Computer Science",
        )
        self.client.force_login(self.bob)
        response = self.client.get(reverse("feed"))
        self.assertContains(response, "Notifications")
        self.assertNotContains(response, "Open notifications")
        self.assertNotContains(response, 'class="eb-badge"')
        self.assertNotContains(response, "does not send notifications")
