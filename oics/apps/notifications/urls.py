from django.urls import path, include
from rest_framework.routers import DefaultRouter
from . import views

router = DefaultRouter()
router.register(r'notifications', views.NotificationViewSet, basename='notification')
router.register(r'templates', views.NotificationTemplateViewSet, basename='notification-template')

urlpatterns = [
    path('', include(router.urls)),
    
    # Notification actions
    path('notifications/<uuid:pk>/read/', views.MarkNotificationReadView.as_view(), name='mark-notification-read'),
    path('notifications/<uuid:pk>/archive/', views.ArchiveNotificationView.as_view(), name='archive-notification'),
    path('notifications/mark-all-read/', views.MarkAllNotificationsReadView.as_view(), name='mark-all-read'),
    
    # Preferences
    path('preferences/', views.NotificationPreferenceView.as_view(), name='notification-preferences'),
    
    # Delivery logs
path('delivery-logs/', views.NotificationDeliveryLogView.as_view(), name='delivery-logs'),
    
    # Analytics
    path('analytics/', views.NotificationAnalyticsView.as_view(), name='notification-analytics'),
]