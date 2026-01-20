
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils.translation import gettext_lazy as _
from django.core.validators import RegexValidator
from oics.apps.core.models import BaseModel
from django.contrib.auth.models import AbstractUser, Group, Permission
from django.utils import timezone
class User(AbstractUser, BaseModel):
    USER_TYPE_CHOICES = (
        ('admin', 'Administrator'),
        ('teacher', 'Teacher'),
        ('student', 'Student'),
        ('parent', 'Parent'),
        ('assistant', 'Teaching Assistant'),
    )
    
    GENDER_CHOICES = (
        ('male', 'Male'),
        ('female', 'Female'),
        ('other', 'Other'),
        ('prefer_not_to_say', 'Prefer not to say'),
    )
    
    user_type = models.CharField(
        max_length=20, 
        choices=USER_TYPE_CHOICES, 
        default='student'
    )
    profile_picture = models.ImageField(
        upload_to='profile_pics/%Y/%m/%d/', 
        null=True, 
        blank=True
    )
    groups = models.ManyToManyField(
    Group,
    verbose_name='groups',
    blank=True,
    help_text='The groups this user belongs to.',
    related_name='custom_user_set',  # Add this
    related_query_name='user',
)
    user_permissions = models.ManyToManyField(
        Permission,
        verbose_name='user permissions',
        blank=True,
        help_text='Specific permissions for this user.',
        related_name='custom_user_set',  
        related_query_name='user',
    )
    
    # Contact Information
    phone_regex = RegexValidator(
        regex=r'^\+?1?\d{9,15}$',
        message="Phone number must be entered in the format: '+999999999'. Up to 15 digits allowed."
    )
    phone_number = models.CharField(
        validators=[phone_regex], 
        max_length=17, 
        blank=True
    )
    secondary_email = models.EmailField(blank=True)
    
    # Personal Information
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(
        max_length=20, 
        choices=GENDER_CHOICES, 
        blank=True
    )
    address = models.TextField(blank=True)
    bio = models.TextField(blank=True)
    
    # Academic Information
    student_id = models.CharField(max_length=50, blank=True, unique=True, null=True)
    department = models.CharField(max_length=100, blank=True)
    year_of_study = models.IntegerField(null=True, blank=True)
    
    # Teacher Information
    teacher_id = models.CharField(max_length=50, blank=True, unique=True, null=True)
    qualification = models.CharField(max_length=200, blank=True)
    specialization = models.CharField(max_length=200, blank=True)
    
    # Status & Verification
    email_verified = models.BooleanField(default=False)
    phone_verified = models.BooleanField(default=False)
    is_verified = models.BooleanField(default=False)
    verification_token = models.CharField(max_length=100, blank=True)
    
    # Device & Session Information
    last_device_login = models.GenericIPAddressField(null=True, blank=True)
    last_login_device = models.CharField(max_length=200, blank=True)
    current_session_key = models.CharField(max_length=40, blank=True)
    
    # Settings & Preferences
    settings = models.JSONField(default=dict, blank=True)
    preferences = models.JSONField(default=dict, blank=True)
    
    # Statistics
    total_login_count = models.IntegerField(default=0)
    last_activity = models.DateTimeField(null=True, blank=True)
    
    # Emergency Contact
    emergency_contact_name = models.CharField(max_length=100, blank=True)
    emergency_contact_phone = models.CharField(max_length=17, blank=True)
    emergency_contact_relation = models.CharField(max_length=50, blank=True)
    
    class Meta:
        verbose_name = _('User')
        verbose_name_plural = _('Users')
        indexes = [
            models.Index(fields=['user_type']),
            models.Index(fields=['email']),
            models.Index(fields=['username']),
            models.Index(fields=['student_id']),
            models.Index(fields=['teacher_id']),
            models.Index(fields=['is_active']),
        ]
        ordering = ['-date_joined']
    
    def __str__(self):
        return f"{self.get_full_name()} ({self.get_user_type_display()})"
    
    @property
    def is_teacher(self):
        return self.user_type == 'teacher'
    
    @property
    def is_student(self):
        return self.user_type == 'student'
    
    @property
    def is_admin_user(self):
        return self.user_type == 'admin' or self.is_superuser
    
    @property
    def display_name(self):
        if self.get_full_name():
            return self.get_full_name()
        return self.username
    
    def get_initials(self):
        """Get user initials for avatar"""
        name_parts = self.get_full_name().split()
        if len(name_parts) >= 2:
            return f"{name_parts[0][0]}{name_parts[-1][0]}".upper()
        elif self.get_full_name():
            return self.get_full_name()[:2].upper()
        else:
            return self.username[:2].upper()
    
    def update_last_activity(self):
        """Update user's last activity timestamp"""
        
        self.last_activity = timezone.now()
        self.save(update_fields=['last_activity'])
    
    def generate_verification_token(self):
        """Generate email verification token"""
        import secrets
        self.verification_token = secrets.token_urlsafe(32)
        self.save()
        return self.verification_token
    
    def save(self, *args, **kwargs):
        # Auto-generate student/teacher IDs
        if not self.username and self.email:
            self.username = self.email
            
        if self.is_student and not self.student_id:
            # Generate student ID: STU-YYYY-XXXXX
            
            year = timezone.now().year
            last_student = User.objects.filter(
                user_type='student'
            ).order_by('-student_id').first()
            
            if last_student and last_student.student_id:
                last_num = int(last_student.student_id.split('-')[-1])
                new_num = last_num + 1
            else:
                new_num = 1
                
            self.student_id = f"STU-{year}-{new_num:05d}"
            
        elif self.is_teacher and not self.teacher_id:
            # Generate teacher ID: TEA-YYYY-XXXX
            
            year = timezone.now().year
            last_teacher = User.objects.filter(
                user_type='teacher'
            ).order_by('-teacher_id').first()
            
            if last_teacher and last_teacher.teacher_id:
                last_num = int(last_teacher.teacher_id.split('-')[-1])
                new_num = last_num + 1
            else:
                new_num = 1
                
            self.teacher_id = f"TEA-{year}-{new_num:04d}"
        
        super().save(*args, **kwargs)

