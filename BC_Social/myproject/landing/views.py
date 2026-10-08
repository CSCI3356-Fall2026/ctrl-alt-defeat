from django.shortcuts import render
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
import os
from django.conf import settings
from django.shortcuts import redirect
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token
from .models import UserProfile
from django.contrib.auth import login
from django.contrib.auth.models import User

CLIENT_SECRETS_FILE = os.path.join(settings.BASE_DIR, 'credentials.json')
SCOPES = [
    'openid',
    'https://www.googleapis.com/auth/userinfo.profile',
    'https://www.googleapis.com/auth/userinfo.email',
]

REDIRECT_URI = 'http://127.0.0.1:8000/google/callback/'

def google_login(request):
    flow = Flow.from_client_secrets_file(
        CLIENT_SECRETS_FILE,
        scopes=SCOPES,
        redirect_uri=REDIRECT_URI
    )
    authorization_url, state = flow.authorization_url(access_type='offline', prompt='select_account')

    request.session['code_verifier'] = flow.code_verifier
    request.session['state'] = state
    return redirect(authorization_url)

def google_callback(request):
    state = request.session.pop('state', None)
    code_verifier = request.session.pop('code_verifier', None)
    if state is None or code_verifier is None:
        return redirect('google_login')

    flow = Flow.from_client_secrets_file(
        CLIENT_SECRETS_FILE,
        scopes=SCOPES,
        redirect_uri=REDIRECT_URI,
        state=state,
        code_verifier=code_verifier
    )

    flow.fetch_token(authorization_response=request.build_absolute_uri())
    credentials = flow.credentials

    with open('token.json', 'w') as token:
        token.write(credentials.to_json())

    id_info = id_token.verify_oauth2_token(
      credentials._id_token,
      google_requests.Request(),
      credentials.client_id,
  )
    google_id = id_info['sub']
    email = id_info.get('email')
    first_name = id_info.get('given_name', '')
    last_name = id_info.get('family_name', '')
    picture = id_info.get('picture', '')

    profile = UserProfile.objects.filter(google_id=google_id).first()

    if profile:
        user = profile.user
        login(request, user)
        if profile.picture != picture:
            profile.picture = picture
            profile.save(update_fields=['picture'])
        return redirect('test')
    else:
        user = User.objects.create_user(
            username=email,
            email=email,
            first_name=first_name,
            last_name=last_name,
        )

        user.set_unusable_password()
        user.save()

        profile, _ = UserProfile.objects.get_or_create(user=user, google_id=google_id, defaults={'picture': picture})

    if profile.picture != picture:
        profile.picture = picture
        profile.save(update_fields=['picture'])

    login(request, user)


    return redirect('profile')


# Create your views here.
def home(request):
    return render(request, "landing/home.html")

def profile(request):
    profile = request.user.profile

    if request.method == 'POST':
        profile.class_year = request.POST.get('class_year')
        profile.major = request.POST.get('major', '').strip()
        profile.major2 = request.POST.get('major2', '').strip()
        profile.interests = request.POST.get('interests', '').strip()

        uploaded_picture = request.FILES.get('profile_picture')
        if uploaded_picture:
            profile.profile_picture = uploaded_picture

        profile.save()
        return redirect('test')

    return render(request, "landing/profile.html")

def test(request):
    return render(request, "landing/test.html")