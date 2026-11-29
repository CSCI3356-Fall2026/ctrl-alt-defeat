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
        self.assertEqual(response.context["conversations"][0].last_message, message)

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

    def test_conversation_keeps_full_history(self):
        for i in range(21):
            Message.objects.create(sender=self.bob, recipient=self.alice, content=f"Message {i}")
        response = self.client.get(self.url)
        self.assertEqual(response.context["conversations"][0].last_message.content, "Message 20")
        response = self.client.get(reverse("messaging_conversation", args=[self.bob.pk]))
        self.assertEqual(len(response.context["chat_messages"]), 21)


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
        history = page.split('class="msg-history"', 1)[1]
        self.assertLess(history.index("First"), history.index("Second"))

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


class CategoryTests(TestCase):
    def setUp(self):
        from coffeechats.models import MentorProfile, CoffeeChatRequest, current_senior_class_year
        User = get_user_model()
        self.student = User.objects.create_user(username="student")
        self.mentor = User.objects.create_user(username="mentor")
        connect_users(self.student, self.mentor)
        profile = MentorProfile.objects.create(user=self.mentor, class_year=current_senior_class_year(), majors="CS")
        CoffeeChatRequest.objects.create(student=self.student, mentor=profile, note="Career advice", status="accepted")
        self.listing = Listing.objects.create(title="Desk lamp", description="Works", price=10, seller=self.mentor, category=Category.objects.first())
        self.general = services.send_message(self.mentor, self.student, "Connection only")
        self.market = services.send_message(self.mentor, self.student, "Marketplace only", listing=self.listing)
        self.coffee = services.send_message(self.mentor, self.student, "Coffee chat only", category="coffee_chats")
        self.client.force_login(self.student)

    def test_same_pair_has_three_separate_threads(self):
        self.assertEqual(Conversation.objects.count(), 3)
        for message, category in [(self.general, "connections"), (self.market, "marketplace"), (self.coffee, "coffee_chats")]:
            reply = services.send_message(self.student, self.mentor, "Reply", category=category)
            self.assertEqual(reply.conversation_id, message.conversation_id)

    def test_tabs_filter_conversations_and_messages(self):
        for message in [self.general, self.market, self.coffee]:
            response = self.client.get(reverse("messaging_inbox"), {"category": message.conversation.category})
            self.assertEqual([c.pk for c in response.context["conversations"]], [message.conversation_id])
            self.assertEqual(response.context["conversations"][0].last_message, message)
            for other in [self.general, self.market, self.coffee]:
                if other != message:
                    self.assertNotContains(response, other.content)
            for label in ["Connections", "Marketplace", "Coffee Chats"]:
                self.assertContains(response, label)

    def test_replies_keep_category_without_listing(self):
        url = reverse("messaging_conversation", args=[self.mentor.pk]) + "?category=marketplace"
        response = self.client.post(url, {"content": "When can I collect it?", "category": "marketplace"})
        self.assertRedirects(response, url)
        self.assertEqual(Message.objects.get(content="When can I collect it?").conversation_id, self.market.conversation_id)
        response = self.client.get(url)
        self.assertNotContains(response, self.general.content)
        self.assertNotContains(response, self.coffee.content)

    def test_opening_one_category_only_clears_its_unread_messages(self):
        url = reverse("messaging_conversation", args=[self.mentor.pk])
        self.client.get(url, {"category": "coffee_chats"})
        for message, unread in [(self.general, True), (self.market, True), (self.coffee, False)]:
            message.refresh_from_db()
            self.assertEqual(not message.is_read, unread)

    def test_notification_links_include_category(self):
        response = self.client.get(reverse("notifications:index"))
        self.assertContains(response, "?category=marketplace")
        self.assertContains(response, "?category=coffee_chats")

    def test_coffee_category_requires_accepted_request(self):
        from coffeechats.models import CoffeeChatRequest
        CoffeeChatRequest.objects.all().update(status="pending")
        with self.assertRaises(services.MessagingNotAllowed):
            services.send_message(self.student, self.mentor, "Too early", category="coffee_chats")
        response = self.client.post(reverse("messaging_conversation", args=[self.mentor.pk]), {"content": "Too early", "category": "coffee_chats"})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Message.objects.filter(content="Too early").exists())

    def test_invalid_category_and_unrelated_listing_rejected(self):
        self.assertEqual(self.client.get(reverse("messaging_inbox"), {"category": "bad"}).status_code, 404)
        with self.assertRaises(services.InvalidMessage):
            services.send_message(self.student, self.mentor, "Hello", category="bad")
        stranger = get_user_model().objects.create_user(username="unrelated")
        self.listing.seller = stranger
        self.listing.save()
        with self.assertRaises(services.InvalidMessage):
            services.send_message(self.student, self.mentor, "Hello", listing=self.listing)
        response = self.client.get(reverse("messaging_conversation", args=[self.mentor.pk]), {"listing": self.listing.pk})
        self.assertEqual(response.status_code, 404)

    def test_data_migration_preserves_history_and_read_state(self):
        from importlib import import_module
        from django.apps import apps
        from django.db import connection
        migration = import_module("messaging.migrations.0005_conversation_categories")
        self.market.conversation.messages.update(conversation=self.general.conversation)
        self.market.conversation.delete()
        self.general.is_read = True
        self.general.save()
        editor = type("Editor", (), {"connection": connection})()
        migration.split_marketplace_messages(apps, editor)
        self.market.refresh_from_db()
        self.general.refresh_from_db()
        self.assertEqual(self.market.conversation.category, "marketplace")
        self.assertEqual(self.general.conversation.category, "connections")
        self.assertTrue(self.general.is_read)
        self.assertEqual(Message.objects.count(), 3)
        migration.merge_categories(apps, editor)
        self.assertEqual(Conversation.objects.count(), 1)
        self.assertEqual(Message.objects.count(), 3)


class MarketplaceComposerTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.seller = User.objects.create_user(username="seller")
        self.buyer = User.objects.create_user(username="buyer")
        self.other = User.objects.create_user(username="other")
        connect_users(self.seller, self.buyer)
        self.listing = Listing.objects.create(title="My desk", description="Good desk", price=20, seller=self.seller, category=Category.objects.first())
        self.url = reverse("messaging_inbox") + "?category=marketplace"
        self.client.force_login(self.seller)

    def test_seller_can_start_conversation_about_own_listing(self):
        response = self.client.post(self.url, {"recipient": self.buyer.pk, "listing": self.listing.pk, "content": "Interested in my desk?"})
        self.assertRedirects(response, reverse("messaging_conversation", args=[self.buyer.pk]) + "?category=marketplace")
        message = Message.objects.get()
        self.assertEqual(message.listing, self.listing)
        self.assertEqual(message.conversation.category, "marketplace")
        self.assertEqual(message.sender, self.seller)

    def test_buyer_can_start_conversation_about_seller_listing(self):
        self.client.force_login(self.buyer)
        response = self.client.post(self.url, {"recipient": self.seller.pk, "listing": self.listing.pk, "content": "Is this available?"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Message.objects.get().listing, self.listing)

    def test_unconnected_recipient_and_unrelated_listing_are_rejected(self):
        response = self.client.post(self.url, {"recipient": self.other.pk, "listing": self.listing.pk, "content": "Hi"})
        self.assertTrue(response.context["form"].errors)
        connect_users(self.seller, self.other)
        self.listing.seller = self.other
        self.listing.save()
        response = self.client.post(self.url, {"recipient": self.buyer.pk, "listing": self.listing.pk, "content": "Hi"})
        self.assertIn("listing", response.context["form"].errors)
        self.assertFalse(Message.objects.exists())

    def test_missing_or_sold_listing_cannot_start_thread(self):
        response = self.client.post(self.url, {"recipient": self.buyer.pk, "content": "Hi"})
        self.assertIn("listing", response.context["form"].errors)
        self.listing.is_sold = True
        self.listing.save()
        response = self.client.post(self.url, {"recipient": self.buyer.pk, "listing": self.listing.pk, "content": "Hi"})
        self.assertIn("listing", response.context["form"].errors)
        self.assertFalse(Message.objects.exists())


class ConversationUpdatesTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.alice = User.objects.create_user(username="alice", first_name="Alice")
        self.bob = User.objects.create_user(username="bob", first_name="Bob")
        self.carol = User.objects.create_user(username="carol", first_name="Carol")
        connect_users(self.alice, self.bob)
        connect_users(self.alice, self.carol)
        self.client.force_login(self.alice)
        self.url = reverse("messaging_conversation", args=[self.bob.pk])

    def test_updates_include_new_messages_and_preserve_category_privacy(self):
        first = services.send_message(self.bob, self.alice, "First reply")
        services.send_message(self.carol, self.alice, "Separate private chat")
        response = self.client.get(self.url, {"live": "1"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual(response.json()["last_message_id"], first.pk)
        self.assertNotIn("Separate private chat", response.json()["history"])
        second = services.send_message(self.bob, self.alice, "<script>New reply</script>")
        response = self.client.get(self.url, {"live": "1"})
        self.assertEqual(response.json()["message_count"], 2)
        self.assertEqual(response.json()["last_message_id"], second.pk)
        self.assertIn("&lt;script&gt;", response.json()["history"])
        second.refresh_from_db()
        self.assertTrue(second.is_read)

    def test_updates_require_login(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url, {"live": "1"}).status_code, 302)

    def test_search_filters_people_in_selected_tab(self):
        services.send_message(self.bob, self.alice, "Hello")
        services.send_message(self.carol, self.alice, "Hi")
        response = self.client.get(reverse("messaging_inbox"), {"q": "bOb", "category": "connections"})
        self.assertEqual([chat.other for chat in response.context["conversations"]], [self.bob])
        response = self.client.get(reverse("messaging_inbox"), {"q": "Nobody"})
        self.assertEqual(response.context["conversations"], [])
        self.assertContains(response, "No conversations match")


# ---- Delivery 5: delete for me, coffee chat request cards, picking a person ----
from coffeechats.models import CoffeeChatRequest, Experience, Industry, MentorProfile, current_senior_class_year
from coffeechats.services import request_chat


class DeleteForMeTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.alice = User.objects.create_user(username="alice", first_name="Alice")
        self.bob = User.objects.create_user(username="bob", first_name="Bob")
        self.carol = User.objects.create_user(username="carol")
        connect_users(self.alice, self.bob)
        self.client.force_login(self.alice)
        self.chat_url = reverse("messaging_conversation", args=[self.bob.pk])

    def test_deleting_a_message_hides_it_only_for_you(self):
        keep = services.send_message(self.bob, self.alice, "Keep me")
        gone = services.send_message(self.alice, self.bob, "Delete me")
        response = self.client.post(reverse("messaging_delete_message", args=[gone.pk]))
        self.assertRedirects(response, self.chat_url)
        self.assertEqual(list(self.client.get(self.chat_url).context["chat_messages"]), [keep])
        self.client.force_login(self.bob)
        self.assertEqual(len(self.client.get(self.chat_url.replace(str(self.bob.pk), str(self.alice.pk))).context["chat_messages"]), 2)
        self.assertTrue(Message.objects.filter(pk=gone.pk).exists())

    def test_deleting_an_unread_message_clears_its_badge(self):
        unread = services.send_message(self.bob, self.alice, "Unread")
        self.client.post(reverse("messaging_delete_message", args=[unread.pk]))
        self.assertEqual(services.unread_count(self.alice), 0)

    def test_cannot_delete_other_peoples_messages(self):
        connect_users(self.bob, self.carol)
        private = services.send_message(self.bob, self.carol, "Not yours")
        self.assertEqual(self.client.post(reverse("messaging_delete_message", args=[private.pk])).status_code, 404)
        self.assertFalse(private.hidden_for.exists())

    def test_delete_requires_post(self):
        message = services.send_message(self.alice, self.bob, "Hi")
        self.assertEqual(self.client.get(reverse("messaging_delete_message", args=[message.pk])).status_code, 405)

    def test_deleting_a_conversation_hides_it_only_for_you_until_a_new_message(self):
        services.send_message(self.bob, self.alice, "Old news")
        response = self.client.post(reverse("messaging_delete_conversation", args=[self.bob.pk]), {"category": "connections"})
        self.assertRedirects(response, reverse("messaging_inbox") + "?category=connections")
        self.assertEqual(services.conversations_for(self.alice), [])
        self.assertEqual(services.unread_count(self.alice), 0)
        self.assertEqual(len(services.conversations_for(self.bob)), 1)  # Bob still has it
        services.send_message(self.bob, self.alice, "Fresh start")
        chats = services.conversations_for(self.alice)
        self.assertEqual(len(chats), 1)
        history = self.client.get(self.chat_url).context["chat_messages"]
        self.assertEqual([m.content for m in history], ["Fresh start"])

    def test_deleting_a_conversation_only_affects_that_tab(self):
        services.send_message(self.bob, self.alice, "General")
        self.client.post(reverse("messaging_delete_conversation", args=[self.bob.pk]), {"category": "marketplace"})
        self.assertEqual(len(services.conversations_for(self.alice)), 1)


class CoffeeChatCardTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.student = User.objects.create_user(username="student", first_name="Sam")
        mentor_user = User.objects.create_user(username="mentor", first_name="Maya")
        self.mentor = MentorProfile.objects.create(user=mentor_user, class_year=current_senior_class_year(), majors="Biology")
        Experience.objects.create(mentor=self.mentor, company="Lab", role="Assistant", industry=Industry.RESEARCH, term="2026")
        self.item = request_chat(self.student, self.mentor, "Could we talk about research?")
        self.student_view = reverse("messaging_conversation", args=[mentor_user.pk]) + "?category=coffee_chats"
        self.mentor_view = reverse("messaging_conversation", args=[self.student.pk]) + "?category=coffee_chats"

    def test_request_appears_in_both_coffee_chat_tabs_as_pending(self):
        for user in (self.student, self.mentor.user):
            chats = services.conversations_for(user, category="coffee_chats")
            self.assertEqual(len(chats), 1)
        self.assertEqual(services.unread_count(self.mentor.user), 1)  # counts toward the Messaging badge

    def test_student_sees_pending_note_and_cannot_reply(self):
        self.client.force_login(self.student)
        response = self.client.get(self.student_view)
        self.assertContains(response, "Coffee chat request")
        self.assertContains(response, "Pending")
        self.assertContains(response, "hasn't accepted yet")
        self.assertNotContains(response, 'id="reply-form"')
        response = self.client.post(self.student_view, {"content": "Hello?", "category": "coffee_chats"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Message.objects.count(), 1)

    def test_mentor_can_accept_from_the_chat(self):
        self.client.force_login(self.mentor.user)
        response = self.client.get(self.mentor_view)
        self.assertContains(response, reverse("coffeechats:respond", args=[self.item.pk, "accept"]))
        self.client.post(reverse("coffeechats:respond", args=[self.item.pk, "accept"]))
        response = self.client.get(self.mentor_view)
        self.assertContains(response, "Accepted")
        self.assertContains(response, 'id="reply-form"')
        self.client.post(self.mentor_view, {"content": "Happy to!", "category": "coffee_chats"})
        self.assertEqual(Message.objects.filter(conversation__category="coffee_chats").count(), 2)

    def test_mentor_can_decline_from_the_chat_and_stays_there(self):
        self.client.force_login(self.mentor.user)
        response = self.client.post(
            reverse("coffeechats:respond", args=[self.item.pk, "decline"]), {"next": self.mentor_view},
        )
        self.assertRedirects(response, self.mentor_view, fetch_redirect_response=False)
        self.client.force_login(self.student)
        self.assertContains(self.client.get(self.student_view), "declined this request")

    def test_decline_ignores_offsite_next(self):
        self.client.force_login(self.mentor.user)
        response = self.client.post(
            reverse("coffeechats:respond", args=[self.item.pk, "decline"]), {"next": "https://evil.example.com/"},
        )
        self.assertRedirects(response, reverse("coffeechats:requests"), fetch_redirect_response=False)

    def test_strangers_cannot_see_the_card(self):
        stranger = get_user_model().objects.create_user(username="stranger")
        self.client.force_login(stranger)
        response = self.client.get(reverse("messaging_conversation", args=[self.student.pk]) + "?category=coffee_chats")
        self.assertNotContains(response, "Could we talk about research?")


class PersonPickerTests(TestCase):
    def test_new_message_lists_only_your_connections(self):
        User = get_user_model()
        me = User.objects.create_user(username="me", first_name="Me")
        friend = User.objects.create_user(username="friend", first_name="Friend", email="friend@bc.edu")
        User.objects.create_user(username="stranger", first_name="Stranger", email="stranger@bc.edu")
        connect_users(me, friend)
        self.client.force_login(me)
        response = self.client.get(reverse("messaging_inbox"))
        self.assertEqual(list(response.context["people"]), [friend])
        self.assertContains(response, reverse("messaging_conversation", args=[friend.pk]))
        self.assertNotContains(response, "stranger@bc.edu")
        self.assertNotContains(response, "<select")
