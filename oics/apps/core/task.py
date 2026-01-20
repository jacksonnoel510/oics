"""
Celery tasks for OICS background processing
"""
import os
import json
import subprocess
import shutil
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Dict, Any, Optional
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet
from celery import shared_task
from django.conf import settings
from django.utils import timezone
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q, Count, Avg, Sum
from django.core.cache import cache
import psutil

from oics.apps.analytics.models import Report
from oics.apps.media.services import  MediaProcessor
from oics.apps.core.utils import OICSUtils, CacheManager

logger = logging.getLogger(__name__)


# ==================== MEDIA PROCESSING TASKS ====================

@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def process_uploaded_media(self, file_path: str, media_file_id: str, lecture_id: Optional[str] = None):
    """
    Background task for media processing
    
    Args:
        file_path: Path to uploaded media file
        media_file_id: ID of MediaFile object
        lecture_id: Optional lecture ID if associated with lecture
    """
    try:
        from apps.media.models import MediaFile, MediaTranscodingJob, Thumbnail
        from apps.classroom.models import Lecture
        
        # Get media file
        media_file = MediaFile.objects.get(id=media_file_id)
        
        # Update processing status
        media_file.processing_status = 'processing'
        media_file.save(update_fields=['processing_status'])
        
        # Get file information
        file_info = MediaProcessor.get_file_info(file_path)
        
        if not file_info:
            raise ValueError(f"Could not get file info for {file_path}")
        
        # Update media file with file info
        media_file.file_size = file_info.get('size', 0)
        media_file.mime_type = file_info.get('mime_type', 'application/octet-stream')
        media_file.dimensions = file_info.get('dimensions', {})
        
        # Set duration for audio/video
        if file_info.get('mime_type', '').startswith(('video/', 'audio/')):
            media_file.duration = file_info.get('duration', 0)
        
        # Update metadata
        if not media_file.metadata:
            media_file.metadata = {}
        
        media_file.metadata.update({
            'file_info': file_info,
            'processing_time': timezone.now().isoformat(),
            'processing_task_id': self.request.id,
        })
        
        # Generate thumbnails for visual media
        if file_info.get('mime_type', '').startswith(('image/', 'video/')):
            # Generate multiple thumbnail sizes
            thumbnail_sizes = [
                ('low', (64, 64)),
                ('medium', (128, 128)),
                ('high', (256, 256)),
                ('original', (512, 512)),
            ]
            
            for quality, size in thumbnail_sizes:
                thumbnail_name = f"{media_file.id}_{quality}.jpg"
                thumbnail_path = Path(settings.MEDIA_ROOT) / 'thumbnails' / thumbnail_name
                
                # For videos, capture frame at 10% duration
                time_offset = 0
                if file_info.get('mime_type', '').startswith('video/'):
                    time_offset = int(file_info.get('duration', 0) * 0.1)
                
                success = MediaProcessor.generate_thumbnail(
                    file_path,
                    thumbnail_path,
                    size=size,
                    quality=85,
                    time_offset=time_offset
                )
                
                if success:
                    # Save thumbnail to database
                    thumbnail, created = Thumbnail.objects.update_or_create(
                        media_file=media_file,
                        quality=quality,
                        defaults={
                            'image': f'thumbnails/{thumbnail_name}',
                            'width': size[0],
                            'height': size[0],  # Square thumbnails
                            'time_offset': time_offset,
                            'is_default': quality == 'medium',
                        }
                    )
        
        # Update processing status
        media_file.is_processed = True
        media_file.processing_status = 'completed'
        media_file.save()
        
        # If associated with lecture, update lecture metadata
        if lecture_id:
            try:
                lecture = Lecture.objects.get(id=lecture_id)
                if not lecture.metadata:
                    lecture.metadata = {}
                
                lecture.metadata.update({
                    'media_processed': True,
                    'media_file_id': str(media_file.id),
                    'processing_time': timezone.now().isoformat(),
                })
                
                # Set file size and duration
                lecture.file_size = media_file.file_size
                if media_file.duration:
                    lecture.duration = media_file.duration // 60  # Convert to minutes
                
                lecture.save()
                
                logger.info(f"Updated lecture {lecture_id} with processed media")
                
            except Lecture.DoesNotExist:
                logger.warning(f"Lecture {lecture_id} not found for media processing")
        
        # Create transcoding jobs for video files
        if file_info.get('mime_type', '').startswith('video/') and file_info.get('codec') != 'h264':
            # Create transcoding job to H.264 for better compatibility
            transcoding_job = MediaTranscodingJob.objects.create(
                media_file=media_file,
                source_format=file_info.get('extension', ''),
                target_format='mp4',
                quality='medium',
                status='queued'
            )
            
            # Start transcoding in background
            transcode_video.delay(transcoding_job.id)
        
        logger.info(f"Successfully processed media file {media_file_id}")
        
        return {
            'success': True,
            'media_file_id': str(media_file.id),
            'file_info': file_info,
        }
        
    except Exception as e:
        logger.error(f"Error processing media file {media_file_id}: {str(e)}", exc_info=True)
        
        # Update processing status to failed
        try:
            media_file = MediaFile.objects.get(id=media_file_id)
            media_file.processing_status = 'failed'
            media_file.processing_log = f"Error: {str(e)}"
            media_file.save(update_fields=['processing_status', 'processing_log'])
        except:
            pass
        
        # Retry the task
        raise self.retry(exc=e)


