"""Template helpers other pages can use.

    {% load connection_tags %}
    {% message_button listing.seller listing=listing label="Contact Seller" %}

Shows the right button for the signed-in student:
connected -> "Message" (opens the conversation), not connected -> a button
that sends a connection request (with the listing attached, if given),
request sent -> "Request sent", they asked you -> "Accept request".
"""
from django import template

from connections import services

register = template.Library()


@register.inclusion_tag("connections/includes/message_button.html", takes_context=True)
def message_button(context, other_user, listing=None, label="Message"):
    request = context["request"]
    viewer = request.user
    status = services.SELF
    connection = None
    if viewer.is_authenticated and other_user is not None:
        status = services.status_between(viewer, other_user)
        if status == services.REQUEST_RECEIVED:
            connection = services.connection_between(viewer, other_user)
    return {
        "request": request,
        "csrf_token": context.get("csrf_token"),
        "other": other_user,
        "listing": listing,
        "label": label,
        "status": status,
        "connection": connection,
        "next": request.get_full_path(),
    }


@register.simple_tag(takes_context=True)
def connection_status(context, other_user):
    """The status string, for pages that want to build their own buttons."""
    return services.status_between(context["request"].user, other_user)
