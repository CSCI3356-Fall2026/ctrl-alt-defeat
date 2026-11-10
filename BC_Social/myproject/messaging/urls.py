from django.urls import path
from . import views

urlpatterns = [
    path("", views.inbox, name="messaging_inbox"),
    path("with/<int:user_id>/", views.conversation, name="messaging_conversation"),
]
