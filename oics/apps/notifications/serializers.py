from rest_framework import serializers
from django.utils import timezone
from django.contrib.auth import get_user_model
from django.db.models import Q
from .models import (
    Notification, NotificationTemplate, NotificationPreference,
    NotificationDeliveryLog, NotificationQueue, NotificationAnalytics,
    PushDevice
)

User = get_user_model()


class NotificationSerializer(serializers.ModelSerializer):
    """Serializer for Notification model"""
    user = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(is_active=True),
        required=True
    )
    user_details = serializers.SerializerMethodField(read_only=True)
    
    # Computed fields
    notification_type_display = serializers.CharField(
        source='get_notification_type_display',
        read_only=True
    )
    priority_display = serializers.CharField(
        source='get_priority_display',
        read_only=True
    )
    is_expired = serializers.BooleanField(read_only=True)
    is_active = serializers.BooleanField(read_only=True)
    is_scheduled = serializers.BooleanField(read_only=True)
    
    # Related object details
    related_object_info = serializers.SerializerMethodField(read_only=True)
    
    # Delivery status
    delivery_status = serializers.SerializerMethodField(read_only=True)
    
    class Meta:
        model = Notification
        fields = [
            'id', 'user', 'user_details',
            'title', 'message', 'notification_type', 'notification_type_display',
            'priority', 'priority_display',
            'action_url', 'action_text', 'action_data',
            'icon', 'color', 'image_url',
            'is_read', 'read_at', 'is_archived', 'is_dismissed',
            'sent_via_email', 'sent_via_push', 'sent_via_sms', 
            'sent_via_websocket', 'sent_via_in_app',
            'scheduled_for', 'expires_at', 'delivered_at',
            'is_expired', 'is_active', 'is_scheduled',
            'related_object_type', 'related_object_id', 'related_object_info',
            'metadata', 'tags',
            'open_count', 'click_count', 'last_opened_at',
            'delivery_status',
            'created_at', 'updated_at'
        ]
        read_only_fields = [
            'id', 'user_details', 'notification_type_display', 'priority_display',
            'is_expired', 'is_active', 'is_scheduled', 'related_object_info', 
            'delivery_status', 'delivered_at', 'last_opened_at',
            'open_count', 'click_count',
            'sent_via_email', 'sent_via_push', 'sent_via_sms', 
            'sent_via_websocket', 'sent_via_in_app',
            'created_at', 'updated_at'
        ]
    
    def get_user_details(self, obj):
        """Get simplified user details"""
        if obj.user:
            return {
                'id': str(obj.user.id),
                'username': obj.user.username,
                'email': obj.user.email,
                'full_name': obj.user.get_full_name() or obj.user.username,
                'user_type': obj.user.user_type if hasattr(obj.user, 'user_type') else None
            }
        return None
    
    def get_related_object_info(self, obj):
        """Get information about related object"""
        if not obj.related_object_type or not obj.related_object_id:
            return None
        
        try:
            # Import models dynamically based on object type
            if obj.related_object_type == 'classroom':
                from apps.classroom.models import Classroom
                related_obj = Classroom.objects.get(id=obj.related_object_id)
                return {
                    'type': 'classroom',
                    'id': str(related_obj.id),
                    'name': related_obj.name,
                    'code': related_obj.code
                }
            
            elif obj.related_object_type == 'lecture':
                from apps.classroom.models import Lecture
                related_obj = Lecture.objects.get(id=obj.related_object_id)
                return {
                    'type': 'lecture',
                    'id': str(related_obj.id),
                    'title': related_obj.title,
                    'classroom': str(related_obj.classroom.id) if related_obj.classroom else None
                }
            
            elif obj.related_object_type == 'assignment':
                from apps.classroom.models import Assignment
                related_obj = Assignment.objects.get(id=obj.related_object_id)
                return {
                    'type': 'assignment',
                    'id': str(related_obj.id),
                    'title': related_obj.title,
                    'classroom': str(related_obj.classroom.id) if related_obj.classroom else None
                }
            
            elif obj.related_object_type == 'quiz':
                from apps.classroom.models import Quiz
                related_obj = Quiz.objects.get(id=obj.related_object_id)
                return {
                    'type': 'quiz',
                    'id': str(related_obj.id),
                    'title': related_obj.title,
                    'classroom': str(related_obj.classroom.id) if related_obj.classroom else None
                }
            
            elif obj.related_object_type == 'user':
                related_obj = User.objects.get(id=obj.related_object_id)
                return {
                    'type': 'user',
                    'id': str(related_obj.id),
                    'username': related_obj.username,
                    'full_name': related_obj.get_full_name() or related_obj.username
                }
            
            # Add more object types as needed
            else:
                return {
                    'type': obj.related_object_type,
                    'id': obj.related_object_id
                }
        
        except Exception:
            return {
                'type': obj.related_object_type,
                'id': obj.related_object_id,
                'error': 'Object not found'
            }
    
    def get_delivery_status(self, obj):
        """Get delivery status across all channels"""
        delivery_logs = obj.delivery_logs.all()
        
        status = {
            'email': None,
            'push': None,
            'sms': None,
            'in_app': None,
            'websocket': None
        }
        
        for log in delivery_logs:
            status[log.delivery_method] = {
                'status': log.status,
                'queued_at': log.queued_at.isoformat() if log.queued_at else None,
                'sent_at': log.sent_at.isoformat() if log.sent_at else None,
                'delivered_at': log.delivered_at.isoformat() if log.delivered_at else None,
                'opened_at': log.opened_at.isoformat() if log.opened_at else None,
                'clicked_at': log.clicked_at.isoformat() if log.clicked_at else None,
            }
        
        return status
    
    def validate_expires_at(self, value):
        """Validate expiration date"""
        if value and value <= timezone.now():
            raise serializers.ValidationError(
                'Expiration date must be in the future'
            )
        return value
    
    def validate_priority(self, value):
        """Validate priority"""
        valid_priorities = [choice[0] for choice in Notification.PRIORITY_CHOICES]
        if value not in valid_priorities:
            raise serializers.ValidationError(
                f'Invalid priority. Must be one of: {", ".join(valid_priorities)}'
            )
        return value
    
    def validate_notification_type(self, value):
        """Validate notification type"""
        valid_types = [choice[0] for choice in Notification.NOTIFICATION_TYPES]
        if value not in valid_types:
            raise serializers.ValidationError(
                f'Invalid notification type. Must be one of: {", ".join(valid_types)}'
            )
        return value
    
    def validate_metadata(self, value):
        """Validate metadata field - ensure it's a dictionary"""
        if not isinstance(value, dict):
            raise serializers.ValidationError('Metadata must be a dictionary')
        return value
    
    def validate_tags(self, value):
        """Validate tags field - ensure it's a list"""
        if not isinstance(value, list):
            raise serializers.ValidationError('Tags must be a list')
        return value


