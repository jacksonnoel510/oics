from django.db import models
from django.utils.translation import gettext_lazy as _
from django.core.validators import MinValueValidator, MaxValueValidator
from django.utils import timezone
from oics.apps.core.models import BaseModel
import uuid

class Notification(BaseModel):
    """User notification model"""
    
    NOTIFICATION_TYPES = (
        ('system', 'System Notification'),
        ('lecture', 'Lecture Update'),
        ('assignment', 'Assignment'),
        ('quiz', 'Quiz'),
        ('attendance', 'Attendance'),
        ('grade', 'Grade'),
        ('message', 'Message'),
        ('announcement', 'Announcement'),
        ('deadline', 'Deadline'),
        ('event', 'Event'),
        ('warning', 'Warning'),
        ('info', 'Information'),
        ('reminder', 'Reminder'),
        ('invitation', 'Invitation'),
    )
    
    PRIORITY_CHOICES = (
        ('low', 'Low'),
        ('normal', 'Normal'),
        ('high', 'High'),
        ('urgent', 'Urgent'),
    )
    
    # Core fields
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        'users.User', 
        on_delete=models.CASCADE, 
        related_name='notifications',
        db_index=True
    )
    
    # Content
    title = models.CharField(max_length=200)
    message = models.TextField()
    notification_type = models.CharField(
        max_length=20, 
        choices=NOTIFICATION_TYPES, 
        default='info',
        db_index=True
    )
    priority = models.CharField(
        max_length=20, 
        choices=PRIORITY_CHOICES, 
        default='normal',
        db_index=True
    )
    
    # Action
    action_url = models.URLField(max_length=500, blank=True)
    action_text = models.CharField(max_length=100, blank=True)
    action_data = models.JSONField(default=dict, blank=True)
    
    # Metadata
    icon = models.CharField(max_length=100, blank=True)
    color = models.CharField(max_length=20, blank=True, default='#4f46e5')
    image_url = models.URLField(max_length=500, blank=True)
    
    # Status
    is_read = models.BooleanField(default=False, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)
    is_archived = models.BooleanField(default=False, db_index=True)
    is_dismissed = models.BooleanField(default=False)
    
    # Delivery tracking
    sent_via_email = models.BooleanField(default=False)
    sent_via_push = models.BooleanField(default=False)
    sent_via_sms = models.BooleanField(default=False)
    sent_via_websocket = models.BooleanField(default=False)
    sent_via_in_app = models.BooleanField(default=True)
    
    # Timing
    scheduled_for = models.DateTimeField(null=True, blank=True, db_index=True)
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    
    # Related objects (for contextual notifications)
    related_object_type = models.CharField(max_length=100, blank=True)
    related_object_id = models.CharField(max_length=100, blank=True)
    
    # Data storage
    metadata = models.JSONField(default=dict, blank=True)
    tags = models.JSONField(default=list, blank=True)
    
    # Analytics
    open_count = models.IntegerField(default=0)
    click_count = models.IntegerField(default=0)
    last_opened_at = models.DateTimeField(null=True, blank=True)
    
    class Meta:
        verbose_name = _('Notification')
        verbose_name_plural = _('Notifications')
        ordering = ['-created_at', '-priority']
        indexes = [
            models.Index(fields=['user', 'is_read', 'created_at']),
            models.Index(fields=['user', 'is_archived']),
            models.Index(fields=['notification_type', 'created_at']),
            models.Index(fields=['priority', 'created_at']),
            models.Index(fields=['scheduled_for', 'expires_at']),
        ]
    
    def __str__(self):
        return f"{self.title} - {self.user}"
    
    @property
    def is_active(self):
        """Check if notification is currently active"""
        now = timezone.now()
        
        if self.is_archived or self.is_dismissed:
            return False
        
        if self.scheduled_for and now < self.scheduled_for:
            return False
        
        if self.expires_at and now > self.expires_at:
            return False
        
        return True
    
    @property
    def is_expired(self):
        """Check if notification is expired"""
        if self.expires_at:
            return timezone.now() > self.expires_at
        return False
    
    @property
    def is_scheduled(self):
        """Check if notification is scheduled for future"""
        if self.scheduled_for:
            return timezone.now() < self.scheduled_for
        return False
    
    def mark_as_read(self, save=True):
        """Mark notification as read"""
        if not self.is_read:
            self.is_read = True
            self.read_at = timezone.now()
            if save:
                self.save()
    
    def mark_as_unread(self, save=True):
        """Mark notification as unread"""
        if self.is_read:
            self.is_read = False
            self.read_at = None
            if save:
                self.save()
    
    def archive(self, save=True):
        """Archive notification"""
        self.is_archived = True
        if save:
            self.save()
    
    def unarchive(self, save=True):
        """Unarchive notification"""
        self.is_archived = False
        if save:
            self.save()
    
    def dismiss(self, save=True):
        """Dismiss notification"""
        self.is_dismissed = True
        if save:
            self.save()
    
    def increment_open_count(self, save=True):
        """Increment open count"""
        self.open_count += 1
        self.last_opened_at = timezone.now()
        if save:
            self.save()
    
    def increment_click_count(self, save=True):
        """Increment click count"""
        self.click_count += 1
        if save:
            self.save()
    
    def deliver(self, method, save=True):
        """Mark notification as delivered via specific method"""
        if method == 'email':
            self.sent_via_email = True
        elif method == 'push':
            self.sent_via_push = True
        elif method == 'sms':
            self.sent_via_sms = True
        elif method == 'websocket':
            self.sent_via_websocket = True
        elif method == 'in_app':
            self.sent_via_in_app = True
        
        if not self.delivered_at:
            self.delivered_at = timezone.now()
        
        if save:
            self.save()

