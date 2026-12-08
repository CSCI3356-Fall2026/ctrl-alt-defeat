from django.urls import path
from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("profile/", views.profile, name="profile"),
    path("students/<int:user_id>/", views.student_profile, name="student_profile"),
    path('google/login/', views.google_login, name='google_login'),
    path('google/callback/', views.google_callback, name='google_callback'),
    path('logout/', views.logout_view, name='logout'),
    # Authenticated home. The name "feed" is what home_feed_url() already
    # selects. The path stays /test/ so the existing login tests keep working.
    path('test/', views.test, name='feed'),
]
