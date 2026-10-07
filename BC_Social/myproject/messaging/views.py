from django.shortcuts import render


from django.http import HttpResponse


def inbox(request):
    return HttpResponse("""
        <h1>Messaging</h1>
        <p>Your conversations will appear here.</p>
        <p>Sending and receiving messages is coming soon.</p>
    """)