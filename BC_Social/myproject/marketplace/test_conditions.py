from io import BytesIO
from tempfile import TemporaryDirectory

from PIL import Image
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from landing.models import UserProfile
from .forms import ListingForm
from .models import Category, Listing


def photo_upload():
    buffer = BytesIO()
    Image.new("RGB", (10, 10)).save(buffer, format="PNG")
    return SimpleUploadedFile("test.png", buffer.getvalue(), content_type="image/png")


class ListingConditionTests(TestCase):
    def setUp(self):
        self.media = TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        settings_override = override_settings(MEDIA_ROOT=self.media.name)
        settings_override.enable()
        self.addCleanup(settings_override.disable)
        self.user = get_user_model().objects.create_user(username="conditions", email="conditions@bc.edu")
        UserProfile.objects.create(user=self.user, google_id="condition-user", class_year="2027", major="CS")
        self.client.force_login(self.user)
        self.category = Category.objects.get(slug="textbooks")
        self.items = {}
        for number, condition in enumerate(Listing.Condition.values, start=1):
            self.items[condition] = Listing.objects.create(
                title=f"Calculus {condition}", description="Textbook",
                price=number * 10, category=self.category,
                seller=self.user, condition=condition,
            )
        self.legacy = Listing.objects.create(
            title="Older listing", description="No condition recorded",
            price=5, category=self.category, seller=self.user,
        )

    def payload(self, condition):
        return {
            "title": "New listing", "description": "Textbook", "price": "12.50",
            "category": self.category.pk, "condition": condition,
        }

    def results(self, params=None):
        response = self.client.get(reverse("marketplace_home"), params or {})
        self.assertEqual(response.status_code, 200)
        return response

    def test_each_condition_is_valid_and_has_expected_label(self):
        for value, label in Listing.Condition.choices:
            with self.subTest(value=value):
                form = ListingForm(self.payload(value), {"photo": photo_upload()})
                self.assertTrue(form.is_valid(), form.errors)
                self.assertEqual(form.save(commit=False).condition, value)
                self.assertEqual(self.items[value].get_condition_display(), label)

    def test_new_listing_requires_valid_condition(self):
        for value in ["", "BROKEN", "Like New"]:
            with self.subTest(value=value):
                form = ListingForm(self.payload(value), {"photo": photo_upload()})
                self.assertFalse(form.is_valid())
                self.assertIn("condition", form.errors)

    def test_create_view_saves_condition_and_photo(self):
        data = self.payload("LIKE_NEW")
        data["photo"] = photo_upload()
        response = self.client.post(reverse("create_listing"), data)
        item = Listing.objects.get(title="New listing")
        self.assertRedirects(response, reverse("listing_detail", args=[item.pk]))
        self.assertEqual(item.condition, "LIKE_NEW")
        self.assertEqual(item.seller, self.user)
        self.assertTrue(item.photos.get().image.storage.exists(item.photos.get().image.name))

    def test_create_view_rejects_invalid_condition_without_saving(self):
        for value in ["", "BROKEN"]:
            data = self.payload(value)
            data["photo"] = photo_upload()
            response = self.client.post(reverse("create_listing"), data)
            self.assertEqual(response.status_code, 200)
            self.assertIn("condition", response.context["form"].errors)
        self.assertFalse(Listing.objects.filter(title="New listing").exists())

    def test_single_and_multiple_conditions(self):
        response = self.results({"condition": "NEW"})
        self.assertEqual(list(response.context["listings"]), [self.items["NEW"]])
        response = self.results({"condition": ["LIKE_NEW", "GOOD"]})
        self.assertCountEqual(response.context["listings"], [self.items["LIKE_NEW"], self.items["GOOD"]])
        self.assertEqual(response.context["selected_conditions"], ["LIKE_NEW", "GOOD"])
        self.assertEqual(response.context["condition_choices"], Listing.Condition.choices)

    def test_invalid_and_duplicate_filters_are_ignored(self):
        response = self.results({"condition": ["BAD", "NEW", "NEW"]})
        self.assertEqual(list(response.context["listings"]), [self.items["NEW"]])
        self.assertEqual(response.context["selected_conditions"], ["NEW"])
        response = self.results({"condition": "BAD"})
        self.assertEqual(response.context["listings"].count(), 5)
        self.assertEqual(response.context["selected_conditions"], [])

    def test_no_filter_includes_legacy_listings(self):
        response = self.results()
        self.assertIn(self.legacy, response.context["listings"])
        self.assertEqual(self.legacy.condition, "")

    def test_condition_combines_with_search_category_price_and_sort(self):
        response = self.results({
            "q": "Calculus", "category": str(self.category.pk),
            "min_price": "15", "max_price": "35", "sort": "price_high",
            "condition": ["NEW", "LIKE_NEW", "GOOD", "FAIR"],
        })
        self.assertEqual(list(response.context["listings"]), [self.items["GOOD"], self.items["LIKE_NEW"]])
        response = self.results({"q": "missing", "condition": "NEW"})
        self.assertFalse(response.context["listings"].exists())
        category = Category.objects.get(slug="furniture")
        response = self.results({"category": str(category.pk), "condition": "NEW"})
        self.assertFalse(response.context["listings"].exists())


class ConditionMigrationTests(TransactionTestCase):
    def test_existing_listing_gets_blank_condition_without_losing_data(self):
        old_target = [("marketplace", "0002_categories")]
        new_target = [("marketplace", "0003_listing_condition")]
        executor = MigrationExecutor(connection)
        executor.migrate(old_target)
        try:
            apps = executor.loader.project_state(old_target).apps
            user = apps.get_model("auth", "User").objects.create(username="condition-migration")
            category = apps.get_model("marketplace", "Category").objects.create(name="Migration category", slug="migration-category")
            item = apps.get_model("marketplace", "Listing").objects.create(
                title="Existing listing", description="Preserve this", price="12.50",
                seller_id=user.pk, category_id=category.pk,
            )
            apps.get_model("marketplace", "ListingPhoto").objects.create(listing_id=item.pk, image="marketplace/old.png")
            executor = MigrationExecutor(connection)
            executor.migrate(new_target)
            apps = executor.loader.project_state(new_target).apps
            migrated = apps.get_model("marketplace", "Listing").objects.get(pk=item.pk)
            self.assertEqual(migrated.condition, "")
            self.assertEqual(migrated.title, "Existing listing")
            self.assertEqual(migrated.category_id, category.pk)
            self.assertEqual(migrated.photos.get().image.name, "marketplace/old.png")
        finally:
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())
