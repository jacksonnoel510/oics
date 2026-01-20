import json
import asyncio
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.db import database_sync_to_async
from django.utils import timezone
from asgiref.sync import sync_to_async
import logging

logger = logging.getLogger(__name__)

class ClassroomConsumer(AsyncWebsocketConsumer):
    """Main WebSocket consumer for classrooms"""
  
    async def connect(self):
        print("nimefika")
        """Handle WebSocket connection"""
        self.classroom_id = self.scope['url_route']['kwargs']['classroom_id']
        self.user = self.scope['user']
        self.room_group_name = f'classroom_{self.classroom_id}'
        
        # Check authentication
        if not self.user.is_authenticated:
            await self.close()
            return
        
        # Check if user is part of classroom
        # if not await self.is_classroom_member():
        #     await self.close(code=4003)  
        #     return
        
        # Join room group
        await self.channel_layer.group_add(
            self.room_group_name,
            self.channel_name
        )
        
        await self.accept()
        
        # Send connection confirmation
        await self.send(text_data=json.dumps({
            'type': 'connection_established',
            'message': f'Connected to classroom {self.classroom_id}',
            'user': self.user.username,
            'user_id': str(self.user.id),
            'timestamp': timezone.now().isoformat(),
        }))
        
        # Update analytics
        await self.update_analytics(increment=True)
        
        # Notify others
        await self.channel_layer.group_send(
            self.room_group_name,
            {
                'type': 'user_joined',
                'user': self.user.username,
                'user_id': str(self.user.id),
                'timestamp': timezone.now().isoformat(),
            }
        )
        
        logger.info(f"User {self.user.username} connected to classroom {self.classroom_id}")
    
    async def disconnect(self, close_code):
        """Handle WebSocket disconnection"""
        if hasattr(self, 'room_group_name'):
            # Leave room group
            await self.channel_layer.group_discard(
                self.room_group_name,
                self.channel_name
            )
            
            # Update analytics
            await self.update_analytics(increment=False)
            
            # Notify others
            await self.channel_layer.group_send(
                self.room_group_name,
                {
                    'type': 'user_left',
                    'user': self.user.username,
                    'user_id': str(self.user.id),
                    'timestamp': timezone.now().isoformat(),
                }
            )
            
            logger.info(f"User {self.user.username} disconnected from classroom {self.classroom_id}")
    
    async def receive(self, text_data):
        """Receive message from WebSocket"""
        try:
            data = json.loads(text_data)
            message_type = data.get('type')
            
            # Route to appropriate handler
            handlers = {
                'chat_message': self.handle_chat_message,
                'poll_vote': self.handle_poll_vote,
                'quiz_response': self.handle_quiz_response,
                'attendance_check': self.handle_attendance_check,
                'whiteboard_update': self.handle_whiteboard_update,
                'screen_share_control': self.handle_screen_share_control,
                'breakout_room_join': self.handle_breakout_room_join,
                'reaction': self.handle_reaction,
                'typing': self.handle_typing,
                'raise_hand': self.handle_raise_hand,
            }
            
            handler = handlers.get(message_type)
            if handler:
                await handler(data)
            else:
                logger.warning(f"Unknown message type: {message_type}")
        
        except json.JSONDecodeError:
            logger.error("Invalid JSON received")
        except Exception as e:
            logger.error(f"Error processing message: {e}")
    
    async def handle_chat_message(self, data):
        """Handle chat messages"""
        message = data.get('message', '').strip()
        reply_to = data.get('reply_to')
        message_type = data.get('message_type', 'text')
        media_id = data.get('media_id')
        
        if not message and not media_id:
            return
        
        # Save message to database
        chat_message = await self.save_chat_message(
            message, reply_to, message_type, media_id
        )
        
        # Broadcast to room
        await self.channel_layer.group_send(
            self.room_group_name,
            {
                'type': 'chat_message',
                'message_id': str(chat_message.id),
                'message': message,
                'user': self.user.username,
                'user_id': str(self.user.id),
                'reply_to': reply_to,
                'message_type': message_type,
                'media_id': media_id,
                'timestamp': chat_message.created_at.isoformat(),
            }
        )
        
        # Update analytics
        await self.update_message_analytics()
    
    async def handle_poll_vote(self, data):
        """Handle poll votes"""
        poll_id = data.get('poll_id')
        option_ids = data.get('option_ids', [])
        
        # Process vote
        success, message = await self.process_poll_vote(poll_id, option_ids)
        
        if success:
            # Get updated poll results
            poll_results = await self.get_poll_results(poll_id)
            
            # Send result to user
            await self.send(text_data=json.dumps({
                'type': 'poll_result',
                'poll_id': poll_id,
                'results': poll_results,
                'message': 'Vote recorded',
            }))
            
            # Update teacher dashboard if teacher is online
            if await self.user_is_teacher():
                await self.channel_layer.group_send(
                    f'teacher_{self.classroom_id}',
                    {
                        'type': 'poll_update',
                        'poll_id': poll_id,
                        'user': self.user.username,
                        'option_ids': option_ids,
                        'timestamp': timezone.now().isoformat(),
                    }
                )
        else:
            await self.send(text_data=json.dumps({
                'type': 'poll_error',
                'poll_id': poll_id,
                'message': message,
            }))
    
    async def handle_quiz_response(self, data):
        """Handle quiz responses"""
        quiz_id = data.get('quiz_id')
        answers = data.get('answers', {})
        
        # Process quiz response
        result = await self.process_quiz_response(quiz_id, answers)
        
        # Send result to user
        await self.send(text_data=json.dumps({
            'type': 'quiz_result',
            'quiz_id': quiz_id,
            'score': result['score'],
            'correct_answers': result['correct_answers'],
            'is_passed': result['is_passed'],
        }))
        
        # Update teacher dashboard
        await self.channel_layer.group_send(
            f'teacher_{self.classroom_id}',
            {
                'type': 'quiz_update',
                'quiz_id': quiz_id,
                'user': self.user.username,
                'score': result['score'],
                'timestamp': timezone.now().isoformat(),
            }
        )
    
    async def handle_attendance_check(self, data):
        """Handle attendance check-ins"""
        qr_token = data.get('qr_token')
        location = data.get('location', {})
        
        # Verify QR token
        attendance_data = await self.verify_qr_token(qr_token)
        
        if attendance_data:
            # Record attendance
            attendance = await self.record_attendance(
                attendance_data['classroom_id'],
                attendance_data.get('lecture_id'),
                location
            )
            
            await self.send(text_data=json.dumps({
                'type': 'attendance_confirmation',
                'status': attendance.status,
                'check_in_time': attendance.check_in_time.isoformat(),
                'message': 'Attendance recorded successfully',
            }))
            
            # Notify teacher
            await self.channel_layer.group_send(
                f'teacher_{self.classroom_id}',
                {
                    'type': 'attendance_update',
                    'user': self.user.username,
                    'status': attendance.status,
                    'timestamp': timezone.now().isoformat(),
                }
            )
        else:
            await self.send(text_data=json.dumps({
                'type': 'attendance_error',
                'message': 'Invalid QR code or expired',
            }))
    
    async def handle_whiteboard_update(self, data):
        """Handle whiteboard updates"""
        whiteboard_id = data.get('whiteboard_id')
        action = data.get('action')
        drawing_data = data.get('data', {})
        
        # Update whiteboard
        await self.update_whiteboard(whiteboard_id, action, drawing_data)
        
        # Broadcast to whiteboard participants
        await self.channel_layer.group_send(
            f'whiteboard_{whiteboard_id}',
            {
                'type': 'whiteboard_update',
                'whiteboard_id': whiteboard_id,
                'action': action,
                'data': drawing_data,
                'user': self.user.username,
                'timestamp': timezone.now().isoformat(),
            }
        )
    
    async def handle_screen_share_control(self, data):
        """Handle screen share controls"""
        session_id = data.get('session_id')
        control_type = data.get('control_type')
        control_data = data.get('data', {})
        
        # Check if user has control permission
        has_permission = await self.check_screen_share_permission(session_id)
        
        if has_permission:
            # Broadcast control to session
            await self.channel_layer.group_send(
                f'screen_share_{session_id}',
                {
                    'type': 'screen_share_control',
                    'session_id': session_id,
                    'control_type': control_type,
                    'data': control_data,
                    'user': self.user.username,
                    'timestamp': timezone.now().isoformat(),
                }
            )
    
    async def handle_breakout_room_join(self, data):
        """Handle breakout room joins"""
        room_id = data.get('room_id')
        
        # Join breakout room
        success = await self.join_breakout_room(room_id)
        
        if success:
            # Join breakout room WebSocket group
            await self.channel_layer.group_add(
                f'breakout_{room_id}',
                self.channel_name
            )
            
            await self.send(text_data=json.dumps({
                'type': 'breakout_room_joined',
                'room_id': room_id,
                'message': 'Joined breakout room',
            }))
            
            # Notify room participants
            await self.channel_layer.group_send(
                f'breakout_{room_id}',
                {
                    'type': 'breakout_user_joined',
                    'user': self.user.username,
                    'timestamp': timezone.now().isoformat(),
                }
            )
    
    async def handle_reaction(self, data):
        """Handle message reactions"""
        message_id = data.get('message_id')
        emoji = data.get('emoji')
        action = data.get('action', 'add')  # 'add' or 'remove'
        
        # Update reaction
        if action == 'add':
            await self.add_reaction(message_id, emoji)
        else:
            await self.remove_reaction(message_id, emoji)
        
        # Broadcast reaction update
        await self.channel_layer.group_send(
            self.room_group_name,
            {
                'type': 'reaction_update',
                'message_id': message_id,
                'emoji': emoji,
                'action': action,
                'user': self.user.username,
                'timestamp': timezone.now().isoformat(),
            }
        )
    
    async def handle_typing(self, data):
        """Handle typing indicators"""
        is_typing = data.get('is_typing', False)
        
        # Broadcast typing indicator
        await self.channel_layer.group_send(
            self.room_group_name,
            {
                'type': 'typing_indicator',
                'user': self.user.username,
                'is_typing': is_typing,
                'timestamp': timezone.now().isoformat(),
            }
        )
    
    async def handle_raise_hand(self, data):
        """Handle raise hand feature"""
        is_raised = data.get('is_raised', False)
        
        # Broadcast raise hand
        await self.channel_layer.group_send(
            self.room_group_name,
            {
                'type': 'raise_hand',
                'user': self.user.username,
                'is_raised': is_raised,
                'timestamp': timezone.now().isoformat(),
            }
        )
    
    # Message handler methods
    async def chat_message(self, event):
        """Send chat message to WebSocket"""
        await self.send(text_data=json.dumps(event))
    
    async def user_joined(self, event):
        """Send user joined notification"""
        await self.send(text_data=json.dumps(event))
    
    async def user_left(self, event):
        """Send user left notification"""
        await self.send(text_data=json.dumps(event))
    
    async def poll_update(self, event):
        """Send poll update to teacher"""
        await self.send(text_data=json.dumps(event))
    
    async def quiz_update(self, event):
        """Send quiz update to teacher"""
        await self.send(text_data=json.dumps(event))
    
    async def attendance_update(self, event):
        """Send attendance update to teacher"""
        await self.send(text_data=json.dumps(event))
    
    async def whiteboard_update(self, event):
        """Send whiteboard update"""
        await self.send(text_data=json.dumps(event))
    
    async def screen_share_control(self, event):
        """Send screen share control"""
        await self.send(text_data=json.dumps(event))
    
    async def breakout_user_joined(self, event):
        """Send breakout room user joined"""
        await self.send(text_data=json.dumps(event))
    
    async def reaction_update(self, event):
        """Send reaction update"""
        await self.send(text_data=json.dumps(event))
    
    async def typing_indicator(self, event):
        """Send typing indicator"""
        await self.send(text_data=json.dumps(event))
    
    async def raise_hand(self, event):
        """Send raise hand notification"""
        await self.send(text_data=json.dumps(event))
    
    # Database operations
    @database_sync_to_async
    def is_classroom_member(self):
        """Check if user is member of classroom"""
        from oics.apps.classroom.models import Classroom
        
        try:
            classroom = Classroom.objects.get(id=self.classroom_id)
            return (
                classroom.teacher == self.user or
                classroom.students.filter(id=self.user.id).exists() or
                classroom.assistants.filter(id=self.user.id).exists()
            )
        except Classroom.DoesNotExist:
            return False
    
    @database_sync_to_async
    def save_chat_message(self, message, reply_to, message_type, media_id):
        """Save chat message to database"""
        from .models import ChatMessage
        from oics.apps.media.models import MediaFile
        
        media_file = None
        if media_id:
            try:
                media_file = MediaFile.objects.get(id=media_id)
            except MediaFile.DoesNotExist:
                pass
        
        parent = None
        if reply_to:
            try:
                parent = ChatMessage.objects.get(id=reply_to)
            except ChatMessage.DoesNotExist:
                pass
        
        chat_message = ChatMessage.objects.create(
            classroom_id=self.classroom_id,
            user=self.user,
            message=message,
            message_type=message_type,
            media_file=media_file,
            parent=parent
        )
        
        return chat_message
    
    @database_sync_to_async
    def process_poll_vote(self, poll_id, option_ids):
        """Process poll vote"""
        from .models import Poll
        
        try:
            poll = Poll.objects.get(id=poll_id, classroom_id=self.classroom_id)
            return poll.vote(self.user, option_ids)
        except Poll.DoesNotExist:
            return False, "Poll not found"
    
    @database_sync_to_async
    def get_poll_results(self, poll_id):
        """Get poll results"""
        from .models import Poll
        
        try:
            poll = Poll.objects.get(id=poll_id)
            return {
                'results': poll.results,
                'total_votes': poll.total_votes,
                'is_anonymous': poll.is_anonymous
            }
        except Poll.DoesNotExist:
            return {}
    
    @database_sync_to_async
    def process_quiz_response(self, quiz_id, answers):
        """Process quiz response"""
        from oics.apps.classroom.models import Quiz, QuizAttempt
        
        try:
            quiz = Quiz.objects.get(id=quiz_id, classroom_id=self.classroom_id)
            
            # Create quiz attempt
            attempt = QuizAttempt.objects.create(
                quiz=quiz,
                student=self.user,
                answers=answers
            )
            
            # Auto-grade if possible
            if quiz.quiz_type != 'survey' and quiz.show_results_immediately:
                attempt.auto_grade()
            
            return {
                'score': attempt.score,
                'correct_answers': attempt.quiz.get_correct_answers(),
                'is_passed': attempt.is_passed
            }
        except Quiz.DoesNotExist:
            return {'score': 0, 'correct_answers': {}, 'is_passed': False}
    
    @database_sync_to_async
    def verify_qr_token(self, qr_token):
        """Verify QR token for attendance"""
        from oics.apps.core.utils import OICSUtils
        return OICSUtils.verify_qr_token(qr_token)
    
    @database_sync_to_async
    def record_attendance(self, classroom_id, lecture_id, location):
        """Record attendance"""
        from oics.apps.classroom.models import Attendance
        
        attendance, created = Attendance.objects.update_or_create(
            classroom_id=classroom_id,
            student=self.user,
            date=timezone.now().date(),
            defaults={
                'lecture_id': lecture_id,
                'check_in_time': timezone.now(),
                'check_in_method': 'qr_code',
                'location': location,
                'status': 'present'
            }
        )
        
        return attendance
    
    @database_sync_to_async
    def update_whiteboard(self, whiteboard_id, action, drawing_data):
        """Update whiteboard"""
        from .models import WhiteboardSession
        
        try:
            whiteboard = WhiteboardSession.objects.get(id=whiteboard_id)
            
            # Update canvas data
            if action == 'draw':
                if 'paths' not in whiteboard.canvas_data:
                    whiteboard.canvas_data['paths'] = []
                whiteboard.canvas_data['paths'].append(drawing_data)
            elif action == 'clear':
                whiteboard.canvas_data = {}
            
            whiteboard.save()
            whiteboard.add_to_history({
                'action': action,
                'data': drawing_data,
                'user': self.user.username
            })
            
        except WhiteboardSession.DoesNotExist:
            pass
    
    @database_sync_to_async
    def check_screen_share_permission(self, session_id):
        """Check screen share control permission"""
        from .models import ScreenShareParticipant
        
        try:
            participant = ScreenShareParticipant.objects.get(
                session_id=session_id,
                user=self.user
            )
            return participant.can_control
        except ScreenShareParticipant.DoesNotExist:
            return False
    
    @database_sync_to_async
    def join_breakout_room(self, room_id):
        """Join breakout room"""
        from .models import BreakoutRoom, BreakoutRoomParticipant
        
        try:
            room = BreakoutRoom.objects.get(id=room_id, classroom_id=self.classroom_id)
            
            if room.is_ongoing and room.participant_count < room.max_participants:
                BreakoutRoomParticipant.objects.get_or_create(
                    room=room,
                    user=self.user
                )
                return True
            return False
        except BreakoutRoom.DoesNotExist:
            return False
    
    @database_sync_to_async
    def add_reaction(self, message_id, emoji):
        """Add reaction to message"""
        from .models import ChatMessage
        
        try:
            message = ChatMessage.objects.get(id=message_id)
            message.add_reaction(self.user, emoji)
        except ChatMessage.DoesNotExist:
            pass
    
    @database_sync_to_async
    def remove_reaction(self, message_id, emoji):
        """Remove reaction from message"""
        from .models import ChatMessage
        
        try:
            message = ChatMessage.objects.get(id=message_id)
            message.remove_reaction(self.user, emoji)
        except ChatMessage.DoesNotExist:
            pass
    
    @database_sync_to_async
    def user_is_teacher(self):
        """Check if user is teacher"""
        return self.user.user_type == 'teacher'
    
    @database_sync_to_async
    def update_analytics(self, increment=True):
        """Update realtime analytics"""
        from .models import RealtimeAnalytics
        from django.utils import timezone
        
        today = timezone.now().date()
        
        analytics, created = RealtimeAnalytics.objects.get_or_create(
            classroom_id=self.classroom_id,
            date=today,
            defaults={
                'active_connections': 1 if increment else 0,
                'total_connections_today': 1 if increment else 0,
            }
        )
        
        if not created:
            analytics.update_connections(1 if increment else -1)
            analytics.update_active_user(str(self.user.id), add=increment)
    
    @database_sync_to_async
    def update_message_analytics(self):
        """Update message analytics"""
        from .models import RealtimeAnalytics
        from django.utils import timezone
        
        today = timezone.now().date()
        
        analytics, created = RealtimeAnalytics.objects.get_or_create(
            classroom_id=self.classroom_id,
            date=today,
            defaults={'messages_sent_today': 1}
        )
        
        if not created:
            analytics.update_messages()

