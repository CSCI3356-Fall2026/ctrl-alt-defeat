from django.urls import path
from . import views

urlpatterns = [
    path("", views.inbox, name="messaging_inbox"),
]