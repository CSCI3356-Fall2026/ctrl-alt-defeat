from django.contrib.auth.models import User
from django.db import models


class UserProfile(models.Model):
  user = models.OneToOneField(
      User, on_delete=models.CASCADE, related_name='profile'
  )
  google_id = models.CharField(max_length=255, unique=True)
  picture = models.URLField(blank=True, null=True)
  profile_picture = models.FileField(upload_to='profile_pictures/', blank=True, null=True)
  class_year = models.CharField(max_length=10, blank=True, null=True)
  major = models.CharField(max_length=100, blank=True, null=True)
  major2 = models.CharField(max_length=100, blank=True, null=True)
  interests = models.TextField(blank=True, null=True)

  def __str__(self):
    return self.user.email