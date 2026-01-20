from rest_framework import serializers
from django.utils import timezone
from django.core.validators import FileExtensionValidator
import os
from pathlib import Path

from oics.apps.core.utils import OICSUtils
from oics.apps.users.models import User

from .models import (
    MediaFile, MediaTranscodingJob, Thumbnail, 
    MediaAccessLog, MediaStorageUsage
)
from oics.apps.users.serializers import UserSerializer

class MediaFileSerializer(serializers.ModelSerializer):
    """Serializer for MediaFile model"""
    uploaded_by = UserSerializer(read_only=True)
    uploaded_by_id = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(),
        write_only=True,
        source='uploaded_by'
    )
    
    # Computed fields
    file_extension = serializers.CharField(read_only=True)
    get_file_size_display = serializers.CharField(read_only=True)
    get_duration_display = serializers.CharField(read_only=True, allow_null=True)
    
    # Status
    processing_status_display = serializers.CharField(
        source='get_processing_status_display',
        read_only=True
    )
    is_active_file = serializers.BooleanField(source='is_active', read_only=True)
    
    # Related fields
    thumbnails = serializers.SerializerMethodField()
    transcoding_jobs = serializers.SerializerMethodField()
    
    class Meta:
        model = MediaFile
        fields = [
            'id', 'name', 'original_filename', 'file',
            'file_extension', 'file_size', 'get_file_size_display',
            'category', 'category',
            'mime_type', 'duration', 'get_duration_display',
            'dimensions', 'uploaded_by', 'uploaded_by_id',
            'description', 'tags',
            'is_processed', 'processing_status', 'processing_status_display',
            'processing_log', 'is_public', 'access_key',
            'version', 'parent',
            'download_count', 'view_count', 'last_accessed',
            'file_extension', 'get_file_size_display', 'get_duration_display',
            'thumbnails', 'transcoding_jobs',
            'is_active_file', 'created_at', 'updated_at'
        ]
        read_only_fields = [
            'id', 'file_extension', 'file_size', 'mime_type',
            'processing_status_display', 'is_active_file',
            'download_count', 'view_count', 'last_accessed',
            'created_at', 'updated_at'
        ]
        extra_kwargs = {
            'file': {'required': True},
            'access_key': {'read_only': True}
        }
    
    def get_thumbnails(self, obj):
        """Get thumbnails for the media file"""
        thumbnails = obj.thumbnails.filter(is_active=True)
        return ThumbnailSerializer(thumbnails, many=True, context=self.context).data
    
    def get_transcoding_jobs(self, obj):
        """Get transcoding jobs for the media file"""
        jobs = obj.transcoding_jobs.filter(is_active=True)
        return MediaTranscodingJobSerializer(jobs, many=True, context=self.context).data
    
    @property
    def category_display(self):
        """Get category display name"""
        return self.get_category_display()
    
    def validate_file(self, value):
        """Validate uploaded file"""
        # Check file size (max 2GB)
        max_size = 2 * 1024 * 1024 * 1024  # 2GB
        if value.size > max_size:
            raise serializers.ValidationError(
                f'File size must be less than 2GB. Current size: {value.size} bytes'
            )
        
        # Check file extension
        allowed_extensions = [
            # Video
            'mp4', 'avi', 'mov', 'wmv', 'flv', 'mkv', 'webm', 'm4v',
            # Audio
            'mp3', 'wav', 'ogg', 'm4a', 'flac', 'aac',
            # Images
            'jpg', 'jpeg', 'png', 'gif', 'webp', 'bmp', 'svg',
            # Documents
            'pdf', 'doc', 'docx', 'ppt', 'pptx', 'xls', 'xlsx', 'txt', 'csv',
            # Archives
            'zip', 'rar', '7z', 'tar', 'gz'
        ]
        
        ext = Path(value.name).suffix.lower().lstrip('.')
        if ext not in allowed_extensions:
            raise serializers.ValidationError(
                f'File extension .{ext} is not allowed. '
                f'Allowed extensions: {", ".join(allowed_extensions)}'
            )
        
        return value
    
    def validate_category(self, value):
        """Validate category"""
        valid_categories = [choice[0] for choice in MediaFile.FILE_CATEGORIES]
        if value not in valid_categories:
            raise serializers.ValidationError(
                f'Invalid category. Must be one of: {", ".join(valid_categories)}'
            )
        return value
    
    def validate_tags(self, value):
        """Validate tags - ensure it's a list of strings"""
        if not isinstance(value, list):
            raise serializers.ValidationError('Tags must be a list')
        
        for tag in value:
            if not isinstance(tag, str):
                raise serializers.ValidationError('All tags must be strings')
            if len(tag) > 50:
                raise serializers.ValidationError('Tag cannot exceed 50 characters')
        
        return value
    
    def create(self, validated_data):
        """Create media file with additional processing"""
        request = self.context.get('request')
        
        if request and hasattr(request, 'user'):
            validated_data['uploaded_by'] = request.user
        
        # Set file size
        if 'file' in validated_data:
            validated_data['file_size'] = validated_data['file'].size
        
        # Extract mime type
        if 'file' in validated_data:
            import mimetypes
            mime_type, _ = mimetypes.guess_type(validated_data['file'].name)
            validated_data['mime_type'] = mime_type or 'application/octet-stream'
        
        # Generate unique name if not provided
        if 'name' not in validated_data or not validated_data['name']:
            validated_data['name'] = Path(validated_data['original_filename']).stem
        
        media_file = super().create(validated_data)
        
        # Start processing in backgroun
        # process_media_file.delay(media_file.id)
        
        return media_file
    
    def update(self, instance, validated_data):
        """Update media file"""
        # Handle file replacement
        if 'file' in validated_data and validated_data['file'] != instance.file:
            # Create new version
            new_file = validated_data.pop('file')
            new_version = instance.create_version(new_file, self.context['request'].user)
            return new_version
        
        return super().update(instance, validated_data)

