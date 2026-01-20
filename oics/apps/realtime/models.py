from datetime import timezone
from django.db import models
from django.utils.translation import gettext_lazy as _
from oics.apps.core.models import BaseModel

class ChatMessage(BaseModel):
    """Chat messages for classrooms"""
    classroom = models.ForeignKey('classroom.Classroom', on_delete=models.CASCADE, related_name='chat_messages')
    user = models.ForeignKey('users.User', on_delete=models.CASCADE)
    message = models.TextField()
    
    # Message type
    message_type = models.CharField(
        max_length=20,
        choices=(
            ('text', 'Text'),
            ('image', 'Image'),
            ('file', 'File'),
            ('system', 'System'),
            ('announcement', 'Announcement'),
        ),
        default='text'
    )
    
    # For media messages
    media_file = models.ForeignKey('media.MediaFile', on_delete=models.SET_NULL, null=True, blank=True)
    
    # Reply to another message
    parent = models.ForeignKey('self', on_delete=models.CASCADE, null=True, blank=True, related_name='replies')
    
    # Moderation
    is_edited = models.BooleanField(default=False)
    edited_at = models.DateTimeField(null=True, blank=True)
    is_hidden = models.BooleanField(default=False)
    hidden_by = models.ForeignKey(
        'users.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='hidden_messages'
    )
    
    # Reactions
    reactions = models.JSONField(default=dict, blank=True)  # {emoji: [user_ids]}
    
    # Read receipts
    read_by = models.ManyToManyField('users.User', through='ChatMessageRead', related_name='read_messages')
    
    class Meta:
        verbose_name = _('Chat Message')
        verbose_name_plural = _('Chat Messages')
        ordering = ['created_at']
        indexes = [
            models.Index(fields=['classroom', 'created_at']),
            models.Index(fields=['user', 'created_at']),
            models.Index(fields=['message_type']),
        ]
    
    def __str__(self):
        return f"{self.user}: {self.message[:50]}"
    
    def add_reaction(self, user, emoji):
        """Add reaction to message"""
        if emoji not in self.reactions:
            self.reactions[emoji] = []
        
        if user.id not in self.reactions[emoji]:
            self.reactions[emoji].append(user.id)
            self.save()
    
    def remove_reaction(self, user, emoji):
        """Remove reaction from message"""
        if emoji in self.reactions and user.id in self.reactions[emoji]:
            self.reactions[emoji].remove(user.id)
            
            # Remove emoji if no reactions left
            if not self.reactions[emoji]:
                del self.reactions[emoji]
            
            self.save()
    
    def mark_as_read(self, user):
        """Mark message as read by user"""
        ChatMessageRead.objects.get_or_create(
            message=self,
            user=user,
            defaults={'read_at': timezone.now()}
        )

class ChatMessageRead(BaseModel):
    """Track read messages"""
    message = models.ForeignKey(ChatMessage, on_delete=models.CASCADE)
    user = models.ForeignKey('users.User', on_delete=models.CASCADE)
    read_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        unique_together = ['message', 'user']
        indexes = [
            models.Index(fields=['message', 'user']),
            models.Index(fields=['read_at']),
        ]
    
    def __str__(self):
        return f"{self.user} read message {self.message.id}"

class Poll(BaseModel):
    """Live polls for classrooms"""
    classroom = models.ForeignKey('classroom.Classroom', on_delete=models.CASCADE, related_name='polls')
    created_by = models.ForeignKey('users.User', on_delete=models.CASCADE)
    
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    options = models.JSONField(default=list)  # [{'id': 1, 'text': 'Option 1'}, ...]
    
    # Settings
    is_anonymous = models.BooleanField(default=False)
    allow_multiple = models.BooleanField(default=False)
    show_results_immediately = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)
    
    # Timing
    duration = models.IntegerField(default=300)  # in seconds
    started_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    
    # Results
    results = models.JSONField(default=dict, blank=True)
    total_votes = models.IntegerField(default=0)
    
    class Meta:
        verbose_name = _('Poll')
        verbose_name_plural = _('Polls')
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['classroom', 'is_active']),
            models.Index(fields=['started_at', 'ended_at']),
        ]
    
    def __str__(self):
        return self.title
    
    @property
    def is_ongoing(self):
        if not self.is_active:
            return False
        
        if self.ended_at and timezone.now() > self.ended_at:
            return False
        
        if self.duration:
            elapsed = (timezone.now() - self.started_at).seconds
            return elapsed < self.duration
        
        return True
    
    def vote(self, user, option_ids):
        """Record vote"""
        from .models import PollVote
        
        # Check if user already voted
        if not self.allow_multiple:
            existing_vote = PollVote.objects.filter(poll=self, user=user).exists()
            if existing_vote:
                return False, "Already voted"
        
        # Record vote(s)
        if isinstance(option_ids, list):
            for option_id in option_ids:
                PollVote.objects.create(
                    poll=self,
                    user=user,
                    option_id=option_id
                )
        else:
            PollVote.objects.create(
                poll=self,
                user=user,
                option_id=option_ids
            )
        
        # Update results
        self.update_results()
        
        return True, "Vote recorded"
    
    def update_results(self):
        """Update poll results"""
        from .models import PollVote
        from django.db.models import Count
        
        # Count votes per option
        votes = PollVote.objects.filter(poll=self).values('option_id').annotate(
            count=Count('id')
        )
        
        self.total_votes = sum(vote['count'] for vote in votes)
        
        # Calculate percentages
        self.results = {}
        for vote in votes:
            percentage = (vote['count'] / self.total_votes * 100) if self.total_votes > 0 else 0
            self.results[str(vote['option_id'])] = {
                'count': vote['count'],
                'percentage': round(percentage, 2)
            }
        
        self.save()

