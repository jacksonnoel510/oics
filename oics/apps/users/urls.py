from django.urls import path, include
from rest_framework.routers import DefaultRouter
from . import views

router = DefaultRouter()
router.register(r'', views.UserViewSet, basename='user')

urlpatterns = [
    path('', include(router.urls)),
    path('me/', views.UserViewSet.as_view({'get': 'me'}), name='user-me'),
    path('update_profile/', views.UserViewSet.as_view({'put': 'update_profile'}), name='update-profile'),
    path('notification-settings/', views.UserNotificationSettingsView.as_view(), name='notification-settings'),
]