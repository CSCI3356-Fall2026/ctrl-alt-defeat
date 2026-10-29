from decimal import Decimal
import django.core.validators
import django.db.models.deletion
from django.db import migrations, models
from django.utils.text import slugify


def migrate_categories(apps, schema_editor):
    Category = apps.get_model("marketplace", "Category")
    Listing = apps.get_model("marketplace", "Listing")
    db = schema_editor.connection.alias
    for name in ["Textbooks", "Furniture", "Electronics", "Clothing", "Dorm Essentials", "Other"]:
        Category.objects.using(db).get_or_create(name=name, defaults={"slug": slugify(name)})
    for item in Listing.objects.using(db).all().iterator():
        name = (item.category or "").strip() or "Other"
        category = Category.objects.using(db).filter(name__iexact=name).first()
        if category is None:
            base = slugify(name) or "category"
            slug = base
            number = 2
            while Category.objects.using(db).filter(slug=slug).exists():
                slug = f"{base}-{number}"
                number += 1
            category = Category.objects.using(db).create(name=name, slug=slug)
        item.category_new_id = category.pk
        item.save(using=db, update_fields=["category_new"])


def restore_categories(apps, schema_editor):
    Listing = apps.get_model("marketplace", "Listing")
    db = schema_editor.connection.alias
    for item in Listing.objects.using(db).select_related("category_new").iterator():
        item.category = item.category_new.name
        item.save(using=db, update_fields=["category"])


class Migration(migrations.Migration):
    dependencies = [("marketplace", "0001_initial")]
    operations = [
        migrations.CreateModel(name="Category", fields=[("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")), ("name", models.CharField(max_length=100, unique=True)), ("slug", models.SlugField(max_length=120, unique=True))], options={"ordering": ["name"], "verbose_name_plural": "Categories"}),
        migrations.AddField(model_name="listing", name="category_new", field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name="listings", to="marketplace.category")),
        migrations.AlterField(model_name="listing", name="category", field=models.CharField(max_length=100, null=True)),
        migrations.RunPython(migrate_categories, restore_categories),
        migrations.RemoveField(model_name="listing", name="category"),
        migrations.RenameField(model_name="listing", old_name="category_new", new_name="category"),
        migrations.AlterField(model_name="listing", name="category", field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="listings", to="marketplace.category")),
        migrations.AlterField(model_name="listing", name="price", field=models.DecimalField(decimal_places=2, max_digits=8, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
        migrations.AlterModelOptions(name="listing", options={"ordering": ["-created_at", "-pk"]}),
        migrations.AddConstraint(model_name="listing", constraint=models.CheckConstraint(condition=models.Q(price__gte=0), name="marketplace_price_nonnegative")),
    ]
