"""Give coffee chat requests that are still pending a request card in Messaging.

Requests answered before this change already have their history (accepted ones
got the note as a message when accepted), so only pending ones need a card.
"""
from django.db import migrations
from django.db.models import Max


def add_cards(apps, schema_editor):
    CoffeeChatRequest = apps.get_model("coffeechats", "CoffeeChatRequest")
    Conversation = apps.get_model("messaging", "Conversation")
    Message = apps.get_model("messaging", "Message")
    for item in CoffeeChatRequest.objects.filter(status="pending").select_related("mentor"):
        if Message.objects.filter(coffee_chat_request=item).exists():
            continue
        student_id, mentor_id = item.student_id, item.mentor.user_id
        if student_id == mentor_id:
            continue
        low, high = sorted((student_id, mentor_id))
        conversation, _ = Conversation.objects.get_or_create(user_a_id=low, user_b_id=high, category="coffee_chats")
        message = Message.objects.create(
            conversation=conversation, sender_id=student_id, recipient_id=mentor_id,
            content=item.note, coffee_chat_request=item,
        )
        # Keep the request's original time rather than the time of this migration.
        Message.objects.filter(pk=message.pk).update(timestamp=item.created_at)
        latest = conversation.messages.aggregate(latest=Max("timestamp"))["latest"]
        Conversation.objects.filter(pk=conversation.pk).update(updated_at=latest)


class Migration(migrations.Migration):
    dependencies = [
        ("messaging", "0006_delete_for_me_and_request_cards"),
        ("coffeechats", "0002_mentor_availability"),
    ]
    operations = [migrations.RunPython(add_cards, migrations.RunPython.noop)]
