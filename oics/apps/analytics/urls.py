from django.urls import path, include
from rest_framework.routers import DefaultRouter
from . import views

router = DefaultRouter()
# router.register(r'reports', views.ReportViewSet, basename='report')
# router.register(r'dashboards', views.DashboardViewSet, basename='dashboard')
# router.register(r'widgets', views.WidgetViewSet, basename='widget')

urlpatterns = [
    path('', include(router.urls)),
    
    # Analytics data
    # path('classroom/<uuid:classroom_id>/', views.ClassroomAnalyticsView.as_view(), name='classroom-analytics'),
    # path('student/<uuid:student_id>/', views.StudentAnalyticsView.as_view(), name='student-analytics'),
    # path('lecture/<uuid:lecture_id>/', views.LectureAnalyticsView.as_view(), name='lecture-analytics'),
    # path('system/', views.SystemAnalyticsView.as_view(), name='system-analytics'),
    
    # # Learning paths
    # path('learning-paths/<uuid:student_id>/<uuid:classroom_id>/', views.LearningPathView.as_view(), name='learning-path'),
    
    # # Predictive analytics
    # path('predictive/', views.PredictiveAnalyticsView.as_view({'get': 'list', 'post': 'create'}), name='predictive-analytics'),
    
    # # Report generation
    # path('reports/generate/', views.GenerateReportView.as_view(), name='generate-report'),
]