from django.contrib import admin

from .models import CoffeeChatRequest, Experience, MentorProfile


class ExperienceInline(admin.TabularInline):
    model = Experience
    extra = 1


@admin.register(MentorProfile)
class MentorProfileAdmin(admin.ModelAdmin):
    list_display = ("display_name", "class_year", "majors", "is_opted_in", "accepting_requests")
    list_filter = ("class_year", "is_opted_in", "accepting_requests")
    search_fields = ("user__first_name", "user__last_name", "majors")
    inlines = [ExperienceInline]


@admin.register(CoffeeChatRequest)
class CoffeeChatRequestAdmin(admin.ModelAdmin):
    list_display = ("student", "mentor", "status", "created_at")
    list_filter = ("status",)