class TeacherConsumer(AsyncWebsocketConsumer):
    """WebSocket consumer for teacher-specific events"""
    
    async def connect(self):
        self.classroom_id = self.scope['url_route']['kwargs']['classroom_id']
        self.user = self.scope['user']
        
        # Check if user is teacher
        if not self.user.is_authenticated or self.user.user_type != 'teacher':
            await self.close()
            return
        
        self.room_group_name = f'teacher_{self.classroom_id}'
        
        # Join teacher room
        await self.channel_layer.group_add(
            self.room_group_name,
            self.channel_name
        )
        
        await self.accept()
        
        logger.info(f"Teacher {self.user.username} connected to classroom {self.classroom_id}")
    
    async def disconnect(self, close_code):
        if hasattr(self, 'room_group_name'):
            await self.channel_layer.group_discard(
                self.room_group_name,
                self.channel_name
            )
    
    async def receive(self, text_data):
        """Receive teacher commands"""
        try:
            data = json.loads(text_data)
            command = data.get('command')
            print(command)
            
            handlers = {
                'start_poll': self.start_poll,
                'end_poll': self.end_poll,
                'start_quiz': self.start_quiz,
                'end_quiz': self.end_quiz,
                'mute_all': self.mute_all,
                'unmute_all': self.unmute_all,
                'send_announcement': self.send_announcement,
                'create_breakout': self.create_breakout,
                'end_breakout': self.end_breakout,
                'start_screen_share': self.start_screen_share,
                'end_screen_share': self.end_screen_share,
                'start_whiteboard': self.start_whiteboard,
                'end_whiteboard': self.end_whiteboard,
            }
            
            handler = handlers.get(command)
            if handler:
                await handler(data)
        
        except Exception as e:
            logger.error(f"Error processing teacher command: {e}")
    
    async def start_poll(self, data):
        """Start a new poll"""
        poll_data = data.get('poll', {})
        print(poll_data)
        # Create poll in database
        poll = await self.create_poll(poll_data)
        print(poll)
        if poll:
            # Broadcast to classroom
            await self.channel_layer.group_send(
                f'classroom_{self.classroom_id}',
                {
                    'type': 'poll_started',
                    'poll': {
                        'id': str(poll.id),
                        'title': poll.title,
                        'description': poll.description,
                        'options': poll.options,
                        'duration': poll.duration,
                        'is_anonymous': poll.is_anonymous,
                        'allow_multiple': poll.allow_multiple,
                    },
                    'timestamp': timezone.now().isoformat(),
                }
            )
    
    async def end_poll(self, data):
        """End an ongoing poll"""
        poll_id = data.get('poll_id')
        
        # End poll in database
        poll = await self.end_poll_db(poll_id)
        
        if poll:
            # Broadcast results
            await self.channel_layer.group_send(
                f'classroom_{self.classroom_id}',
                {
                    'type': 'poll_ended',
                    'poll_id': poll_id,
                    'results': poll.results,
                    'total_votes': poll.total_votes,
                    'timestamp': timezone.now().isoformat(),
                }
            )
    
    async def start_quiz(self, data):
        """Start a quiz"""
        quiz_id = data.get('quiz_id')
        
        # Broadcast quiz start
        await self.channel_layer.group_send(
            f'classroom_{self.classroom_id}',
            {
                'type': 'quiz_started',
                'quiz_id': quiz_id,
                'timestamp': timezone.now().isoformat(),
            }
        )
    
    async def end_quiz(self, data):
        """End a quiz"""
        quiz_id = data.get('quiz_id')
        
        # Broadcast quiz end
        await self.channel_layer.group_send(
            f'classroom_{self.classroom_id}',
            {
                'type': 'quiz_ended',
                'quiz_id': quiz_id,
                'timestamp': timezone.now().isoformat(),
            }
        )
    
    async def mute_all(self, data):
        """Mute all students"""
        await self.channel_layer.group_send(
            f'classroom_{self.classroom_id}',
            {
                'type': 'mute_all',
                'timestamp': timezone.now().isoformat(),
            }
        )
    
    async def unmute_all(self, data):
        """Unmute all students"""
        await self.channel_layer.group_send(
            f'classroom_{self.classroom_id}',
            {
                'type': 'unmute_all',
                'timestamp': timezone.now().isoformat(),
            }
        )
    
    async def send_announcement(self, data):
        """Send announcement to classroom"""
        announcement = data.get('announcement', {})
        
        await self.channel_layer.group_send(
            f'classroom_{self.classroom_id}',
            {
                'type': 'announcement',
                'title': announcement.get('title', ''),
                'message': announcement.get('message', ''),
                'priority': announcement.get('priority', 'normal'),
                'timestamp': timezone.now().isoformat(),
            }
        )
    
    async def create_breakout(self, data):
        """Create breakout rooms"""
        rooms_data = data.get('rooms', [])
        
        # Create breakout rooms
        rooms = await self.create_breakout_rooms(rooms_data)
        
        # Broadcast room assignments
        for room in rooms:
            # Get assigned students
            assignments = await self.get_breakout_assignments(room['id'])
            
            for student_id in assignments:
                # Send assignment to individual student
                await self.channel_layer.group_send(
                    f'user_{student_id}',
                    {
                        'type': 'breakout_assignment',
                        'room_id': room['id'],
                        'room_name': room['name'],
                        'timestamp': timezone.now().isoformat(),
                    }
                )
    
    async def end_breakout(self, data):
        """End all breakout rooms"""
        await self.channel_layer.group_send(
            f'classroom_{self.classroom_id}',
            {
                'type': 'breakout_ended',
                'timestamp': timezone.now().isoformat(),
            }
        )
    
    async def start_screen_share(self, data):
        """Start screen sharing"""
        session_data = data.get('session', {})
        
        # Create screen share session
        session = await self.create_screen_share_session(session_data)
        
        if session:
            # Broadcast session info
            await self.channel_layer.group_send(
                f'classroom_{self.classroom_id}',
                {
                    'type': 'screen_share_started',
                    'session_id': session.session_id,
                    'title': session.title,
                    'allow_control': session.allow_control,
                    'timestamp': timezone.now().isoformat(),
                }
            )
    
    async def end_screen_share(self, data):
        """End screen sharing"""
        session_id = data.get('session_id')
        
        # End session
        await self.end_screen_share_session(session_id)
        
        # Broadcast session end
        await self.channel_layer.group_send(
            f'classroom_{self.classroom_id}',
            {
                'type': 'screen_share_ended',
                'session_id': session_id,
                'timestamp': timezone.now().isoformat(),
            }
        )
    
    async def start_whiteboard(self, data):
        """Start whiteboard session"""
        whiteboard_data = data.get('whiteboard', {})
        
        # Create whiteboard session
        whiteboard = await self.create_whiteboard_session(whiteboard_data)
        
        if whiteboard:
            # Broadcast whiteboard info
            await self.channel_layer.group_send(
                f'classroom_{self.classroom_id}',
                {
                    'type': 'whiteboard_started',
                    'whiteboard_id': str(whiteboard.id),
                    'title': whiteboard.title,
                    'session_id': whiteboard.session_id,
                    'timestamp': timezone.now().isoformat(),
                }
            )
    
    async def end_whiteboard(self, data):
        """End whiteboard session"""
        whiteboard_id = data.get('whiteboard_id')
        
        # End whiteboard session
        await self.end_whiteboard_session(whiteboard_id)
        
        # Broadcast whiteboard end
        await self.channel_layer.group_send(
            f'classroom_{self.classroom_id}',
            {
                'type': 'whiteboard_ended',
                'whiteboard_id': whiteboard_id,
                'timestamp': timezone.now().isoformat(),
            }
        )
    
    # Database operations
    @database_sync_to_async
    def create_poll(self, poll_data):
        """Create poll in database"""
        from .models import Poll
        
        poll = Poll.objects.create(
            classroom_id=self.classroom_id,
            created_by=self.user,
            title=poll_data.get('title', ''),
            description=poll_data.get('description', ''),
            options=poll_data.get('options', []),
            is_anonymous=poll_data.get('is_anonymous', False),
            allow_multiple=poll_data.get('allow_multiple', False),
            show_results_immediately=poll_data.get('show_results_immediately', True),
            duration=poll_data.get('duration', 300),
        )
        
        return poll
    
    @database_sync_to_async
    def end_poll_db(self, poll_id):
        """End poll in database"""
        from .models import Poll
        
        try:
            poll = Poll.objects.get(id=poll_id, classroom_id=self.classroom_id)
            poll.is_active = False
            poll.ended_at = timezone.now()
            poll.update_results()
            poll.save()
            return poll
        except Poll.DoesNotExist:
            return None
    
    @database_sync_to_async
    def create_breakout_rooms(self, rooms_data):
        """Create breakout rooms"""
        from .models import BreakoutRoom
        
        rooms = []
        for room_data in rooms_data:
            room = BreakoutRoom.objects.create(
                classroom_id=self.classroom_id,
                created_by=self.user,
                name=room_data.get('name', ''),
                description=room_data.get('description', ''),
                max_participants=room_data.get('max_participants', 10),
                duration=room_data.get('duration', 900),
            )
            rooms.append({'id': str(room.id), 'name': room.name})
        
        return rooms
    
    @database_sync_to_async
    def get_breakout_assignments(self, room_id):
        """Get breakout room assignments (simplified)"""
        # In a real implementation, this would assign students to rooms
        # For now, return empty list
        return []
    
    @database_sync_to_async
    def create_screen_share_session(self, session_data):
        """Create screen share session"""
        from .models import ScreenShareSession
        import uuid
        
        session = ScreenShareSession.objects.create(
            classroom_id=self.classroom_id,
            started_by=self.user,
            session_id=str(uuid.uuid4()),
            title=session_data.get('title', 'Screen Share'),
            allow_control=session_data.get('allow_control', False),
            recording_enabled=session_data.get('recording_enabled', False),
        )
        
        # Add teacher as participant
        from .models import ScreenShareParticipant
        ScreenShareParticipant.objects.create(
            session=session,
            user=self.user,
            is_presenter=True,
            can_control=True
        )
        
        return session
    
    @database_sync_to_async
    def end_screen_share_session(self, session_id):
        """End screen share session"""
        from .models import ScreenShareSession
        
        try:
            session = ScreenShareSession.objects.get(
                id=session_id,
                classroom_id=self.classroom_id,
                started_by=self.user
            )
            session.end_session()
        except ScreenShareSession.DoesNotExist:
            pass
    
    @database_sync_to_async
    def create_whiteboard_session(self, whiteboard_data):
        """Create whiteboard session"""
        from .models import WhiteboardSession
        import uuid
        
        whiteboard = WhiteboardSession.objects.create(
            classroom_id=self.classroom_id,
            created_by=self.user,
            session_id=str(uuid.uuid4()),
            title=whiteboard_data.get('title', 'Whiteboard'),
            allow_drawing=whiteboard_data.get('allow_drawing', True),
            allow_editing=whiteboard_data.get('allow_editing', True),
        )
        
        # Add teacher as participant
        from .models import WhiteboardParticipant
        WhiteboardParticipant.objects.create(
            session=whiteboard,
            user=self.user,
            can_draw=True,
            can_edit=True
        )
        
        return whiteboard
    
    @database_sync_to_async
    def end_whiteboard_session(self, whiteboard_id):
        """End whiteboard session"""
        from .models import WhiteboardSession
        
        try:
            whiteboard = WhiteboardSession.objects.get(
                id=whiteboard_id,
                classroom_id=self.classroom_id,
                created_by=self.user
            )
            whiteboard.is_active = False
            whiteboard.save()
        except WhiteboardSession.DoesNotExist:
            pass

