from django.contrib.auth.models import User
from django.db import models


class UserProfile(models.Model):
  user = models.OneToOneField(
      User, on_delete=models.CASCADE, related_name='profile'
  )
  google_id = models.CharField(max_length=255, unique=True)
  picture = models.URLField(blank=True, null=True)
  profile_picture = models.FileField(
    upload_to='profile_pictures/',
    blank=True,
    null=True
)
  class_year = models.CharField(max_length=10, blank=True, null=True)
  major = models.CharField(max_length=100, blank=True, null=True)
  major2 = models.CharField(max_length=100, blank=True, null=True)
  interests = models.TextField(blank=True, null=True)
  bio = models.TextField(blank=True, null=True)
  minor = models.CharField(max_length=100, blank=True, null=True)
  clubs = models.TextField(blank=True, default='')
  sports = models.TextField(blank=True, default='')
  # Connections can open this student's profile page only while this is on.
  profile_visible = models.BooleanField(default=True)

  @property
  def photo_url(self):
    if self.profile_picture:
      return self.profile_picture.url
    return self.picture or ''

  @property
  def is_complete(self):
    """Class year and a first major are required before using the site (Critical Requirement 3)."""
    return bool(self.class_year and str(self.class_year).strip() and self.major and self.major.strip())

  def __str__(self):
    return self.user.email
