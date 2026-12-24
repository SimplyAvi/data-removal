"""The pages anyone can read before they have an account: what the service is, and its plans and prices."""

from pathlib import Path

from django.http import FileResponse
from django.shortcuts import render

from . import brokers, policy
from .views_access import price

# From the repository README: "nearly 900 companies" are written to.
COMPANIES = 'About 900'


def _context(request):
    return {'public_shell': True, 'sites': len(brokers.BROKERS), 'companies': COMPANIES, 'price': price()}


@policy.public
def welcome(request):
    return render(request, 'portal/welcome.html', _context(request))


@policy.public
def plans(request):
    return render(request, 'portal/plans.html', _context(request))


@policy.public
def nunito(request):
    """The site's own copy of the Nunito font (SIL Open Font License, fonts/Nunito-OFL.txt), so no page reaches another site for it."""
    response = FileResponse((Path(__file__).with_name('fonts') / 'Nunito.ttf').open('rb'), content_type='font/ttf')
    response['Cache-Control'] = 'public, max-age=31536000, immutable'
    return response
