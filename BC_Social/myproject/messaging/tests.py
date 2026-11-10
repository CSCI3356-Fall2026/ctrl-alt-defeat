from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from connections.services import connect_users

from .models import Message

class InboxTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.alice = User.objects.create_user(username="alice")
        self.bob = User.objects.create_user(username="bob")
        self.carol = User.objects.create_user(username="carol")
        # Messaging requires an accepted connection (Delivery 4).
        connect_users(self.alice, self.bob)
        self.url = reverse("messaging_inbox")
        self.client.force_login(self.alice)

    def test_login_required(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.assertEqual(self.client.post(self.url, {}).status_code, 302)

    def test_send_and_receive(self):
        response = self.client.post(self.url, {
            "recipient": self.bob.pk, "content": "Hello Bob", "sender": self.carol.pk,
        })
        self.assertRedirects(response, self.url)
        message = Message.objects.get()
        self.assertEqual(message.sender, self.alice)
        self.assertEqual(message.recipient, self.bob)
        self.assertContains(self.client.get(self.url), "Hello Bob")
        self.assertEqual(Message.objects.count(), 1)
        self.client.force_login(self.bob)
        response = self.client.get(self.url)
        self.assertEqual(list(response.context["received_messages"]), [message])

    def test_other_peoples_messages_are_private(self):
        Message.objects.create(sender=self.bob, recipient=self.carol, content="Private message")
        self.assertNotContains(self.client.get(self.url), "Private message")

    def test_invalid_messages_are_not_saved(self):
        self.carol.is_active = False
        self.carol.save()
        for recipient, content in (
            (self.alice.pk, "Hello"), (self.carol.pk, "Hello"), (99999, "Hello"),
            (self.bob.pk, "   "), (self.bob.pk, "x" * 5001),
        ):
            response = self.client.post(self.url, {"recipient": recipient, "content": content})
            self.assertTrue(response.context["form"].errors)
        self.assertEqual(Message.objects.count(), 0)

    def test_html_is_escaped(self):
        Message.objects.create(sender=self.bob, recipient=self.alice, content="<script>alert(1)</script>")
        response = self.client.get(self.url)
        self.assertContains(response, "&lt;script&gt;")
        self.assertNotContains(response, "<script>alert(1)</script>")

    def test_csrf_protection(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.alice)
        response = client.post(self.url, {"recipient": self.bob.pk, "content": "Hello"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Message.objects.count(), 0)

    def test_pagination_keeps_older_messages_accessible(self):
        for i in range(21):
            Message.objects.create(sender=self.bob, recipient=self.alice, content=f"Message {i}")
        response = self.client.get(self.url)
        self.assertEqual(len(response.context["received_messages"]), 20)
        self.assertEqual(response.context["received_messages"][0].content, "Message 20")
        response = self.client.get(self.url, {"received_page": 2})
        self.assertEqual(response.context["received_messages"][0].content, "Message 0")


# ---- Delivery 4: conversations, connection rule, listing context, unread ----
from decimal import Decimal

from connections.models import Connection
from marketplace.models import Category, Listing

from . import services
from .models import Conversation


class SharedBackendTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.alice = User.objects.create_user(username="alice", first_name="Alice")
        self.bob = User.objects.create_user(username="bob", first_name="Bob")
        self.stranger = User.objects.create_user(username="stranger")
        connect_users(self.alice, self.bob)

    def test_both_directions_share_one_conversation(self):
        first = services.send_message(self.alice, self.bob, "Hi Bob")
        reply = services.send_message(self.bob, self.alice, "Hi Alice")
        self.assertEqual(first.conversation, reply.conversation)
        self.assertEqual(Conversation.objects.count(), 1)

    def test_strangers_cannot_message(self):
        with self.assertRaises(services.MessagingNotAllowed):
            services.send_message(self.alice, self.stranger, "Hello")
        self.assertEqual(Message.objects.count(), 0)

    def test_pending_or_declined_requests_cannot_message(self):
        Connection.objects.create(from_user=self.alice, to_user=self.stranger)
        with self.assertRaises(services.MessagingNotAllowed):
            services.send_message(self.alice, self.stranger, "Hello")
        Connection.objects.filter(to_user=self.stranger).update(status="declined")
        with self.assertRaises(services.MessagingNotAllowed):
            services.send_message(self.stranger, self.alice, "Hello")

    def test_removed_connection_stops_new_messages_but_keeps_history(self):
        from connections.services import remove_connection
        services.send_message(self.alice, self.bob, "Before")
        remove_connection(self.alice, self.bob)
        with self.assertRaises(services.MessagingNotAllowed):
            services.send_message(self.alice, self.bob, "After")
        self.assertEqual(Message.objects.get().content, "Before")

    def test_empty_and_too_long_messages_are_rejected(self):
        for content in ("", "   ", "x" * 5001):
            with self.assertRaises(services.InvalidMessage):
                services.send_message(self.alice, self.bob, content)

    def test_listing_context_is_saved(self):
        listing = Listing.objects.create(
            title="Desk lamp", price=Decimal("10"), category=Category.objects.first(),
            description="Works", seller=self.bob,
        )
        message = services.send_message(self.alice, self.bob, "Still available?", listing=listing)
        self.assertEqual(message.listing, listing)

    def test_unread_counts_and_mark_read(self):
        services.send_message(self.alice, self.bob, "One")
        services.send_message(self.alice, self.bob, "Two")
        services.send_message(self.bob, self.alice, "Reply")
        self.assertEqual(services.unread_count(self.bob), 2)
        chat = services.conversations_for(self.bob)[0]
        self.assertEqual(chat.unread, 2)
        self.assertEqual(chat.other, self.alice)
        self.assertEqual(chat.last_message.content, "Reply")
        services.mark_conversation_read(chat, self.bob)
        self.assertEqual(services.unread_count(self.bob), 0)
        self.assertEqual(services.unread_count(self.alice), 1)

    def test_conversations_sorted_by_latest_message(self):
        carol = get_user_model().objects.create_user(username="carol")
        connect_users(self.alice, carol)
        services.send_message(self.alice, self.bob, "Older")
        services.send_message(self.alice, carol, "Newer")
        self.assertEqual([c.other for c in services.conversations_for(self.alice)], [carol, self.bob])


class ConversationPageTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.alice = User.objects.create_user(username="alice", first_name="Alice")
        self.bob = User.objects.create_user(username="bob", first_name="Bob")
        self.stranger = User.objects.create_user(username="stranger", first_name="Sam")
        connect_users(self.alice, self.bob)
        self.client.force_login(self.alice)

    def url(self, user):
        return reverse("messaging_conversation", args=[user.pk])

    def test_shows_history_in_order_and_replies(self):
        services.send_message(self.bob, self.alice, "First")
        response = self.client.post(self.url(self.bob), {"content": "Second"})
        self.assertRedirects(response, self.url(self.bob))
        page = self.client.get(self.url(self.bob)).content.decode()
        self.assertLess(page.index("First"), page.index("Second"))

    def test_opening_marks_messages_read(self):
        services.send_message(self.bob, self.alice, "Unread")
        self.client.get(self.url(self.bob))
        self.assertFalse(Message.objects.filter(is_read=False).exists())

    def test_stranger_page_offers_connection_request_instead_of_reply(self):
        response = self.client.get(self.url(self.stranger))
        self.assertContains(response, "Send connection request")
        self.assertNotContains(response, 'name="content"')

    def test_posting_to_a_stranger_is_blocked(self):
        response = self.client.post(self.url(self.stranger), {"content": "Hi"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Message.objects.count(), 0)

    def test_cannot_read_other_peoples_conversations(self):
        carol = get_user_model().objects.create_user(username="carol")
        connect_users(self.bob, carol)
        services.send_message(self.bob, carol, "Secret")
        self.assertNotContains(self.client.get(self.url(carol)), "Secret")
        self.assertNotContains(self.client.get(self.url(self.bob)), "Secret")

    def test_listing_link_carries_context_into_first_message(self):
        listing = Listing.objects.create(
            title="Desk lamp", price=Decimal("10"), category=Category.objects.first(),
            description="Works", seller=self.bob,
        )
        response = self.client.get(self.url(self.bob), {"listing": listing.pk})
        self.assertContains(response, "About: Desk lamp")
        self.client.post(self.url(self.bob), {"content": "Is it available?", "listing": listing.pk})
        self.assertEqual(Message.objects.get().listing, listing)

    def test_self_and_missing_users(self):
        self.assertRedirects(self.client.get(self.url(self.alice)), reverse("messaging_inbox"))
        self.assertEqual(self.client.get(reverse("messaging_conversation", args=[9999])).status_code, 404)

    def test_login_required(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url(self.bob)).status_code, 302)

    def test_inbox_dropdown_only_lists_connections(self):
        response = self.client.get(reverse("messaging_inbox"))
        choices = list(response.context["form"].fields["recipient"].queryset)
        self.assertEqual(choices, [self.bob])
