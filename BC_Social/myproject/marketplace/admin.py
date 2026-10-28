from django.contrib import admin
from .models import Category, Listing, ListingPhoto


class ListingPhotoInline(admin.TabularInline):
    model = ListingPhoto
    extra = 0


@admin.register(Listing)
class ListingAdmin(admin.ModelAdmin):
    list_display = ["title", "seller", "category", "price", "is_sold"]
    list_filter = ["is_sold", "category"]
    search_fields = ["title", "description"]
    inlines = [ListingPhotoInline]


admin.site.register(Category)
