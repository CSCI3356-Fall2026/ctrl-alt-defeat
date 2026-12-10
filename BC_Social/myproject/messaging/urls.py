from django.urls import path
from . import views

urlpatterns = [
    path("", views.inbox, name="messaging_inbox"),
    path("clubs/", views.club_inbox, name="messaging_clubs"),
    path("with/<int:user_id>/", views.conversation, name="messaging_conversation"),
    path("with/<int:user_id>/delete/", views.delete_conversation, name="messaging_delete_conversation"),
    path("message/<int:message_id>/delete/", views.delete_message, name="messaging_delete_message"),
]