@shared_task(bind=True, max_retries=3, default_retry_delay=120)
def transcode_video(self, job_id: str):
    """
    Transcode video to different format/quality
    """
    try:
        from apps.media.models import MediaTranscodingJob, MediaFile
        
        job = MediaTranscodingJob.objects.get(id=job_id)
        media_file = job.media_file
        
        # Update job status
        job.status = 'processing'
        job.start_time = timezone.now()
        job.save()
        
        # Prepare output path
        output_filename = f"{media_file.id}_{job.quality}_{job.target_format}.{job.target_format}"
        output_dir = Path(settings.MEDIA_ROOT) / 'transcoded'
        output_dir.mkdir(exist_ok=True)
        output_path = output_dir / output_filename
        
        # Transcode video
        success = MediaProcessor.transcode_video(
            media_file.file.path,
            output_path,
            quality=job.quality,
            format=job.target_format
        )
        
        if success:
            # Create new media file for transcoded version
            transcoded_file = MediaFile.objects.create(
                name=f"{media_file.name} ({job.quality})",
                original_filename=output_filename,
                file=f"transcoded/{output_filename}",
                category=media_file.category,
                mime_type=f"video/{job.target_format}",
                file_size=output_path.stat().st_size,
                uploaded_by=media_file.uploaded_by,
                description=f"Transcoded version: {job.quality} quality",
                is_public=media_file.is_public,
                parent=media_file,
                version=media_file.version + 1,
            )
            
            # Update job
            job.status = 'completed'
            job.progress = 100
            job.end_time = timezone.now()
            job.output_file = transcoded_file
            job.save()
            
            # Process the transcoded file
            process_uploaded_media.delay(
                str(output_path),
                str(transcoded_file.id)
            )
            
            logger.info(f"Successfully transcoded video job {job_id}")
            
            return {
                'success': True,
                'job_id': str(job.id),
                'output_file_id': str(transcoded_file.id),
            }
        else:
            raise ValueError("Transcoding failed")
            
    except Exception as e:
        logger.error(f"Error transcoding video job {job_id}: {str(e)}", exc_info=True)
        
        # Update job status
        try:
            job = MediaTranscodingJob.objects.get(id=job_id)
            job.status = 'failed'
            job.end_time = timezone.now()
            job.log = f"Error: {str(e)}"
            job.save()
        except:
            pass
        
        raise self.retry(exc=e)


@shared_task
def cleanup_temp_files(days_old: int = 1):
    """
    Clean up temporary files older than specified days
    
    Args:
        days_old: Delete files older than this many days
    """
    try:
        temp_dirs = [
            Path(settings.MEDIA_ROOT) / 'chunks',
            Path(settings.MEDIA_ROOT) / 'temp',
            Path(settings.BASE_DIR) / 'tmp',
        ]
        
        deleted_files = 0
        deleted_size = 0
        
        for temp_dir in temp_dirs:
            if temp_dir.exists():
                cutoff_time = timezone.now() - timedelta(days=days_old)
                
                for item in temp_dir.rglob('*'):
                    if item.is_file():
                        # Check file age
                        stat = item.stat()
                        file_time = datetime.fromtimestamp(stat.st_mtime)
                        file_time = timezone.make_aware(file_time)
                        
                        if file_time < cutoff_time:
                            # Delete old file
                            deleted_size += stat.st_size
                            item.unlink()
                            deleted_files += 1
                    
                    elif item.is_dir():
                        # Try to remove empty directories
                        try:
                            if not any(item.iterdir()):
                                item.rmdir()
                        except:
                            pass
        
        logger.info(f"Cleaned up {deleted_files} temp files ({OICSUtils.format_file_size(deleted_size)})")
        
        return {
            'success': True,
            'deleted_files': deleted_files,
            'deleted_size': deleted_size,
        }
        
    except Exception as e:
        logger.error(f"Error cleaning up temp files: {str(e)}")
        return {'success': False, 'error': str(e)}


# ==================== NOTIFICATION TASKS ====================

