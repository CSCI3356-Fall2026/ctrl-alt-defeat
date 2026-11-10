"""Put every existing message into a conversation between its sender and recipient."""
from django.db import migrations, models


def fill_conversations(apps, schema_editor):
    Conversation = apps.get_model("messaging", "Conversation")
    Message = apps.get_model("messaging", "Message")
    # A message to yourself can't belong to a two-person conversation.
    Message.objects.filter(sender_id=models.F("recipient_id")).delete()
    for message in Message.objects.filter(conversation__isnull=True).order_by("timestamp", "pk"):
        low, high = sorted((message.sender_id, message.recipient_id))
        conversation, _ = Conversation.objects.get_or_create(user_a_id=low, user_b_id=high)
        message.conversation = conversation
        message.save(update_fields=["conversation"])
    # Sort old conversations by their latest message, not by when this migration ran.
    for conversation in Conversation.objects.all():
        latest = conversation.messages.order_by("-timestamp").first()
        if latest:
            Conversation.objects.filter(pk=conversation.pk).update(
                created_at=conversation.messages.order_by("timestamp").first().timestamp,
                updated_at=latest.timestamp,
            )


class Migration(migrations.Migration):
    dependencies = [("messaging", "0002_conversation_and_listing")]
    operations = [migrations.RunPython(fill_conversations, migrations.RunPython.noop)]
