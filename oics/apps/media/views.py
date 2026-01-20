from rest_framework import viewsets, status, generics, permissions
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.parsers import MultiPartParser, FormParser
from django.http import FileResponse, HttpResponse, StreamingHttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator
from django.shortcuts import get_object_or_404
import os
from pathlib import Path

from .models import MediaFile, MediaTranscodingJob, Thumbnail, MediaAccessLog, MediaStorageUsage
from .serializers import (
    MediaFileSerializer, MediaTranscodingJobSerializer,
    ThumbnailSerializer, MediaStorageUsageSerializer
)
from .services import MediaProcessor, ChunkedUploader
from oics.apps.core.permissions import IsOwnerOrAdmin, IsAuthenticated
import logging

logger = logging.getLogger(__name__)

class MediaFileViewSet(viewsets.ModelViewSet):
    """ViewSet for MediaFile model"""
    queryset = MediaFile.objects.filter(is_active=True)
    serializer_class = MediaFileSerializer
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]
    
    def get_queryset(self):
        """Filter media files based on user permissions"""
        user = self.request.user
        
        if user.is_admin_user:
            return MediaFile.objects.filter(is_active=True)
        
        # Users can see their own files and public files
        return MediaFile.objects.filter(
            is_active=True
        ).filter(
            models.Q(uploaded_by=user) | models.Q(is_public=True)
        )
    
    def perform_create(self, serializer):
        """Create media file with uploader info"""
        media_file = serializer.save(uploaded_by=self.request.user)
        
        # Process media file in background
        from .tasks import process_media_file
        process_media_file.delay(media_file.id)
    
    @action(detail=True, methods=['get'])
    def download(self, request, pk=None):
        """Download media file"""
        media_file = self.get_object()
        
        # Check permissions
        if not media_file.is_public and media_file.uploaded_by != request.user:
            if not request.user.is_admin_user:
                return Response(
                    {'error': 'You do not have permission to download this file'},
                    status=status.HTTP_403_FORBIDDEN
                )
        
        # Log access
        self.log_media_access(media_file, 'download', request)
        
        # Increment download count
        media_file.increment_download_count()
        
        # Serve file
        response = FileResponse(
            media_file.file.open('rb'),
            content_type=media_file.mime_type,
            as_attachment=True,
            filename=media_file.original_filename
        )
        
        return response
    
    @action(detail=True, methods=['get'])
    def stream(self, request, pk=None):
        """Stream media file with range support"""
        media_file = self.get_object()
        
        # Check permissions
        if not media_file.is_public and media_file.uploaded_by != request.user:
            if not request.user.is_admin_user:
                return Response(
                    {'error': 'You do not have permission to stream this file'},
                    status=status.HTTP_403_FORBIDDEN
                )
        
        # Log access
        self.log_media_access(media_file, 'stream', request)
        
        # Increment view count
        media_file.increment_view_count()
        
        # Get file path
        file_path = media_file.file.path
        
        # Check if file exists
        if not os.path.exists(file_path):
            return Response(
                {'error': 'File not found'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        # Get file size
        file_size = os.path.getsize(file_path)
        
        # Get range header
        range_header = request.META.get('HTTP_RANGE', '').strip()
        
        # Parse range header
        if range_header.startswith('bytes='):
            range_bytes = range_header[6:].split('-')
            start = int(range_bytes[0]) if range_bytes[0] else 0
            end = int(range_bytes[1]) if range_bytes[1] else file_size - 1
            
            if end >= file_size:
                end = file_size - 1
            
            length = end - start + 1
            
            # Open file and seek to start position
            file = open(file_path, 'rb')
            file.seek(start)
            
            response = StreamingHttpResponse(
                self.file_iterator(file, start, end),
                status=206,
                content_type=media_file.mime_type,
            )
            
            response['Content-Range'] = f'bytes {start}-{end}/{file_size}'
            response['Accept-Ranges'] = 'bytes'
            response['Content-Length'] = str(length)
            
        else:
            # Full file response
            response = FileResponse(
                open(file_path, 'rb'),
                content_type=media_file.mime_type
            )
            response['Content-Length'] = str(file_size)
        
        response['Content-Disposition'] = f'inline; filename="{media_file.original_filename}"'
        
        return response
    
    def file_iterator(self, file, start, end, chunk_size=8192):
        """File chunk iterator for streaming"""
        remaining = end - start + 1
        
        while remaining > 0:
            chunk_size = min(chunk_size, remaining)
            data = file.read(chunk_size)
            if not data:
                break
            remaining -= len(data)
            yield data
        
        file.close()
    
    @action(detail=True, methods=['post'])
    def transcode(self, request, pk=None):
        """Request transcoding of media file"""
        media_file = self.get_object()
        
        # Check if user can transcode
        if media_file.uploaded_by != request.user and not request.user.is_admin_user:
            return Response(
                {'error': 'You do not have permission to transcode this file'},
                status=status.HTTP_403_FORBIDDEN
            )
        
        # Get transcoding parameters
        target_format = request.data.get('target_format', 'mp4')
        quality = request.data.get('quality', 'medium')
        
        # Create transcoding job
        job = MediaTranscodingJob.objects.create(
            media_file=media_file,
            source_format=media_file.file_extension,
            target_format=target_format,
            quality=quality,
        )
        
        # Start transcoding in background
        from .tasks import transcode_media
        transcode_media.delay(job.id)
        
        return Response({
            'message': 'Transcoding job created',
            'job_id': job.id
        }, status=status.HTTP_202_ACCEPTED)
    
    @action(detail=True, methods=['post'])
    def generate_thumbnail(self, request, pk=None):
        """Generate thumbnail for media file"""
        media_file = self.get_object()
        
        # Check permissions
        if media_file.uploaded_by != request.user and not request.user.is_admin_user:
            return Response(
                {'error': 'You do not have permission to generate thumbnails'},
                status=status.HTTP_403_FORBIDDEN
            )
        
        quality = request.data.get('quality', 'medium')
        time_offset = request.data.get('time_offset', 0)
        
        # Generate thumbnail
        thumbnail_path = MediaProcessor.generate_thumbnail(
            media_file.file.path,
            Path(settings.MEDIA_ROOT) / 'thumbnails' / f'{media_file.id}_{quality}.jpg',
            quality=quality,
            time_offset=time_offset
        )
        
        if thumbnail_path:
            # Save thumbnail to database
            thumbnail = Thumbnail.objects.create(
                media_file=media_file,
                image=thumbnail_path,
                quality=quality,
                time_offset=time_offset
            )
            
            return Response(ThumbnailSerializer(thumbnail).data)
        
        return Response(
            {'error': 'Failed to generate thumbnail'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
    
    @action(detail=True, methods=['post'])
    def make_public(self, request, pk=None):
        """Make media file publicly accessible"""
        media_file = self.get_object()
        
        # Check permissions
        if media_file.uploaded_by != request.user and not request.user.is_admin_user:
            return Response(
                {'error': 'You do not have permission to modify this file'},
                status=status.HTTP_403_FORBIDDEN
            )
        
        media_file.is_public = True
        media_file.generate_access_key()
        media_file.save()
        
        return Response({
            'message': 'File is now public',
            'access_key': media_file.access_key
        })
    
    @action(detail=True, methods=['post'])
    def make_private(self, request, pk=None):
        """Make media file private"""
        media_file = self.get_object()
        
        # Check permissions
        if media_file.uploaded_by != request.user and not request.user.is_admin_user:
            return Response(
                {'error': 'You do not have permission to modify this file'},
                status=status.HTTP_403_FORBIDDEN
            )
        
        media_file.is_public = False
        media_file.access_key = ''
        media_file.save()
        
        return Response({'message': 'File is now private'})
    
    @action(detail=False, methods=['get'])
    def storage_usage(self, request):
        """Get storage usage for current user"""
        from django.utils import timezone
        
        now = timezone.now()
        usage, created = MediaStorageUsage.objects.get_or_create(
            user=request.user,
            period_year=now.year,
            period_month=now.month,
            defaults={
                'storage_limit': 10737418240  # 10GB
            }
        )
        
        # Update usage statistics
        usage.update_usage()
        
        return Response(MediaStorageUsageSerializer(usage).data)
    
    def log_media_access(self, media_file, access_type, request):
        """Log media file access"""
        MediaAccessLog.objects.create(
            media_file=media_file,
            user=request.user if request.user.is_authenticated else None,
            access_type=access_type,
            ip_address=self.get_client_ip(request),
            user_agent=request.META.get('HTTP_USER_AGENT', ''),
            referer=request.META.get('HTTP_REFERER', ''),
            range_header=request.META.get('HTTP_RANGE', ''),
            session_id=request.session.session_key if hasattr(request, 'session') else '',
        )
    
    def get_client_ip(self, request):
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            ip = x_forwarded_for.split(',')[0]
        else:
            ip = request.META.get('REMOTE_ADDR')
        return ip

class ChunkedUploadView(generics.CreateAPIView):
    """Handle chunked file uploads"""
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]
    
    @method_decorator(csrf_exempt)
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)
    
    def create(self, request, *args, **kwargs):
        """Handle chunked upload"""
        chunk_number = int(request.data.get('chunk_number', 0))
        total_chunks = int(request.data.get('total_chunks', 1))
        file_name = request.data.get('file_name', '')
        chunk_data = request.FILES.get('chunk')
        
        if not chunk_data or not file_name:
            return Response(
                {'error': 'Missing required data'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Initialize uploader
        uploader = ChunkedUploader(
            user=request.user,
            file_name=file_name,
            total_chunks=total_chunks
        )
        
        # Save chunk
        final_path = uploader.save_chunk(chunk_number, chunk_data)
        
        if final_path:
            # All chunks uploaded, create media file
            media_file = MediaFile.objects.create(
                name=Path(file_name).stem,
                original_filename=file_name,
                file=final_path,
                uploaded_by=request.user,
                category='other'
            )
            
            # Process media file
            from .tasks import process_media_file
            process_media_file.delay(media_file.id)
            
            return Response({
                'message': 'Upload complete',
                'media_file_id': media_file.id
            }, status=status.HTTP_201_CREATED)
        
        return Response({
            'message': f'Chunk {chunk_number} uploaded',
            'chunk_number': chunk_number,
            'total_chunks': total_chunks
        }, status=status.HTTP_200_OK)

class PublicMediaView(generics.RetrieveAPIView):
    """Public media access via access key"""
    permission_classes = [permissions.AllowAny]
    
    def get_object(self):
        access_key = self.kwargs.get('access_key')
        return get_object_or_404(MediaFile, access_key=access_key, is_public=True)
    
    def retrieve(self, request, *args, **kwargs):
        media_file = self.get_object()
        
        # Log access
        MediaAccessLog.objects.create(
            media_file=media_file,
            user=request.user if request.user.is_authenticated else None,
            access_type='view',
            ip_address=self.get_client_ip(request),
            user_agent=request.META.get('HTTP_USER_AGENT', ''),
            referer=request.META.get('HTTP_REFERER', ''),
            session_id=request.session.session_key if hasattr(request, 'session') else '',
        )
        
        # Increment view count
        media_file.increment_view_count()
        
        # Serve file
        response = FileResponse(
            media_file.file.open('rb'),
            content_type=media_file.mime_type,
            as_attachment=False,
            filename=media_file.original_filename
        )
        
        response['Content-Disposition'] = f'inline; filename="{media_file.original_filename}"'
        
        return response
    
    def get_client_ip(self, request):
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            ip = x_forwarded_for.split(',')[0]
        else:
            ip = request.META.get('REMOTE_ADDR')
        return ip

class TranscodingJobViewSet(viewsets.ReadOnlyModelViewSet):
    """ViewSet for MediaTranscodingJob model"""
    queryset = MediaTranscodingJob.objects.all()
    serializer_class = MediaTranscodingJobSerializer
    permission_classes = [permissions.IsAuthenticated]
    
    def get_queryset(self):
        """Filter jobs based on user permissions"""
        user = self.request.user
        
        if user.is_admin_user:
            return MediaTranscodingJob.objects.all()
        
        # Users can only see their own jobs
        return MediaTranscodingJob.objects.filter(
            media_file__uploaded_by=user
        )