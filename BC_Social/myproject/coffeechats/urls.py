from django.urls import path

from . import views

app_name = "coffeechats"

urlpatterns = [
    path("", views.mentor_list, name="mentor_list"),
]
