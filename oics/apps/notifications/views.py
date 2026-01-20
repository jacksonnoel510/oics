"""
Notification Views for OICS
"""
from django.http import Http404
from rest_framework import viewsets, status, generics, permissions, filters
from rest_framework.decorators import action
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend
from django.utils import timezone
from django.db.models import Q, Count
import logging

from oics.apps.core.task import send_bulk_notifications

from .models import (
    Notification, 
    NotificationTemplate,
    NotificationPreference,
    NotificationDeliveryLog,
    NotificationQueue,
    NotificationAnalytics,
    PushDevice
)
from .serializers import (
    NotificationSerializer,
    NotificationTemplateSerializer,
    NotificationPreferenceSerializer,
    NotificationDeliveryLogSerializer,
    NotificationQueueSerializer,
    NotificationAnalyticsSerializer,
    PushDeviceSerializer,
    MarkNotificationReadSerializer,
    ArchiveNotificationSerializer
)
from oics.apps.core.permissions import IsOwnerOrAdmin, IsAdminUser
from oics.apps.core.utils import CacheManager

logger = logging.getLogger(__name__)


class NotificationViewSet(viewsets.ModelViewSet):
    """
    ViewSet for managing user notifications
    """
    serializer_class = NotificationSerializer
    permission_classes = [permissions.IsAuthenticated]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['notification_type', 'priority', 'is_read', 'is_archived']
    search_fields = ['title', 'message']
    ordering_fields = ['created_at', 'priority', 'is_read']
    ordering = ['-priority', '-created_at']

    def get_queryset(self):
        """Return notifications for the current user"""
        return Notification.objects.filter(
            user=self.request.user,
            is_archived=False
        ).select_related('user')

    def perform_create(self, serializer):
        """Create notification with current user"""
        serializer.save(user=self.request.user)

    @action(detail=True, methods=['post'])
    def mark_read(self, request, pk=None):
        """Mark notification as read"""
        notification = self.get_object()
        
        # Check permission
        if notification.user != request.user and not request.user.is_admin_user:
            return Response(
                {'error': 'You do not have permission to modify this notification'},
                status=status.HTTP_403_FORBIDDEN
            )
        
        notification.mark_as_read()
        
        # Invalidate notification cache
        CacheManager.invalidate_user_cache(request.user.id)
        
        return Response({
            'success': True,
            'message': 'Notification marked as read',
            'notification_id': str(notification.id)
        })

    @action(detail=True, methods=['post'])
    def mark_unread(self, request, pk=None):
        """Mark notification as unread"""
        notification = self.get_object()
        
        # Check permission
        if notification.user != request.user and not request.user.is_admin_user:
            return Response(
                {'error': 'You do not have permission to modify this notification'},
                status=status.HTTP_403_FORBIDDEN
            )
        
        notification.mark_as_unread()
        
        return Response({
            'success': True,
            'message': 'Notification marked as unread',
            'notification_id': str(notification.id)
        })

    @action(detail=True, methods=['post'])
    def archive(self, request, pk=None):
        """Archive notification"""
        notification = self.get_object()
        
        # Check permission
        if notification.user != request.user and not request.user.is_admin_user:
            return Response(
                {'error': 'You do not have permission to modify this notification'},
                status=status.HTTP_403_FORBIDDEN
            )
        
        notification.archive()
        
        return Response({
            'success': True,
            'message': 'Notification archived',
            'notification_id': str(notification.id)
        })

    @action(detail=True, methods=['post'])
    def unarchive(self, request, pk=None):
        """Unarchive notification"""
        notification = self.get_object()
        
        # Check permission
        if notification.user != request.user and not request.user.is_admin_user:
            return Response(
                {'error': 'You do not have permission to modify this notification'},
                status=status.HTTP_403_FORBIDDEN
            )
        
        notification.unarchive()
        
        return Response({
            'success': True,
            'message': 'Notification unarchived',
            'notification_id': str(notification.id)
        })

    @action(detail=False, methods=['get'])
    def unread_count(self, request):
        """Get count of unread notifications"""
        count = self.get_queryset().filter(is_read=False).count()
        
        return Response({
            'count': count,
            'user_id': str(request.user.id)
        })

    @action(detail=False, methods=['post'])
    def mark_all_read(self, request):
        """Mark all notifications as read"""
        updated_count = self.get_queryset().filter(is_read=False).update(
            is_read=True,
            read_at=timezone.now()
        )
        
        # Invalidate notification cache
        CacheManager.invalidate_user_cache(request.user.id)
        
        return Response({
            'success': True,
            'message': f'{updated_count} notifications marked as read',
            'count': updated_count
        })

    @action(detail=False, methods=['get'])
    def recent(self, request):
        """Get recent notifications (last 7 days)"""
        cutoff_date = timezone.now() - timezone.timedelta(days=7)
        
        notifications = self.get_queryset().filter(
            created_at__gte=cutoff_date
        )[:50]  # Limit to 50
        
        serializer = self.get_serializer(notifications, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def urgent(self, request):
        """Get urgent notifications"""
        notifications = self.get_queryset().filter(
            priority__in=['high', 'urgent'],
            is_read=False
        )
        
        serializer = self.get_serializer(notifications, many=True)
        return Response(serializer.data)


class NotificationTemplateViewSet(viewsets.ModelViewSet):
    """
    ViewSet for managing notification templates
    """
    queryset = NotificationTemplate.objects.filter(is_active=True)
    serializer_class = NotificationTemplateSerializer
    permission_classes = [permissions.IsAuthenticated, IsAdminUser]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['template_type', 'notification_type']
    search_fields = ['name', 'description']

    def perform_create(self, serializer):
        """Create template with creator info"""
        serializer.save(created_by=self.request.user)

    @action(detail=True, methods=['post'])
    def duplicate(self, request, pk=None):
        """Duplicate a notification template"""
        template = self.get_object()
        
        new_template = NotificationTemplate.objects.create(
            name=f"{template.name} (Copy)",
            template_type=template.template_type,
            notification_type=template.notification_type,
            subject=template.subject,
            title=template.title,
            message=template.message,
            html_message=template.html_message,
            variables=template.variables,
            priority=template.priority,
            description=template.description,
            created_by=request.user
        )
        
        serializer = self.get_serializer(new_template)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'])
    def preview(self, request, pk=None):
        """Preview template with sample data"""
        template = self.get_object()
        context = request.data.get('context', {})
        
        rendered_text = template.render(context)
        rendered_html = template.render_html(context)
        
        return Response({
            'text': rendered_text,
            'html': rendered_html,
            'variables_used': list(context.keys()),
            'variables_available': template.variables
        })

    @action(detail=True, methods=['post'])
    def send_test(self, request, pk=None):
        """Send test notification using template"""
      
        
        template = self.get_object()
        test_data = request.data
        
        # Create test notification
        notification_data = {
            'title': template.title,
            'message': template.render(test_data.get('context', {})),
            'notification_type': template.notification_type,
            'priority': template.priority,
            'send_email': test_data.get('send_email', False),
            'action_url': test_data.get('action_url', ''),
            'action_text': test_data.get('action_text', ''),
        }
        
        # Send to current user
        send_notification.delay(str(request.user.id), notification_data)
        
        return Response({
            'success': True,
            'message': 'Test notification sent',
            'recipient': request.user.email
        })


class NotificationPreferenceView(generics.RetrieveUpdateAPIView):
    """
    View for managing notification preferences
    """
    serializer_class = NotificationPreferenceSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        """Get or create notification preferences for user"""
        preferences, created = NotificationPreference.objects.get_or_create(
            user=self.request.user
        )
        return preferences


class NotificationDeliveryLogView(generics.ListAPIView):
    """
    View for viewing notification delivery logs
    """
    serializer_class = NotificationDeliveryLogSerializer
    permission_classes = [permissions.IsAuthenticated, IsAdminUser]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['delivery_method', 'status']
    search_fields = ['recipient', 'notification__title']

    def get_queryset(self):
        """Return delivery logs for the current user's notifications"""
        return NotificationDeliveryLog.objects.filter(
            notification__user=self.request.user
        ).select_related('notification')


class NotificationQueueView(generics.ListAPIView):
    """
    View for viewing queued notifications
    """
    serializer_class = NotificationQueueSerializer
    permission_classes = [permissions.IsAuthenticated, IsAdminUser]
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['status', 'delivery_method']
    ordering_fields = ['priority', 'scheduled_for']
    ordering = ['-priority', 'scheduled_for']

    def get_queryset(self):
        """Return queued notifications"""
        return NotificationQueue.objects.filter(
            notification__user=self.request.user
        ).select_related('notification')


class NotificationAnalyticsView(generics.ListAPIView):
    """
    View for notification analytics
    """
    serializer_class = NotificationAnalyticsSerializer
    permission_classes = [permissions.IsAuthenticated, IsAdminUser]

    def get_queryset(self):
        """Return analytics data"""
        # Get date range from query params
        start_date = self.request.query_params.get('start_date')
        end_date = self.request.query_params.get('end_date')
        
        queryset = NotificationAnalytics.objects.all()
        
        if start_date:
            queryset = queryset.filter(date__gte=start_date)
        if end_date:
            queryset = queryset.filter(date__lte=end_date)
        
        return queryset.order_by('-date')

    def list(self, request, *args, **kwargs):
        """Custom list to include summary statistics"""
        queryset = self.get_queryset()
        
        # Get analytics data
        analytics_data = self.get_serializer(queryset, many=True).data
        
        # Calculate summary
        summary = self.calculate_summary(queryset)
        
        return Response({
            'analytics': analytics_data,
            'summary': summary,
            'period': {
                'start_date': request.query_params.get('start_date'),
                'end_date': request.query_params.get('end_date')
            }
        })

    def calculate_summary(self, queryset):
        """Calculate summary statistics"""
        total_notifications = sum(item.total_notifications for item in queryset)
        emails_sent = sum(item.emails_sent for item in queryset)
        emails_opened = sum(item.emails_opened for item in queryset)
        notifications_read = sum(item.notifications_read for item in queryset)
        
        email_open_rate = (emails_opened / emails_sent * 100) if emails_sent > 0 else 0
        notification_read_rate = (notifications_read / total_notifications * 100) if total_notifications > 0 else 0
        
        return {
            'total_notifications': total_notifications,
            'emails_sent': emails_sent,
            'emails_opened': emails_opened,
            'notifications_read': notifications_read,
            'email_open_rate': round(email_open_rate, 2),
            'notification_read_rate': round(notification_read_rate, 2),
            'period_days': queryset.count()
        }


class PushDeviceViewSet(viewsets.ModelViewSet):
    """
    ViewSet for managing push notification devices
    """
    serializer_class = PushDeviceSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        """Return push devices for current user"""
        return PushDevice.objects.filter(
            user=self.request.user,
            is_active=True
        )

    def perform_create(self, serializer):
        """Create push device with current user"""
        serializer.save(user=self.request.user)

    @action(detail=True, methods=['post'])
    def deactivate(self, request, pk=None):
        """Deactivate push device"""
        device = self.get_object()
        
        if device.user != request.user:
            return Response(
                {'error': 'You do not have permission to modify this device'},
                status=status.HTTP_403_FORBIDDEN
            )
        
        device.is_active = False
        device.save()
        
        return Response({
            'success': True,
            'message': 'Device deactivated',
            'device_id': device.device_id
        })

    @action(detail=False, methods=['post'])
    def register(self, request):
        """Register a new push device"""
        device_id = request.data.get('device_id')
        device_token = request.data.get('device_token')
        device_type = request.data.get('device_type')
        
        if not all([device_id, device_token, device_type]):
            return Response(
                {'error': 'Missing required fields: device_id, device_token, device_type'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Check if device already exists
        device, created = PushDevice.objects.update_or_create(
            device_id=device_id,
            user=request.user,
            defaults={
                'device_token': device_token,
                'device_type': device_type,
                'device_name': request.data.get('device_name', ''),
                'app_version': request.data.get('app_version', ''),
                'os_version': request.data.get('os_version', ''),
                'language': request.data.get('language', 'en'),
                'timezone': request.data.get('timezone', ''),
                'is_active': True
            }
        )
        
        serializer = self.get_serializer(device)
        
        return Response({
            'success': True,
            'created': created,
            'device': serializer.data
        })

    @action(detail=False, methods=['post'])
    def unregister(self, request):
        """Unregister a push device"""
        device_id = request.data.get('device_id')
        
        if not device_id:
            return Response(
                {'error': 'device_id is required'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            device = PushDevice.objects.get(
                device_id=device_id,
                user=request.user
            )
            device.is_active = False
            device.save()
            
            return Response({
                'success': True,
                'message': 'Device unregistered'
            })
            
        except PushDevice.DoesNotExist:
            return Response({
                'success': False,
                'error': 'Device not found'
            }, status=status.HTTP_404_NOT_FOUND)


class MarkNotificationReadView(generics.UpdateAPIView):
    """
    View for marking a notification as read
    """
    serializer_class = MarkNotificationReadSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        """Get notification by ID"""
        notification_id = self.kwargs.get('message_id')
        
        try:
            notification = Notification.objects.get(
                id=notification_id,
                user=self.request.user
            )
            return notification
        except Notification.DoesNotExist:
            raise Http404

    def update(self, request, *args, **kwargs):
        """Mark notification as read"""
        notification = self.get_object()
        notification.mark_as_read()
        
        return Response({
            'success': True,
            'message': 'Notification marked as read',
            'notification_id': str(notification.id)
        })


class ArchiveNotificationView(generics.UpdateAPIView):
    """
    View for archiving a notification
    """
    serializer_class = ArchiveNotificationSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        """Get notification by ID"""
        notification_id = self.kwargs.get('pk')
        
        try:
            notification = Notification.objects.get(
                id=notification_id,
                user=self.request.user
            )
            return notification
        except Notification.DoesNotExist:
            raise Http404

    def update(self, request, *args, **kwargs):
        """Archive notification"""
        notification = self.get_object()
        notification.archive()
        
        return Response({
            'success': True,
            'message': 'Notification archived',
            'notification_id': str(notification.id)
        })


class MarkAllNotificationsReadView(generics.CreateAPIView):
    """
    View for marking all notifications as read
    """
    permission_classes = [permissions.IsAuthenticated]

    def create(self, request, *args, **kwargs):
        """Mark all unread notifications as read"""
        updated_count = Notification.objects.filter(
            user=request.user,
            is_read=False,
            is_archived=False
        ).update(
            is_read=True,
            read_at=timezone.now()
        )
        
        # Invalidate notification cache
        CacheManager.invalidate_user_cache(request.user.id)
        
        return Response({
            'success': True,
            'message': f'{updated_count} notifications marked as read',
            'count': updated_count
        })


class SendNotificationView(generics.CreateAPIView):
    """
    View for manually sending notifications
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminUser]

    def create(self, request, *args, **kwargs):
        """Send notification to users"""

        
        user_ids = request.data.get('user_ids', [])
        notification_data = request.data.get('notification', {})
        
        if not user_ids or not notification_data.get('title'):
            return Response(
                {'error': 'user_ids and notification.title are required'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Send notifications
        send_bulk_notifications.delay(user_ids, notification_data)
        
        return Response({
            'success': True,
            'message': f'Notification sent to {len(user_ids)} users',
            'notification': notification_data.get('title')
        })