class NotificationCreateSerializer(serializers.ModelSerializer):
    """Serializer for creating notifications (simplified)"""
    user_ids = serializers.ListField(
        child=serializers.UUIDField(),
        write_only=True,
        required=False
    )
    
    class Meta:
        model = Notification
        fields = [
            'user_ids', 'user',
            'title', 'message', 'notification_type', 'priority',
            'action_url', 'action_text', 'action_data',
            'icon', 'color', 'image_url',
            'scheduled_for', 'expires_at',
            'related_object_type', 'related_object_id',
            'metadata', 'tags'
        ]
        extra_kwargs = {
            'user': {'required': False}
        }
    
    def validate(self, data):
        """Validate notification creation data"""
        user_ids = data.get('user_ids', [])
        user = data.get('user')
        
        # Either user_ids or user must be provided
        if not user_ids and not user:
            raise serializers.ValidationError(
                'Either user_ids or user must be provided'
            )
        
        # Validate user_ids exist
        if user_ids:
            existing_users = User.objects.filter(
                id__in=user_ids,
                is_active=True
            ).count()
            
            if existing_users != len(user_ids):
                raise serializers.ValidationError({
                    'user_ids': 'One or more users not found'
                })
        
        return data
    
    def create(self, validated_data):
        """Create notification(s) for one or multiple users"""
        user_ids = validated_data.pop('user_ids', [])
        user = validated_data.pop('user', None)
        
        notifications = []
        
        # Create notification for single user
        if user:
            notification = Notification.objects.create(
                user=user,
                **validated_data
            )
            notifications.append(notification)
        
        # Create notifications for multiple users
        elif user_ids:
            for user_id in user_ids:
                try:
                    user_obj = User.objects.get(id=user_id, is_active=True)
                    notification = Notification.objects.create(
                        user=user_obj,
                        **validated_data
                    )
                    notifications.append(notification)
                except User.DoesNotExist:
                    continue
        
        # If multiple notifications were created, return the first one
        # In practice, you might want to return a list or use bulk_create
        if notifications:
            return notifications[0]
        
        return None


