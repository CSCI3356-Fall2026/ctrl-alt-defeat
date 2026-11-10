from django.urls import path
from . import views

urlpatterns = [
    path("", views.home, name="clubs_home"),
    path("explore/", views.explore, name="clubs_explore"),
    path("create/", views.create, name="clubs_create"),
    path("<int:club_id>/", views.detail, name="clubs_detail"),
]