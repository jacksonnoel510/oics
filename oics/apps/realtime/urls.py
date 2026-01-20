from django.urls import path
from . import views

urlpatterns = [
      path('test-websocket/', views.websocket_test, name='test_websocket'),

    # WebSocket endpoints are handled in routing.py
    
    # REST API endpoints for realtime features
    # path('polls/', views.PollViewSet.as_view({'get': 'list', 'post': 'create'}), name='poll-list'),
    # path('polls/<uuid:pk>/vote/', views.PollViewSet.as_view({'post': 'vote'}), name='poll-vote'),
    # path('polls/<uuid:pk>/results/', views.PollViewSet.as_view({'get': 'results'}), name='poll-results'),
    
    # path('screen-share/', views.ScreenShareViewSet.as_view({'get': 'list', 'post': 'create'}), name='screen-share-list'),
    # path('whiteboards/', views.WhiteboardViewSet.as_view({'get': 'list', 'post': 'create'}), name='whiteboard-list'),
    # path('breakout-rooms/', views.BreakoutRoomViewSet.as_view({'get': 'list', 'post': 'create'}), name='breakout-room-list'),
    
    # path('chat/history/<uuid:classroom_id>/', views.ChatHistoryView.as_view(), name='chat-history'),
    # path('chat/mark-read/<uuid:message_id>/', views.MarkMessageReadView.as_view(), name='mark-message-read'),
]