class NotificationTemplate(BaseModel):
    """Template for notifications"""
    
    TEMPLATE_TYPES = (
        ('email', 'Email'),
        ('push', 'Push Notification'),
        ('sms', 'SMS'),
        ('in_app', 'In-App Notification'),
        ('websocket', 'WebSocket'),
    )
    
    LANGUAGES = (
        ('en', 'English'),
        ('es', 'Spanish'),
        ('fr', 'French'),
        ('de', 'German'),
        ('hi', 'Hindi'),
        ('zh', 'Chinese'),
        ('ar', 'Arabic'),
    )
    
    # Core fields
    name = models.CharField(max_length=100, unique=True, db_index=True)
    template_type = models.CharField(
        max_length=20, 
        choices=TEMPLATE_TYPES,
        db_index=True
    )
    notification_type = models.CharField(
        max_length=20, 
        choices=Notification.NOTIFICATION_TYPES,
        db_index=True
    )
    language = models.CharField(max_length=10, choices=LANGUAGES, default='en')
    
    # Content
    subject = models.CharField(max_length=200, blank=True)
    title_template = models.CharField(max_length=200)
    message_template = models.TextField()
    html_template = models.TextField(blank=True)  # For email templates
    sms_template = models.CharField(max_length=160, blank=True)  # SMS character limit
    
    # Variables
    variables = models.JSONField(default=list, blank=True, help_text="Available template variables")
    default_data = models.JSONField(default=dict, blank=True, help_text="Default values for variables")
    
    # Settings
    is_active = models.BooleanField(default=True, db_index=True)
    priority = models.CharField(
        max_length=20, 
        choices=Notification.PRIORITY_CHOICES, 
        default='normal'
    )
    
    # Metadata
    description = models.TextField(blank=True)
    category = models.CharField(max_length=100, blank=True)
    tags = models.JSONField(default=list, blank=True)
    
    # Usage tracking
    usage_count = models.IntegerField(default=0)
    last_used_at = models.DateTimeField(null=True, blank=True)
    
    class Meta:
        verbose_name = _('Notification Template')
        verbose_name_plural = _('Notification Templates')
        ordering = ['name', 'template_type']
        indexes = [
            models.Index(fields=['name', 'template_type']),
            models.Index(fields=['notification_type', 'is_active']),
            models.Index(fields=['category']),
        ]
        unique_together = ['name', 'template_type', 'language']
    
    def __str__(self):
        return f"{self.name} ({self.get_template_type_display()})"
    
    def render(self, context=None):
        """Render template with context"""
        from django.template import Template, Context
        
        if context is None:
            context = {}
        
        # Merge with default data
        context = {**self.default_data, **context}
        
        try:
            template = Template(self.message_template)
            return template.render(Context(context))
        except Exception as e:
            return f"Error rendering template: {str(e)}"
    
    def render_html(self, context=None):
        """Render HTML template"""
        if not self.html_template:
            return ""
        
        from django.template import Template, Context
        
        if context is None:
            context = {}
        
        context = {**self.default_data, **context}
        
        try:
            template = Template(self.html_template)
            return template.render(Context(context))
        except Exception:
            return ""
    
    def render_sms(self, context=None):
        """Render SMS template"""
        if not self.sms_template:
            return ""
        
        from django.template import Template, Context
        
        if context is None:
            context = {}
        
        context = {**self.default_data, **context}
        
        try:
            template = Template(self.sms_template)
            return template.render(Context(context))
        except Exception:
            return ""
    
    def increment_usage(self, save=True):
        """Increment usage count"""
        self.usage_count += 1
        self.last_used_at = timezone.now()
        if save:
            self.save()

