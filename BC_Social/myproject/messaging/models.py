from django.conf import settings
from django.db import models
from django.db.models import F, Q


class Conversation(models.Model):
    """One ongoing chat between two students.

    The pair is stored in a fixed order (lower user id first) so the same two
    students share one conversation per category, whoever writes first.
    """
    class Category(models.TextChoices):
        CONNECTIONS = "connections", "Connections"
        MARKETPLACE = "marketplace", "Marketplace"
        COFFEE_CHATS = "coffee_chats", "Coffee Chats"

    category = models.CharField(max_length=20, choices=Category.choices, default=Category.CONNECTIONS)

    user_a = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='+',
    )
    user_b = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='+',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    # Updated whenever a message is sent, so the inbox can sort by latest activity.
    updated_at = models.DateTimeField(auto_now_add=True)
    # "Delete conversation" is per person: each side hides everything sent
    # before the moment they deleted it. New messages after that still show.
    a_cleared_at = models.DateTimeField(null=True, blank=True)
    b_cleared_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-updated_at', '-pk']
        constraints = [
            models.UniqueConstraint(fields=['user_a', 'user_b', 'category'], name='one_conversation_per_pair_category'),
            models.CheckConstraint(condition=Q(user_a__lt=F('user_b')), name='conversation_pair_ordered'),
        ]

    def __str__(self):
        return f'Conversation between {self.user_a} and {self.user_b}'

    @classmethod
    def between(cls, a, b, category=Category.CONNECTIONS):
        """Get (or start) the conversation between two students."""
        low, high = sorted((a, b), key=lambda user: user.pk)
        conversation, _ = cls.objects.get_or_create(user_a=low, user_b=high, category=category)
        return conversation

    def includes(self, user):
        return user.pk in (self.user_a_id, self.user_b_id)

    def other_participant(self, user):
        return self.user_b if user.pk == self.user_a_id else self.user_a

    def cleared_at_for(self, user):
        return self.a_cleared_at if user.pk == self.user_a_id else self.b_cleared_at


class Message(models.Model):
    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.CASCADE,
        related_name='messages',
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='sent_messages'
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='received_messages'
    )
    content = models.TextField()
    timestamp = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False)
    # Optional context, e.g. the Marketplace listing this message is about.
    listing = models.ForeignKey(
        'marketplace.Listing',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='messages',
    )
    # Set on the note a student sends with a coffee chat request. The message
    # shows as a request card (pending / accepted / declined) in Coffee Chats.
    coffee_chat_request = models.OneToOneField(
        'coffeechats.CoffeeChatRequest',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='card',
    )
    # "Delete message" is per person: it hides the message only for these users.
    hidden_for = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name='hidden_messages',
    )

    class Meta:
        indexes = [models.Index(fields=['conversation', 'timestamp'])]

    def save(self, *args, **kwargs):
        # Older code (and tests) create messages with just sender + recipient.
        if self.conversation_id is None:
            self.conversation = Conversation.between(self.sender, self.recipient)
        super().save(*args, **kwargs)

    def __str__(self):
        return f'Message from {self.sender} to {self.recipient} at {self.timestamp}'