class PollVote(BaseModel):
    """Individual poll votes"""
    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, related_name='votes')
    user = models.ForeignKey('users.User', on_delete=models.CASCADE)
    option_id = models.IntegerField()
    voted_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        unique_together = ['poll', 'user', 'option_id']
        indexes = [
            models.Index(fields=['poll', 'user']),
            models.Index(fields=['option_id']),
        ]
    
    def __str__(self):
        return f"{self.user} voted for option {self.option_id}"

class ScreenShareSession(BaseModel):
    """Screen sharing sessions"""
    classroom = models.ForeignKey('classroom.Classroom', on_delete=models.CASCADE, related_name='screen_shares')
    started_by = models.ForeignKey('users.User', on_delete=models.CASCADE, related_name='started_screen_shares')
    
    # Session info
    session_id = models.CharField(max_length=100, unique=True)
    title = models.CharField(max_length=200, blank=True)
    
    # Status
    is_active = models.BooleanField(default=True)
    started_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    
    # Participants
    participants = models.ManyToManyField('users.User', through='ScreenShareParticipant', related_name='screen_shares')
    
    # Settings
    allow_control = models.BooleanField(default=False)
    recording_enabled = models.BooleanField(default=False)
    
    # Recording
    recording_file = models.ForeignKey('media.MediaFile', on_delete=models.SET_NULL, null=True, blank=True)
    
    class Meta:
        verbose_name = _('Screen Share Session')
        verbose_name_plural = _('Screen Share Sessions')
        ordering = ['-started_at']
        indexes = [
            models.Index(fields=['classroom', 'is_active']),
            models.Index(fields=['session_id']),
        ]
    
    def __str__(self):
        return f"Screen share: {self.title or self.session_id}"
    
    def end_session(self):
        """End screen sharing session"""
        self.is_active = False
        self.ended_at = timezone.now()
        self.save()
    
    @property
    def participant_count(self):
        return self.participants.count()

class ScreenShareParticipant(BaseModel):
    """Screen sharing participants"""
    session = models.ForeignKey(ScreenShareSession, on_delete=models.CASCADE)
    user = models.ForeignKey('users.User', on_delete=models.CASCADE)
    joined_at = models.DateTimeField(auto_now_add=True)
    left_at = models.DateTimeField(null=True, blank=True)
    is_presenter = models.BooleanField(default=False)
    
    # Permissions
    can_control = models.BooleanField(default=False)
    
    # Stats
    connection_time = models.IntegerField(default=0)  # in seconds
    
    class Meta:
        unique_together = ['session', 'user']
        indexes = [
            models.Index(fields=['session', 'user']),
        ]
    
    def __str__(self):
        return f"{self.user} in {self.session}"
    
    def leave(self):
        """Mark participant as left"""
        self.left_at = timezone.now()
        self.connection_time = (self.left_at - self.joined_at).seconds
        self.save()