class NotificationTemplateSerializer(serializers.ModelSerializer):
    """Serializer for NotificationTemplate model"""
    # Computed fields
    template_type_display = serializers.CharField(
        source='get_template_type_display',
        read_only=True
    )
    notification_type_display = serializers.CharField(
        source='get_notification_type_display',
        read_only=True
    )
    priority_display = serializers.CharField(
        source='get_priority_display',
        read_only=True
    )
    language_display = serializers.CharField(
        source='get_language_display',
        read_only=True
    )
    
    class Meta:
        model = NotificationTemplate
        fields = [
            'id', 'name', 'template_type', 'template_type_display',
            'notification_type', 'notification_type_display',
            'language', 'language_display',
            'subject', 'title_template', 'message_template', 
            'html_template', 'sms_template',
            'variables', 'default_data',
            'is_active', 'priority', 'priority_display',
            'description', 'category', 'tags',
            'usage_count', 'last_used_at',
            'created_at', 'updated_at'
        ]
        read_only_fields = [
            'id', 'template_type_display', 'notification_type_display',
            'language_display', 'priority_display',
            'usage_count', 'last_used_at',
            'created_at', 'updated_at'
        ]
    
    def validate_variables(self, value):
        """Validate template variables"""
        if not isinstance(value, list):
            raise serializers.ValidationError('Variables must be a list')
        
        for var in value:
            if not isinstance(var, str):
                raise serializers.ValidationError('All variables must be strings')
        
        return value
    
    def validate_template_type(self, value):
        """Validate template type"""
        valid_types = [choice[0] for choice in NotificationTemplate.TEMPLATE_TYPES]
        if value not in valid_types:
            raise serializers.ValidationError(
                f'Invalid template type. Must be one of: {", ".join(valid_types)}'
            )
        return value
    
    def validate_notification_type(self, value):
        """Validate notification type"""
        valid_types = [choice[0] for choice in Notification.NOTIFICATION_TYPES]
        if value not in valid_types:
            raise serializers.ValidationError(
                f'Invalid notification type. Must be one of: {", ".join(valid_types)}'
            )
        return value
    
    def validate_language(self, value):
        """Validate language"""
        valid_languages = [choice[0] for choice in NotificationTemplate.LANGUAGES]
        if value not in valid_languages:
            raise serializers.ValidationError(
                f'Invalid language. Must be one of: {", ".join(valid_languages)}'
            )
        return value