class MediaFileCreateSerializer(serializers.ModelSerializer):
    """Simplified serializer for creating media files (no nested relations)"""
    class Meta:
        model = MediaFile
        fields = [
            'name', 'original_filename', 'file',
            'category', 'description', 'tags'
        ]
    
    def validate(self, data):
        """Validate creation data"""
        # Ensure original_filename is set from file if not provided
        if 'file' in data and 'original_filename' not in data:
            data['original_filename'] = data['file'].name
        
        return data

class MediaTranscodingJobSerializer(serializers.ModelSerializer):
    """Serializer for MediaTranscodingJob model"""
    media_file = MediaFileSerializer(read_only=True)
    media_file_id = serializers.PrimaryKeyRelatedField(
        queryset=MediaFile.objects.filter(is_active=True),
        write_only=True,
        source='media_file'
    )
    
    # Computed fields
    quality_display = serializers.CharField(
        source='get_quality_display',
        read_only=True
    )
    status_display = serializers.CharField(
        source='get_status_display',
        read_only=True
    )
    duration = serializers.FloatField(read_only=True)
    output_file_info = serializers.SerializerMethodField()
    
    class Meta:
        model = MediaTranscodingJob
        fields = [
            'id', 'media_file', 'media_file_id',
            'source_format', 'target_format',
            'quality', 'quality_display',
            'status', 'status_display',
            'progress', 'start_time', 'end_time', 'duration',
            'output_file', 'output_file_info',
            'log', 'retry_count', 'max_retries',
            'created_at', 'updated_at'
        ]
        read_only_fields = [
            'id', 'quality_display', 'status_display',
            'start_time', 'end_time', 'duration',
            'output_file', 'log', 'retry_count',
            'created_at', 'updated_at'
        ]
    
    def get_output_file_info(self, obj):
        """Get info about output file"""
        if obj.output_file:
            return {
                'id': str(obj.output_file.id),
                'name': obj.output_file.name,
                'file_size': obj.output_file.file_size,
                'file_size_display': obj.output_file.get_file_size_display(),
                'url': obj.output_file.file.url if obj.output_file.file else None
            }
        return None
    
    def validate(self, data):
        """Validate transcoding job data"""
        media_file = data.get('media_file')
        
        if media_file:
            # Check if media file is processed
            if not media_file.is_processed:
                raise serializers.ValidationError({
                    'media_file': 'Media file must be processed before transcoding'
                })
            
            # Check if file exists
            if not media_file.file:
                raise serializers.ValidationError({
                    'media_file': 'Media file has no file attached'
                })
        
        # Validate format conversion
        source_format = data.get('source_format')
        target_format = data.get('target_format')
        
        if source_format and target_format:
            # Define allowed conversions
            allowed_conversions = {
                # Video conversions
                'mp4': ['mp4', 'avi', 'mov', 'webm', 'mkv'],
                'avi': ['mp4', 'avi', 'mov'],
                'mov': ['mp4', 'avi', 'mov'],
                'mkv': ['mp4', 'mkv'],
                # Audio conversions
                'mp3': ['mp3', 'wav', 'ogg', 'm4a'],
                'wav': ['mp3', 'wav', 'ogg'],
                # Image conversions
                'jpg': ['jpg', 'png', 'webp'],
                'png': ['jpg', 'png', 'webp'],
                'webp': ['jpg', 'png', 'webp'],
            }
            
            if (source_format in allowed_conversions and 
                target_format not in allowed_conversions[source_format]):
                raise serializers.ValidationError({
                    'target_format': f'Cannot convert from {source_format} to {target_format}'
                })
        
        return data
    
    def create(self, validated_data):
        """Create transcoding job"""
        job = super().create(validated_data)
        
        # Start transcoding in background
        # transcode_media.delay(job.id)
        
        return job

