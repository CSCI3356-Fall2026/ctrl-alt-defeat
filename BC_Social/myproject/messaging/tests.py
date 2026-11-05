from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from .models import Message

class InboxTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.alice = User.objects.create_user(username="alice")
        self.bob = User.objects.create_user(username="bob")
        self.carol = User.objects.create_user(username="carol")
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
