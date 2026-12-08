"""
Project-wide middleware.
"""
from django.conf import settings
from django.shortcuts import render


class FriendlyNotFoundMiddleware:
    """
    Show the custom "Can't Loan Here!" 404 page even when DEBUG is True.

    With DEBUG off, Django already uses handler404 (errors/404.html), so this
    middleware does nothing. With DEBUG on, Django would normally show its
    yellow technical 404 page; this swaps that HTML page for the custom one.

    It is listed *before* CommonMiddleware so CommonMiddleware's APPEND_SLASH
    redirect (e.g. /dashboard -> /dashboard/) still happens first.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if (
            settings.DEBUG
            and response.status_code == 404
            and response.get('Content-Type', '').startswith('text/html')
            and not getattr(response, 'is_friendly_404', False)
        ):
            response = render(request, 'errors/404.html', status=404)
            response.is_friendly_404 = True
        return response
