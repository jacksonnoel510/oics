from django.urls import path, include
from rest_framework_nested import routers
from . import views

router = routers.DefaultRouter()
router.register(r'classrooms', views.ClassroomViewSet, basename='classroom')
router.register(r'lectures', views.LectureViewSet, basename='lecture')
# router.register(r'assignments', views.AssignmentViewSet, basename='assignment')
# router.register(r'quizzes', views.QuizViewSet, basename='quiz')
# router.register(r'attendance', views.AttendanceViewSet, basename='attendance')
# router.register(r'notices', views.NoticeViewSet, basename='notice')
# router.register(r'discussions', views.DiscussionViewSet, basename='discussion')

# Nested routers for classroom-specific resources
classroom_router = routers.NestedDefaultRouter(router, r'classrooms', lookup='classroom')
classroom_router.register(r'lectures', views.LectureViewSet, basename='classroom-lectures')
# classroom_router.register(r'assignments', views.AssignmentViewSet, basename='classroom-assignments')
# classroom_router.register(r'quizzes', views.QuizViewSet, basename='classroom-quizzes')
# classroom_router.register(r'attendance', views.AttendanceViewSet, basename='classroom-attendance')
# classroom_router.register(r'notices', views.NoticeViewSet, basename='classroom-notices')
# classroom_router.register(r'discussions', views.DiscussionViewSet, basename='classroom-discussions')

urlpatterns = [
    path('', include(router.urls)),
    path('', include(classroom_router.urls)),
    
    # Additional endpoints
    # path('enrollment-requests/', views.EnrollmentRequestViewSet.as_view({'get': 'list', 'post': 'create'}), name='enrollment-requests'),
    # path('assignment-submissions/', views.AssignmentSubmissionViewSet.as_view({'get': 'list', 'post': 'create'}), name='assignment-submissions'),
    # path('quiz-attempts/', views.QuizAttemptViewSet.as_view({'get': 'list', 'post': 'create'}), name='quiz-attempts'),
    
    # # QR Code endpoints
    # path('attendance/qr/<uuid:classroom_id>/', views.GenerateQRAttendanceView.as_view(), name='generate-qr-attendance'),
    # path('attendance/checkin/', views.CheckInWithQRView.as_view(), name='checkin-qr'),
]