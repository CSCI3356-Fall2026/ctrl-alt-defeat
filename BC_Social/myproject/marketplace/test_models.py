from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from .models import Category, Listing, ListingPhoto


class MarketplaceModelTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(username="model-test")
        self.category, _ = Category.objects.get_or_create(name="Textbooks", defaults={"slug": "textbooks"})
        self.item = Listing.objects.create(title="Book", description="A textbook", category=self.category, price=Decimal("10.00"), seller=user)

    def test_category_cannot_be_deleted_while_in_use(self):
        with self.assertRaises(ProtectedError):
            self.category.delete()

    def test_negative_price_fails_validation(self):
        self.item.price = Decimal("-0.01")
        with self.assertRaises(ValidationError):
            self.item.full_clean()

    def test_photos_belong_to_listing_and_cascade(self):
        ListingPhoto.objects.create(listing=self.item, image="marketplace/example.png")
        self.assertEqual(self.item.photos.count(), 1)
        self.item.delete()
        self.assertFalse(ListingPhoto.objects.exists())


from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class CategoryMigrationTests(TransactionTestCase):
    def test_existing_categories_and_photos_survive_migration(self):
        executor = MigrationExecutor(connection)
        old_target = [("marketplace", "0001_initial")]
        new_target = [("marketplace", "0002_categories")]
        executor.migrate(old_target)
        try:
            apps = executor.loader.project_state(old_target).apps
            User = apps.get_model("auth", "User")
            OldListing = apps.get_model("marketplace", "Listing")
            OldPhoto = apps.get_model("marketplace", "ListingPhoto")
            user = User.objects.create(username="migration-user")
            for name in ["textbooks", "Custom Stuff", "Custom-Stuff", ""]:
                item = OldListing.objects.create(title="Preserved " + name, description="Description", price="2.50", category=name, seller_id=user.pk)
                OldPhoto.objects.create(listing_id=item.pk, image="marketplace/existing.png")
            executor = MigrationExecutor(connection)
            executor.migrate(new_target)
            apps = executor.loader.project_state(new_target).apps
            NewListing = apps.get_model("marketplace", "Listing")
            NewPhoto = apps.get_model("marketplace", "ListingPhoto")
            self.assertEqual(NewListing.objects.count(), 4)
            self.assertEqual(NewPhoto.objects.count(), 4)
            self.assertEqual(list(NewListing.objects.order_by("pk").values_list("category__name", flat=True)), ["Textbooks", "Custom Stuff", "Custom-Stuff", "Other"])
            executor = MigrationExecutor(connection)
            executor.migrate(old_target)
            apps = executor.loader.project_state(old_target).apps
            self.assertEqual(apps.get_model("marketplace", "Listing").objects.get(title="Preserved Custom Stuff").category, "Custom Stuff")
        finally:
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())
