from django.urls import re_path
from . import consumers

websocket_urlpatterns = [
    # Classroom WebSocket
    re_path(r'^ws/classroom/(?P<classroom_id>[^/]+)/$', consumers.ClassroomConsumer.as_asgi()),
    
    # Teacher WebSocket
    re_path(r'^ws/teacher/(?P<classroom_id>[^/]+)/$', consumers.TeacherConsumer.as_asgi()),
    
    # Screen Share WebSocket
    re_path(r'^ws/screenshare/(?P<session_id>[^/]+)/$', consumers.ScreenShareConsumer.as_asgi()),
    
    # Whiteboard WebSocket
    re_path(r'^ws/whiteboard/(?P<whiteboard_id>[^/]+)/$', consumers.WhiteboardConsumer.as_asgi()),
    
    # Breakout Room WebSocket
    re_path(r'^ws/breakout/(?P<room_id>[^/]+)/$', consumers.BreakoutRoomConsumer.as_asgi()),
]