class NotificationPreference(BaseModel):
    """User notification preferences"""
    
    DIGEST_FREQUENCIES = (
        ('never', 'Never'),
        ('instant', 'Instant'),
        ('hourly', 'Hourly'),
        ('daily', 'Daily'),
        ('weekly', 'Weekly'),
    )
    
    # User reference
    user = models.OneToOneField(
        'users.User', 
        on_delete=models.CASCADE, 
        related_name='notification_preferences',
        # primary_key=True
    )
    
    # Global settings
    email_enabled = models.BooleanField(default=True)
    push_enabled = models.BooleanField(default=True)
    sms_enabled = models.BooleanField(default=False)
    in_app_enabled = models.BooleanField(default=True)
    websocket_enabled = models.BooleanField(default=True)
    
    # Digest settings
    email_digest = models.CharField(
        max_length=20, 
        choices=DIGEST_FREQUENCIES, 
        default='instant'
    )
    push_digest = models.CharField(
        max_length=20, 
        choices=DIGEST_FREQUENCIES, 
        default='instant'
    )
    
    # Notification type preferences
    notify_system = models.BooleanField(default=True)
    notify_lectures = models.BooleanField(default=True)
    notify_assignments = models.BooleanField(default=True)
    notify_quizzes = models.BooleanField(default=True)
    notify_attendance = models.BooleanField(default=True)
    notify_grades = models.BooleanField(default=True)
    notify_messages = models.BooleanField(default=True)
    notify_announcements = models.BooleanField(default=True)
    notify_deadlines = models.BooleanField(default=True)
    notify_events = models.BooleanField(default=True)
    notify_warnings = models.BooleanField(default=True)
    notify_reminders = models.BooleanField(default=True)
    notify_invitations = models.BooleanField(default=True)
    
    # Priority preferences
    notify_low_priority = models.BooleanField(default=True)
    notify_normal_priority = models.BooleanField(default=True)
    notify_high_priority = models.BooleanField(default=True)
    notify_urgent_priority = models.BooleanField(default=True)
    
    # Quiet hours
    quiet_hours_enabled = models.BooleanField(default=False)
    quiet_hours_start = models.TimeField(default='22:00')
    quiet_hours_end = models.TimeField(default='07:00')
    quiet_hours_days = models.JSONField(
        default=list,
        blank=True,
        help_text="Days of week (0=Monday, 6=Sunday)"
    )
    
    # Do not disturb
    dnd_enabled = models.BooleanField(default=False)
    dnd_start = models.DateTimeField(null=True, blank=True)
    dnd_end = models.DateTimeField(null=True, blank=True)
    dnd_message = models.CharField(max_length=200, blank=True)
    
    # Custom preferences
    preferences = models.JSONField(default=dict, blank=True)
    
    # Last updated
    last_updated = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = _('Notification Preference')
        verbose_name_plural = _('Notification Preferences')
    
    def __str__(self):
        return f"Notification preferences for {self.user}"
    
    @property
    def in_quiet_hours(self):
        """Check if current time is within quiet hours"""
        if not self.quiet_hours_enabled:
            return False
        
        now = timezone.now()
        current_time = now.time()
        current_day = now.weekday()
        
        # Check day restriction
        if self.quiet_hours_days and current_day not in self.quiet_hours_days:
            return False
        
        # Check time
        if self.quiet_hours_start < self.quiet_hours_end:
            # Normal case: start < end
            return self.quiet_hours_start <= current_time <= self.quiet_hours_end
        else:
            # Crosses midnight
            return current_time >= self.quiet_hours_start or current_time <= self.quiet_hours_end
    
    @property
    def in_dnd(self):
        """Check if Do Not Disturb is active"""
        if not self.dnd_enabled:
            return False
        
        now = timezone.now()
        
        if self.dnd_start and self.dnd_end:
            return self.dnd_start <= now <= self.dnd_end
        
        return False
    
    def can_receive_notification(self, notification_type, priority='normal'):
        """Check if user can receive a specific notification"""
        # Check Do Not Disturb
        if self.in_dnd:
            return False
        
        # Check quiet hours for non-urgent notifications
        if priority != 'urgent' and self.in_quiet_hours:
            return False
        
        # Check notification type preference
        type_mapping = {
            'system': self.notify_system,
            'lecture': self.notify_lectures,
            'assignment': self.notify_assignments,
            'quiz': self.notify_quizzes,
            'attendance': self.notify_attendance,
            'grade': self.notify_grades,
            'message': self.notify_messages,
            'announcement': self.notify_announcements,
            'deadline': self.notify_deadlines,
            'event': self.notify_events,
            'warning': self.notify_warnings,
            'reminder': self.notify_reminders,
            'invitation': self.notify_invitations,
        }
        
        if not type_mapping.get(notification_type, True):
            return False
        
        # Check priority preference
        priority_mapping = {
            'low': self.notify_low_priority,
            'normal': self.notify_normal_priority,
            'high': self.notify_high_priority,
            'urgent': self.notify_urgent_priority,
        }
        
        return priority_mapping.get(priority, True)

