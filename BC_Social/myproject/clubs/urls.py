from django.urls import path
from . import views

urlpatterns = [
    path("", views.home, name="clubs_home"),
    path("explore/", views.explore, name="clubs_explore"),
    path("create/", views.create, name="clubs_create"),
    path("<int:club_id>/", views.detail, name="clubs_detail"),
    path("<int:club_id>/chat/", views.chat, name="clubs_chat"),
    path("<int:club_id>/join/", views.join_club, name="clubs_join"),
    path("<int:club_id>/leave/", views.leave_club, name="clubs_leave"),
    path("<int:club_id>/edit/", views.edit_club, name="clubs_edit"),
    path("<int:club_id>/members/<int:membership_id>/remove/", views.remove_member, name="clubs_remove_member"),
    path("<int:club_id>/delete/", views.delete_club, name="clubs_delete"),

    path("<int:club_id>/members/<int:membership_id>/make-admin/", views.make_admin, name="clubs_make_admin"),
    path("<int:club_id>/members/<int:membership_id>/transfer-admin/", views.transfer_admin, name="clubs_transfer_admin"),
    path("<int:club_id>/members/<int:membership_id>/remove-admin/", views.remove_admin, name="clubs_remove_admin"),
    path("<int:club_id>/step-down/", views.step_down, name="clubs_step_down"),
    path("<int:club_id>/profile-visibility/", views.set_profile_visibility, name="clubs_profile_visibility"),
]