@shared_task(bind=True, max_retries=3, default_retry_delay=30)
def send_bulk_notifications(self, user_ids: List[str], notification_data: Dict[str, Any]):
    """
    Send notifications to multiple users
    
    Args:
        user_ids: List of user IDs to send notifications to
        notification_data: Notification content and settings
    """
    try:
        from apps.users.models import User
        from apps.notifications.models import (
            Notification, 
            NotificationDeliveryLog,
            NotificationPreference
        )
        
        # Get users
        users = User.objects.filter(id__in=user_ids, is_active=True)
        
        notifications = []
        delivery_logs = []
        
        for user in users:
            # Check user notification preferences
            try:
                preferences = user.notification_preferences
                
                # Check if user wants this type of notification
                notification_type = notification_data.get('type', 'info')
                if not preferences.can_send_notification(notification_type):
                    continue
                
                # Check quiet hours
                if preferences.in_quiet_hours and notification_data.get('priority') != 'urgent':
                    # Schedule for later
                    schedule_notification.delay(
                        str(user.id),
                        notification_data,
                        timezone.now() + timedelta(hours=2)
                    )
                    continue
                    
            except NotificationPreference.DoesNotExist:
                # Use default preferences
                pass
            
            # Create notification
            notification = Notification(
                user=user,
                title=notification_data['title'],
                message=notification_data['message'],
                notification_type=notification_data.get('type', 'info'),
                priority=notification_data.get('priority', 'normal'),
                action_url=notification_data.get('action_url', ''),
                action_text=notification_data.get('action_text', ''),
                icon=notification_data.get('icon', ''),
                color=notification_data.get('color', ''),
                related_object_type=notification_data.get('related_object_type', ''),
                related_object_id=notification_data.get('related_object_id', ''),
                data=notification_data.get('data', {}),
                expires_at=notification_data.get('expires_at'),
            )
            notifications.append(notification)
        
        # Bulk create notifications
        if notifications:
            created_notifications = Notification.objects.bulk_create(notifications)
            
            # Create delivery logs
            for notification in created_notifications:
                # In-app delivery
                delivery_log = NotificationDeliveryLog(
                    notification=notification,
                    delivery_method='in_app',
                    status='queued',
                    recipient=str(notification.user.id)
                )
                delivery_logs.append(delivery_log)
                
                # Email delivery if enabled
                if notification_data.get('send_email', False) and notification.user.email:
                    email_log = NotificationDeliveryLog(
                        notification=notification,
                        delivery_method='email',
                        status='queued',
                        recipient=notification.user.email
                    )
                    delivery_logs.append(email_log)
            
            NotificationDeliveryLog.objects.bulk_create(delivery_logs)
            
            # Process delivery logs
            for log in delivery_logs:
                process_notification_delivery.delay(str(log.id))
            
            # Send WebSocket notifications for online users
            for notification in created_notifications:
                send_ws_notification.delay(str(notification.user.id), {
                    'id': str(notification.id),
                    'title': notification.title,
                    'message': notification.message,
                    'type': notification.notification_type,
                    'priority': notification.priority,
                    'timestamp': notification.created_at.isoformat(),
                })
        
        logger.info(f"Sent {len(notifications)} notifications to {len(users)} users")
        
        return {
            'success': True,
            'notifications_sent': len(notifications),
            'users_count': len(users),
        }
        
    except Exception as e:
        logger.error(f"Error sending bulk notifications: {str(e)}", exc_info=True)
        raise self.retry(exc=e)


@shared_task(bind=True, max_retries=3, default_retry_delay=30)
def send_notification(self, notification_id: str):
    """
    Send a single notification with all delivery methods
    """
    try:
        from apps.notifications.models import Notification, NotificationDeliveryLog
        
        notification = Notification.objects.get(id=notification_id)
        
        # Create delivery logs for all methods
        delivery_methods = ['in_app']
        
        # Add email if user has email
        if notification.user.email:
            delivery_methods.append('email')
        
        # Add push if user has push devices
        if notification.user.push_devices.filter(is_active=True).exists():
            delivery_methods.append('push')
        
        delivery_logs = []
        for method in delivery_methods:
            recipient = ''
            if method == 'email':
                recipient = notification.user.email
            elif method == 'push':
                recipient = 'push_device'
            else:
                recipient = str(notification.user.id)
            
            log = NotificationDeliveryLog(
                notification=notification,
                delivery_method=method,
                status='queued',
                recipient=recipient
            )
            delivery_logs.append(log)
        
        NotificationDeliveryLog.objects.bulk_create(delivery_logs)
        
        # Process each delivery
        for log in delivery_logs:
            process_notification_delivery.delay(str(log.id))
        
        return {'success': True, 'delivery_logs': len(delivery_logs)}
        
    except Exception as e:
        logger.error(f"Error sending notification {notification_id}: {str(e)}")
        raise self.retry(exc=e)


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def process_notification_delivery(self, delivery_log_id: str):
    """
    Process a single notification delivery
    """
    try:
        from apps.notifications.models import NotificationDeliveryLog
        
        delivery_log = NotificationDeliveryLog.objects.get(id=delivery_log_id)
        
        # Mark as sending
        delivery_log.status = 'sending'
        delivery_log.save()
        
        if delivery_log.delivery_method == 'email':
            success = send_notification_email(delivery_log)
        elif delivery_log.delivery_method == 'push':
            success = send_notification_push(delivery_log)
        elif delivery_log.delivery_method == 'in_app':
            success = True  # Already delivered via WebSocket
            delivery_log.status = 'delivered'
            delivery_log.delivered_at = timezone.now()
            delivery_log.save()
        else:
            success = False
        
        if success and delivery_log.delivery_method != 'in_app':
            delivery_log.status = 'delivered'
            delivery_log.delivered_at = timezone.now()
            delivery_log.save()
        
        return {'success': success, 'method': delivery_log.delivery_method}
        
    except Exception as e:
        logger.error(f"Error processing delivery {delivery_log_id}: {str(e)}")
        
        # Update delivery log with error
        try:
            delivery_log = NotificationDeliveryLog.objects.get(id=delivery_log_id)
            delivery_log.status = 'failed'
            delivery_log.error_message = str(e)
            delivery_log.save()
        except:
            pass
        
        raise self.retry(exc=e)


def send_notification_email(delivery_log):
    """Send notification via email"""
    try:
        notification = delivery_log.notification
        
        # Use Django's email system
        send_mail(
            subject=notification.title,
            message=notification.message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[delivery_log.recipient],
            fail_silently=False,
            html_message=generate_notification_html(notification)
        )
        
        return True
    except Exception as e:
        logger.error(f"Error sending email notification: {str(e)}")
        return False


