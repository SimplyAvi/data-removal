from django.urls import path

from . import views, views_more, views_stop

urlpatterns = [
    path('', views.index, name='index'),
    path('health/', views.health, name='health'),
    path('me/', views.my_details, name='my_details'),
    path('relatives/add/', views.add_relative, name='add_relative'),
    path('people/<slug:slug>/', views.person_page, name='person'),
    path('people/<slug:slug>/approval/', views.send_approval, name='send_approval'),
    path('people/<slug:slug>/scan/', views.upload_scan, name='upload_scan'),
    path('people/<slug:slug>/invite/', views.invite_viewer, name='invite_viewer'),
    path('members/invite/', views.invite_member, name='invite_member'),
    path('start/<str:token>/', views_more.start_setup, name='start_setup'),
    path('jobs/<int:job_id>/', views_more.job_page, name='job'),
    path('me/mailbox/', views_more.my_mailbox, name='my_mailbox'),
    path('people/<slug:slug>/letters/', views_more.send_letters, name='send_letters'),
    path('people/<slug:slug>/edit/', views_more.edit_details, name='edit_details'),
    path('people/<slug:slug>/names/', views_more.suggestions, name='suggestions'),
    path('people/<slug:slug>/names/add/', views_more.add_variants, name='add_variants'),
    path('people/<slug:slug>/history/', views_more.history_page, name='history'),
    path('people/<slug:slug>/forms/', views_more.forms_page, name='forms'),
    path('people/<slug:slug>/forms/submitted/', views_more.form_submitted, name='form_submitted'),
    path('people/<slug:slug>/forms/problem/', views_more.form_problem, name='form_problem'),
    path('people/<slug:slug>/stop/', views_stop.stop_page, name='stop'),
    path('people/<slug:slug>/stop/mark/', views_stop.stop_mark, name='stop_mark'),
    path('people/<slug:slug>/stop/profile/', views_stop.stop_profile, name='stop_profile'),
    path('people/<slug:slug>/stop/phone/', views_stop.phone_print, name='phone_print'),
    path('people/<slug:slug>/stop/phone/send/', views_stop.phone_send, name='phone_send'),
    path('approvals/again/', views_stop.resign_all, name='resign_all'),
    path('phone/<str:token>/', views_stop.phone_shared, name='phone_shared'),
    path('approve/<str:token>/', views.approve, name='approve'),
]