class NotificationPreferenceSerializer(serializers.ModelSerializer):
    """Serializer for NotificationPreference model"""
    user = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(is_active=True),
        required=True
    )
    user_details = serializers.SerializerMethodField(read_only=True)
    
    # Computed fields
    email_digest_display = serializers.CharField(
        source='get_email_digest_display',
        read_only=True
    )
    push_digest_display = serializers.CharField(
        source='get_push_digest_display',
        read_only=True
    )
    in_quiet_hours = serializers.BooleanField(read_only=True)
    in_dnd = serializers.BooleanField(read_only=True)
    
    class Meta:
        model = NotificationPreference
        fields = [
            'user', 'user_details',
            # Global settings
            'email_enabled', 'push_enabled', 'sms_enabled',
            'in_app_enabled', 'websocket_enabled',
            # Digest settings
            'email_digest', 'email_digest_display',
            'push_digest', 'push_digest_display',
            # Notification type preferences
            'notify_system', 'notify_lectures', 'notify_assignments',
            'notify_quizzes', 'notify_attendance', 'notify_grades',
            'notify_messages', 'notify_announcements', 'notify_deadlines',
            'notify_events', 'notify_warnings', 'notify_reminders',
            'notify_invitations',
            # Priority preferences
            'notify_low_priority', 'notify_normal_priority',
            'notify_high_priority', 'notify_urgent_priority',
            # Quiet hours
            'quiet_hours_enabled', 'quiet_hours_start', 'quiet_hours_end',
            'quiet_hours_days', 'in_quiet_hours',
            # Do not disturb
            'dnd_enabled', 'dnd_start', 'dnd_end', 'dnd_message', 'in_dnd',
            # Custom preferences
            'preferences',
            'last_updated'
        ]
        read_only_fields = [
            'user_details', 'email_digest_display', 'push_digest_display',
            'in_quiet_hours', 'in_dnd', 'last_updated'
        ]
    
    def get_user_details(self, obj):
        """Get simplified user details"""
        if obj.user:
            return {
                'id': str(obj.user.id),
                'username': obj.user.username,
                'email': obj.user.email,
                'full_name': obj.user.get_full_name() or obj.user.username
            }
        return None
    
    def validate_quiet_hours_start(self, value):
        """Validate quiet hours start time"""
        if value and not isinstance(value, timezone.time):
            raise serializers.ValidationError('Invalid time format')
        return value
    
    def validate_quiet_hours_end(self, value):
        """Validate quiet hours end time"""
        if value and not isinstance(value, timezone.time):
            raise serializers.ValidationError('Invalid time format')
        return value
    
    def validate_quiet_hours_days(self, value):
        """Validate quiet hours days"""
        if not isinstance(value, list):
            raise serializers.ValidationError('Quiet hours days must be a list')
        
        for day in value:
            if not isinstance(day, int) or day < 0 or day > 6:
                raise serializers.ValidationError(
                    'Days must be integers between 0 (Monday) and 6 (Sunday)'
                )
        
        return value
    
    def validate(self, data):
        """Validate preference data"""
        quiet_hours_start = data.get('quiet_hours_start')
        quiet_hours_end = data.get('quiet_hours_end')
        quiet_hours_enabled = data.get('quiet_hours_enabled', False)
        
        if quiet_hours_enabled and (not quiet_hours_start or not quiet_hours_end):
            raise serializers.ValidationError(
                'Quiet hours start and end times are required when quiet hours are enabled'
            )
        
        dnd_start = data.get('dnd_start')
        dnd_end = data.get('dnd_end')
        dnd_enabled = data.get('dnd_enabled', False)
        
        if dnd_enabled and (not dnd_start or not dnd_end):
            raise serializers.ValidationError(
                'DND start and end times are required when DND is enabled'
            )
        
        if dnd_start and dnd_end and dnd_start >= dnd_end:
            raise serializers.ValidationError(
                'DND start time must be before end time'
            )
        
        return data


class NotificationDeliveryLogSerializer(serializers.ModelSerializer):
    """Serializer for NotificationDeliveryLog model"""
    notification = serializers.PrimaryKeyRelatedField(
        queryset=Notification.objects.filter(
            is_archived=False,
            is_dismissed=False
        ).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())
        ),
        required=True
    )
    notification_details = serializers.SerializerMethodField(read_only=True)
    
    # Computed fields
    delivery_method_display = serializers.CharField(
        source='get_delivery_method_display',
        read_only=True
    )
    status_display = serializers.CharField(
        source='get_status_display',
        read_only=True
    )
    delivery_time = serializers.FloatField(read_only=True)
    processing_time = serializers.FloatField(read_only=True)
    
    class Meta:
        model = NotificationDeliveryLog
        fields = [
            'id', 'notification', 'notification_details',
            'delivery_method', 'delivery_method_display',
            'status', 'status_display',
            'queued_at', 'processing_started_at', 'sent_at',
            'delivered_at', 'opened_at', 'clicked_at',
            'recipient', 'recipient_name',
            'service_provider', 'message_id', 'external_id',
            'error_code', 'error_message',
            'retry_count', 'max_retries',
            'open_count', 'click_count',
            'delivery_time', 'processing_time',
            'metadata',
            'created_at', 'updated_at'
        ]
        read_only_fields = [
            'id', 'notification_details', 'delivery_method_display',
            'status_display', 'queued_at', 'processing_started_at',
            'sent_at', 'delivered_at', 'opened_at', 'clicked_at',
            'retry_count', 'open_count', 'click_count',
            'delivery_time', 'processing_time',
            'created_at', 'updated_at'
        ]
    
    def get_notification_details(self, obj):
        """Get simplified notification details"""
        if obj.notification:
            return {
                'id': str(obj.notification.id),
                'title': obj.notification.title,
                'type': obj.notification.notification_type,
                'user_id': str(obj.notification.user.id) if obj.notification.user else None
            }
        return None
    
    def validate_delivery_method(self, value):
        """Validate delivery method"""
        valid_methods = [choice[0] for choice in NotificationDeliveryLog.DELIVERY_METHODS]
        if value not in valid_methods:
            raise serializers.ValidationError(
                f'Invalid delivery method. Must be one of: {", ".join(valid_methods)}'
            )
        return value
    
    def validate_status(self, value):
        """Validate status"""
        valid_statuses = [choice[0] for choice in NotificationDeliveryLog.DELIVERY_STATUS]
        if value not in valid_statuses:
            raise serializers.ValidationError(
                f'Invalid status. Must be one of: {", ".join(valid_statuses)}'
            )
        return value