def send_notification_push(delivery_log):
    """Send notification via push"""
    try:
        from apps.notifications.models import PushDevice
        
        notification = delivery_log.notification
        user = notification.user
        
        # Get user's active push devices
        devices = user.push_devices.filter(is_active=True)
        
        for device in devices:
            # This is a simplified example
            # In production, you would use Firebase Cloud Messaging or Apple Push Notification Service
            logger.info(f"Sending push to device {device.device_id} for user {user.id}")
            
            # Simulate push delivery
            # TODO: Integrate with actual push notification service
        
        return True
    except Exception as e:
        logger.error(f"Error sending push notification: {str(e)}")
        return False


def generate_notification_html(notification):
    """Generate HTML email template for notification"""
    html_template = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <style>
            body {{ font-family: Arial, sans-serif; line-height: 1.6; }}
            .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
            .header {{ background-color: #4f46e5; color: white; padding: 20px; text-align: center; }}
            .content {{ padding: 20px; background-color: #f9fafb; }}
            .footer {{ padding: 20px; text-align: center; color: #6b7280; font-size: 12px; }}
            .btn {{ display: inline-block; padding: 10px 20px; background-color: #4f46e5; color: white; text-decoration: none; border-radius: 5px; }}
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <h1>OICS Notification</h1>
            </div>
            <div class="content">
                <h2>{notification.title}</h2>
                <p>{notification.message}</p>
                {f'<p><a href="{notification.action_url}" class="btn">{notification.action_text or "View Details"}</a></p>' if notification.action_url else ''}
            </div>
            <div class="footer">
                <p>This is an automated message from OICS (Offline Interactive Classroom System).</p>
                <p>© {timezone.now().year} OICS. All rights reserved.</p>
            </div>
        </div>
    </body>
    </html>
    """
    return html_template


@shared_task
def schedule_notification(user_id: str, notification_data: Dict[str, Any], scheduled_time: datetime):
    """
    Schedule a notification for later delivery
    """
    from apps.notifications.models import NotificationQueue
    
    queue_entry = NotificationQueue.objects.create(
        notification_id=notification_data.get('id'),
        delivery_method=notification_data.get('method', 'in_app'),
        scheduled_for=scheduled_time,
        priority=notification_data.get('priority', 0)
    )
    
    logger.info(f"Scheduled notification for user {user_id} at {scheduled_time}")
    
    return {'success': True, 'queue_id': str(queue_entry.id)}


@shared_task
def process_notification_queue():
    """
    Process queued notifications that are due
    """
    try:
        from apps.notifications.models import NotificationQueue
        
        now = timezone.now()
        queued_items = NotificationQueue.objects.filter(
            status='queued',
            scheduled_for__lte=now
        ).order_by('-priority', 'scheduled_for')[:100]  # Process 100 at a time
        
        processed_count = 0
        
        for item in queued_items:
            item.mark_as_processing(str(timezone.now()))
            
            try:
                if item.notification:
                    send_notification.delay(str(item.notification.id))
                    item.mark_as_completed()
                else:
                    item.status = 'cancelled'
                    item.save()
                
                processed_count += 1
                
            except Exception as e:
                logger.error(f"Error processing queue item {item.id}: {str(e)}")
                item.mark_as_failed()
        
        logger.info(f"Processed {processed_count} queued notifications")
        
        return {'success': True, 'processed': processed_count}
        
    except Exception as e:
        logger.error(f"Error processing notification queue: {str(e)}")
        return {'success': False, 'error': str(e)}


@shared_task
def send_ws_notification(user_id: str, notification_data: Dict[str, Any]):
    """
    Send WebSocket notification to specific user
    """
    try:
        from apps.realtime.consumers import send_user_notification
        
        # This would use Django Channels to send WebSocket message
        # For now, we'll just log it
        logger.info(f"WebSocket notification for user {user_id}: {notification_data.get('title')}")
        
        # In production, you would use something like:
        # from channels.layers import get_channel_layer
        # from asgiref.sync import async_to_sync
        # channel_layer = get_channel_layer()
        # async_to_sync(channel_layer.group_send)(
        #     f'user_{user_id}',
        #     {
        #         'type': 'notification',
        #         'data': notification_data
        #     }
        # )
        
        return {'success': True}
        
    except Exception as e:
        logger.error(f"Error sending WebSocket notification: {str(e)}")
        return {'success': False, 'error': str(e)}


# ==================== BACKUP & MAINTENANCE TASKS ====================

@shared_task
def backup_database():
    """
    Automated database backup
    """
    try:
        timestamp = timezone.now().strftime('%Y%m%d_%H%M%S')
        backup_dir = Path(settings.BASE_DIR) / 'backups'
        backup_dir.mkdir(parents=True, exist_ok=True)
        
        backup_file = backup_dir / f'db_backup_{timestamp}.sql'
        
        # Get database config
        db_config = settings.DATABASES['default']
        
        # Build pg_dump command
        cmd = [
            'pg_dump',
            '-h', db_config.get('HOST', 'localhost'),
            '-p', str(db_config.get('PORT', '5432')),
            '-U', db_config.get('USER', 'postgres'),
            '-d', db_config.get('NAME', 'oics_db'),
            '-F', 'c',  # Custom format (compressed)
            '-f', str(backup_file)
        ]
        
        # Set password in environment
        env = os.environ.copy()
        env['PGPASSWORD'] = db_config.get('PASSWORD', '')
        
        # Run backup
        result = subprocess.run(
            cmd,
            env=env,
            capture_output=True,
            text=True,
            timeout=300  # 5 minute timeout
        )
        
        if result.returncode != 0:
            raise subprocess.CalledProcessError(
                result.returncode,
                cmd,
                output=result.stdout,
                stderr=result.stderr
            )
        
        # Compress backup
        compressed_file = backup_dir / f'db_backup_{timestamp}.sql.gz'
        with open(backup_file, 'rb') as f_in:
            import gzip
            with gzip.open(compressed_file, 'wb') as f_out:
                shutil.copyfileobj(f_in, f_out)
        
        # Remove uncompressed file
        backup_file.unlink()
        
        # Clean up old backups (keep last 7 days)
        cleanup_old_backups(backup_dir, days_to_keep=7)
        
        # Backup media files (metadata only)
        backup_media_metadata(backup_dir / f'media_metadata_{timestamp}.json')
        
        logger.info(f"Database backup created: {compressed_file}")
        
        # Send backup notification to admins
        backup_size = compressed_file.stat().st_size
        admin_ids = get_admin_user_ids()
        
        if admin_ids:
            send_bulk_notifications.delay(
                admin_ids,
                {
                    'title': 'Database Backup Completed',
                    'message': f'Backup created: {OICSUtils.format_file_size(backup_size)}',
                    'type': 'system',
                    'priority': 'low',
                }
            )
        
        return {
            'success': True,
            'backup_file': str(compressed_file),
            'size': backup_size,
            'size_display': OICSUtils.format_file_size(backup_size),
        }
        
    except subprocess.TimeoutExpired:
        logger.error("Database backup timed out after 5 minutes")
        return {'success': False, 'error': 'Backup timed out'}
    except Exception as e:
        logger.error(f"Error creating database backup: {str(e)}", exc_info=True)
        return {'success': False, 'error': str(e)}


def cleanup_old_backups(backup_dir: Path, days_to_keep: int = 7):
    """Clean up old backup files"""
    try:
        cutoff_date = timezone.now() - timedelta(days=days_to_keep)
        
        deleted_files = 0
        deleted_size = 0
        
        for backup_file in backup_dir.glob('db_backup_*.sql.gz'):
            # Parse date from filename
            try:
                date_str = backup_file.stem.replace('db_backup_', '').replace('.sql', '')
                file_date = datetime.strptime(date_str[:8], '%Y%m%d')
                file_date = timezone.make_aware(file_date)
                
                if file_date < cutoff_date:
                    deleted_size += backup_file.stat().st_size
                    backup_file.unlink()
                    deleted_files += 1
            except:
                continue
        
        if deleted_files > 0:
            logger.info(f"Cleaned up {deleted_files} old backup files ({OICSUtils.format_file_size(deleted_size)})")
        
        return deleted_files
    except Exception as e:
        logger.error(f"Error cleaning up old backups: {str(e)}")
        return 0


def backup_media_metadata(output_file: Path):
    """Backup media file metadata (not the actual files)"""
    try:
        from apps.media.models import MediaFile
        
        media_files = MediaFile.objects.filter(is_active=True).values(
            'id', 'name', 'original_filename', 'category', 'file_size',
            'uploaded_by_id', 'created_at', 'updated_at'
        )
        
        metadata = {
            'backup_time': timezone.now().isoformat(),
            'total_files': len(media_files),
            'total_size': sum(mf['file_size'] for mf in media_files),
            'files': list(media_files)
        }
        
        with open(output_file, 'w') as f:
            json.dump(metadata, f, indent=2, default=str)
        
        return True
    except Exception as e:
        logger.error(f"Error backing up media metadata: {str(e)}")
        return False


def get_admin_user_ids():
    """Get IDs of admin users for notifications"""
    try:
        from apps.users.models import User
        return list(User.objects.filter(
            user_type='admin',
            is_active=True
        ).values_list('id', flat=True))
    except:
        return []


@shared_task
def restore_database(backup_file: str):
    """
    Restore database from backup
    WARNING: This will overwrite the current database
    """
    try:
        backup_path = Path(backup_file)
        if not backup_path.exists():
            raise FileNotFoundError(f"Backup file not found: {backup_file}")
        
        db_config = settings.DATABASES['default']
        
        # Stop background workers temporarily
        # This would depend on your deployment setup
        
        # Drop and recreate database (dangerous!)
        # In production, you might want to restore to a temporary database first
        
        # For safety, this task is not implemented fully
        # You should handle database restoration manually or with extreme caution
        
        logger.warning(f"Database restore requested for {backup_file}. Not implemented for safety.")
        
        return {
            'success': False,
            'error': 'Database restore not implemented for safety reasons',
            'warning': 'Manual restoration required'
        }
        
    except Exception as e:
        logger.error(f"Error restoring database: {str(e)}")
        return {'success': False, 'error': str(e)}


@shared_task
def cleanup_expired_notifications():
    """Clean up expired notifications"""
    try:
        from apps.notifications.models import Notification
        
        expired_count = Notification.objects.filter(
            expires_at__lt=timezone.now(),
            is_archived=False
        ).update(is_archived=True)
        
        logger.info(f"Cleaned up {expired_count} expired notifications")
        
        return {'success': True, 'cleaned_count': expired_count}
    except Exception as e:
        logger.error(f"Error cleaning up expired notifications: {str(e)}")
        return {'success': False, 'error': str(e)}


@shared_task
def cleanup_old_activity_logs(days_to_keep: int = 90):
    """Clean up old activity logs"""
    try:
        from apps.core.models import ActivityLog
        
        cutoff_date = timezone.now() - timedelta(days=days_to_keep)
        
        deleted_count, _ = ActivityLog.objects.filter(
            created_at__lt=cutoff_date
        ).delete()
        
        logger.info(f"Cleaned up {deleted_count} old activity logs (older than {days_to_keep} days)")
        
        return {'success': True, 'deleted_count': deleted_count}
    except Exception as e:
        logger.error(f"Error cleaning up activity logs: {str(e)}")
        return {'success': False, 'error': str(e)}


# ==================== ANALYTICS & REPORTING TASKS ====================

@shared_task
def generate_daily_analytics(date_str: str = None):
    """
    Generate daily analytics for all classrooms
    """
    try:
        from apps.analytics.models import (
            ClassroomAnalytics, 
            SystemAnalytics,
            StudentAnalytics
        )
        from apps.classroom.models import Classroom
        from apps.users.models import User
        
        # Use specified date or yesterday
        if date_str:
            date = datetime.strptime(date_str, '%Y-%m-%d').date()
        else:
            date = (timezone.now() - timedelta(days=1)).date()
        
        # Generate system analytics
        system_analytics, created = SystemAnalytics.objects.get_or_create(date=date)
        system_analytics.update_user_stats()
        system_analytics.update_classroom_stats()
        
        # Generate classroom analytics
        classrooms = Classroom.objects.filter(is_active=True)
        
        for classroom in classrooms:
            analytics, created = ClassroomAnalytics.objects.get_or_create(
                classroom=classroom,
                date=date
            )
            
            analytics.update_attendance()
            analytics.update_engagement()
            
            # Generate student analytics for this classroom
            students = classroom.students.filter(is_active=True)
            
            for student in students:
                student_analytics, created = StudentAnalytics.objects.get_or_create(
                    student=student,
                    classroom=classroom,
                    date=date
                )
                
                student_analytics.update_attendance()
                student_analytics.update_performance()
        
        logger.info(f"Generated daily analytics for {date}")
        
        return {
            'success': True,
            'date': date.isoformat(),
            'classrooms_processed': classrooms.count(),
        }
        
    except Exception as e:
        logger.error(f"Error generating daily analytics: {str(e)}", exc_info=True)
        return {'success': False, 'error': str(e)}


@shared_task
def generate_weekly_report(start_date_str: str = None):
    """
    Generate weekly analytics report
    """
    try:
        from apps.analytics.models import Report
        
        if start_date_str:
            start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
        else:
            # Last Monday
            today = timezone.now().date()
            start_date = today - timedelta(days=today.weekday())
        
        end_date = start_date + timedelta(days=6)
        
        # Create report
        report = Report.objects.create(
            name=f"Weekly Analytics Report - Week of {start_date}",
            report_type='system',
            format='pdf',
            start_date=start_date,
            end_date=end_date,
            status='pending',
            filters={
                'period': 'weekly',
                'start_date': start_date.isoformat(),
                'end_date': end_date.isoformat(),
            }
        )
        
        # Generate report in background
        generate_report_task.delay(str(report.id))
        
        logger.info(f"Created weekly report for {start_date} to {end_date}")
        
        return {
            'success': True,
            'report_id': str(report.id),
            'start_date': start_date.isoformat(),
            'end_date': end_date.isoformat(),
        }
        
    except Exception as e:
        logger.error(f"Error generating weekly report: {str(e)}")
        return {'success': False, 'error': str(e)}


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def generate_report_task(self, report_id: str):
    """
    Generate report file
    """
    try:

        
        report = Report.objects.get(id=report_id)
        
        # Update status
        report.status = 'processing'
        report.save()
        
        # Create PDF document
        filename = f"report_{report.id}_{timezone.now().strftime('%Y%m%d_%H%M%S')}.pdf"
        filepath = Path(settings.MEDIA_ROOT) / 'reports' / filename
        filepath.parent.mkdir(parents=True, exist_ok=True)
        
        doc = SimpleDocTemplate(str(filepath), pagesize=letter)
        story = []
        styles = getSampleStyleSheet()
        
        # Add title
        story.append(Paragraph(report.name, styles['Title']))
        story.append(Spacer(1, 12))
        
        # Add report details
        story.append(Paragraph(f"Period: {report.start_date} to {report.end_date}", styles['Normal']))
        story.append(Paragraph(f"Generated: {timezone.now().strftime('%Y-%m-%d %H:%M:%S')}", styles['Normal']))
        story.append(Spacer(1, 24))
        
        # Generate report content based on type
        if report.report_type == 'attendance':
            data = generate_attendance_report_data(report)
        elif report.report_type == 'performance':
            data = generate_performance_report_data(report)
        elif report.report_type == 'system':
            data = generate_system_report_data(report)
        else:
            data = [['No data available for this report type']]
        
        # Create table
        table = Table(data)
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 14),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
            ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
            ('GRID', (0, 0), (-1, -1), 1, colors.black)
        ]))
        
        story.append(table)
        
        # Build PDF
        doc.build(story)
        
        # Update report
        report.file = f'reports/{filename}'
        report.status = 'completed'
        report.save()
        
        logger.info(f"Generated report {report_id}: {filepath}")
        
        # Send notification to report creator
        if report.generated_by:
            send_notification.delay(str(report.generated_by.id), {
                'title': 'Report Generated',
                'message': f'Your report "{report.name}" has been generated.',
                'type': 'system',
                'action_url': f'/api/v1/analytics/reports/{report.id}/download/',
                'action_text': 'Download Report',
            })
        
        return {'success': True, 'report_id': str(report.id), 'filepath': str(filepath)}
        
    except Exception as e:
        logger.error(f"Error generating report {report_id}: {str(e)}", exc_info=True)
        
        # Update report status
        try:
            report = Report.objects.get(id=report_id)
            report.status = 'failed'
            report.save()
        except:
            pass
        
        raise self.retry(exc=e)


def generate_attendance_report_data(report):
    """Generate attendance report data"""
    from apps.classroom.models import Attendance
    from django.db.models import Count, Q
    
    data = [
        ['Date', 'Classroom', 'Total Students', 'Present', 'Absent', 'Attendance Rate']
    ]
    
    attendances = Attendance.objects.filter(
        date__range=[report.start_date, report.end_date]
    ).values('date', 'classroom__name').annotate(
        total=Count('id'),
        present=Count('id', filter=Q(status='present')),
        absent=Count('id', filter=Q(status='absent'))
    )
    
    for att in attendances:
        rate = (att['present'] / att['total'] * 100) if att['total'] > 0 else 0
        data.append([
            att['date'].strftime('%Y-%m-%d'),
            att['classroom__name'],
            att['total'],
            att['present'],
            att['absent'],
            f"{rate:.1f}%"
        ])
    
    return data


def generate_performance_report_data(report):
    """Generate performance report data"""
    from apps.classroom.models import QuizAttempt, AssignmentSubmission
    from django.db.models import Avg
    
    data = [
        ['Assessment', 'Type', 'Total Attempts', 'Average Score', 'Pass Rate']
    ]
    
    # Quiz performance
    quizzes = QuizAttempt.objects.filter(
        created_at__date__range=[report.start_date, report.end_date],
        status='graded'
    ).values('quiz__title').annotate(
        total=Count('id'),
        avg_score=Avg('percentage'),
        pass_count=Count('id', filter=Q(percentage__gte=60))
    )
    
    for quiz in quizzes:
        pass_rate = (quiz['pass_count'] / quiz['total'] * 100) if quiz['total'] > 0 else 0
        data.append([
            quiz['quiz__title'],
            'Quiz',
            quiz['total'],
            f"{quiz['avg_score'] or 0:.1f}%",
            f"{pass_rate:.1f}%"
        ])
    
    # Assignment performance
    assignments = AssignmentSubmission.objects.filter(
        created_at__date__range=[report.start_date, report.end_date],
        status='graded'
    ).values('assignment__title').annotate(
        total=Count('id'),
        avg_score=Avg('grade_percentage'),
        pass_count=Count('id', filter=Q(grade_percentage__gte=60))
    )
    
    for assignment in assignments:
        pass_rate = (assignment['pass_count'] / assignment['total'] * 100) if assignment['total'] > 0 else 0
        data.append([
            assignment['assignment__title'],
            'Assignment',
            assignment['total'],
            f"{assignment['avg_score'] or 0:.1f}%",
            f"{pass_rate:.1f}%"
        ])
    
    return data


def generate_system_report_data(report):
    """Generate system report data"""
    from apps.users.models import User
    from apps.classroom.models import Classroom
    from apps.media.models import MediaFile
    
    data = [
        ['Metric', 'Value', 'Change']
    ]
    
    # User statistics
    total_users = User.objects.filter(is_active=True).count()
    new_users = User.objects.filter(
        date_joined__date__range=[report.start_date, report.end_date]
    ).count()
    
    # Classroom statistics
    total_classrooms = Classroom.objects.filter(is_active=True).count()
    
    # Media statistics
    total_media = MediaFile.objects.filter(is_active=True).count()
    media_size = MediaFile.objects.filter(is_active=True).aggregate(
        total_size=Sum('file_size')
    )['total_size'] or 0
    
    data.append(['Total Users', total_users, ''])
    data.append(['New Users', new_users, ''])
    data.append(['Total Classrooms', total_classrooms, ''])
    data.append(['Media Files', total_media, ''])
    data.append(['Storage Used', OICSUtils.format_file_size(media_size), ''])
    
    return data


# ==================== SYSTEM MONITORING TASKS ====================

@shared_task
def monitor_system_health():
    """
    Monitor system health and send alerts if needed
    """
    try:
        health_checks = []
        
        # Check disk space
        disk_usage = psutil.disk_usage('/')
        if disk_usage.percent > 90:
            health_checks.append({
                'status': 'critical',
                'check': 'disk_space',
                'message': f"Disk space is {disk_usage.percent}% full",
                'value': disk_usage.percent
            })
        elif disk_usage.percent > 80:
            health_checks.append({
                'status': 'warning',
                'check': 'disk_space',
                'message': f"Disk space is {disk_usage.percent}% full",
                'value': disk_usage.percent
            })
        
        # Check memory usage
        memory_usage = psutil.virtual_memory()
        if memory_usage.percent > 90:
            health_checks.append({
                'status': 'critical',
                'check': 'memory',
                'message': f"Memory usage is {memory_usage.percent}%",
                'value': memory_usage.percent
            })
        
        # Check CPU usage
        cpu_usage = psutil.cpu_percent(interval=1)
        if cpu_usage > 90:
            health_checks.append({
                'status': 'warning',
                'check': 'cpu',
                'message': f"CPU usage is {cpu_usage}%",
                'value': cpu_usage
            })
        
        # Check database connections
        try:
            from django.db import connection
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                health_checks.append({
                    'status': 'healthy',
                    'check': 'database',
                    'message': 'Database connection OK',
                    'value': 100
                })
        except Exception as e:
            health_checks.append({
                'status': 'critical',
                'check': 'database',
                'message': f"Database connection failed: {str(e)}",
                'value': 0
            })
        
        # Check Redis
        try:
            import redis
            r = redis.Redis(
                host=settings.REDIS_HOST,
                port=settings.REDIS_PORT,
                socket_connect_timeout=1
            )
            r.ping()
            health_checks.append({
                'status': 'healthy',
                'check': 'redis',
                'message': 'Redis connection OK',
                'value': 100
            })
        except Exception as e:
            health_checks.append({
                'status': 'critical',
                'check': 'redis',
                'message': f"Redis connection failed: {str(e)}",
                'value': 0
            })
        
        # Send alerts for critical issues
        critical_issues = [h for h in health_checks if h['status'] == 'critical']
        
        if critical_issues and settings.ADMINS:
            admin_emails = [admin[1] for admin in settings.ADMINS]
            
            # Send email alert
            subject = f"OICS System Alert: {len(critical_issues)} Critical Issue(s)"
            message = "Critical System Issues:\n\n"
            for issue in critical_issues:
                message += f"- {issue['check']}: {issue['message']}\n"
            
            send_mail(
                subject=subject,
                message=message,
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=admin_emails,
                fail_silently=True
            )
        
        # Cache health check results
        cache_key = 'system_health_check'
        cache.set(cache_key, {
            'timestamp': timezone.now().isoformat(),
            'checks': health_checks,
            'overall_status': 'healthy' if not critical_issues else 'critical'
        }, timeout=300)
        
        logger.info(f"System health check completed: {len(health_checks)} checks, {len(critical_issues)} critical")
        
        return {
            'success': True,
            'timestamp': timezone.now().isoformat(),
            'checks': health_checks,
            'critical_count': len(critical_issues),
        }
        
    except Exception as e:
        logger.error(f"Error monitoring system health: {str(e)}", exc_info=True)
        return {'success': False, 'error': str(e)}


@shared_task
def cleanup_old_sessions():
    """
    Clean up old user sessions
    """
    try:
        from django.contrib.sessions.models import Session
        from django.utils import timezone
        
        # Delete sessions older than 7 days
        cutoff = timezone.now() - timedelta(days=7)
        deleted_count, _ = Session.objects.filter(
            expire_date__lt=cutoff
        ).delete()
        
        logger.info(f"Cleaned up {deleted_count} old sessions")
        
        return {'success': True, 'deleted_count': deleted_count}
    except Exception as e:
        logger.error(f"Error cleaning up old sessions: {str(e)}")
        return {'success': False, 'error': str(e)}


@shared_task
def update_storage_usage():
    """
    Update storage usage statistics for all users
    """
    try:
        from apps.media.models import MediaStorageUsage
        from apps.users.models import User
        from django.utils import timezone
        
        now = timezone.now()
        users = User.objects.filter(is_active=True)
        
        updated_count = 0
        
        for user in users:
            usage, created = MediaStorageUsage.objects.get_or_create(
                user=user,
                period_year=now.year,
                period_month=now.month,
                defaults={
                    'storage_limit': 10737418240  # 10GB default
                }
            )
            
            usage.update_usage()
            updated_count += 1
        
        logger.info(f"Updated storage usage for {updated_count} users")
        
        return {'success': True, 'updated_count': updated_count}
    except Exception as e:
        logger.error(f"Error updating storage usage: {str(e)}")
        return {'success': False, 'error': str(e)}


# ==================== SCHEDULED TASKS ====================

@shared_task
def run_scheduled_tasks():
    """
    Run all scheduled maintenance tasks
    """
    tasks = [
        ('cleanup_temp_files', cleanup_temp_files.s()),
        ('cleanup_expired_notifications', cleanup_expired_notifications.s()),
        ('cleanup_old_activity_logs', cleanup_old_activity_logs.s()),
        ('cleanup_old_sessions', cleanup_old_sessions.s()),
        ('monitor_system_health', monitor_system_health.s()),
        ('update_storage_usage', update_storage_usage.s()),
        ('process_notification_queue', process_notification_queue.s()),
    ]
    
    results = {}
    
    for task_name, task in tasks:
        try:
            result = task.apply()
            results[task_name] = {'success': True, 'result': result.id}
        except Exception as e:
            results[task_name] = {'success': False, 'error': str(e)}
    
    logger.info(f"Ran scheduled tasks: {len(tasks)} tasks")
    
    return {'success': True, 'tasks': results}


@shared_task
def run_daily_tasks():
    """
    Run daily scheduled tasks
    """
    tasks = [
        ('backup_database', backup_database.s()),
        ('generate_daily_analytics', generate_daily_analytics.s()),
    ]
    
    results = {}
    
    for task_name, task in tasks:
        try:
            result = task.apply()
            results[task_name] = {'success': True, 'result': result.id}
        except Exception as e:
            results[task_name] = {'success': False, 'error': str(e)}
    
    logger.info(f"Ran daily tasks: {len(tasks)} tasks")
    
    return {'success': True, 'tasks': results}


@shared_task
def run_weekly_tasks():
    """
    Run weekly scheduled tasks
    """
    tasks = [
        ('generate_weekly_report', generate_weekly_report.s()),
    ]
    
    results = {}
    
    for task_name, task in tasks:
        try:
            result = task.apply()
            results[task_name] = {'success': True, 'result': result.id}
        except Exception as e:
            results[task_name] = {'success': False, 'error': str(e)}
    
    logger.info(f"Ran weekly tasks: {len(tasks)} tasks")
    
    return {'success': True, 'tasks': results}