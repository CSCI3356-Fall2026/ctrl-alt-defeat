from django.shortcuts import render
from django.contrib.auth.decorators import login_required


@login_required(login_url="home")
def home(request):
    return render(request, "clubs/home.html")


@login_required(login_url="home")
def explore(request):
    return render(request, "clubs/explore.html")


@login_required(login_url="home")
def create(request):
    return render(request, "clubs/create.html")


@login_required(login_url="home")
def detail(request, club_id):
    return render(request, "clubs/detail.html")