class NotificationQueueSerializer(serializers.ModelSerializer):
    """Serializer for NotificationQueue model"""
    notification = serializers.PrimaryKeyRelatedField(
        queryset=Notification.objects.filter(
            is_archived=False,
            is_dismissed=False
        ).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())
        ),
        required=True
    )
    notification_details = serializers.SerializerMethodField(read_only=True)
    
    # Computed fields
    delivery_method_display = serializers.CharField(
        source='get_delivery_method_display',
        read_only=True
    )
    status_display = serializers.CharField(
        source='get_status_display',
        read_only=True
    )
    priority_display = serializers.CharField(
        source='get_priority_display',
        read_only=True
    )
    is_expired = serializers.BooleanField(read_only=True)
    is_due = serializers.BooleanField(read_only=True)
    processing_time = serializers.FloatField(read_only=True)
    
    class Meta:
        model = NotificationQueue
        fields = [
            'id', 'notification', 'notification_details',
            'delivery_method', 'delivery_method_display',
            'priority', 'priority_display',
            'scheduled_for', 'expires_at',
            'status', 'status_display',
            'assigned_to', 'processing_started_at', 'processing_completed_at',
            'retry_count', 'last_retry_at',
            'error_message', 'error_traceback',
            'is_expired', 'is_due', 'processing_time',
            'metadata',
            'created_at', 'updated_at'
        ]
        read_only_fields = [
            'id', 'notification_details', 'delivery_method_display',
            'priority_display', 'status_display',
            'assigned_to', 'processing_started_at', 'processing_completed_at',
            'retry_count', 'last_retry_at',
            'is_expired', 'is_due', 'processing_time',
            'created_at', 'updated_at'
        ]
    
    def get_notification_details(self, obj):
        """Get simplified notification details"""
        if obj.notification:
            return {
                'id': str(obj.notification.id),
                'title': obj.notification.title,
                'type': obj.notification.notification_type,
                'user_id': str(obj.notification.user.id) if obj.notification.user else None
            }
        return None
    
    def validate_scheduled_for(self, value):
        """Validate scheduled time"""
        if value and value <= timezone.now():
            raise serializers.ValidationError(
                'Scheduled time must be in the future'
            )
        return value
    
    def validate_priority(self, value):
        """Validate priority"""
        valid_priorities = [choice[0] for choice in NotificationQueue.PRIORITY_LEVELS]
        if value not in valid_priorities:
            raise serializers.ValidationError(
                f'Invalid priority. Must be one of: {", ".join(valid_priorities)}'
            )
        return value


