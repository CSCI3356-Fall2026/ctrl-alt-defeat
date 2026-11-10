from django.contrib import admin

from .models import Connection


@admin.register(Connection)
class ConnectionAdmin(admin.ModelAdmin):
    list_display = ("from_user", "to_user", "status", "listing", "created_at")
    list_filter = ("status",)
    search_fields = ("from_user__email", "to_user__email")
