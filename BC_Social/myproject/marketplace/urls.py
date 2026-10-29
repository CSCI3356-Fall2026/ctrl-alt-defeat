
from django.urls import path
from . import views

urlpatterns = [
    path(
        "",
        views.marketplace_home,
        name="marketplace_home"
    ),
    path(
        "create/",
        views.create_listing,
        name="create_listing"
    ),
    path(
        "<int:pk>/",
        views.listing_detail,
        name="listing_detail"
    ),
    path(
        "<int:pk>/sold/",
        views.mark_sold,
        name="mark_sold"
    ),
]
