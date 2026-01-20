from rest_framework import viewsets, status, generics, permissions
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView
from django.contrib.auth import login, logout
from django.utils import timezone
from django.core.cache import cache
import logging
from oics.apps.classroom.models import Classroom
from .models import User, UserSession, UserNotificationSettings
from .serializers import (
    UserSerializer, UserRegistrationSerializer, LoginSerializer,
    PasswordChangeSerializer, ProfilePictureSerializer,
    UserNotificationSettingsSerializer
)
from oics.apps.core.permissions import IsAdminUser, IsOwnerOrAdmin
from oics.apps.core.utils import CacheManager
from django.contrib.auth import logout
from django.contrib.sessions.models import Session
logger = logging.getLogger(__name__)

class UserViewSet(viewsets.ModelViewSet):
    """ViewSet for User model"""
    queryset = User.objects.filter(is_active=True)
    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated]
    
    def get_permissions(self):
        """Instantiate and return the list of permissions for this view"""
        if self.action in ['create', 'destroy']:
            permission_classes = [IsAdminUser]
        elif self.action in ['update', 'partial_update']:
            permission_classes = [IsOwnerOrAdmin]
        else:
            permission_classes = [permissions.IsAuthenticated]
        return [permission() for permission in permission_classes]
    
    def get_queryset(self):
        """Filter queryset based on user role"""
        user = self.request.user
        if user.is_admin_user:
            return User.objects.filter(is_active=True)
        elif user.is_teacher:
            # Teachers can see students in their classrooms

            classroom_ids = Classroom.objects.filter(teacher=user).values_list('id', flat=True)
            student_ids = Classroom.objects.filter(
                id__in=classroom_ids
            ).values_list('students', flat=True)
            return User.objects.filter(
                id__in=student_ids,
                is_active=True
            )
        else:
            # Students can only see themselves
            return User.objects.filter(id=user.id, is_active=True)
    
    @action(detail=False, methods=['get'])
    def me(self, request):
        """Get current user profile"""
        serializer = self.get_serializer(request.user)
        return Response(serializer.data)
    
    @action(detail=False, methods=['put'], serializer_class=UserSerializer)
    def update_profile(self, request):
        """Update current user profile"""
        user = request.user
        serializer = self.get_serializer(user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        
        # Invalidate user cache
        CacheManager.invalidate_user_cache(user.id)
        
        return Response(serializer.data)
    
    @action(detail=True, methods=['post'])
    def deactivate(self, request, pk=None):
        """Deactivate user account (soft delete)"""
        user = self.get_object()
        
        # Prevent self-deactivation for admins
        if user == request.user and request.user.is_admin_user:
            return Response(
                {'error': 'Cannot deactivate your own admin account'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        user.is_active = False
        user.save()
        
        # Logout user if they're currently logged in
  
        
        # Delete all user sessions
        Session.objects.filter(
            session_key__in=user.sessions.filter(is_active=True).values_list('session_key', flat=True)
        ).delete()
        
        user.sessions.filter(is_active=True).update(
            is_active=False,
            logout_time=timezone.now()
        )
        
        logger.info(f"User {user.username} deactivated by {request.user.username}")
        
        return Response({'message': 'User deactivated successfully'})
    
    @action(detail=True, methods=['post'])
    def activate(self, request, pk=None):
        """Activate user account"""
        user = self.get_object()
        user.is_active = True
        user.save()
        
        logger.info(f"User {user.username} activated by {request.user.username}")
        
        return Response({'message': 'User activated successfully'})
    
    @action(detail=False, methods=['get'])
    def stats(self, request):
        """Get user statistics"""
        from django.db.models import Count, Q
        from datetime import datetime, timedelta
        
        now = timezone.now()
        last_month = now - timedelta(days=30)
        
        stats = {
            'total_users': User.objects.filter(is_active=True).count(),
            'total_students': User.objects.filter(user_type='student', is_active=True).count(),
            'total_teachers': User.objects.filter(user_type='teacher', is_active=True).count(),
            'new_users_last_month': User.objects.filter(
                date_joined__gte=last_month,
                is_active=True
            ).count(),
            'users_by_type': User.objects.filter(is_active=True).values('user_type').annotate(
                count=Count('id')
            ),
            'active_users_today': User.objects.filter(
                last_login__date=now.date(),
                is_active=True
            ).count(),
        }
        
        return Response(stats)

class RegistrationView(generics.CreateAPIView):
    """User registration view"""
    serializer_class = UserRegistrationSerializer
    permission_classes = [permissions.AllowAny]
    
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        
        # Create notification settings for user
        UserNotificationSettings.objects.create(user=user)
        
        # Generate tokens
        refresh = RefreshToken.for_user(user)
        
        # Track session
        self.track_user_session(user, request)
        
        # Log activity
        logger.info(f"New user registered: {user.username} ({user.user_type})")
        
        return Response({
            'user': UserSerializer(user).data,
            'refresh': str(refresh),
            'access': str(refresh.access_token),
            'message': 'Registration successful'
        }, status=status.HTTP_201_CREATED)
    
    def track_user_session(self, user, request):
        """Track user session"""
        session_key = request.session.session_key
        if not session_key:
            request.session.create()
            session_key = request.session.session_key
        
        UserSession.objects.create(
            user=user,
            session_key=session_key,
            ip_address=self.get_client_ip(request),
            user_agent=request.META.get('HTTP_USER_AGENT', ''),
            device_type=self.get_device_type(request),
            browser=self.get_browser(request),
            os=self.get_os(request),
            login_time=timezone.now(),
            is_active=True
        )
        
        # Update user stats
        user.last_device_login = self.get_client_ip(request)
        user.total_login_count += 1
        user.save(update_fields=['last_device_login', 'total_login_count'])
    
    def get_client_ip(self, request):
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            ip = x_forwarded_for.split(',')[0]
        else:
            ip = request.META.get('REMOTE_ADDR')
        return ip
    
    def get_device_type(self, request):
        user_agent = request.META.get('HTTP_USER_AGENT', '').lower()
        if 'mobile' in user_agent:
            return 'mobile'
        elif 'tablet' in user_agent:
            return 'tablet'
        else:
            return 'desktop'
    
    def get_browser(self, request):
        # Simplified browser detection
        user_agent = request.META.get('HTTP_USER_AGENT', '')
        if 'Chrome' in user_agent:
            return 'Chrome'
        elif 'Firefox' in user_agent:
            return 'Firefox'
        elif 'Safari' in user_agent:
            return 'Safari'
        elif 'Edge' in user_agent:
            return 'Edge'
        else:
            return 'Unknown'
    
    def get_os(self, request):
        # Simplified OS detection
        user_agent = request.META.get('HTTP_USER_AGENT', '')
        if 'Windows' in user_agent:
            return 'Windows'
        elif 'Mac' in user_agent:
            return 'macOS'
        elif 'Linux' in user_agent:
            return 'Linux'
        elif 'Android' in user_agent:
            return 'Android'
        elif 'iOS' in user_agent:
            return 'iOS'
        else:
            return 'Unknown'

class LoginView(APIView):
    """User login view"""
    permission_classes = [permissions.AllowAny]
    serializer_class = LoginSerializer
    
    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        user = serializer.validated_data['user']
        device_info = serializer.validated_data.get('device_info', {})
        
        # Generate tokens
        refresh = RefreshToken.for_user(user)
        print(refresh)
        # Track session
        self.track_user_session(user, request, device_info)
        
        # Login user (for session-based auth if needed)
        login(request, user)
    
        # Update user last activity
        user.update_last_activity()
        
        logger.info(f"User {user.username} logged in from {self.get_client_ip(request)}")
        
        return Response({
            'user': UserSerializer(user).data,
            'refresh': str(refresh),
            'access': str(refresh.access_token),
            'session_id': request.session.session_key,
            'message': 'Login successful'
        })
    
    def track_user_session(self, user, request, device_info):
        """Track user session"""
        session_key = request.session.session_key
        print(session_key)
        if not session_key:
            request.session.create()
            session_key = request.session.session_key
        
        # End previous active sessions if any
        user.sessions.filter(is_active=True).update(
            is_active=False,
            logout_time=timezone.now()
        )
        
        UserSession.objects.create(
            user=user,
            session_key=session_key,
            ip_address=self.get_client_ip(request),
            # user_agent=request.META.get('HTTP_USER_AGENT', ''),
            # device_type=device_info.get('device_type', self.get_device_type(request)),
            # browser=device_info.get('browser', self.get_browser(request)),
            # os=device_info.get('os', self.get_os(request)),
            login_time=timezone.now(),
            is_active=True
        )
        
        # Update user stats
        user.last_device_login = self.get_client_ip(request)
        user.last_login_device = request.META.get('HTTP_USER_AGENT', '')[:200]
        user.total_login_count += 1
        user.save(update_fields=['last_device_login', 'last_login_device', 'total_login_count'])
    
    def get_client_ip(self, request):
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            ip = x_forwarded_for.split(',')[0]
        else:
            ip = request.META.get('REMOTE_ADDR')
        return ip
    
    def get_device_type(self, request):
        user_agent = request.META.get('HTTP_USER_AGENT', '').lower()
        if 'mobile' in user_agent:
            return 'mobile'
        elif 'tablet' in user_agent:
            return 'tablet'
        else:
            return 'desktop'
    
    def get_browser(self, request):
        user_agent = request.META.get('HTTP_USER_AGENT', '')
        if 'Chrome' in user_agent:
            return 'Chrome'
        elif 'Firefox' in user_agent:
            return 'Firefox'
        elif 'Safari' in user_agent:
            return 'Safari'
        elif 'Edge' in user_agent:
            return 'Edge'
        else:
            return 'Unknown'
    
    def get_os(self, request):
        user_agent = request.META.get('HTTP_USER_AGENT', '')
        if 'Windows' in user_agent:
            return 'Windows'
        elif 'Mac' in user_agent:
            return 'macOS'
        elif 'Linux' in user_agent:
            return 'Linux'
        elif 'Android' in user_agent:
            return 'Android'
        elif 'iOS' in user_agent:
            return 'iOS'
        else:
            return 'Unknown'

class LogoutView(APIView):
    """User logout view"""
    permission_classes = [permissions.IsAuthenticated]
    
    def post(self, request):
        # End user session
        session_key = request.session.session_key
        if session_key:
            user_session = UserSession.objects.filter(
                user=request.user,
                session_key=session_key,
                is_active=True
            ).first()
            
            if user_session:
                user_session.is_active = False
                user_session.logout_time = timezone.now()
                user_session.save()
        
        # Logout user
        logout(request)
        
        logger.info(f"User {request.user.username} logged out")
        
        return Response({'message': 'Logout successful'})

class PasswordChangeView(generics.UpdateAPIView):
    """Change user password"""
    serializer_class = PasswordChangeSerializer
    permission_classes = [permissions.IsAuthenticated]
    
    def get_object(self):
        return self.request.user
    
    def update(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        user = self.get_object()
        user.set_password(serializer.validated_data['new_password'])
        user.save()
        
        logger.info(f"User {user.username} changed password")
        
        return Response({'message': 'Password changed successfully'})

class ProfilePictureUploadView(generics.UpdateAPIView):
    """Upload profile picture"""
    serializer_class = ProfilePictureSerializer
    permission_classes = [permissions.IsAuthenticated]
    
    def get_object(self):
        return self.request.user
    
    def update(self, request, *args, **kwargs):
        user = self.get_object()
        
        # Remove old profile picture if exists
        if user.profile_picture:
            user.profile_picture.delete(save=False)
        
        serializer = self.get_serializer(user, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        
        logger.info(f"User {user.username} updated profile picture")
        
        return Response(serializer.data)

class UserNotificationSettingsView(generics.RetrieveUpdateAPIView):
    """User notification settings"""
    serializer_class = UserNotificationSettingsSerializer
    permission_classes = [permissions.IsAuthenticated]
    
    def get_object(self):
        settings, created = UserNotificationSettings.objects.get_or_create(
            user=self.request.user
        )
        return settings

class CustomTokenObtainPairView(TokenObtainPairView):
    """Custom JWT token obtain view with additional user data"""
    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        
        if response.status_code == 200:
            # Add user data to response
            from django.contrib.auth import authenticate
            username = request.data.get('username')
            password = request.data.get('password')
            
            user = authenticate(username=username, password=password)
            if user:
                response.data['user'] = UserSerializer(user).data
        
        return response