class NotificationAnalyticsSerializer(serializers.ModelSerializer):
    """Serializer for NotificationAnalytics model"""
    # Computed metrics
    overall_open_rate = serializers.FloatField(read_only=True)
    overall_click_rate = serializers.FloatField(read_only=True)
    user_engagement_rate = serializers.FloatField(read_only=True)
    
    # Formatted dates
    date_display = serializers.SerializerMethodField(read_only=True)
    time_period = serializers.CharField(read_only=True)
    
    class Meta:
        model = NotificationAnalytics
        fields = [
            'id', 'date', 'hour', 'date_display', 'time_period',
            # Counts
            'notifications_created', 'notifications_sent', 'notifications_delivered',
            'notifications_opened', 'notifications_clicked',
            # By type
            'by_notification_type', 'by_priority', 'by_delivery_method',
            # Performance metrics
            'average_delivery_time', 'average_processing_time',
            'delivery_success_rate', 'open_rate', 'click_rate',
            # Error tracking
            'delivery_failures', 'bounce_rate', 'spam_complaints',
            # User engagement
            'active_notification_users', 'total_notification_users',
            # Platform metrics
            'by_platform', 'by_user_type',
            # Computed metrics
            'overall_open_rate', 'overall_click_rate', 'user_engagement_rate',
            'created_at', 'updated_at'
        ]
        read_only_fields = [
            'id', 'date_display', 'time_period',
            'overall_open_rate', 'overall_click_rate', 'user_engagement_rate',
            'created_at', 'updated_at'
        ]
    
    def get_date_display(self, obj):
        """Format date for display"""
        return obj.date.strftime('%Y-%m-%d')


class PushDeviceSerializer(serializers.ModelSerializer):
    """Serializer for PushDevice model"""
    user = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(is_active=True),
        required=True
    )
    user_details = serializers.SerializerMethodField(read_only=True)
    
    # Computed fields
    platform_display = serializers.CharField(
        source='get_platform_display',
        read_only=True
    )
    
    # Token masking
    masked_device_token = serializers.SerializerMethodField(read_only=True)
    
    class Meta:
        model = PushDevice
        fields = [
            'id', 'user', 'user_details',
            'device_id', 'platform', 'platform_display',
            'device_token', 'masked_device_token',
            'device_name', 'device_model', 'device_manufacturer',
            'app_version', 'app_build', 'app_bundle_id',
            'os_version', 'os_name',
            'is_active', 'is_production',
            'last_active', 'registered_at',
            'language', 'timezone', 'badge_count',
            'capabilities', 'metadata',
            'created_at', 'updated_at'
        ]
        read_only_fields = [
            'id', 'user_details', 'platform_display', 'masked_device_token',
            'last_active', 'registered_at',
            'created_at', 'updated_at'
        ]
        extra_kwargs = {
            'device_token': {'write_only': True}
        }
    
    def get_user_details(self, obj):
        """Get simplified user details"""
        if obj.user:
            return {
                'id': str(obj.user.id),
                'username': obj.user.username,
                'email': obj.user.email,
                'full_name': obj.user.get_full_name() or obj.user.username
            }
        return None
    
    def get_masked_device_token(self, obj):
        """Get masked device token for display"""
        if obj.device_token and len(obj.device_token) > 10:
            return f"{obj.device_token[:6]}...{obj.device_token[-4:]}"
        return "***"
    
    def validate_platform(self, value):
        """Validate platform"""
        valid_platforms = [choice[0] for choice in PushDevice.PLATFORMS]
        if value not in valid_platforms:
            raise serializers.ValidationError(
                f'Invalid platform. Must be one of: {", ".join(valid_platforms)}'
            )
        return value
    
    def validate_device_token(self, value):
        """Validate device token"""
        if not value or len(value) < 10:
            raise serializers.ValidationError('Device token is too short')
        
        # Check for duplicate device tokens (optional)
        if PushDevice.objects.filter(device_token=value).exclude(id=self.instance.id if self.instance else None).exists():
            raise serializers.ValidationError('Device token already registered')
        
        return value


class MarkNotificationReadSerializer(serializers.Serializer):
    """Serializer for marking notifications as read"""
    notification_ids = serializers.ListField(
        child=serializers.UUIDField(),
        required=True,
        min_length=1,
        max_length=100
    )
    read = serializers.BooleanField(default=True)
    
    def validate_notification_ids(self, value):
        """Validate notification IDs belong to current user"""
        request = self.context.get('request')
        user = request.user if request else None
        
        if not user:
            raise serializers.ValidationError('User not found')
        
        # Check that notifications exist and belong to user
        notifications = Notification.objects.filter(
            id__in=value,
            user=user,
            is_archived=False,
            is_dismissed=False
        ).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())
        )
        
        if notifications.count() != len(value):
            raise serializers.ValidationError(
                'One or more notifications not found, do not belong to you, or are not active'
            )
        
        return value