class ThumbnailSerializer(serializers.ModelSerializer):
    """Serializer for Thumbnail model"""
    media_file = MediaFileSerializer(read_only=True)
    media_file_id = serializers.PrimaryKeyRelatedField(
        queryset=MediaFile.objects.filter(is_active=True),
        write_only=True,
        source='media_file'
    )
    
    # Computed fields
    quality_display = serializers.CharField(
        source='get_quality_display',
        read_only=True
    )
    dimensions_display = serializers.CharField(source='dimensions', read_only=True)
    image_url = serializers.SerializerMethodField()
    
    class Meta:
        model = Thumbnail
        fields = [
            'id', 'media_file', 'media_file_id',
            'image', 'image_url',
            'width', 'height', 'dimensions_display',
            'quality', 'quality_display',
            'time_offset', 'is_default',
            'created_at', 'updated_at'
        ]
        read_only_fields = [
            'id', 'dimensions_display', 'image_url',
            'created_at', 'updated_at'
        ]
    
    def get_image_url(self, obj):
        """Get absolute URL for thumbnail image"""
        request = self.context.get('request')
        if obj.image and request:
            return request.build_absolute_uri(obj.image.url)
        return None
    
    def validate(self, data):
        """Validate thumbnail data"""
        media_file = data.get('media_file')
        
        if media_file and media_file.category not in ['video', 'image']:
            raise serializers.ValidationError({
                'media_file': 'Thumbnails can only be generated for video and image files'
            })
        
        # Validate dimensions
        width = data.get('width')
        height = data.get('height')
        
        if width and height:
            if width <= 0 or height <= 0:
                raise serializers.ValidationError({
                    'width': 'Dimensions must be positive',
                    'height': 'Dimensions must be positive'
                })
            
            if width > 4096 or height > 4096:
                raise serializers.ValidationError({
                    'width': 'Dimensions cannot exceed 4096 pixels',
                    'height': 'Dimensions cannot exceed 4096 pixels'
                })
        
        return data
    
    def create(self, validated_data):
        """Create thumbnail"""
        thumbnail = super().create(validated_data)
        
        # If this is set as default, update other thumbnails
        if thumbnail.is_default:
            Thumbnail.objects.filter(
                media_file=thumbnail.media_file,
                is_default=True
            ).exclude(id=thumbnail.id).update(is_default=False)
        
        return thumbnail
    
    def update(self, instance, validated_data):
        """Update thumbnail"""
        # Handle default thumbnail setting
        if 'is_default' in validated_data and validated_data['is_default']:
            Thumbnail.objects.filter(
                media_file=instance.media_file,
                is_default=True
            ).exclude(id=instance.id).update(is_default=False)
        
        return super().update(instance, validated_data)

class MediaAccessLogSerializer(serializers.ModelSerializer):
    """Serializer for MediaAccessLog model"""
    media_file = MediaFileSerializer(read_only=True)
    media_file_id = serializers.PrimaryKeyRelatedField(
        queryset=MediaFile.objects.filter(is_active=True),
        write_only=True,
        source='media_file'
    )
    
    user = UserSerializer(read_only=True)
    user_id = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(is_active=True),
        write_only=True,
        source='user',
        required=False,
        allow_null=True
    )
    
    # Computed fields
    access_type_display = serializers.CharField(
        source='get_access_type_display',
        read_only=True
    )
    bytes_served_display = serializers.SerializerMethodField()
    
    class Meta:
        model = MediaAccessLog
        fields = [
            'id', 'media_file', 'media_file_id',
            'user', 'user_id',
            'access_type', 'access_type_display',
            'ip_address', 'user_agent', 'referer',
            'range_header', 'bytes_served', 'bytes_served_display',
            'session_id', 'response_time', 'cache_status',
            'created_at'
        ]
        read_only_fields = [
            'id', 'access_type_display', 'bytes_served_display',
            'created_at'
        ]
    
    def get_bytes_served_display(self, obj):
        """Format bytes served for display"""
        if obj.bytes_served:
            for unit in ['B', 'KB', 'MB', 'GB']:
                if obj.bytes_served < 1024.0:
                    return f"{obj.bytes_served:.2f} {unit}"
                obj.bytes_served /= 1024.0
            return f"{obj.bytes_served:.2f} TB"
        return "0 B"

