from datetime import timezone
from django.db import models
from django.utils.translation import gettext_lazy as _
from oics.apps.core.models import BaseModel
from django.core.validators import FileExtensionValidator
import os
from pathlib import Path

from oics.apps.core.utils import OICSUtils

class MediaFile(BaseModel):
    """Media file storage with versioning"""
    FILE_CATEGORIES = (
        ('lecture', 'Lecture Media'),
        ('assignment', 'Assignment File'),
        ('profile', 'Profile Picture'),
        ('thumbnail', 'Thumbnail'),
        ('document', 'Document'),
        ('other', 'Other'),
    )
    
    name = models.CharField(max_length=255)
    original_filename = models.CharField(max_length=255)
    file = models.FileField(
        upload_to='media/%Y/%m/%d/',
        validators=[
            FileExtensionValidator(allowed_extensions=[
                'mp4', 'avi', 'mov', 'wmv', 'flv', 'mkv',  # Video
                'mp3', 'wav', 'ogg', 'm4a',  # Audio
                'jpg', 'jpeg', 'png', 'gif', 'webp', 'bmp',  # Images
                'pdf', 'doc', 'docx', 'ppt', 'pptx', 'xls', 'xlsx', 'txt',  # Documents
                'zip', 'rar', '7z'  # Archives
            ])
        ]
    )
    category = models.CharField(max_length=20, choices=FILE_CATEGORIES, default='other')
    mime_type = models.CharField(max_length=100)
    file_size = models.BigIntegerField()  # in bytes
    duration = models.IntegerField(null=True, blank=True)  # for video/audio in seconds
    dimensions = models.JSONField(default=dict, blank=True)  # for images/video: {width, height}
    
    # Metadata
    uploaded_by = models.ForeignKey('users.User', on_delete=models.CASCADE)
    description = models.TextField(blank=True)
    tags = models.JSONField(default=list, blank=True)
    
    # Processing
    is_processed = models.BooleanField(default=False)
    processing_status = models.CharField(
        max_length=20,
        choices=(
            ('pending', 'Pending'),
            ('processing', 'Processing'),
            ('completed', 'Completed'),
            ('failed', 'Failed'),
        ),
        default='pending'
    )
    processing_log = models.TextField(blank=True)
    
    # Access control
    is_public = models.BooleanField(default=False)
    access_key = models.CharField(max_length=64, blank=True, unique=True)
    
    # Versioning
    version = models.IntegerField(default=1)
    parent = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True)
    
    # Statistics
    download_count = models.IntegerField(default=0)
    view_count = models.IntegerField(default=0)
    last_accessed = models.DateTimeField(null=True, blank=True)
    
    class Meta:
        verbose_name = _('Media File')
        verbose_name_plural = _('Media Files')
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['category']),
            models.Index(fields=['uploaded_by']),
            models.Index(fields=['is_processed']),
            models.Index(fields=['access_key']),
            models.Index(fields=['mime_type']),
        ]
    
    def __str__(self):
        return f"{self.name} ({self.get_file_size_display()})"
    
    @property
    def file_extension(self):
        return Path(self.original_filename).suffix.lower()
    
    @property
    def get_file_size_display(self):
        """Human readable file size"""
        from apps.core.utils import OICSUtils
        return OICSUtils.format_file_size(self.file_size)
    
    @property
    def get_duration_display(self):
        """Human readable duration"""
        if not self.duration:
            return None
        
        hours = self.duration // 3600
        minutes = (self.duration % 3600) // 60
        seconds = self.duration % 60
        
        if hours > 0:
            return f"{hours}h {minutes}m {seconds}s"
        elif minutes > 0:
            return f"{minutes}m {seconds}s"
        else:
            return f"{seconds}s"
    
    def increment_download_count(self):
        """Increment download counter"""
        self.download_count += 1
        self.last_accessed = timezone.now()
        self.save(update_fields=['download_count', 'last_accessed'])
    
    def increment_view_count(self):
        """Increment view counter"""
        self.view_count += 1
        self.last_accessed = timezone.now()
        self.save(update_fields=['view_count', 'last_accessed'])
    
    def generate_access_key(self):
        """Generate secure access key"""
        import secrets
        self.access_key = secrets.token_urlsafe(32)
        self.save()
        return self.access_key
    
    def create_version(self, new_file, user):
        """Create new version of media file"""
        from django.utils import timezone
        
        new_media = MediaFile.objects.create(
            name=self.name,
            original_filename=new_file.name,
            file=new_file,
            category=self.category,
            uploaded_by=user,
            description=self.description,
            tags=self.tags,
            parent=self,
            version=self.version + 1,
            mime_type=self.mime_type,
            file_size=new_file.size,
        )
        
        # Update parent to point to new version
        self.is_active = False
        self.save()
        
        return new_media
    
    def save(self, *args, **kwargs):
        # Set file size
        if self.file and hasattr(self.file, 'size'):
            self.file_size = self.file.size
        
        # Extract mime type
        if self.file:
            import mimetypes
            mime_type, _ = mimetypes.guess_type(self.file.name)
            self.mime_type = mime_type or 'application/octet-stream'
        
        # Generate access key if public
        if self.is_public and not self.access_key:
            self.generate_access_key()
        
        super().save(*args, **kwargs)