class UserSession(BaseModel):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='sessions')
    session_key = models.CharField(max_length=40, db_index=True)
    ip_address = models.GenericIPAddressField()
    user_agent = models.TextField()
    device_type = models.CharField(max_length=50, blank=True)  # mobile, desktop, tablet
    browser = models.CharField(max_length=100, blank=True)
    os = models.CharField(max_length=100, blank=True)
    login_time = models.DateTimeField()
    logout_time = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    duration = models.IntegerField(null=True, blank=True)  # in seconds
    
    class Meta:
        verbose_name = _('User Session')
        verbose_name_plural = _('User Sessions')
        indexes = [
            models.Index(fields=['user', 'login_time']),
            models.Index(fields=['session_key']),
            models.Index(fields=['ip_address']),
        ]
    
    def save(self, *args, **kwargs):
        if self.logout_time and self.login_time:
            self.duration = (self.logout_time - self.login_time).seconds
        super().save(*args, **kwargs)

class UserNotificationSettings(BaseModel):
    """User notification preferences"""
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='notification_settings')
    
    # Email notifications
    email_lecture_updates = models.BooleanField(default=True)
    email_quiz_results = models.BooleanField(default=True)
    email_announcements = models.BooleanField(default=True)
    email_assignment_deadlines = models.BooleanField(default=True)
    
    # Push notifications
    push_lecture_updates = models.BooleanField(default=True)
    push_quiz_notifications = models.BooleanField(default=True)
    push_chat_messages = models.BooleanField(default=True)
    push_system_alerts = models.BooleanField(default=True)
    
    # In-app notifications
    inapp_lecture_updates = models.BooleanField(default=True)
    inapp_quiz_results = models.BooleanField(default=True)
    inapp_announcements = models.BooleanField(default=True)
    
    # Quiet hours
    quiet_hours_start = models.TimeField(null=True, blank=True)
    quiet_hours_end = models.TimeField(null=True, blank=True)
    quiet_hours_enabled = models.BooleanField(default=False)
    
    class Meta:
        verbose_name = _('User Notification Settings')
        verbose_name_plural = _('User Notification Settings')
    
    def __str__(self):
        return f"Notification settings for {self.user}"