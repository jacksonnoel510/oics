from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from django.views.decorators.csrf import csrf_exempt
from django.http import JsonResponse, HttpResponse
from django.utils import timezone
import json
from oics.apps.classroom.models import Classroom
from .models import Poll,  WhiteboardSession, ScreenShareSession, BreakoutRoom
from oics.apps.users.models import User

@login_required
@csrf_exempt
def websocket_test(request):
    """Real WebSocket test with actual data creation"""
    
    # Get or create a test classroom
    classroom, created = Classroom.objects.get_or_create(
        name="Real Test Classroom",
        defaults={
            'teacher': request.user,
            'description': 'Classroom for REAL WebSocket testing',
            'code': f"REAL{timezone.now().strftime('%H%M%S')}",
            'is_active': True
        }
    )
    
    # Add current user to classroom if not already
    if request.user.user_type == 'student' and not classroom.students.filter(id=request.user.id).exists():
        classroom.students.add(request.user)
    
    # Create REAL test objects
    test_data = {}
    
    # Create a real poll
    poll = Poll.objects.create(
        classroom=classroom,
        created_by=request.user,
        title="Real Poll: Favorite WebSocket Feature",
        description="Which feature do you find most useful?",
        options=["Chat Messages", "Polls & Quizzes", "Whiteboard", "Screen Sharing", "Breakout Rooms", "Realtime Analytics"],
        is_anonymous=True,
        allow_multiple=False,
        show_results_immediately=True,
        duration=600,  # 10 minutes
        is_active=True
    )
    test_data['poll_id'] = str(poll.id)
    
    # Create a real quiz
    # quiz = QuizTemplate.objects.create(
    #     classroom=classroom,
    #     created_by=request.user,
    #     title="Real Quiz: WebSocket & Django Channels",
    #     description="Test your real-time web knowledge",
    #     quiz_type="multiple_choice",
    #     duration=900,  # 15 minutes
    #     show_results_immediately=True,
    #     is_active=True
    # )
    # test_data['quiz_id'] = str(quiz.id)
    
    # Create a real whiteboard
    whiteboard = WhiteboardSession.objects.create(
        classroom=classroom,
        created_by=request.user,
        title="Real Whiteboard Test",
        session_id=f"wb-real-{timezone.now().strftime('%Y%m%d%H%M%S')}",
        allow_drawing=True,
        allow_editing=True,
        is_active=True
    )
    test_data['whiteboard_id'] = str(whiteboard.id)
    
    # Create a real screen share session
    screen_share = ScreenShareSession.objects.create(
        classroom=classroom,
        started_by=request.user,
        session_id=f"ss-real-{timezone.now().strftime('%Y%m%d%H%M%S')}",
        title="Real Screen Share Test",
        allow_control=True,
        recording_enabled=False,
        is_active=True
    )
    test_data['screen_share_id'] = screen_share.session_id
    
    # Create a real breakout room
    breakout = BreakoutRoom.objects.create(
        classroom=classroom,
        created_by=request.user,
        name="Real Breakout Room Test",
        description="Test breakout room functionality",
        max_participants=5,
        duration=1200,  
        is_active=True,
        # is_ongoing=True
    )
    test_data['breakout_room_id'] = str(breakout.id)
    
    # Get some test students
    test_students = User.objects.filter(user_type='student')[:5]
    
    context = {
        'classroom_id': str(classroom.id),
        'classroom_name': classroom.name,
        'user_type': request.user.user_type,
        'user': {
            'id': str(request.user.id),
            'username': request.user.username,
            'email': request.user.email,
            'user_type': request.user.user_type
        },
        'test_data': test_data,
        'test_students': [
            {'id': str(s.id), 'username': s.username} 
            for s in test_students
        ],
        'server_time': timezone.now().isoformat()
    }
    
    return render(request, 'test_websocket.html', context)

@csrf_exempt
def create_test_data(request,test_data):
    """API endpoint to create test data"""
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            classroom_id = data.get('classroom_id')
            
            # Create test objects and return IDs
            # (Similar to above but for AJAX calls)
            return JsonResponse({'status': 'success', 'data': test_data})
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)})
    
    return JsonResponse({'status': 'error', 'message': 'Invalid method'})