class ScreenShareConsumer(AsyncWebsocketConsumer):
    """WebSocket consumer for screen sharing"""
    
    async def connect(self):
        self.session_id = self.scope['url_route']['kwargs']['session_id']
        self.user = self.scope['user']
        self.room_group_name = f'screen_share_{self.session_id}'
        
        if not self.user.is_authenticated:
            await self.close()
            return
        
        # Check if session exists and user is part of classroom
        # if not await self.is_session_participant():
        #     await self.close(code=4003)
        #     return
        
        await self.channel_layer.group_add(
            self.room_group_name,
            self.channel_name
        )
        
        await self.accept()
        
        # Add participant
        await self.add_participant()
        
        logger.info(f"User {self.user.username} joined screen share {self.session_id}")
    
    async def disconnect(self, close_code):
        if hasattr(self, 'room_group_name'):
            await self.channel_layer.group_discard(
                self.room_group_name,
                self.channel_name
            )
            
            # Remove participant
            await self.remove_participant()
            
            logger.info(f"User {self.user.username} left screen share {self.session_id}")
    
    async def receive(self, text_data):
        """Receive screen share data"""
        try:
            data = json.loads(text_data)
            data_type = data.get('type')
            
            if data_type == 'screen_data':
                # Forward screen data to other participants
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'screen_data',
                        'data': data.get('data'),
                        'user_id': str(self.user.id),
                        'timestamp': timezone.now().isoformat(),
                    }
                )
            
            elif data_type == 'control_event':
                # Handle control events
                await self.handle_control_event(data)
        
        except Exception as e:
            logger.error(f"Error in screen share: {e}")
    
    async def screen_data(self, event):
        """Send screen data to WebSocket"""
        # Don't send back to sender
        if event.get('user_id') != str(self.user.id):
            await self.send(text_data=json.dumps(event))
    
    async def handle_control_event(self, data):
        """Handle control events (mouse, keyboard)"""
        # Check if user has control permission
        if await self.has_control_permission():
            # Forward control event
            await self.channel_layer.group_send(
                self.room_group_name,
                {
                    'type': 'control_event',
                    'event': data.get('event'),
                    'user_id': str(self.user.id),
                    'timestamp': timezone.now().isoformat(),
                }
            )
    
    @database_sync_to_async
    def is_session_participant(self):
        """Check if user can join screen share"""
        from .models import ScreenShareSession
        
        try:
            session = ScreenShareSession.objects.get(session_id=self.session_id)
            classroom = session.classroom
            
            return (
                classroom.teacher == self.user or
                classroom.students.filter(id=self.user.id).exists() or
                classroom.assistants.filter(id=self.user.id).exists()
            )
        except ScreenShareSession.DoesNotExist:
            return False
    
    @database_sync_to_async
    def add_participant(self):
        """Add user as screen share participant"""
        from .models import ScreenShareSession, ScreenShareParticipant
        
        try:
            session = ScreenShareSession.objects.get(session_id=self.session_id)
            ScreenShareParticipant.objects.get_or_create(
                session=session,
                user=self.user
            )
        except ScreenShareSession.DoesNotExist:
            pass
    
    @database_sync_to_async
    def remove_participant(self):
        """Remove user from screen share participants"""
        from .models import ScreenShareSession, ScreenShareParticipant
        
        try:
            session = ScreenShareSession.objects.get(session_id=self.session_id)
            participant = ScreenShareParticipant.objects.get(
                session=session,
                user=self.user
            )
            participant.leave()
        except (ScreenShareSession.DoesNotExist, ScreenShareParticipant.DoesNotExist):
            pass
    
    @database_sync_to_async
    def has_control_permission(self):
        """Check if user has control permission"""
        from .models import ScreenShareSession, ScreenShareParticipant
        
        try:
            session = ScreenShareSession.objects.get(session_id=self.session_id)
            participant = ScreenShareParticipant.objects.get(
                session=session,
                user=self.user
            )
            return participant.can_control
        except (ScreenShareSession.DoesNotExist, ScreenShareParticipant.DoesNotExist):
            return False

