from rest_framework import permissions
from rest_framework.permissions import BasePermission, SAFE_METHODS
from django.contrib.auth import get_user_model

User = get_user_model()

class IsAuthenticated(permissions.IsAuthenticated):
    """
    Custom IsAuthenticated permission with additional checks
    """
    def has_permission(self, request, view):
        # First check if user is authenticated
        if not super().has_permission(request, view):
            return False
        
        # Additional checks for active users
        if not request.user.is_active:
            return False
        
        # Check if user email is verified (optional)
        if hasattr(request.user, 'email_verified') and not request.user.email_verified:
            # Allow access but log or track unverified users
            pass
        
        return True

class IsAdminUser(permissions.IsAdminUser):
    """
    Custom IsAdminUser permission that checks Django admin status
    """
    def has_permission(self, request, view):
        return super().has_permission(request, view) and request.user.is_active
    
    def has_object_permission(self, request, view, obj):
        return self.has_permission(request, view)

class IsTeacherUser(BasePermission):
    """
    Permission that allows access only to teacher users
    """
    def has_permission(self, request, view):
        return (
            request.user and 
            request.user.is_authenticated and
            request.user.is_active and
            request.user.user_type == 'teacher'
        )
    
    def has_object_permission(self, request, view, obj):
        return self.has_permission(request, view)

class IsStudentUser(BasePermission):
    """
    Permission that allows access only to student users
    """
    def has_permission(self, request, view):
        return (
            request.user and 
            request.user.is_authenticated and
            request.user.is_active and
            request.user.user_type == 'student'
        )
    
    def has_object_permission(self, request, view, obj):
        return self.has_permission(request, view)

class IsOwnerOrReadOnly(BasePermission):
    """
    Object-level permission to only allow owners of an object to edit it.
    Assumes the model instance has an `owner` attribute.
    """
    def has_object_permission(self, request, view, obj):
        # Read permissions are allowed to any request,
        # so we'll always allow GET, HEAD or OPTIONS requests.
        if request.method in SAFE_METHODS:
            return True
        
        # Instance must have an attribute named `owner`.
        return obj.owner == request.user

class IsOwnerOrAdmin(BasePermission):
    """
    Object-level permission that allows owners or admin users full access.
    Assumes the model instance has an `owner` or `user` or `uploaded_by` attribute.
    """
    def has_object_permission(self, request, view, obj):
        # Admin users have full access
        if request.user and request.user.is_staff:
            return True
        
        # Check various ownership attributes
        if hasattr(obj, 'owner') and obj.owner == request.user:
            return True
        
        if hasattr(obj, 'user') and obj.user == request.user:
            return True
        
        if hasattr(obj, 'uploaded_by') and obj.uploaded_by == request.user:
            return True
        
        if hasattr(obj, 'created_by') and obj.created_by == request.user:
            return True
        
        if hasattr(obj, 'student') and obj.student == request.user:
            return True
        
        if hasattr(obj, 'teacher') and obj.teacher == request.user:
            return True
        
        # Check for user field with different names
        user_fields = ['author', 'creator', 'submitter', 'sender', 'receiver']
        for field in user_fields:
            if hasattr(obj, field) and getattr(obj, field) == request.user:
                return True
        
        return False

class IsOwnerAdminOrReadOnly(BasePermission):
    """
    Object-level permission that allows owners or admin users full access,
    but allows read-only access to others for safe methods.
    """
    def has_object_permission(self, request, view, obj):
        # Read permissions are allowed to any request for safe methods
        if request.method in SAFE_METHODS:
            return True
        
        # Admin users have full access
        if request.user and request.user.is_staff:
            return True
        
        # Check various ownership attributes
        if hasattr(obj, 'owner') and obj.owner == request.user:
            return True
        
        if hasattr(obj, 'user') and obj.user == request.user:
            return True
        
        if hasattr(obj, 'uploaded_by') and obj.uploaded_by == request.user:
            return True
        
        if hasattr(obj, 'created_by') and obj.created_by == request.user:
            return True
        
        return False

class IsClassroomMember(BasePermission):
    """
    Permission that checks if user is a member of a classroom
    """
    def has_permission(self, request, view):
        # Get classroom ID from view kwargs or request data
        classroom_id = view.kwargs.get('classroom_id') or view.kwargs.get('pk')
        
        if not classroom_id:
            # Try to get from request data
            classroom_id = request.data.get('classroom_id') or request.data.get('classroom')
        
        if not classroom_id:
            return False
        
        from apps.classroom.models import Classroom
        
        try:
            classroom = Classroom.objects.get(id=classroom_id)
            
            # Check if user is a member
            return (
                classroom.teacher == request.user or
                classroom.students.filter(id=request.user.id).exists() or
                classroom.assistants.filter(id=request.user.id).exists()
            )
        except Classroom.DoesNotExist:
            return False
    
    def has_object_permission(self, request, view, obj):
        # For classroom objects
        if hasattr(obj, 'classroom'):
            classroom = obj.classroom
            return (
                classroom.teacher == request.user or
                classroom.students.filter(id=request.user.id).exists() or
                classroom.assistants.filter(id=request.user.id).exists()
            )
        
        # For other objects, check if user is classroom member through related object
        return self.has_permission(request, view)