class WhiteboardSession(BaseModel):
    """Interactive whiteboard sessions"""
    classroom = models.ForeignKey('classroom.Classroom', on_delete=models.CASCADE, related_name='whiteboards')
    created_by = models.ForeignKey('users.User', on_delete=models.CASCADE)
    
    # Session info
    session_id = models.CharField(max_length=100, unique=True)
    title = models.CharField(max_length=200)
    
    # Whiteboard data
    canvas_data = models.JSONField(default=dict, blank=True)
    
    # Status
    is_active = models.BooleanField(default=True)
    is_public = models.BooleanField(default=True)
    
    # Participants
    participants = models.ManyToManyField('users.User', through='WhiteboardParticipant', related_name='whiteboards')
    
    # Settings
    allow_drawing = models.BooleanField(default=True)
    allow_editing = models.BooleanField(default=True)
    
    # History
    history = models.JSONField(default=list, blank=True)
    
    class Meta:
        verbose_name = _('Whiteboard Session')
        verbose_name_plural = _('Whiteboard Sessions')
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['classroom', 'is_active']),
            models.Index(fields=['session_id']),
        ]
    
    def __str__(self):
        return f"Whiteboard: {self.title}"
    
    def add_to_history(self, action):
        """Add action to history"""
        if not self.history:
            self.history = []
        
        self.history.append({
            'action': action,
            'timestamp': timezone.now().isoformat(),
            'user': self.created_by.username
        })
        
        # Keep only last 1000 actions
        if len(self.history) > 1000:
            self.history = self.history[-1000:]
        
        self.save()

class WhiteboardParticipant(BaseModel):
    """Whiteboard participants"""
    session = models.ForeignKey(WhiteboardSession, on_delete=models.CASCADE)
    user = models.ForeignKey('users.User', on_delete=models.CASCADE)
    joined_at = models.DateTimeField(auto_now_add=True)
    last_active = models.DateTimeField(auto_now=True)
    
    # Permissions
    can_draw = models.BooleanField(default=True)
    can_edit = models.BooleanField(default=False)
    
    # Drawing tools
    tool = models.CharField(max_length=50, default='pen')
    color = models.CharField(max_length=20, default='#000000')
    thickness = models.IntegerField(default=2)
    
    class Meta:
        unique_together = ['session', 'user']
        indexes = [
            models.Index(fields=['session', 'user']),
            models.Index(fields=['last_active']),
        ]
    
    def __str__(self):
        return f"{self.user} in whiteboard {self.session}"

class BreakoutRoom(BaseModel):
    """Breakout rooms for group discussions"""
    classroom = models.ForeignKey('classroom.Classroom', on_delete=models.CASCADE, related_name='breakout_rooms')
    created_by = models.ForeignKey('users.User', on_delete=models.CASCADE)
    
    # Room info
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    
    # Settings
    max_participants = models.IntegerField(default=10)
    is_active = models.BooleanField(default=True)
    duration = models.IntegerField(default=900)  # 15 minutes default
    
    # Timing
    started_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    
    # Participants
    participants = models.ManyToManyField('users.User', through='BreakoutRoomParticipant', related_name='breakout_rooms')
    
    # Chat
    chat_enabled = models.BooleanField(default=True)
    
    class Meta:
        verbose_name = _('Breakout Room')
        verbose_name_plural = _('Breakout Rooms')
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['classroom', 'is_active']),
            models.Index(fields=['started_at', 'ended_at']),
        ]
    
    def __str__(self):
        return f"Breakout: {self.name}"
    
    @property
    def is_ongoing(self):
        if not self.is_active:
            return False
        
        if self.ended_at and timezone.now() > self.ended_at:
            return False
        
        if self.duration:
            elapsed = (timezone.now() - self.started_at).seconds
            return elapsed < self.duration
        
        return True
    
    @property
    def participant_count(self):
        return self.participants.count()
    
    def end_room(self):
        """End breakout room"""
        self.is_active = False
        self.ended_at = timezone.now()
        self.save()

class BreakoutRoomParticipant(BaseModel):
    """Breakout room participants"""
    room = models.ForeignKey(BreakoutRoom, on_delete=models.CASCADE)
    user = models.ForeignKey('users.User', on_delete=models.CASCADE)
    joined_at = models.DateTimeField(auto_now_add=True)
    left_at = models.DateTimeField(null=True, blank=True)
    
    # Role
    is_leader = models.BooleanField(default=False)
    
    class Meta:
        unique_together = ['room', 'user']
        indexes = [
            models.Index(fields=['room', 'user']),
        ]
    
    def __str__(self):
        return f"{self.user} in {self.room}"
    
    def leave(self):
        """Mark participant as left"""
        self.left_at = timezone.now()
        self.save()

