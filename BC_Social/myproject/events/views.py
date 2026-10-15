from django.shortcuts import render


def event_preview(request):
    return render(request, "events/event_preview.html")
