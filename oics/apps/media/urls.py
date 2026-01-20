from django.urls import path, include
from rest_framework.routers import DefaultRouter
from . import views

router = DefaultRouter()
router.register(r'files', views.MediaFileViewSet, basename='media-file')
router.register(r'transcoding-jobs', views.TranscodingJobViewSet, basename='transcoding-job')

urlpatterns = [
    path('', include(router.urls)),
    
    # Chunked upload
    path('upload-chunk/', views.ChunkedUploadView.as_view(), name='upload-chunk'),
    
    # Public access
    path('public/<str:access_key>/', views.PublicMediaView.as_view(), name='public-media'),
    
    # Storage usage
    path('storage-usage/', views.MediaFileViewSet.as_view({'get': 'storage_usage'}), name='storage-usage'),
]