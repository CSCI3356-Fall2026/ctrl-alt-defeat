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


    def test_condition_controls_render_and_selected_filters_are_preserved(self):
        from html.parser import HTMLParser

        class Controls(HTMLParser):
            def __init__(self):
                super().__init__()
                self.inputs = []
                self.selects = []

            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag == "input":
                    self.inputs.append(attrs)
                if tag == "select":
                    self.selects.append(attrs)

        response = self.client.get(reverse("create_listing"))
        controls = Controls()
        controls.feed(response.content.decode())
        self.assertTrue(any(select.get("name") == "condition" and "required" in select for select in controls.selects))
        for value, label in Listing.Condition.choices:
            self.assertContains(response, f'value="{value}"')
            self.assertContains(response, label)
        response = self.results({"condition": ["NEW", "GOOD"], "q": "Calculus", "min_price": "5", "sort": "price_low"})
        controls = Controls()
        controls.feed(response.content.decode())
        checkboxes = {control["value"]: control for control in controls.inputs if control.get("type") == "checkbox"}
        self.assertEqual(set(checkboxes), set(Listing.Condition.values))
        self.assertIn("checked", checkboxes["NEW"])
        self.assertIn("checked", checkboxes["GOOD"])
        self.assertNotIn("checked", checkboxes["FAIR"])
        hidden = [control for control in controls.inputs if control.get("type") == "hidden"]
        self.assertEqual({control["value"] for control in hidden if control.get("name") == "condition"}, {"NEW", "GOOD"})
        self.assertTrue(any(control.get("name") == "min_price" and control.get("value") == "5" for control in hidden))
        self.assertContains(self.client.get(reverse("listing_detail", args=[self.legacy.pk])), "Not specified")

    def test_demo_journey_and_seller_permissions(self):
        data = self.payload("LIKE_NEW")
        data["title"] = "Demo desk lamp"
        data["photo"] = photo_upload()
        response = self.client.post(reverse("create_listing"), data, follow=True)
        item = Listing.objects.get(title="Demo desk lamp")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Like New")
        self.assertContains(response, item.photos.get().image.url)
        response = self.results({"q": "Demo desk", "category": str(self.category.pk), "condition": "LIKE_NEW", "min_price": "10", "max_price": "20"})
        self.assertEqual(list(response.context["listings"]), [item])
        self.assertContains(response, reverse("listing_detail", args=[item.pk]))
        other = get_user_model().objects.create_user(username="demo-buyer", email="buyer@bc.edu")
        UserProfile.objects.create(user=other, google_id="demo-buyer", class_year="2027", major="CS")
        self.client.force_login(other)
        url = reverse("mark_sold", args=[item.pk])
        self.assertEqual(self.client.post(url).status_code, 404)
        item.refresh_from_db()
        self.assertFalse(item.is_sold)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(url).status_code, 405)
        response = self.client.post(url, follow=True)
        item.refresh_from_db()
        self.assertTrue(item.is_sold)
        self.assertContains(response, "Sold")
        self.assertNotContains(response, "Mark as Sold")
        self.client.logout()
        self.assertEqual(self.client.get(reverse("create_listing")).status_code, 302)

    def test_photo_save_failure_rolls_back_listing_and_file(self):
        from pathlib import Path
        from unittest.mock import patch
        from django.db import IntegrityError
        from .models import ListingPhoto

        original_save = ListingPhoto.save

        def fail_after_save(photo, *args, **kwargs):
            original_save(photo, *args, **kwargs)
            raise IntegrityError("Simulated storage record failure")

        data = self.payload("GOOD")
        data["photo"] = photo_upload()
        with patch.object(ListingPhoto, "save", fail_after_save):
            with self.assertRaises(IntegrityError):
                self.client.post(reverse("create_listing"), data)
        self.assertFalse(Listing.objects.filter(title="New listing").exists())
        self.assertEqual(list(Path(self.media.name).rglob("*.png")), [])

    def test_missing_photo_is_rejected_with_visible_error(self):
        response = self.client.post(reverse("create_listing"), self.payload("GOOD"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("photo", response.context["form"].errors)
        self.assertContains(response, "This field is required.")
        self.assertFalse(Listing.objects.filter(title="New listing").exists())


    def test_phone_mpo_jpeg_can_be_posted(self):
        buffer = BytesIO()
        Image.new("RGB", (20, 20), "red").save(
            buffer, format="MPO", save_all=True,
            append_images=[Image.new("RGB", (20, 20), "blue")],
        )
        data = self.payload("GOOD")
        data["photo"] = SimpleUploadedFile("phone.jpeg", buffer.getvalue(), content_type="image/jpeg")
        response = self.client.post(reverse("create_listing"), data, follow=True)
        self.assertEqual(response.status_code, 200)
        item = Listing.objects.get(title="New listing")
        photo = item.photos.get()
        self.assertTrue(photo.image.name.endswith(".jpg"))
        self.assertContains(response, photo.image.url)
        with photo.image.open("rb") as stored:
            image = Image.open(stored)
            self.assertEqual(image.format, "MPO")
            image.seek(0)
            image.load()

    def test_gif_is_still_rejected_and_error_is_visible(self):
        buffer = BytesIO()
        Image.new("RGB", (20, 20)).save(buffer, format="GIF")
        data = self.payload("GOOD")
        data["photo"] = SimpleUploadedFile("photo.gif", buffer.getvalue(), content_type="image/gif")
        response = self.client.post(reverse("create_listing"), data)
        self.assertEqual(response.status_code, 200)
        self.assertIn("photo", response.context["form"].errors)
        self.assertContains(response, "Your listing was not posted.")
        self.assertContains(response, "Please upload a JPEG, PNG, or WebP image.")
        self.assertFalse(Listing.objects.filter(title="New listing").exists())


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