class NotificationDeliveryLog(BaseModel):
    """Log of notification deliveries"""
    
    DELIVERY_METHODS = (
        ('email', 'Email'),
        ('push', 'Push Notification'),
        ('sms', 'SMS'),
        ('in_app', 'In-App'),
        ('websocket', 'WebSocket'),
    )
    
    DELIVERY_STATUS = (
        ('queued', 'Queued'),
        ('processing', 'Processing'),
        ('sent', 'Sent'),
        ('delivered', 'Delivered'),
        ('opened', 'Opened'),
        ('clicked', 'Clicked'),
        ('failed', 'Failed'),
        ('bounced', 'Bounced'),
        ('spam', 'Marked as Spam'),
    )
    
    # Core fields
    notification = models.ForeignKey(
        Notification, 
        on_delete=models.CASCADE, 
        related_name='delivery_logs'
    )
    delivery_method = models.CharField(
        max_length=20, 
        choices=DELIVERY_METHODS,
        db_index=True
    )
    
    # Status
    status = models.CharField(
        max_length=20, 
        choices=DELIVERY_STATUS, 
        default='queued',
        db_index=True
    )
    
    # Timing
    queued_at = models.DateTimeField(auto_now_add=True)
    processing_started_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    opened_at = models.DateTimeField(null=True, blank=True)
    clicked_at = models.DateTimeField(null=True, blank=True)
    
    # Recipient info
    recipient = models.CharField(max_length=255)  # Email, phone, device token, etc.
    recipient_name = models.CharField(max_length=200, blank=True)
    
    # Service info
    service_provider = models.CharField(max_length=100, blank=True)
    message_id = models.CharField(max_length=200, blank=True, db_index=True)
    external_id = models.CharField(max_length=200, blank=True)
    
    # Error handling
    error_code = models.CharField(max_length=100, blank=True)
    error_message = models.TextField(blank=True)
    retry_count = models.IntegerField(default=0)
    max_retries = models.IntegerField(default=3)
    
    # Analytics
    open_count = models.IntegerField(default=0)
    click_count = models.IntegerField(default=0)
    
    # Metadata
    metadata = models.JSONField(default=dict, blank=True)
    
    class Meta:
        verbose_name = _('Notification Delivery Log')
        verbose_name_plural = _('Notification Delivery Logs')
        ordering = ['-queued_at']
        indexes = [
            models.Index(fields=['notification', 'delivery_method']),
            models.Index(fields=['status', 'queued_at']),
            models.Index(fields=['recipient', 'delivery_method']),
            models.Index(fields=['sent_at']),
        ]
    
    def __str__(self):
        return f"{self.delivery_method} delivery for {self.notification}"
    
    @property
    def delivery_time(self):
        """Calculate delivery time in seconds"""
        if self.sent_at and self.delivered_at:
            return (self.delivered_at - self.sent_at).total_seconds()
        return None
    
    @property
    def processing_time(self):
        """Calculate processing time in seconds"""
        if self.processing_started_at and self.sent_at:
            return (self.sent_at - self.processing_started_at).total_seconds()
        return None
    
    def mark_as_processing(self, save=True):
        """Mark as processing"""
        self.status = 'processing'
        self.processing_started_at = timezone.now()
        if save:
            self.save()
    
    def mark_as_sent(self, message_id='', external_id='', save=True):
        """Mark as sent"""
        self.status = 'sent'
        self.sent_at = timezone.now()
        self.message_id = message_id
        self.external_id = external_id
        if save:
            self.save()
    
    def mark_as_delivered(self, save=True):
        """Mark as delivered"""
        self.status = 'delivered'
        self.delivered_at = timezone.now()
        if save:
            self.save()
    
    def mark_as_opened(self, save=True):
        """Mark as opened"""
        self.status = 'opened'
        self.opened_at = timezone.now()
        self.open_count += 1
        if save:
            self.save()
    
    def mark_as_clicked(self, save=True):
        """Mark as clicked"""
        self.status = 'clicked'
        self.clicked_at = timezone.now()
        self.click_count += 1
        if save:
            self.save()
    
    def mark_as_failed(self, error_code='', error_message='', save=True):
        """Mark as failed"""
        self.status = 'failed'
        self.error_code = error_code
        self.error_message = error_message
        self.retry_count += 1
        if save:
            self.save()
    
    def can_retry(self):
        """Check if delivery can be retried"""
        return self.retry_count < self.max_retries

