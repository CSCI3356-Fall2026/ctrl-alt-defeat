from django.urls import path

from . import views

app_name = "coffeechats"

urlpatterns = [
    path("mentor/settings/", views.mentor_settings, name="mentor_settings"),
    path("mentor/delete/", views.delete_mentor, name="delete_mentor"),
    path("requests/", views.requests, name="requests"),
    path("mentor/<int:mentor_id>/request/", views.create_request, name="create_request"),
    path("requests/<int:pk>/<str:action>/", views.respond, name="respond"),
    path("", views.mentor_list, name="mentor_list"),
]