class LiveEvent(BaseModel):
    """Live events/announcements"""
    classroom = models.ForeignKey('classroom.Classroom', on_delete=models.CASCADE, related_name='live_events')
    created_by = models.ForeignKey('users.User', on_delete=models.CASCADE)
    
    # Event info
    title = models.CharField(max_length=200)
    content = models.TextField()
    event_type = models.CharField(
        max_length=20,
        choices=(
            ('announcement', 'Announcement'),
            ('reminder', 'Reminder'),
            ('deadline', 'Deadline'),
            ('quiz_start', 'Quiz Start'),
            ('poll_start', 'Poll Start'),
            ('lecture_start', 'Lecture Start'),
            ('break_start', 'Break Start'),
            ('custom', 'Custom'),
        ),
        default='announcement'
    )
    
    # Timing
    scheduled_for = models.DateTimeField()
    duration = models.IntegerField(default=300)  # 5 minutes default
    
    # Status
    is_active = models.BooleanField(default=True)
    is_recurring = models.BooleanField(default=False)
    recurrence_pattern = models.JSONField(default=dict, blank=True)
    
    # Audience
    audience = models.CharField(
        max_length=20,
        choices=(
            ('all', 'All'),
            ('students', 'Students Only'),
            ('teachers', 'Teachers Only'),
            ('specific', 'Specific Users'),
        ),
        default='all'
    )
    specific_users = models.ManyToManyField('users.User', blank=True, related_name='specific_events')
    
    # Actions
    action_url = models.URLField(blank=True)
    action_text = models.CharField(max_length=100, blank=True)
    
    # Tracking
    views = models.IntegerField(default=0)
    acknowledged_by = models.ManyToManyField('users.User', through='EventAcknowledgment', related_name='acknowledged_events')
    
    class Meta:
        verbose_name = _('Live Event')
        verbose_name_plural = _('Live Events')
        ordering = ['-scheduled_for']
        indexes = [
            models.Index(fields=['classroom', 'is_active']),
            models.Index(fields=['scheduled_for']),
            models.Index(fields=['event_type']),
        ]
    
    def __str__(self):
        return f"Event: {self.title}"
    
    @property
    def is_upcoming(self):
        return timezone.now() < self.scheduled_for
    
    @property
    def is_ongoing(self):
        now = timezone.now()
        return (
            self.is_active and
            now >= self.scheduled_for and
            now <= self.scheduled_for + timezone.timedelta(seconds=self.duration)
        )
    
    def increment_views(self):
        """Increment view count"""
        self.views += 1
        self.save(update_fields=['views'])
    
    def acknowledge(self, user):
        """Acknowledge event"""
        EventAcknowledgment.objects.get_or_create(
            event=self,
            user=user,
            defaults={'acknowledged_at': timezone.now()}
        )

class EventAcknowledgment(BaseModel):
    """Event acknowledgments"""
    event = models.ForeignKey(LiveEvent, on_delete=models.CASCADE)
    user = models.ForeignKey('users.User', on_delete=models.CASCADE)
    acknowledged_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        unique_together = ['event', 'user']
        indexes = [
            models.Index(fields=['event', 'user']),
            models.Index(fields=['acknowledged_at']),
        ]
    
    def __str__(self):
        return f"{self.user} acknowledged {self.event}"

class RealtimeAnalytics(BaseModel):
    """Real-time analytics tracking"""
    classroom = models.ForeignKey('classroom.Classroom', on_delete=models.CASCADE, related_name='realtime_analytics')
    
    # Connection stats
    active_connections = models.IntegerField(default=0)
    total_connections_today = models.IntegerField(default=0)
    
    # Message stats
    messages_sent = models.IntegerField(default=0)
    messages_sent_today = models.IntegerField(default=0)
    
    # Activity stats
    active_users = models.JSONField(default=list, blank=True)
    last_activity = models.DateTimeField(auto_now=True)
    
    # Performance
    average_response_time = models.FloatField(default=0.0)  # in milliseconds
    peak_connections = models.IntegerField(default=0)
    
    # Date tracking
    date = models.DateField(auto_now_add=True)
    
    class Meta:
        verbose_name = _('Realtime Analytics')
        verbose_name_plural = _('Realtime Analytics')
        unique_together = ['classroom', 'date']
        indexes = [
            models.Index(fields=['classroom', 'date']),
            models.Index(fields=['date']),
        ]
    
    def __str__(self):
        return f"Analytics for {self.classroom} on {self.date}"
    
    def update_connections(self, increment=1):
        """Update connection counts"""
        self.active_connections = max(0, self.active_connections + increment)
        if increment > 0:
            self.total_connections_today += 1
            self.peak_connections = max(self.peak_connections, self.active_connections)
        self.save()
    
    def update_messages(self):
        """Update message counts"""
        self.messages_sent += 1
        self.messages_sent_today += 1
        self.save()
    
    def update_active_user(self, user_id, add=True):
        """Update active users list"""
        if add:
            if user_id not in self.active_users:
                self.active_users.append(user_id)
        else:
            if user_id in self.active_users:
                self.active_users.remove(user_id)
        self.save()