class MediaTranscodingJob(BaseModel):
    """Media transcoding jobs"""
    media_file = models.ForeignKey(MediaFile, on_delete=models.CASCADE, related_name='transcoding_jobs')
    
    # Source and target formats
    source_format = models.CharField(max_length=20)
    target_format = models.CharField(max_length=20)
    
    # Quality settings
    quality = models.CharField(
        max_length=20,
        choices=(
            ('low', 'Low (360p)'),
            ('medium', 'Medium (480p)'),
            ('high', 'High (720p)'),
            ('hd', 'HD (1080p)'),
            ('original', 'Original'),
        ),
        default='medium'
    )
    
    # Job settings
    status = models.CharField(
        max_length=20,
        choices=(
            ('queued', 'Queued'),
            ('processing', 'Processing'),
            ('completed', 'Completed'),
            ('failed', 'Failed'),
            ('cancelled', 'Cancelled'),
        ),
        default='queued'
    )
    
    # Progress tracking
    progress = models.IntegerField(default=0)  # 0-100
    start_time = models.DateTimeField(null=True, blank=True)
    end_time = models.DateTimeField(null=True, blank=True)
    
    # Output
    output_file = models.ForeignKey(
        MediaFile,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='transcoded_from'
    )
    log = models.TextField(blank=True)
    
    # Retry logic
    retry_count = models.IntegerField(default=0)
    max_retries = models.IntegerField(default=3)
    
    class Meta:
        verbose_name = _('Media Transcoding Job')
        verbose_name_plural = _('Media Transcoding Jobs')
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['media_file', 'status']),
            models.Index(fields=['status']),
            models.Index(fields=['created_at']),
        ]
    
    def __str__(self):
        return f"Transcoding {self.media_file.name} to {self.target_format}"
    
    @property
    def duration(self):
        """Job duration in seconds"""
        if self.start_time and self.end_time:
            return (self.end_time - self.start_time).seconds
        return None
    
    def start(self):
        """Mark job as started"""
        self.status = 'processing'
        self.start_time = timezone.now()
        self.save()
    
    def complete(self, output_file):
        """Mark job as completed"""
        self.status = 'completed'
        self.progress = 100
        self.end_time = timezone.now()
        self.output_file = output_file
        self.save()
    
    def fail(self, error_message):
        """Mark job as failed"""
        self.status = 'failed'
        self.end_time = timezone.now()
        self.log += f"\nError: {error_message}"
        
        if self.retry_count < self.max_retries:
            self.retry_count += 1
            self.status = 'queued'
            self.progress = 0
            self.start_time = None
            self.end_time = None
        
        self.save()
    
    def cancel(self):
        """Cancel the job"""
        self.status = 'cancelled'
        self.end_time = timezone.now()
        self.save()

class Thumbnail(BaseModel):
    """Generated thumbnails for media files"""
    media_file = models.ForeignKey(MediaFile, on_delete=models.CASCADE, related_name='thumbnails')
    
    # Thumbnail file
    image = models.ImageField(upload_to='thumbnails/%Y/%m/%d/')
    
    # Dimensions
    width = models.IntegerField()
    height = models.IntegerField()
    
    # Quality
    quality = models.CharField(
        max_length=20,
        choices=(
            ('low', 'Low (64px)'),
            ('medium', 'Medium (128px)'),
            ('high', 'High (256px)'),
            ('original', 'Original Size'),
        ),
        default='medium'
    )
    
    # Time offset for video thumbnails (in seconds)
    time_offset = models.IntegerField(default=0)
    
    # Is default thumbnail
    is_default = models.BooleanField(default=False)
    
    class Meta:
        verbose_name = _('Thumbnail')
        verbose_name_plural = _('Thumbnails')
        unique_together = ['media_file', 'quality', 'time_offset']
        indexes = [
            models.Index(fields=['media_file', 'is_default']),
            models.Index(fields=['quality']),
        ]
    
    def __str__(self):
        return f"Thumbnail for {self.media_file.name} ({self.quality})"
    
    @property
    def dimensions(self):
        return f"{self.width}x{self.height}"

