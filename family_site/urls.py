from django.urls import include, path
from allauth.account import views as account_views

# Only the code sign-in pages of allauth are exposed: no password, signup or reset pages of its own exist; Sign up is portal/views_join.py.
urlpatterns = [
    path('sign-in/', account_views.request_login_code, name='account_login'),
    path('sign-in/code/', account_views.request_login_code, name='account_request_login_code'),
    path('sign-in/code/confirm/', account_views.confirm_login_code, name='account_confirm_login_code'),
    path('sign-out/', account_views.logout, name='account_logout'),
    path('', include('family_site.portal.urls')),
]