class NotificationQueue(BaseModel):
    """Queue for notification processing"""
    
    PRIORITY_LEVELS = (
        (0, 'Lowest'),
        (1, 'Low'),
        (2, 'Normal'),
        (3, 'High'),
        (4, 'Highest'),
        (5, 'Immediate'),
    )
    
    # Core fields
    notification = models.ForeignKey(
        Notification, 
        on_delete=models.CASCADE, 
        related_name='queue_entries'
    )
    delivery_method = models.CharField(
        max_length=20, 
        choices=NotificationDeliveryLog.DELIVERY_METHODS,
        db_index=True
    )
    
    # Priority
    priority = models.IntegerField(
        choices=PRIORITY_LEVELS, 
        default=2,
        db_index=True
    )
    
    # Timing
    scheduled_for = models.DateTimeField(default=timezone.now, db_index=True)
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    
    # Status
    status = models.CharField(
        max_length=20,
        choices=(
            ('pending', 'Pending'),
            ('queued', 'Queued'),
            ('processing', 'Processing'),
            ('completed', 'Completed'),
            ('failed', 'Failed'),
            ('cancelled', 'Cancelled'),
        ),
        default='pending',
        db_index=True
    )
    
    # Processing
    assigned_to = models.CharField(max_length=100, blank=True)
    processing_started_at = models.DateTimeField(null=True, blank=True)
    processing_completed_at = models.DateTimeField(null=True, blank=True)
    
    # Retry logic
    retry_count = models.IntegerField(default=0)
    last_retry_at = models.DateTimeField(null=True, blank=True)
    
    # Error handling
    error_message = models.TextField(blank=True)
    error_traceback = models.TextField(blank=True)
    
    # Metadata
    metadata = models.JSONField(default=dict, blank=True)
    
    class Meta:
        verbose_name = _('Notification Queue')
        verbose_name_plural = _('Notification Queue')
        ordering = ['-priority', 'scheduled_for']
        indexes = [
            models.Index(fields=['status', 'scheduled_for']),
            models.Index(fields=['delivery_method', 'status']),
            models.Index(fields=['priority', 'status']),
        ]
    
    def __str__(self):
        return f"Queue entry: {self.notification} via {self.delivery_method}"
    
    @property
    def is_expired(self):
        """Check if queue entry is expired"""
        if self.expires_at:
            return timezone.now() > self.expires_at
        return False
    
    @property
    def is_due(self):
        """Check if queue entry is due for processing"""
        return timezone.now() >= self.scheduled_for
    
    @property
    def processing_time(self):
        """Calculate processing time in seconds"""
        if self.processing_started_at and self.processing_completed_at:
            return (self.processing_completed_at - self.processing_started_at).total_seconds()
        return None
    
    def mark_as_queued(self, save=True):
        """Mark as queued"""
        self.status = 'queued'
        if save:
            self.save()
    
    def mark_as_processing(self, worker_id='', save=True):
        """Mark as processing"""
        self.status = 'processing'
        self.processing_started_at = timezone.now()
        self.assigned_to = worker_id
        if save:
            self.save()
    
    def mark_as_completed(self, save=True):
        """Mark as completed"""
        self.status = 'completed'
        self.processing_completed_at = timezone.now()
        if save:
            self.save()
    
    def mark_as_failed(self, error_message='', error_traceback='', save=True):
        """Mark as failed"""
        self.status = 'failed'
        self.error_message = error_message
        self.error_traceback = error_traceback
        self.last_retry_at = timezone.now()
        if save:
            self.save()
    
    def schedule_retry(self, delay_minutes=5, save=True):
        """Schedule a retry"""
        if self.retry_count < 5:  # Max 5 retries
            self.retry_count += 1
            self.status = 'pending'
            self.scheduled_for = timezone.now() + timezone.timedelta(minutes=delay_minutes)
            if save:
                self.save()
    
    def cancel(self, save=True):
        """Cancel queue entry"""
        self.status = 'cancelled'
        if save:
            self.save()

