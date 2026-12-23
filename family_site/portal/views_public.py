"""The pages anyone can read before they have an account: what the service is, and its plans and prices."""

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
