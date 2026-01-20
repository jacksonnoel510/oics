# apps/classroom/api/views.py
from rest_framework import viewsets, status, filters
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django_filters.rest_framework import DjangoFilterBackend
from django.db.models import Q, Count, Avg
from django.utils import timezone
import pytz

from .models import Classroom, Lecture, Attendance
from .serializers import (
    ClassroomSerializer, 
    LectureSerializer,
    AttendanceSerializer,
    ClassroomDetailSerializer,
    # LectureCreateSerializer,
)
# from apps.core.permissions import IsTeacher, IsStudent, IsClassroomMember

class ClassroomViewSet(viewsets.ModelViewSet):
    queryset = Classroom.objects.all()
    serializer_class = ClassroomSerializer
    permission_classes = [IsAuthenticated]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['is_active', 'teacher']
    search_fields = ['code', 'name', 'description']
    ordering_fields = ['created_at', 'name']
    
    def get_serializer_class(self):
        if self.action == 'retrieve':
            return ClassroomDetailSerializer
        return super().get_serializer_class()
    
    def get_queryset(self):
        user = self.request.user
        
        if user.is_teacher:
            # Teachers see their own classrooms
            return Classroom.objects.filter(teacher=user)
        elif user.is_student:
            # Students see enrolled classrooms
            return Classroom.objects.filter(students=user)
        else:
            # Admins see all
            return Classroom.objects.all()
    
    @action(detail=True, methods=['post'])
    def join(self, request, pk=None):
        """Student joins a classroom using code"""
        classroom = self.get_object()
        join_code = request.data.get('code')
        
        if classroom.code != join_code:
            return Response(
                {'error': 'Invalid join code'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        if request.user in classroom.students.all():
            return Response(
                {'error': 'Already enrolled'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        classroom.students.add(request.user)
        return Response(
            {'message': 'Successfully joined classroom'},
            status=status.HTTP_200_OK
        )
    
    @action(detail=True, methods=['get'])
    def analytics(self, request, pk=None):
        """Get classroom analytics"""
        classroom = self.get_object()
        
        # Calculate attendance rate
        attendance_stats = Attendance.objects.filter(
            classroom=classroom,
            date__gte=timezone.now() - timezone.timedelta(days=30)
        ).aggregate(
            total=Count('id'),
            present=Count('id', filter=Q(status='present')),
            average_score=Avg('score', filter=Q(score__isnull=False))
        )
        
        # Lecture completion stats
        lecture_stats = {
            'total': classroom.lecture_set.count(),
            'published': classroom.lecture_set.filter(is_published=True).count(),
            'completed': 0,  # Would need student progress tracking
        }
        
        return Response({
            'attendance': {
                'rate': (attendance_stats['present'] / attendance_stats['total'] * 100 
                         if attendance_stats['total'] > 0 else 0),
                'total_students': classroom.students.count(),
                'last_30_days': attendance_stats,
            },
            'lectures': lecture_stats,
            'activity': self.get_recent_activity(classroom),
        })
    
    def get_recent_activity(self, classroom):
        """Get recent classroom activity"""
        from apps.realtime.models import ChatMessage
        from django.db.models import Count
        
        recent_messages = ChatMessage.objects.filter(
            classroom=classroom,
            created_at__gte=timezone.now() - timezone.timedelta(days=7)
        ).values('created_at__date').annotate(
            count=Count('id')
        ).order_by('-created_at__date')[:5]
        
        return list(recent_messages)

class LectureViewSet(viewsets.ModelViewSet):
    queryset = Lecture.objects.all()
    permission_classes = []
    
    def get_serializer_class(self):
        # if self.action in ['create', 'update', 'partial_update']:
        #     return LectureCreateSerializer
        return LectureSerializer
    
    def get_queryset(self):
        classroom_id = self.kwargs.get('classroom_pk')
        return Lecture.objects.filter(
            classroom_id=classroom_id
        ).order_by('order')
    
    @action(detail=True, methods=['post'])
    def publish(self, request, classroom_pk=None, pk=None):
        """Publish/unpublish a lecture"""
        lecture = self.get_object()
        
        if lecture.is_published:
            lecture.is_published = False
            lecture.published_at = None
            message = 'Lecture unpublished'
        else:
            lecture.is_published = True
            lecture.published_at = timezone.now()
            message = 'Lecture published'
        
        lecture.save()
        
        # Notify students
   
        student_ids = lecture.classroom.students.values_list('id', flat=True)
        
        send_bulk_notifications.delay(
            list(student_ids),
            {
                'title': f'Lecture {"published" if lecture.is_published else "unpublished"}',
                'message': f'{lecture.title} has been {message.lower()}',
                'type': 'lecture_update',
                'data': {
                    'lecture_id': lecture.id,
                    'classroom_id': lecture.classroom.id,
                    'action': 'publish' if lecture.is_published else 'unpublish',
                }
            }
        )
        
        return Response({'message': message})
    
    @action(detail=True, methods=['get'])
    def stream(self, request, classroom_pk=None, pk=None):
        """Stream lecture media"""
        lecture = self.get_object()
        
        if not lecture.content_file:
            return Response(
                {'error': 'No media file available'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        file_path = lecture.content_file.path
        
        from apps.media.services import MediaService
        response = MediaService.stream_file(file_path, request)
        
        if response:
            return response
        
        return Response(
            {'error': 'File not found'},
            status=status.HTTP_404_NOT_FOUND
        )