class NotificationAnalytics(BaseModel):
    """Analytics for notifications"""
    
    # Time period
    date = models.DateField(db_index=True)
    hour = models.IntegerField(
        null=True, 
        blank=True, 
        validators=[MinValueValidator(0), MaxValueValidator(23)],
        db_index=True
    )
    
    # Counts
    notifications_created = models.IntegerField(default=0)
    notifications_sent = models.IntegerField(default=0)
    notifications_delivered = models.IntegerField(default=0)
    notifications_opened = models.IntegerField(default=0)
    notifications_clicked = models.IntegerField(default=0)
    
    # By type
    by_notification_type = models.JSONField(default=dict, blank=True)
    by_priority = models.JSONField(default=dict, blank=True)
    by_delivery_method = models.JSONField(default=dict, blank=True)
    
    # Performance metrics
    average_delivery_time = models.FloatField(default=0.0)  # in seconds
    average_processing_time = models.FloatField(default=0.0)  # in seconds
    delivery_success_rate = models.FloatField(default=0.0)  # percentage
    open_rate = models.FloatField(default=0.0)  # percentage
    click_rate = models.FloatField(default=0.0)  # percentage
    
    # Error tracking
    delivery_failures = models.IntegerField(default=0)
    bounce_rate = models.FloatField(default=0.0)  # percentage
    spam_complaints = models.IntegerField(default=0)
    
    # User engagement
    active_notification_users = models.IntegerField(default=0)
    total_notification_users = models.IntegerField(default=0)
    
    # Platform metrics
    by_platform = models.JSONField(default=dict, blank=True)
    by_user_type = models.JSONField(default=dict, blank=True)
    
    class Meta:
        verbose_name = _('Notification Analytics')
        verbose_name_plural = _('Notification Analytics')
        unique_together = ['date', 'hour']
        indexes = [
            models.Index(fields=['date', 'hour']),
            models.Index(fields=['date']),
        ]
    
    def __str__(self):
        if self.hour is not None:
            return f"Notification analytics for {self.date} hour {self.hour}"
        return f"Notification analytics for {self.date}"
    
    @property
    def time_period(self):
        """Get time period description"""
        if self.hour is not None:
            return f"{self.date} {self.hour:02d}:00"
        return str(self.date)
    
    @property
    def overall_open_rate(self):
        """Calculate overall open rate"""
        if self.notifications_delivered > 0:
            return (self.notifications_opened / self.notifications_delivered) * 100
        return 0
    
    @property
    def overall_click_rate(self):
        """Calculate overall click rate"""
        if self.notifications_opened > 0:
            return (self.notifications_clicked / self.notifications_opened) * 100
        return 0
    
    @property
    def user_engagement_rate(self):
        """Calculate user engagement rate"""
        if self.total_notification_users > 0:
            return (self.active_notification_users / self.total_notification_users) * 100
        return 0

