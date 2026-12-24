from django.urls import include, path
from django.views.generic import RedirectView
from allauth.account import views as account_views

from .portal import policy

# The earlier code sign-in addresses lead to the password page; they are open on purpose, like the page they lead to.
old_code_page = policy.public(RedirectView.as_view(pattern_name='account_login', query_string=False))

# Only these pages of allauth are exposed: sign in, sign out, Forgot your password (a mailed code), and the address-confirmation link.
# Its own sign-up, password change and email pages are not mounted; Sign up is portal/views_join.py.
urlpatterns = [
    path('sign-in/', account_views.login, name='account_login'),
    path('sign-in/code/', old_code_page),
    path('sign-in/code/confirm/', old_code_page),
    path('sign-out/', account_views.logout, name='account_logout'),
    path('forgot-password/', account_views.password_reset, name='account_reset_password'),
    path('forgot-password/code/', account_views.confirm_password_reset_code, name='account_confirm_password_reset_code'),
    path('forgot-password/new/', account_views.complete_password_reset, name='account_complete_password_reset'),
    path('forgot-password/done/', account_views.password_reset_from_key_done, name='account_password_reset_completed'),
    path('confirm-email/<str:key>/', account_views.confirm_email, name='account_confirm_email'),
    path('', include('family_site.portal.urls')),
]