class MediaStorageUsageSerializer(serializers.ModelSerializer):
    """Serializer for MediaStorageUsage model"""
    user = UserSerializer(read_only=True)
    user_id = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(is_active=True),
        write_only=True,
        source='user'
    )
    
    # Computed fields
    storage_used_display = serializers.CharField(read_only=True)
    storage_remaining_display = serializers.CharField(read_only=True)
    storage_used_percentage = serializers.FloatField(read_only=True)
    storage_limit_display = serializers.SerializerMethodField()
    
    class Meta:
        model = MediaStorageUsage
        fields = [
            'id', 'user', 'user_id',
            'storage_limit', 'storage_limit_display',
            'storage_used', 'storage_used_display',
            'storage_remaining', 'storage_remaining_display',
            'storage_used_percentage',
            'total_files',
            'category_breakdown',
            'period_year', 'period_month',
            'created_at', 'updated_at'
        ]
        read_only_fields = [
            'id', 'storage_used_display', 'storage_remaining_display',
            'storage_used_percentage', 'total_files', 'category_breakdown',
            'created_at', 'updated_at'
        ]
    
    def get_storage_limit_display(self, obj):
        """Format storage limit for display"""
        from apps.core.utils import OICSUtils
        return OICSUtils.format_file_size(obj.storage_limit)
    
    def validate_storage_limit(self, value):
        """Validate storage limit"""
        if value < 0:
            raise serializers.ValidationError('Storage limit cannot be negative')
        
        # Maximum 1TB limit
        max_limit = 1024 * 1024 * 1024 * 1024  # 1TB
        if value > max_limit:
            raise serializers.ValidationError(f'Storage limit cannot exceed {OICSUtils.format_file_size(max_limit)}')
        
        return value
    
    def create(self, validated_data):
        """Create storage usage record with auto-calculation"""
        usage = super().create(validated_data)
        usage.update_usage()
        return usage

class MediaUploadSerializer(serializers.Serializer):
    """Serializer for media upload with chunk support"""
    file = serializers.FileField(required=True)
    name = serializers.CharField(max_length=255, required=False)
    category = serializers.ChoiceField(
        choices=MediaFile.FILE_CATEGORIES,
        default='other'
    )
    description = serializers.CharField(required=False, allow_blank=True)
    tags = serializers.ListField(
        child=serializers.CharField(max_length=50),
        required=False,
        default=list
    )
    
    # Chunked upload fields
    chunk_number = serializers.IntegerField(min_value=1, required=False)
    total_chunks = serializers.IntegerField(min_value=1, required=False)
    chunk_size = serializers.IntegerField(min_value=1, required=False)
    
    def validate(self, data):
        """Validate upload data"""
        file = data.get('file')
        
        if file:
            # Check if chunked upload
            chunk_number = data.get('chunk_number')
            total_chunks = data.get('total_chunks')
            
            if chunk_number and total_chunks:
                if chunk_number > total_chunks:
                    raise serializers.ValidationError({
                        'chunk_number': f'Chunk number {chunk_number} exceeds total chunks {total_chunks}'
                    })
            else:
                # Single file upload - validate size
                max_size = 100 * 1024 * 1024  # 100MB for single upload
                if file.size > max_size:
                    raise serializers.ValidationError({
                        'file': f'File size must be less than 100MB for single upload. Use chunked upload for larger files.'
                    })
        
        return data
    
    def create(self, validated_data):
        """Handle file upload (single or chunked)"""
        request = self.context.get('request')
        user = request.user if request and hasattr(request, 'user') else None
        
        file = validated_data.get('file')
        chunk_number = validated_data.get('chunk_number')
        total_chunks = validated_data.get('total_chunks')
        
        if chunk_number and total_chunks:
            # Chunked upload
            from .services import ChunkedUploader
            
            uploader = ChunkedUploader(
                user=user,
                file_name=file.name,
                total_chunks=total_chunks
            )
            
            final_path = uploader.save_chunk(chunk_number, file)
            
            if final_path:
                # All chunks uploaded, create media file
                media_file = MediaFile.objects.create(
                    name=validated_data.get('name') or Path(file.name).stem,
                    original_filename=file.name,
                    file=final_path,
                    uploaded_by=user,
                    category=validated_data.get('category', 'other'),
                    description=validated_data.get('description', ''),
                    tags=validated_data.get('tags', [])
                )
                
                # Start processing
                # from .tasks import process_media_file
                # process_media_file.delay(media_file.id)
                
                return {'status': 'complete', 'media_file_id': media_file.id}
            else:
                return {'status': 'chunk_uploaded', 'chunk_number': chunk_number}
        else:
            # Single file upload
            media_file = MediaFile.objects.create(
                name=validated_data.get('name') or Path(file.name).stem,
                original_filename=file.name,
                file=file,
                uploaded_by=user,
                category=validated_data.get('category', 'other'),
                description=validated_data.get('description', ''),
                tags=validated_data.get('tags', [])
            )
            
            # Start processing
            # from .tasks import process_media_file
            # process_media_file.delay(media_file.id)
            
            return {'status': 'complete', 'media_file_id': media_file.id}