class ArchiveNotificationSerializer(serializers.Serializer):
    """Serializer for archiving notifications"""
    notification_ids = serializers.ListField(
        child=serializers.UUIDField(),
        required=True,
        min_length=1,
        max_length=100
    )
    archive = serializers.BooleanField(default=True)
    
    def validate_notification_ids(self, value):
        """Validate notification IDs belong to current user"""
        request = self.context.get('request')
        user = request.user if request else None
        
        if not user:
            raise serializers.ValidationError('User not found')
        
        # Check that notifications exist and belong to user
        notifications = Notification.objects.filter(
            id__in=value,
            user=user,
            is_dismissed=False
        ).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())
        )
        
        if notifications.count() != len(value):
            raise serializers.ValidationError(
                'One or more notifications not found, do not belong to you, or are dismissed/expired'
            )
        
        return value


class DismissNotificationSerializer(serializers.Serializer):
    """Serializer for dismissing notifications"""
    notification_ids = serializers.ListField(
        child=serializers.UUIDField(),
        required=True,
        min_length=1,
        max_length=100
    )
    dismiss = serializers.BooleanField(default=True)
    
    def validate_notification_ids(self, value):
        """Validate notification IDs belong to current user"""
        request = self.context.get('request')
        user = request.user if request else None
        
        if not user:
            raise serializers.ValidationError('User not found')
        
        # Check that notifications exist and belong to user
        notifications = Notification.objects.filter(
            id__in=value,
            user=user,
            is_archived=False
        ).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())
        )
        
        if notifications.count() != len(value):
            raise serializers.ValidationError(
                'One or more notifications not found, do not belong to you, or are archived/expired'
            )
        
        return value


class NotificationBulkCreateSerializer(serializers.Serializer):
    """Serializer for bulk notification creation"""
    notifications = serializers.ListField(
        child=serializers.DictField(),
        required=True,
        min_length=1,
        max_length=1000
    )
    
    def validate_notifications(self, value):
        """Validate bulk notification data"""
        validated_notifications = []
        
        for idx, notification_data in enumerate(value):
            # Validate each notification
            serializer = NotificationCreateSerializer(
                data=notification_data,
                context=self.context
            )
            
            if not serializer.is_valid():
                raise serializers.ValidationError({
                    f'notification_{idx}': serializer.errors
                })
            
            validated_notifications.append(serializer.validated_data)
        
        return validated_notifications


class NotificationFilterSerializer(serializers.Serializer):
    """Serializer for filtering notifications"""
    notification_type = serializers.ChoiceField(
        choices=Notification.NOTIFICATION_TYPES,
        required=False
    )
    priority = serializers.ChoiceField(
        choices=Notification.PRIORITY_CHOICES,
        required=False
    )
    is_read = serializers.BooleanField(required=False)
    is_archived = serializers.BooleanField(required=False)
    is_dismissed = serializers.BooleanField(required=False)
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    related_object_type = serializers.CharField(required=False)
    search = serializers.CharField(required=False, max_length=100)
    active_only = serializers.BooleanField(default=False)
    
    # Pagination
    page = serializers.IntegerField(min_value=1, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=100, default=20)
    order_by = serializers.ChoiceField(
        choices=[
            'created_at', '-created_at',
            'priority', '-priority',
            'scheduled_for', '-scheduled_for',
            'is_read', '-is_read'
        ],
        default='-created_at'
    )


class NotificationStatsSerializer(serializers.Serializer):
    """Serializer for notification statistics"""
    total = serializers.IntegerField()
    unread = serializers.IntegerField()
    archived = serializers.IntegerField()
    dismissed = serializers.IntegerField()
    by_type = serializers.DictField()
    by_priority = serializers.DictField()
    last_7_days = serializers.ListField()


# Export all serializers
__all__ = [
    'NotificationSerializer',
    'NotificationCreateSerializer',
    'NotificationTemplateSerializer',
    'NotificationPreferenceSerializer',
    'NotificationDeliveryLogSerializer',
    'NotificationQueueSerializer',
    'NotificationAnalyticsSerializer',
    'PushDeviceSerializer',
    'MarkNotificationReadSerializer',
    'ArchiveNotificationSerializer',
    'DismissNotificationSerializer',
    'NotificationBulkCreateSerializer',
    'NotificationFilterSerializer',
    'NotificationStatsSerializer'
]