class IsClassroomTeacher(BasePermission):
    """
    Permission that checks if user is the teacher of a classroom
    """
    def has_permission(self, request, view):
        # Get classroom ID from view kwargs or request data
        classroom_id = view.kwargs.get('classroom_id') or view.kwargs.get('pk')
        
        if not classroom_id:
            # Try to get from request data
            classroom_id = request.data.get('classroom_id') or request.data.get('classroom')
        
        if not classroom_id:
            return False
        
        from apps.classroom.models import Classroom
        
        try:
            classroom = Classroom.objects.get(id=classroom_id)
            return classroom.teacher == request.user
        except Classroom.DoesNotExist:
            return False
    
    def has_object_permission(self, request, view, obj):
        # For classroom objects
        if hasattr(obj, 'teacher'):
            return obj.teacher == request.user
        
        # For objects with classroom relationship
        if hasattr(obj, 'classroom'):
            return obj.classroom.teacher == request.user
        
        return False

class IsClassroomStudent(BasePermission):
    """
    Permission that checks if user is a student in a classroom
    """
    def has_permission(self, request, view):
        # Get classroom ID from view kwargs or request data
        classroom_id = view.kwargs.get('classroom_id') or view.kwargs.get('pk')
        
        if not classroom_id:
            # Try to get from request data
            classroom_id = request.data.get('classroom_id') or request.data.get('classroom')
        
        if not classroom_id:
            return False
        
        from apps.classroom.models import Classroom
        
        try:
            classroom = Classroom.objects.get(id=classroom_id)
            return classroom.students.filter(id=request.user.id).exists()
        except Classroom.DoesNotExist:
            return False
    
    def has_object_permission(self, request, view, obj):
        # For classroom objects
        if hasattr(obj, 'students'):
            return obj.students.filter(id=request.user.id).exists()
        
        # For objects with classroom relationship
        if hasattr(obj, 'classroom'):
            return obj.classroom.students.filter(id=request.user.id).exists()
        
        return False

class HasRolePermission(BasePermission):
    """
    Permission that checks if user has specific role(s)
    """
    def __init__(self, roles):
        self.roles = roles if isinstance(roles, list) else [roles]
    
    def has_permission(self, request, view):
        return (
            request.user and 
            request.user.is_authenticated and
            request.user.is_active and
            request.user.user_type in self.roles
        )
    
    def has_object_permission(self, request, view, obj):
        return self.has_permission(request, view)

class IsPublicOrAuthenticated(BasePermission):
    """
    Permission that allows public read access but requires authentication for write
    """
    def has_permission(self, request, view):
        # Allow all for safe methods (GET, HEAD, OPTIONS)
        if request.method in SAFE_METHODS:
            return True
        
        # Require authentication for other methods
        return request.user and request.user.is_authenticated
    
    def has_object_permission(self, request, view, obj):
        # For safe methods, check if object is public
        if request.method in SAFE_METHODS:
            if hasattr(obj, 'is_public') and obj.is_public:
                return True
        
        # For other methods or non-public objects, require authentication
        if not request.user or not request.user.is_authenticated:
            return False
        
        # Check ownership
        if hasattr(obj, 'owner') and obj.owner == request.user:
            return True
        
        if hasattr(obj, 'user') and obj.user == request.user:
            return True
        
        # Admin users have full access
        if request.user.is_staff:
            return True
        
        return False

class IsVerifiedUser(BasePermission):
    """
    Permission that requires email verification
    """
    def has_permission(self, request, view):
        return (
            request.user and 
            request.user.is_authenticated and
            request.user.is_active and
            getattr(request.user, 'email_verified', True)  # Default to True if attribute doesn't exist
        )
    
    def has_object_permission(self, request, view, obj):
        return self.has_permission(request, view)

class HasPermissionForAction(BasePermission):
    """
    Permission that checks specific permissions based on action
    """
    action_permissions = {
        'list': ['view'],
        'retrieve': ['view'],
        'create': ['add'],
        'update': ['change'],
        'partial_update': ['change'],
        'destroy': ['delete']
    }
    
    def has_permission(self, request, view):
        action = view.action if hasattr(view, 'action') else None
        
        if not action or action not in self.action_permissions:
            return True
        
        # Get required permissions for this action
        required_perms = self.action_permissions[action]
        
        # Check if user has any of the required permissions
        for perm in required_perms:
            if request.user.has_perm(f'{view.queryset.model._meta.app_label}.{perm}_{view.queryset.model._meta.model_name}'):
                return True
        
        return False
    
    def has_object_permission(self, request, view, obj):
        return self.has_permission(request, view)

