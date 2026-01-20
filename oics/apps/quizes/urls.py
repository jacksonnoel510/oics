from django.urls import path, include
from rest_framework.routers import DefaultRouter
from . import views

router = DefaultRouter()
# router.register(r'question-banks', views.QuestionBankViewSet, basename='question-bank')
# router.register(r'quiz-templates', views.QuizTemplateViewSet, basename='quiz-template')
# router.register(r'quiz-sessions', views.QuizSessionViewSet, basename='quiz-session')
# router.register(r'quiz-reports', views.QuizReportViewSet, basename='quiz-report')

urlpatterns = [
    path('', include(router.urls)),
    
    # Question bank operations
    # path('question-banks/<uuid:pk>/questions/', views.QuestionBankQuestionsView.as_view(), name='question-bank-questions'),
    # path('question-banks/<uuid:pk>/export/', views.ExportQuestionBankView.as_view(), name='export-question-bank'),
    # path('question-banks/import/', views.ImportQuestionBankView.as_view(), name='import-question-bank'),
    
    # # Quiz template operations
    # path('quiz-templates/<uuid:pk>/create-quiz/', views.CreateQuizFromTemplateView.as_view(), name='create-quiz-from-template'),
    
    # # Advanced analytics
    # path('analytics/quiz/<uuid:quiz_id>/', views.AdvancedQuizAnalyticsView.as_view(), name='advanced-quiz-analytics'),
    # path('analytics/calculate/<uuid:quiz_id>/', views.CalculateQuizAnalyticsView.as_view(), name='calculate-quiz-analytics'),
    
    # # Quiz session operations
    # path('quiz-sessions/<uuid:pk>/start/', views.StartQuizSessionView.as_view(), name='start-quiz-session'),
    # path('quiz-sessions/<uuid:pk>/end/', views.EndQuizSessionView.as_view(), name='end-quiz-session'),
    # path('quiz-sessions/<uuid:pk>/join/', views.JoinQuizSessionView.as_view(), name='join-quiz-session'),
    # path('quiz-sessions/<uuid:pk>/proctoring-data/', views.ProctoringDataView.as_view(), name='proctoring-data'),
    
    # # Quiz report generation
    # path('quiz-reports/generate/<uuid:quiz_id>/', views.GenerateQuizReportView.as_view(), name='generate-quiz-report'),
]