class WhiteboardConsumer(AsyncWebsocketConsumer):
    """WebSocket consumer for whiteboard"""
    
    async def connect(self):
        self.whiteboard_id = self.scope['url_route']['kwargs']['whiteboard_id']
        self.user = self.scope['user']
        self.room_group_name = f'whiteboard_{self.whiteboard_id}'
        
        if not self.user.is_authenticated:
            await self.close()
            return
        
        # Check if user can access whiteboard
        # if not await self.can_access_whiteboard():
        #     await self.close(code=4003)
        #     return
        
        await self.channel_layer.group_add(
            self.room_group_name,
            self.channel_name
        )
        
        await self.accept()
        
        # Add participant
        await self.add_participant()
        
        # Send current canvas state
        canvas_state = await self.get_canvas_state()
        await self.send(text_data=json.dumps({
            'type': 'canvas_state',
            'data': canvas_state,
            'timestamp': timezone.now().isoformat(),
        }))
        
        logger.info(f"User {self.user.username} joined whiteboard {self.whiteboard_id}")
    
    async def disconnect(self, close_code):
        if hasattr(self, 'room_group_name'):
            await self.channel_layer.group_discard(
                self.room_group_name,
                self.channel_name
            )
            
            # Update last active
            await self.update_last_active()
            
            logger.info(f"User {self.user.username} left whiteboard {self.whiteboard_id}")
    
    async def receive(self, text_data):
        """Receive whiteboard drawing data"""
        try:
            data = json.loads(text_data)
            action = data.get('action')
            drawing_data = data.get('data', {})
            
            # Check if user can draw
            if not await self.can_draw():
                return
            
            # Update whiteboard
            await self.update_whiteboard(action, drawing_data)
            
            # Broadcast to other participants
            await self.channel_layer.group_send(
                self.room_group_name,
                {
                    'type': 'drawing_update',
                    'action': action,
                    'data': drawing_data,
                    'user_id': str(self.user.id),
                    'timestamp': timezone.now().isoformat(),
                }
            )
        
        except Exception as e:
            logger.error(f"Error in whiteboard: {e}")
    
    async def drawing_update(self, event):
        """Send drawing update to WebSocket"""
        # Don't send back to sender
        if event.get('user_id') != str(self.user.id):
            await self.send(text_data=json.dumps(event))
    
    @database_sync_to_async
    def can_access_whiteboard(self):
        """Check if user can access whiteboard"""
        from .models import WhiteboardSession
        
        try:
            whiteboard = WhiteboardSession.objects.get(id=self.whiteboard_id)
            
            if whiteboard.is_public:
                return True
            
            classroom = whiteboard.classroom
            return (
                classroom.teacher == self.user or
                classroom.students.filter(id=self.user.id).exists() or
                classroom.assistants.filter(id=self.user.id).exists()
            )
        except WhiteboardSession.DoesNotExist:
            return False
    
    @database_sync_to_async
    def add_participant(self):
        """Add user as whiteboard participant"""
        from .models import WhiteboardSession, WhiteboardParticipant
        
        try:
            whiteboard = WhiteboardSession.objects.get(id=self.whiteboard_id)
            WhiteboardParticipant.objects.get_or_create(
                session=whiteboard,
                user=self.user
            )
        except WhiteboardSession.DoesNotExist:
            pass
    
    @database_sync_to_async
    def update_last_active(self):
        """Update participant's last active time"""
        from .models import WhiteboardSession, WhiteboardParticipant
        
        try:
            whiteboard = WhiteboardSession.objects.get(id=self.whiteboard_id)
            participant = WhiteboardParticipant.objects.get(
                session=whiteboard,
                user=self.user
            )
            participant.save()  # This will update last_active field
        except (WhiteboardSession.DoesNotExist, WhiteboardParticipant.DoesNotExist):
            pass
    
    @database_sync_to_async
    def get_canvas_state(self):
        """Get current canvas state"""
        from .models import WhiteboardSession
        
        try:
            whiteboard = WhiteboardSession.objects.get(id=self.whiteboard_id)
            return whiteboard.canvas_data
        except WhiteboardSession.DoesNotExist:
            return {}
    
    @database_sync_to_async
    def can_draw(self):
        """Check if user can draw on whiteboard"""
        from .models import WhiteboardSession, WhiteboardParticipant
        
        try:
            whiteboard = WhiteboardSession.objects.get(id=self.whiteboard_id)
            
            if not whiteboard.allow_drawing:
                return False
            
            participant = WhiteboardParticipant.objects.get(
                session=whiteboard,
                user=self.user
            )
            return participant.can_draw
        except (WhiteboardSession.DoesNotExist, WhiteboardParticipant.DoesNotExist):
            return False
    
    @database_sync_to_async
    def update_whiteboard(self, action, drawing_data):
        """Update whiteboard in database"""
        from .models import WhiteboardSession
        
        try:
            whiteboard = WhiteboardSession.objects.get(id=self.whiteboard_id)
            
            if action == 'draw':
                if 'paths' not in whiteboard.canvas_data:
                    whiteboard.canvas_data['paths'] = []
                whiteboard.canvas_data['paths'].append(drawing_data)
            
            elif action == 'clear':
                whiteboard.canvas_data = {}
            
            elif action == 'undo':
                if 'paths' in whiteboard.canvas_data and whiteboard.canvas_data['paths']:
                    whiteboard.canvas_data['paths'].pop()
            
            whiteboard.save()
            whiteboard.add_to_history({
                'action': action,
                'data': drawing_data,
                'user': self.user.username
            })
        
        except WhiteboardSession.DoesNotExist:
            pass

