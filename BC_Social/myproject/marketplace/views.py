
from decimal import Decimal, InvalidOperation

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q, Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import ListingForm
from .models import Category, Listing, ListingPhoto


@login_required
def marketplace_home(request):
    listings = Listing.objects.select_related(
        "category", "seller"
    ).prefetch_related(
        Prefetch("photos", queryset=ListingPhoto.objects.order_by("pk"))
    )

    categories = Category.objects.all()

    query = request.GET.get("q", "").strip()
    selected_category = request.GET.get("category", "")
    min_price = request.GET.get("min_price", "")
    max_price = request.GET.get("max_price", "")
    sort = request.GET.get("sort", "newest")
    selected_conditions = list(dict.fromkeys(
        value for value in request.GET.getlist("condition")
        if value in Listing.Condition.values
    ))

    if query:
        listings = listings.filter(
            Q(title__icontains=query)
            | Q(description__icontains=query)
        )

    if selected_category.isdigit():
        listings = listings.filter(category_id=int(selected_category))

    if selected_conditions:
        listings = listings.filter(condition__in=selected_conditions)

    if min_price:
        try:
            minimum = Decimal(min_price)
            if minimum >= 0 and minimum.is_finite():
                listings = listings.filter(price__gte=minimum)
        except InvalidOperation:
            pass

    if max_price:
        try:
            maximum = Decimal(max_price)
            if maximum >= 0 and maximum.is_finite():
                listings = listings.filter(price__lte=maximum)
        except InvalidOperation:
            pass

    if sort == "price_low":
        listings = listings.order_by("price", "-created_at")
    elif sort == "price_high":
        listings = listings.order_by("-price", "-created_at")
    else:
        sort = "newest"
        listings = listings.order_by("-created_at", "-pk")

    context = {
        "listings": listings,
        "categories": categories,
        "query": query,
        "selected_category": selected_category,
        "min_price": min_price,
        "max_price": max_price,
        "sort": sort,
        "condition_choices": Listing.Condition.choices,
        "selected_conditions": selected_conditions,
    }

    return render(request, "marketplace/index.html", context)


@login_required
def create_listing(request):
    if request.method == "POST":
        form = ListingForm(request.POST, request.FILES)

        if form.is_valid():
            photo = ListingPhoto(image=form.cleaned_data["photo"])
            try:
                with transaction.atomic():
                    listing = form.save(commit=False)
                    listing.seller = request.user
                    listing.save()
                    photo.listing = listing
                    photo.save()
            except Exception:
                if photo.image._committed:
                    photo.image.delete(save=False)
                raise

            return redirect("listing_detail", pk=listing.pk)
    else:
        form = ListingForm()

    return render(
        request,
        "marketplace/create_listing.html",
        {"form": form}
    )


@login_required
def listing_detail(request, pk):
    listing = get_object_or_404(
        Listing.objects.select_related(
            "category", "seller"
        ).prefetch_related("photos"),
        pk=pk
    )

    return render(
        request,
        "marketplace/listing_detail.html",
        {"listing": listing}
    )


@login_required
@require_POST
def mark_sold(request, pk):
    listing = get_object_or_404(
        Listing,
        pk=pk,
        seller=request.user
    )

    if not listing.is_sold:
        listing.is_sold = True
        listing.save(update_fields=["is_sold"])

    return redirect("listing_detail", pk=listing.pk)
