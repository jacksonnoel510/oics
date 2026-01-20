from django.contrib import admin
from django.urls import path, include, re_path
from django.conf import settings
from django.conf.urls.static import static
from django.views.generic import TemplateView
from rest_framework import permissions
from drf_yasg.views import get_schema_view
from drf_yasg import openapi
from rest_framework_simplejwt.views import TokenRefreshView

from oics.apps.users.views import (
    CustomTokenObtainPairView, RegistrationView, LoginView, LogoutView,
    PasswordChangeView, ProfilePictureUploadView, UserNotificationSettingsView
)
from oics.apps.realtime import consumers
# Swagger/OpenAPI documentation
schema_view = get_schema_view(
    openapi.Info(
        title="Offline Interactive Classroom System (OICS) API",
        default_version='v1',
        description="API documentation for OICS - Offline Classroom Management System",
        terms_of_service="https://oics.local/terms/",
        contact=openapi.Contact(email="support@oics.local"),
        license=openapi.License(name="MIT License"),
    ),
    public=True,
    permission_classes=(permissions.AllowAny,),
)

urlpatterns = [
    # API Documentation
    path('api/docs/', schema_view.with_ui('swagger', cache_timeout=0), name='schema-swagger-ui'),
    path('api/redoc/', schema_view.with_ui('redoc', cache_timeout=0), name='schema-redoc'),
    
    # API v1
    path('api/v1/', include([
        # Auth endpoints
        
        path('auth/register/', RegistrationView.as_view(), name='register'),
        path('auth/login/', LoginView.as_view(), name='login'),
        path('auth/logout/', LogoutView.as_view(), name='logout'),
        path('auth/token/', CustomTokenObtainPairView.as_view(), name='token_obtain_pair'),
        path('auth/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
        path('auth/password/change/', PasswordChangeView.as_view(), name='password_change'),
        path('auth/profile/picture/', ProfilePictureUploadView.as_view(), name='profile_picture'),
        
        # Health check
        # path('health/', include('oics.apps.core.urls')),
        
        # Apps

    ])),
        path('users/', include('oics.apps.users.urls')),
        path('classrooms/', include('oics.apps.classroom.urls')),
        path('media/', include('oics.apps.media.urls')),
        path('realtime/', include('oics.apps.realtime.urls')),
        path('notifications/', include('oics.apps.notifications.urls')),
        path('analytics/', include('oics.apps.analytics.urls')),
        path('quizzes/', include('oics.apps.quizes.urls')),
    # WebSocket endpoint (handled by ASGI)
    
    # Frontend SPA (catch-all route for React/Vue)
    # re_path(r'^.*$', TemplateView.as_view(template_name='index.html'), name='frontend'),
]

# Serve media files in development
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)

# Admin site customization
admin.site.site_header = 'OICS Administration'
admin.site.site_title = 'OICS Admin Portal'
admin.site.index_title = 'Welcome to OICS Administration'