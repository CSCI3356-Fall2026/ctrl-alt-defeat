from django.urls import path

from . import views

app_name = "events"

urlpatterns = [
    path("", views.event_list, name="list"),
    path("new/", views.event_create, name="create"),
    path("<int:pk>/", views.event_detail, name="detail"),
    path("<int:pk>/edit/", views.event_edit, name="edit"),
    path("<int:pk>/updates/", views.event_message, name="message"),
    path("<int:pk>/delete/", views.event_delete, name="delete"),
    path("<int:pk>/rsvp/", views.event_rsvp, name="rsvp"),
    path("<int:pk>/cancel/", views.event_cancel_rsvp, name="cancel_rsvp"),
    path("<int:pk>/admins/invite/", views.event_invite_admin, name="invite_admin"),
    path("admins/<int:invite_id>/accept/", views.event_accept_admin, name="accept_admin"),
    path("admins/<int:invite_id>/decline/", views.event_decline_admin, name="decline_admin"),
    path("admins/<int:invite_id>/cancel/", views.event_cancel_admin, name="cancel_admin"),
    path("admins/<int:invite_id>/remove/", views.event_remove_admin, name="remove_admin"),
]