class BreakoutRoomConsumer(AsyncWebsocketConsumer):
    """WebSocket consumer for breakout rooms"""
    
    async def connect(self):
        self.room_id = self.scope['url_route']['kwargs']['room_id']
        self.user = self.scope['user']
        self.room_group_name = f'breakout_{self.room_id}'
        
        if not self.user.is_authenticated:
            await self.close()
            return
        
        # Check if user can join breakout room
        # if not await self.can_join_breakout_room():
        #     await self.close(code=4003)
        #     return
        
        await self.channel_layer.group_add(
            self.room_group_name,
            self.channel_name
        )
        
        await self.accept()
        
        # Add participant
        await self.add_participant()
        
        # Send room info
        room_info = await self.get_room_info()
        await self.send(text_data=json.dumps({
            'type': 'room_info',
            'room': room_info,
            'timestamp': timezone.now().isoformat(),
        }))
        
        # Notify other participants
        await self.channel_layer.group_send(
            self.room_group_name,
            {
                'type': 'participant_joined',
                'user': self.user.username,
                'user_id': str(self.user.id),
                'timestamp': timezone.now().isoformat(),
            }
        )
        
        logger.info(f"User {self.user.username} joined breakout room {self.room_id}")
    
    async def disconnect(self, close_code):
        if hasattr(self, 'room_group_name'):
            await self.channel_layer.group_discard(
                self.room_group_name,
                self.channel_name
            )
            
            # Remove participant
            await self.remove_participant()
            
            # Notify other participants
            await self.channel_layer.group_send(
                self.room_group_name,
                {
                    'type': 'participant_left',
                    'user': self.user.username,
                    'user_id': str(self.user.id),
                    'timestamp': timezone.now().isoformat(),
                }
            )
            
            logger.info(f"User {self.user.username} left breakout room {self.room_id}")
    
    async def receive(self, text_data):
        """Receive breakout room messages"""
        try:
            data = json.loads(text_data)
            message_type = data.get('type')
            
            if message_type == 'chat_message':
                message = data.get('message', '')
                
                # Save chat message
                chat_message = await self.save_breakout_chat(message)
                
                # Broadcast to room
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'breakout_chat',
                        'message': message,
                        'user': self.user.username,
                        'user_id': str(self.user.id),
                        'timestamp': chat_message.created_at.isoformat(),
                    }
                )
            
            elif message_type == 'raise_hand':
                # Broadcast raise hand
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'breakout_raise_hand',
                        'user': self.user.username,
                        'user_id': str(self.user.id),
                        'timestamp': timezone.now().isoformat(),
                    }
                )
        
        except Exception as e:
            logger.error(f"Error in breakout room: {e}")
    
    async def participant_joined(self, event):
        """Send participant joined notification"""
        await self.send(text_data=json.dumps(event))
    
    async def participant_left(self, event):
        """Send participant left notification"""
        await self.send(text_data=json.dumps(event))
    
    async def breakout_chat(self, event):
        """Send breakout chat message"""
        await self.send(text_data=json.dumps(event))
    
    async def breakout_raise_hand(self, event):
        """Send raise hand notification"""
        await self.send(text_data=json.dumps(event))
    
    @database_sync_to_async
    def can_join_breakout_room(self):
        """Check if user can join breakout room"""
        from .models import BreakoutRoom
        
        try:
            room = BreakoutRoom.objects.get(id=self.room_id)
            
            # Check if room is active
            if not room.is_ongoing:
                return False
            
            # Check if room is full
            if room.participant_count >= room.max_participants:
                return False
            
            # Check if user is in classroom
            classroom = room.classroom
            return (
                classroom.teacher == self.user or
                classroom.students.filter(id=self.user.id).exists() or
                classroom.assistants.filter(id=self.user.id).exists()
            )
        except BreakoutRoom.DoesNotExist:
            return False
    
    @database_sync_to_async
    def add_participant(self):
        """Add user as breakout room participant"""
        from .models import BreakoutRoom, BreakoutRoomParticipant
        
        try:
            room = BreakoutRoom.objects.get(id=self.room_id)
            BreakoutRoomParticipant.objects.get_or_create(
                room=room,
                user=self.user
            )
        except BreakoutRoom.DoesNotExist:
            pass
    
    @database_sync_to_async
    def remove_participant(self):
        """Remove user from breakout room"""
        from .models import BreakoutRoom, BreakoutRoomParticipant
        
        try:
            room = BreakoutRoom.objects.get(id=self.room_id)
            participant = BreakoutRoomParticipant.objects.get(
                room=room,
                user=self.user
            )
            participant.leave()
        except (BreakoutRoom.DoesNotExist, BreakoutRoomParticipant.DoesNotExist):
            pass
    
    @database_sync_to_async
    def get_room_info(self):
        """Get breakout room information"""
        from .models import BreakoutRoom
        
        try:
            room = BreakoutRoom.objects.get(id=self.room_id)
            return {
                'id': str(room.id),
                'name': room.name,
                'description': room.description,
                'duration': room.duration,
                'started_at': room.started_at.isoformat(),
                'participant_count': room.participant_count,
            }
        except BreakoutRoom.DoesNotExist:
            return {}
    
    @database_sync_to_async
    def save_breakout_chat(self, message):
        """Save breakout chat message"""
        from .models import ChatMessage
        
        chat_message = ChatMessage.objects.create(
            classroom_id=self.room.classroom_id if hasattr(self, 'room') else None,
            user=self.user,
            message=message,
            message_type='text'
        )
        
        return chat_message