from django.urls import path
from . import views

urlpatterns = [
    path('register/', views.register_view, name='register'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('dashboard/', views.dashboard_redirect, name='dashboard_redirect'),
    path('profile/', views.profile_view, name='profile'),
    path('profile/edit/', views.profile_edit_view, name='profile_edit'),
    path('users/<int:user_id>/id-document/', views.view_id_document, name='view_id_document'),
    path('users/<int:user_id>/income-document/', views.view_income_document, name='view_income_document'),
    path('users/<int:user_id>/profile-photo/', views.view_profile_photo, name='view_profile_photo'),
]