class IsSameUserOrAdmin(BasePermission):
    """
    Permission that allows users to access only their own data, or admin access
    """
    def has_permission(self, request, view):
        # Admin users have full access
        if request.user and request.user.is_staff:
            return True
        
        # For user-specific endpoints, check if user is accessing their own data
        user_id = view.kwargs.get('pk') or view.kwargs.get('user_id')
        
        if user_id:
            return str(request.user.id) == str(user_id)
        
        return True
    
    def has_object_permission(self, request, view, obj):
        # Admin users have full access
        if request.user and request.user.is_staff:
            return True
        
        # Check if object belongs to user
        if hasattr(obj, 'user') and obj.user == request.user:
            return True
        
        if hasattr(obj, 'owner') and obj.owner == request.user:
            return True
        
        # For User objects
        if isinstance(obj, User) and obj == request.user:
            return True
        
        return False

class CanViewMediaFile(BasePermission):
    """
    Permission for viewing media files
    """
    def has_permission(self, request, view):
        # Admin users can view all
        if request.user and request.user.is_staff:
            return True
        
        # Authenticated users can view their own or public files
        return request.user and request.user.is_authenticated
    
    def has_object_permission(self, request, view, obj):
        # Admin users can view all
        if request.user and request.user.is_staff:
            return True
        
        # Owner can view their own files
        if hasattr(obj, 'uploaded_by') and obj.uploaded_by == request.user:
            return True
        
        # Public files can be viewed by anyone
        if hasattr(obj, 'is_public') and obj.is_public:
            return True
        
        # Check shared access
        if hasattr(obj, 'shared_with') and obj.shared_with.filter(id=request.user.id).exists():
            return True
        
        return False

class CanEditMediaFile(BasePermission):
    """
    Permission for editing media files
    """
    def has_permission(self, request, view):
        # Only authenticated users can edit
        return request.user and request.user.is_authenticated
    
    def has_object_permission(self, request, view, obj):
        # Admin users can edit all
        if request.user and request.user.is_staff:
            return True
        
        # Only owner can edit
        if hasattr(obj, 'uploaded_by') and obj.uploaded_by == request.user:
            return True
        
        return False

class CanDeleteMediaFile(BasePermission):
    """
    Permission for deleting media files
    """
    def has_permission(self, request, view):
        # Only authenticated users can delete
        return request.user and request.user.is_authenticated
    
    def has_object_permission(self, request, view, obj):
        # Admin users can delete all
        if request.user and request.user.is_staff:
            return True
        
        # Only owner can delete
        if hasattr(obj, 'uploaded_by') and obj.uploaded_by == request.user:
            return True
        
        return False

class CombinedPermission(BasePermission):
    """
    Combine multiple permissions with AND or OR logic
    """
    def __init__(self, permissions, logic='AND'):
        self.permissions = permissions
        self.logic = logic.upper()
    
    def has_permission(self, request, view):
        results = [perm.has_permission(request, view) for perm in self.permissions]
        
        if self.logic == 'AND':
            return all(results)
        elif self.logic == 'OR':
            return any(results)
        return False
    
    def has_object_permission(self, request, view, obj):
        results = [perm.has_object_permission(request, view, obj) for perm in self.permissions]
        
        if self.logic == 'AND':
            return all(results)
        elif self.logic == 'OR':
            return any(results)
        return False

# Utility function to create permission classes
def create_permission_class(**kwargs):
    """
    Dynamically create a permission class
    """
    class DynamicPermission(BasePermission):
        def has_permission(self, request, view):
            return kwargs.get('has_permission', lambda r, v: True)(request, view)
        
        def has_object_permission(self, request, view, obj):
            return kwargs.get('has_object_permission', lambda r, v, o: True)(request, view, obj)
    
    return DynamicPermission

# Export all permission classes
__all__ = [
    'IsAuthenticated',
    'IsAdminUser',
    'IsTeacherUser',
    'IsStudentUser',
    'IsOwnerOrReadOnly',
    'IsOwnerOrAdmin',
    'IsOwnerAdminOrReadOnly',
    'IsClassroomMember',
    'IsClassroomTeacher',
    'IsClassroomStudent',
    'HasRolePermission',
    'IsPublicOrAuthenticated',
    'IsVerifiedUser',
    'HasPermissionForAction',
    'IsSameUserOrAdmin',
    'CanViewMediaFile',
    'CanEditMediaFile',
    'CanDeleteMediaFile',
    'CombinedPermission',
    'create_permission_class',
]