class PushDevice(BaseModel):
    """Push notification device registration"""
    
    PLATFORMS = (
        ('android', 'Android'),
        ('ios', 'iOS'),
        ('web', 'Web'),
        ('windows', 'Windows'),
        ('macos', 'macOS'),
        ('linux', 'Linux'),
    )
    
    # User reference
    user = models.ForeignKey(
        'users.User', 
        on_delete=models.CASCADE, 
        related_name='push_devices'
    )
    
    # Device identification
    device_id = models.CharField(max_length=255, db_index=True)
    platform = models.CharField(max_length=20, choices=PLATFORMS, db_index=True)
    device_token = models.TextField()
    device_name = models.CharField(max_length=200, blank=True)
    device_model = models.CharField(max_length=100, blank=True)
    device_manufacturer = models.CharField(max_length=100, blank=True)
    
    # App info
    app_version = models.CharField(max_length=50, blank=True)
    app_build = models.CharField(max_length=50, blank=True)
    app_bundle_id = models.CharField(max_length=200, blank=True)
    
    # OS info
    os_version = models.CharField(max_length=50, blank=True)
    os_name = models.CharField(max_length=50, blank=True)
    
    # Status
    is_active = models.BooleanField(default=True, db_index=True)
    is_production = models.BooleanField(default=True)  # For APNS: True for production, False for sandbox
    last_active = models.DateTimeField(auto_now=True)
    registered_at = models.DateTimeField(auto_now_add=True)
    
    # Settings
    language = models.CharField(max_length=10, default='en')
    timezone = models.CharField(max_length=50, blank=True)
    badge_count = models.IntegerField(default=0)
    
    # Metadata
    capabilities = models.JSONField(default=dict, blank=True)  # Sound, vibration, etc.
    metadata = models.JSONField(default=dict, blank=True)
    
    class Meta:
        verbose_name = _('Push Device')
        verbose_name_plural = _('Push Devices')
        unique_together = ['user', 'device_id']
        indexes = [
            models.Index(fields=['device_token']),
            models.Index(fields=['platform', 'is_active']),
            models.Index(fields=['last_active']),
        ]
    
    def __str__(self):
        return f"{self.platform} device for {self.user}"
    
    def deactivate(self, save=True):
        """Deactivate device"""
        self.is_active = False
        if save:
            self.save()
    
    def activate(self, save=True):
        """Activate device"""
        self.is_active = True
        self.last_active = timezone.now()
        if save:
            self.save()
    
    def update_last_active(self, save=True):
        """Update last active timestamp"""
        self.last_active = timezone.now()
        if save:
            self.save()
    
    def increment_badge(self, amount=1, save=True):
        """Increment badge count"""
        self.badge_count += amount
        if save:
            self.save()
    
    def clear_badge(self, save=True):
        """Clear badge count"""
        self.badge_count = 0
        if save:
            self.save()