class MediaAccessLog(BaseModel):
    """Log media file access"""
    media_file = models.ForeignKey(MediaFile, on_delete=models.CASCADE, related_name='access_logs')
    user = models.ForeignKey('users.User', on_delete=models.CASCADE, null=True, blank=True)
    
    # Access details
    access_type = models.CharField(
        max_length=20,
        choices=(
            ('view', 'View'),
            ('download', 'Download'),
            ('stream', 'Stream'),
            ('edit', 'Edit'),
            ('share', 'Share'),
        ),
        default='view'
    )
    
    # Technical details
    ip_address = models.GenericIPAddressField()
    user_agent = models.TextField(blank=True)
    referer = models.URLField(blank=True)
    
    # Streaming details
    range_header = models.CharField(max_length=100, blank=True)
    bytes_served = models.BigIntegerField(default=0)
    
    # Session
    session_id = models.CharField(max_length=100, blank=True)
    
    # Performance
    response_time = models.FloatField(null=True, blank=True)  # in seconds
    cache_status = models.CharField(max_length=20, blank=True)
    
    class Meta:
        verbose_name = _('Media Access Log')
        verbose_name_plural = _('Media Access Logs')
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['media_file', 'created_at']),
            models.Index(fields=['user', 'created_at']),
            models.Index(fields=['access_type']),
            models.Index(fields=['ip_address']),
        ]
    
    def __str__(self):
        return f"{self.user or 'Anonymous'} {self.access_type} {self.media_file}"

class MediaStorageUsage(BaseModel):
    """Track media storage usage"""
    user = models.ForeignKey('users.User', on_delete=models.CASCADE, related_name='storage_usage')
    
    # Storage limits
    storage_limit = models.BigIntegerField(default=10737418240)  # 10GB default
    storage_used = models.BigIntegerField(default=0)
    
    # File counts
    total_files = models.IntegerField(default=0)
    
    # Category breakdown
    category_breakdown = models.JSONField(default=dict, blank=True)
    
    # Period (monthly tracking)
    period_year = models.IntegerField()
    period_month = models.IntegerField()
    
    class Meta:
        verbose_name = _('Media Storage Usage')
        verbose_name_plural = _('Media Storage Usage')
        unique_together = ['user', 'period_year', 'period_month']
        indexes = [
            models.Index(fields=['user', 'period_year', 'period_month']),
        ]
    
    def __str__(self):
        return f"Storage for {self.user} - {self.period_month}/{self.period_year}"
    
    @property
    def storage_used_percentage(self):
        if self.storage_limit == 0:
            return 0
        return (self.storage_used / self.storage_limit) * 100
    
    @property
    def storage_remaining(self):
        return max(0, self.storage_limit - self.storage_used)
    
    @property
    def storage_remaining_display(self):
        from apps.core.utils import OICSUtils
        return OICSUtils.format_file_size(self.storage_remaining)
    
    @property
    def storage_used_display(self):
        from apps.core.utils import OICSUtils
        return OICSUtils.format_file_size(self.storage_used)
    
    def update_usage(self):
        """Update storage usage from actual files"""
        from django.db.models import Sum, Count
        
        # Get user's media files
        user_files = MediaFile.objects.filter(
            uploaded_by=self.user,
            is_active=True
        )
        
        # Calculate totals
        aggregates = user_files.aggregate(
            total_size=Sum('file_size'),
            total_count=Count('id')
        )
        
        self.storage_used = aggregates['total_size'] or 0
        self.total_files = aggregates['total_count'] or 0
        
        # Calculate category breakdown
        category_data = user_files.values('category').annotate(
            total_size=Sum('file_size'),
            file_count=Count('id')
        )
        
        self.category_breakdown = {}
        for item in category_data:
            self.category_breakdown[item['category']] = {
                'size': item['total_size'],
                'count': item['file_count'],
                'size_display': OICSUtils.format_file_size(item['total_size'] or 0)
            }
        
        self.save()