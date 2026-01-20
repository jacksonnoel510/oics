from rest_framework import serializers
from django.contrib.auth import authenticate
from django.utils.translation import gettext_lazy as _
from .models import User, UserNotificationSettings
import re

class UserSerializer(serializers.ModelSerializer):
    """Serializer for User model"""
    initials = serializers.SerializerMethodField()
    user_type_display = serializers.CharField(source='get_user_type_display', read_only=True)
    
    class Meta:
        model = User
        fields = [
            'id', 'username', 'email', 'first_name', 'last_name',
            'user_type', 'user_type_display', 'profile_picture',
            'phone_number', 'date_of_birth', 'gender', 'address', 'bio',
            'student_id', 'teacher_id', 'department', 'year_of_study',
            'qualification', 'specialization', 'initials',
            'is_verified', 'last_login', 'date_joined',
            'settings', 'preferences',
        ]
        read_only_fields = ['id', 'date_joined', 'last_login']
        extra_kwargs = {
            'password': {'write_only': True},
            'email': {'required': True},
        }
    
    def get_initials(self, obj):
        return obj.get_initials()
    
    def validate_email(self, value):
        """Validate email uniqueness"""
        if User.objects.filter(email=value).exists():
            raise serializers.ValidationError(_("A user with this email already exists."))
        return value
    
    def validate_phone_number(self, value):
        """Validate phone number format"""
        if value:
            pattern = re.compile(r'^\+?1?\d{9,15}$')
            if not pattern.match(value):
                raise serializers.ValidationError(_("Invalid phone number format."))
        return value
    
    def create(self, validated_data):
        """Create a new user with encrypted password"""
        password = validated_data.pop('password', None)
        user = User(**validated_data)
        
        if password:
            user.set_password(password)
        
        user.save()
        return user
    
    def update(self, instance, validated_data):
        """Update user, handling password separately"""
        password = validated_data.pop('password', None)
        
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        
        if password:
            instance.set_password(password)
        
        instance.save()
        return instance

class UserRegistrationSerializer(serializers.ModelSerializer):
    """Serializer for user registration"""
    password = serializers.CharField(
        write_only=True,
        required=True,
        style={'input_type': 'password'},
        min_length=8,
        error_messages={
            'min_length': _('Password must be at least 8 characters long.')
        }
    )
    password_confirm = serializers.CharField(
        write_only=True,
        required=True,
        style={'input_type': 'password'}
    )
    
    class Meta:
        model = User
        fields = [
            'username', 'email', 'password', 'password_confirm',
            'first_name', 'last_name', 'user_type',
            'phone_number', 'date_of_birth', 'gender'
        ]
    
    def validate(self, data):
        """Validate registration data"""
        # Check password confirmation
        if data['password'] != data['password_confirm']:
            raise serializers.ValidationError({
                'password_confirm': _('Passwords do not match.')
            })
        
        # Check username uniqueness
        if User.objects.filter(username=data['username']).exists():
            raise serializers.ValidationError({
                'username': _('A user with this username already exists.')
            })
        
        # Check email uniqueness
        if User.objects.filter(email=data['email']).exists():
            raise serializers.ValidationError({
                'email': _('A user with this email already exists.')
            })
        
        return data
    
    def create(self, validated_data):
        """Create new user account"""
        validated_data.pop('password_confirm')
        password = validated_data.pop('password')
        
        user = User(**validated_data)
        user.set_password(password)
        user.is_active = True
        
        # Generate verification token
        user.generate_verification_token()
        
        user.save()
        return user

class LoginSerializer(serializers.Serializer):
    """Serializer for user login"""
    username = serializers.CharField(required=True)
    password = serializers.CharField(
        required=True,
        style={'input_type': 'password'},
        write_only=True
    )
    device_info = serializers.JSONField(required=False)
    
    def validate(self, data):
        username = data.get('username')
        password = data.get('password')
        
        # Authenticate user
        user = authenticate(username=username, password=password)
        
        if not user:
            raise serializers.ValidationError(_('Invalid username or password.'))
        
        if not user.is_active:
            raise serializers.ValidationError(_('User account is disabled.'))
        
        data['user'] = user
        return data

class PasswordChangeSerializer(serializers.Serializer):
    """Serializer for password change"""
    old_password = serializers.CharField(required=True, write_only=True)
    new_password = serializers.CharField(
        required=True,
        write_only=True,
        min_length=8
    )
    new_password_confirm = serializers.CharField(
        required=True,
        write_only=True
    )
    
    def validate(self, data):
        # Check new passwords match
        if data['new_password'] != data['new_password_confirm']:
            raise serializers.ValidationError({
                'new_password_confirm': _('New passwords do not match.')
            })
        
        # Check old password is correct
        user = self.context['request'].user
        if not user.check_password(data['old_password']):
            raise serializers.ValidationError({
                'old_password': _('Old password is incorrect.')
            })
        
        return data

class ProfilePictureSerializer(serializers.ModelSerializer):
    """Serializer for profile picture upload"""
    class Meta:
        model = User
        fields = ['profile_picture']
    
    def validate_profile_picture(self, value):
        """Validate profile picture"""
        # Check file size (max 5MB)
        max_size = 5 * 1024 * 1024  # 5MB
        if value.size > max_size:
            raise serializers.ValidationError(
                _('Profile picture must be less than 5MB.')
            )
        
        # Check file type
        allowed_types = ['image/jpeg', 'image/png', 'image/gif', 'image/webp']
        if value.content_type not in allowed_types:
            raise serializers.ValidationError(
                _('Only JPEG, PNG, GIF, and WebP images are allowed.')
            )
        
        return value

class UserNotificationSettingsSerializer(serializers.ModelSerializer):
    """Serializer for user notification settings"""
    class Meta:
        model = UserNotificationSettings
        fields = '__all__'
        read_only_fields = ['user']