class MediaSearchSerializer(serializers.Serializer):
    """Serializer for media search"""
    query = serializers.CharField(required=False)
    category = serializers.ChoiceField(
        choices=MediaFile.FILE_CATEGORIES,
        required=False
    )
    uploaded_by = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(is_active=True),
        required=False
    )
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    tags = serializers.ListField(
        child=serializers.CharField(max_length=50),
        required=False
    )
    min_size = serializers.IntegerField(min_value=0, required=False)
    max_size = serializers.IntegerField(min_value=0, required=False)
    is_public = serializers.BooleanField(required=False)
    is_processed = serializers.BooleanField(required=False)
    
    page = serializers.IntegerField(min_value=1, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=100, default=20)
    order_by = serializers.ChoiceField(
        choices=[
            'created_at', '-created_at',
            'name', '-name',
            'file_size', '-file_size',
            'view_count', '-view_count',
            'download_count', '-download_count'
        ],
        default='-created_at'
    )

class MediaBulkDeleteSerializer(serializers.Serializer):
    """Serializer for bulk media deletion"""
    media_ids = serializers.ListField(
        child=serializers.UUIDField(),
        min_length=1,
        max_length=100
    )
    
    def validate_media_ids(self, value):
        """Validate media IDs"""
        # Check that all media files exist and user has permission
        request = self.context.get('request')
        user = request.user if request else None
        
        if user:
            media_files = MediaFile.objects.filter(
                id__in=value,
                is_active=True
            )
            
            # Check permissions
            for media_file in media_files:
                if not (user.is_admin_user or media_file.uploaded_by == user):
                    raise serializers.ValidationError(
                        f'You do not have permission to delete media file {media_file.id}'
                    )
            
            # Return validated IDs
            return [str(mf.id) for mf in media_files]
        
        return value

class MediaShareSerializer(serializers.Serializer):
    """Serializer for sharing media files"""
    media_ids = serializers.ListField(
        child=serializers.UUIDField(),
        min_length=1,
        max_length=50
    )
    user_ids = serializers.ListField(
        child=serializers.UUIDField(),
        min_length=1,
        max_length=100
    )
    permission = serializers.ChoiceField(
        choices=['view', 'download'],
        default='view'
    )
    expires_at = serializers.DateTimeField(required=False)
    
    def validate(self, data):
        """Validate share data"""
        media_ids = data.get('media_ids', [])
        user_ids = data.get('user_ids', [])
        
        # Check that media files exist
        media_files = MediaFile.objects.filter(
            id__in=media_ids,
            is_active=True
        ).count()
        
        if media_files != len(media_ids):
            raise serializers.ValidationError({
                'media_ids': 'One or more media files not found'
            })
        
        # Check that users exist
        users = User.objects.filter(
            id__in=user_ids,
            is_active=True
        ).count()
        
        if users != len(user_ids):
            raise serializers.ValidationError({
                'user_ids': 'One or more users not found'
            })
        
        return data

# Export all serializers
__all__ = [
    'MediaFileSerializer',
    'MediaFileCreateSerializer',
    'MediaTranscodingJobSerializer',
    'ThumbnailSerializer',
    'MediaAccessLogSerializer',
    'MediaStorageUsageSerializer',
    'MediaUploadSerializer',
    'MediaSearchSerializer',
    'MediaBulkDeleteSerializer',
    'MediaShareSerializer'
]