from django.contrib import admin

from .models import Conversation, Message


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ('user_a', 'user_b', 'category', 'updated_at')
    list_filter = ('category',)


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ('sender', 'recipient', 'timestamp', 'is_read', 'listing')
    list_filter = ('is_read', 'conversation__category')
