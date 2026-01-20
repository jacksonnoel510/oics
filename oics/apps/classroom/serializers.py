from rest_framework import serializers
from django.utils import timezone

from oics.apps.users.models import User
from .models import (
    Classroom, Lecture, Assignment, Quiz, Question,
    Attendance, Notice, Discussion, DiscussionReply,
    ClassroomEnrollmentRequest, AssignmentSubmission,
    QuizAttempt, AssignmentGroup
)
from oics.apps.users.serializers import UserSerializer

class ClassroomSerializer(serializers.ModelSerializer):
    """Serializer for Classroom model"""
    teacher = UserSerializer(read_only=True)
    teacher_id = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(user_type='teacher'),
        write_only=True,
        source='teacher'
    )
    student_count = serializers.IntegerField(read_only=True)
    assistant_count = serializers.IntegerField(read_only=True)
    is_active_session = serializers.BooleanField(read_only=True)
    upcoming_sessions = serializers.SerializerMethodField()
    
    class Meta:
        model = Classroom
        fields = [
            'id', 'code', 'name', 'description',
            'teacher', 'teacher_id', 'students', 'assistants',
            'max_students', 'is_public', 'requires_approval',
            'schedule', 'start_date', 'end_date',
            'meeting_link', 'meeting_password',
            'grading_system', 'passing_grade',
            'settings',
            'student_count', 'assistant_count',
            'total_lectures', 'total_assignments', 'total_quizzes',
            'is_active', 'is_active_session', 'upcoming_sessions',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'code', 'student_count', 'assistant_count',
            'total_lectures', 'total_assignments', 'total_quizzes',
            'created_at', 'updated_at'
        ]
    
    def get_upcoming_sessions(self, obj):
        return obj.get_upcoming_sessions(days=7)
    
    def validate(self, data):
        """Validate classroom data"""
        # Check end date is after start date
        if data.get('end_date') and data.get('start_date'):
            if data['end_date'] < data['start_date']:
                raise serializers.ValidationError({
                    'end_date': 'End date must be after start date'
                })
        
        # Validate schedule format
        schedule = data.get('schedule', [])
        if schedule:
            required_fields = ['day', 'start_time', 'end_time']
            days = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']
            
            for session in schedule:
                # Check required fields
                for field in required_fields:
                    if field not in session:
                        raise serializers.ValidationError({
                            'schedule': f'Each session must have {field} field'
                        })
                
                # Check day is valid
                if session['day'].lower() not in days:
                    raise serializers.ValidationError({
                        'schedule': f"Invalid day: {session['day']}. Must be one of {days}"
                    })
                
                # Check time format
                try:
                    start = timezone.datetime.strptime(session['start_time'], '%H:%M').time()
                    end = timezone.datetime.strptime(session['end_time'], '%H:%M').time()
                    
                    if start >= end:
                        raise serializers.ValidationError({
                            'schedule': f"Start time must be before end time for {session['day']}"
                        })
                except ValueError:
                    raise serializers.ValidationError({
                        'schedule': f"Invalid time format. Use HH:MM for {session['day']}"
                    })
        
        return data

class ClassroomDetailSerializer(ClassroomSerializer):
    """Detailed serializer for Classroom"""
    students = UserSerializer(many=True, read_only=True)
    assistants = UserSerializer(many=True, read_only=True)
    
    class Meta(ClassroomSerializer.Meta):
        fields = ClassroomSerializer.Meta.fields + ['students', 'assistants']

class LectureSerializer(serializers.ModelSerializer):
    """Serializer for Lecture model"""
    classroom = ClassroomSerializer(read_only=True)
    classroom_id = serializers.PrimaryKeyRelatedField(
        queryset=Classroom.objects.all(),
        write_only=True,
        source='classroom'
    )
    formatted_duration = serializers.CharField(read_only=True)
    formatted_file_size = serializers.CharField(read_only=True)
    is_available = serializers.BooleanField(read_only=True)
    
    class Meta:
        model = Lecture
        fields = [
            'id', 'classroom', 'classroom_id', 'title', 'description', 'content',
            'lecture_type', 'media_file', 'thumbnail', 'external_url',
            'duration', 'formatted_duration',
            'file_size', 'formatted_file_size', 'file_format',
            'order', 'section',
            'is_published', 'published_at', 'publish_schedule',
            'is_preview', 'requires_completion',
            'completion_criteria', 'metadata',
            'view_count', 'download_count', 'average_rating',
            'is_available', 'formatted_duration', 'formatted_file_size',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'view_count', 'download_count', 'average_rating',
            'file_size', 'file_format', 'published_at',
            'created_at', 'updated_at'
        ]
    
    def validate(self, data):
        """Validate lecture data"""
        lecture_type = data.get('lecture_type')
        
        # Check required fields based on lecture type
        if lecture_type == 'video' or lecture_type == 'audio' or lecture_type == 'document':
            if not data.get('media_file'):
                raise serializers.ValidationError({
                    'media_file': f'Media file is required for {lecture_type} lectures'
                })
        
        elif lecture_type == 'link':
            if not data.get('external_url'):
                raise serializers.ValidationError({
                    'external_url': 'External URL is required for link lectures'
                })
        
        elif lecture_type == 'text':
            if not data.get('content'):
                raise serializers.ValidationError({
                    'content': 'Content is required for text lectures'
                })
        
        # Check publish schedule is in future
        publish_schedule = data.get('publish_schedule')
        if publish_schedule and publish_schedule <= timezone.now():
            raise serializers.ValidationError({
                'publish_schedule': 'Publish schedule must be in the future'
            })
        
        return data
    
    def create(self, validated_data):
        """Create lecture with auto-increment order"""
        classroom = validated_data['classroom']
        
        # Set order as last in classroom if not provided
        if 'order' not in validated_data or validated_data['order'] is None:
            last_lecture = Lecture.objects.filter(
                classroom=classroom
            ).order_by('-order').first()
            
            validated_data['order'] = last_lecture.order + 1 if last_lecture else 0
        
        # Update classroom lecture count
        classroom.total_lectures += 1
        classroom.save(update_fields=['total_lectures'])
        
        return super().create(validated_data)
    
    def update(self, instance, validated_data):
        """Update lecture"""
        # Handle publishing
        if 'is_published' in validated_data:
            if validated_data['is_published'] and not instance.is_published:
                validated_data['published_at'] = timezone.now()
        
        return super().update(instance, validated_data)

class AssignmentSerializer(serializers.ModelSerializer):
    """Serializer for Assignment model"""
    classroom = ClassroomSerializer(read_only=True)
    classroom_id = serializers.PrimaryKeyRelatedField(
        queryset=Classroom.objects.all(),
        write_only=True,
        source='classroom'
    )
    is_published = serializers.BooleanField(read_only=True)
    is_active = serializers.BooleanField(read_only=True)
    is_late_submission = serializers.BooleanField(read_only=True)
    
    class Meta:
        model = Assignment
        fields = [
            'id', 'classroom', 'classroom_id', 'title', 'description',
            'submission_type', 'allowed_file_types', 'max_file_size', 'max_files',
            'publish_date', 'due_date', 'allow_late_submission',
            'late_submission_deadline', 'late_submission_penalty',
            'total_points', 'grading_rubric',
            'is_group_assignment', 'max_group_size',
            'requires_peer_review', 'peer_review_deadline',
            'total_submissions', 'average_score',
            'is_published', 'is_active', 'is_late_submission',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'total_submissions', 'average_score',
            'created_at', 'updated_at'
        ]
    
    def validate(self, data):
        """Validate assignment data"""
        # Check due date is after publish date
        due_date = data.get('due_date')
        publish_date = data.get('publish_date', timezone.now())
        
        if due_date and due_date <= publish_date:
            raise serializers.ValidationError({
                'due_date': 'Due date must be after publish date'
            })
        
        # Check late submission deadline is after due date
        late_deadline = data.get('late_submission_deadline')
        if late_deadline and late_deadline <= due_date:
            raise serializers.ValidationError({
                'late_submission_deadline': 'Late submission deadline must be after due date'
            })
        
        # Check peer review deadline is after due date
        peer_review_deadline = data.get('peer_review_deadline')
        if peer_review_deadline and peer_review_deadline <= due_date:
            raise serializers.ValidationError({
                'peer_review_deadline': 'Peer review deadline must be after due date'
            })
        
        return data
    
    def create(self, validated_data):
        """Create assignment"""
        assignment = super().create(validated_data)
        
        # Update classroom assignment count
        assignment.classroom.total_assignments += 1
        assignment.classroom.save(update_fields=['total_assignments'])
        
        return assignment

class QuizSerializer(serializers.ModelSerializer):
    """Serializer for Quiz model"""
    classroom = ClassroomSerializer(read_only=True)
    classroom_id = serializers.PrimaryKeyRelatedField(
        queryset=Classroom.objects.all(),
        write_only=True,
        source='classroom'
    )
    is_active = serializers.BooleanField(read_only=True)
    is_upcoming = serializers.BooleanField(read_only=True)
    is_ended = serializers.BooleanField(read_only=True)
    question_count = serializers.IntegerField(read_only=True)
    
    class Meta:
        model = Quiz
        fields = [
            'id', 'classroom', 'classroom_id', 'title', 'description',
            'start_time', 'end_time', 'time_limit',
            'quiz_type', 'max_attempts',
            'show_correct_answers', 'show_results_immediately',
            'shuffle_questions', 'shuffle_answers',
            'total_points', 'passing_score',
            'require_password', 'password',
            'total_attempts', 'average_score',
            'is_active', 'is_upcoming', 'is_ended', 'question_count',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'total_attempts', 'average_score',
            'created_at', 'updated_at'
        ]
        extra_kwargs = {
            'password': {'write_only': True}
        }
    
    def validate(self, data):
        """Validate quiz data"""
        # Check end time is after start time
        end_time = data.get('end_time')
        start_time = data.get('start_time')
        
        if end_time and start_time and end_time <= start_time:
            raise serializers.ValidationError({
                'end_time': 'End time must be after start time'
            })
        
        # Check time limit is reasonable
        time_limit = data.get('time_limit', 0)
        if time_limit < 0:
            raise serializers.ValidationError({
                'time_limit': 'Time limit must be 0 or positive'
            })
        if time_limit > 240:  # 4 hours max
            raise serializers.ValidationError({
                'time_limit': 'Time limit cannot exceed 240 minutes (4 hours)'
            })
        
        return data
    
    def create(self, validated_data):
        """Create quiz"""
        quiz = super().create(validated_data)
        
        # Update classroom quiz count
        quiz.classroom.total_quizzes += 1
        quiz.classroom.save(update_fields=['total_quizzes'])
        
        return quiz

class QuestionSerializer(serializers.ModelSerializer):
    """Serializer for Question model"""
    quiz = QuizSerializer(read_only=True)
    quiz_id = serializers.PrimaryKeyRelatedField(
        queryset=Quiz.objects.all(),
        write_only=True,
        source='quiz'
    )
    
    class Meta:
        model = Question
        fields = [
            'id', 'quiz', 'quiz_id', 'question_type', 'text', 'image',
            'points', 'order', 'explanation',
            'options', 'correct_answer', 'matching_pairs',
            'is_required',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']
    
    def validate(self, data):
        """Validate question data"""
        question_type = data.get('question_type')
        
        # Validate based on question type
        if question_type in ['multiple_choice', 'true_false']:
            options = data.get('options', [])
            correct_answer = data.get('correct_answer', [])
            
            if not options:
                raise serializers.ValidationError({
                    'options': 'Options are required for multiple choice/true false questions'
                })
            
            if not correct_answer:
                raise serializers.ValidationError({
                    'correct_answer': 'Correct answer is required for multiple choice/true false questions'
                })
            
            # Check correct answers are valid indices
            if isinstance(correct_answer, list):
                for ans in correct_answer:
                    if not isinstance(ans, int) or ans < 0 or ans >= len(options):
                        raise serializers.ValidationError({
                            'correct_answer': f'Invalid correct answer index: {ans}'
                        })
            else:
                if not isinstance(correct_answer, int) or correct_answer < 0 or correct_answer >= len(options):
                    raise serializers.ValidationError({
                        'correct_answer': f'Invalid correct answer index: {correct_answer}'
                    })
        
        elif question_type == 'short_answer':
            correct_answer = data.get('correct_answer', [])
            if not correct_answer:
                raise serializers.ValidationError({
                    'correct_answer': 'Correct answer(s) are required for short answer questions'
                })
        
        elif question_type == 'matching':
            matching_pairs = data.get('matching_pairs', [])
            if not matching_pairs:
                raise serializers.ValidationError({
                    'matching_pairs': 'Matching pairs are required for matching questions'
                })
            
            # Validate matching pairs format
            for pair in matching_pairs:
                if 'left' not in pair or 'right' not in pair:
                    raise serializers.ValidationError({
                        'matching_pairs': 'Each pair must have "left" and "right" fields'
                    })
        
        elif question_type == 'ordering':
            correct_answer = data.get('correct_answer', [])
            if not correct_answer:
                raise serializers.ValidationError({
                    'correct_answer': 'Correct order is required for ordering questions'
                })
        
        elif question_type == 'fill_blank':
            correct_answer = data.get('correct_answer', [])
            if not correct_answer:
                raise serializers.ValidationError({
                    'correct_answer': 'Correct answers are required for fill in blank questions'
                })
        
        return data

class AttendanceSerializer(serializers.ModelSerializer):
    """Serializer for Attendance model"""
    classroom = ClassroomSerializer(read_only=True)
    classroom_id = serializers.PrimaryKeyRelatedField(
        queryset=Classroom.objects.all(),
        write_only=True,
        source='classroom'
    )
    student = UserSerializer(read_only=True)
    student_id = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(user_type='student'),
        write_only=True,
        source='student'
    )
    lecture = LectureSerializer(read_only=True)
    lecture_id = serializers.PrimaryKeyRelatedField(
        queryset=Lecture.objects.all(),
        write_only=True,
        source='lecture',
        required=False,
        allow_null=True
    )
    duration = serializers.FloatField(read_only=True)
    is_late = serializers.BooleanField(read_only=True)
    
    class Meta:
        model = Attendance
        fields = [
            'id', 'classroom', 'classroom_id', 'lecture', 'lecture_id',
            'student', 'student_id', 'date', 'status',
            'check_in_time', 'check_out_time', 'duration',
            'check_in_method', 'device_info', 'ip_address', 'location',
            'notes', 'verified_by', 'is_late',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'duration', 'verified_by', 'created_at', 'updated_at'
        ]
    
    def validate(self, data):
        """Validate attendance data"""
        # Check check-out time is after check-in time
        check_out_time = data.get('check_out_time')
        check_in_time = data.get('check_in_time', timezone.now())
        
        if check_out_time and check_out_time <= check_in_time:
            raise serializers.ValidationError({
                'check_out_time': 'Check-out time must be after check-in time'
            })
        
        # Check student is enrolled in classroom
        classroom = data.get('classroom')
        student = data.get('student')
        
        if classroom and student:
            if not classroom.students.filter(id=student.id).exists():
                raise serializers.ValidationError({
                    'student': 'Student is not enrolled in this classroom'
                })
        
        return data

class NoticeSerializer(serializers.ModelSerializer):
    """Serializer for Notice model"""
    classroom = ClassroomSerializer(read_only=True)
    classroom_id = serializers.PrimaryKeyRelatedField(
        queryset=Classroom.objects.all(),
        write_only=True,
        source='classroom'
    )
    is_active = serializers.BooleanField(read_only=True)
    
    class Meta:
        model = Notice
        fields = [
            'id', 'classroom', 'classroom_id', 'title', 'content',
            'priority', 'audience', 'specific_users',
            'is_published', 'publish_date', 'expiry_date',
            'attachments', 'views', 'important', 'requires_acknowledgment',
            'is_active',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'views', 'created_at', 'updated_at']
    
    def validate(self, data):
        """Validate notice data"""
        # Check expiry date is after publish date
        expiry_date = data.get('expiry_date')
        publish_date = data.get('publish_date', timezone.now())
        
        if expiry_date and expiry_date <= publish_date:
            raise serializers.ValidationError({
                'expiry_date': 'Expiry date must be after publish date'
            })
        
        return data

class DiscussionSerializer(serializers.ModelSerializer):
    """Serializer for Discussion model"""
    classroom = ClassroomSerializer(read_only=True)
    classroom_id = serializers.PrimaryKeyRelatedField(
        queryset=Classroom.objects.all(),
        write_only=True,
        source='classroom'
    )
    created_by = UserSerializer(read_only=True)
    
    class Meta:
        model = Discussion
        fields = [
            'id', 'classroom', 'classroom_id', 'title', 'content',
            'created_by', 'is_pinned', 'is_locked', 'allow_anonymous',
            'view_count', 'reply_count', 'last_activity',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'created_by', 'view_count', 'reply_count',
            'last_activity', 'created_at', 'updated_at'
        ]

class DiscussionReplySerializer(serializers.ModelSerializer):
    """Serializer for DiscussionReply model"""
    discussion = DiscussionSerializer(read_only=True)
    discussion_id = serializers.PrimaryKeyRelatedField(
        queryset=Discussion.objects.all(),
        write_only=True,
        source='discussion'
    )
    author = UserSerializer(read_only=True)
    parent = serializers.PrimaryKeyRelatedField(
        queryset=DiscussionReply.objects.all(),
        required=False,
        allow_null=True
    )
    vote_score = serializers.IntegerField(read_only=True)
    
    class Meta:
        model = DiscussionReply
        fields = [
            'id', 'discussion', 'discussion_id', 'parent',
            'author', 'content', 'is_anonymous',
            'is_edited', 'edited_at', 'is_hidden', 'hidden_by', 'hidden_reason',
            'upvotes', 'downvotes', 'vote_score',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'author', 'is_edited', 'edited_at',
            'is_hidden', 'hidden_by', 'hidden_reason',
            'upvotes', 'downvotes', 'created_at', 'updated_at'
        ]
    
    def create(self, validated_data):
        """Create discussion reply"""
        request = self.context.get('request')
        if request and request.user:
            validated_data['author'] = request.user
        
        reply = super().create(validated_data)
        
        # Update discussion reply count and activity
        discussion = reply.discussion
        discussion.update_reply_count()
        
        return reply

# Additional serializers for specific operations
class ClassroomEnrollmentRequestSerializer(serializers.ModelSerializer):
    """Serializer for enrollment requests"""
    classroom = ClassroomSerializer(read_only=True)
    student = UserSerializer(read_only=True)
    processed_by = UserSerializer(read_only=True)
    
    class Meta:
        model = ClassroomEnrollmentRequest
        fields = '__all__'
        read_only_fields = ['requested_at', 'processed_at', 'processed_by']

class AssignmentSubmissionSerializer(serializers.ModelSerializer):
    """Serializer for assignment submissions"""
    assignment = AssignmentSerializer(read_only=True)
    student = UserSerializer(read_only=True)
    group = serializers.PrimaryKeyRelatedField(
        queryset=AssignmentGroup.objects.all(),
        required=False,
        allow_null=True
    )
    graded_by = UserSerializer(read_only=True)
    final_grade = serializers.FloatField(read_only=True)
    final_percentage = serializers.FloatField(read_only=True)
    
    class Meta:
        model = AssignmentSubmission
        fields = '__all__'
        read_only_fields = [
            'submission_time', 'graded_at', 'graded_by',
            'ip_address', 'created_at', 'updated_at'
        ]
    
    def validate(self, data):
        """Validate submission data"""
        assignment = self.instance.assignment if self.instance else data.get('assignment')
        
        if assignment:
            # Check submission type
            submission_type = assignment.submission_type
            
            if submission_type == 'file' and not data.get('submitted_files'):
                raise serializers.ValidationError({
                    'submitted_files': 'File submission is required for this assignment'
                })
            
            if submission_type == 'text' and not data.get('text_content'):
                raise serializers.ValidationError({
                    'text_content': 'Text submission is required for this assignment'
                })
            
            if submission_type == 'both' and not data.get('submitted_files') and not data.get('text_content'):
                raise serializers.ValidationError({
                    'text_content': 'Either text or file submission is required for this assignment',
                    'submitted_files': 'Either text or file submission is required for this assignment'
                })
            
            # Check file types if files are submitted
            if data.get('submitted_files'):
                allowed_types = assignment.allowed_file_types
                if allowed_types:
                    for file_info in data['submitted_files']:
                        filename = file_info.get('name', '')
                        if filename:
                            import os
                            _, ext = os.path.splitext(filename)
                            if ext.lower().lstrip('.') not in allowed_types:
                                raise serializers.ValidationError({
                                    'submitted_files': f'File type {ext} is not allowed. Allowed types: {allowed_types}'
                                })
            
            # Check max files
            if data.get('submitted_files') and len(data['submitted_files']) > assignment.max_files:
                raise serializers.ValidationError({
                    'submitted_files': f'Maximum {assignment.max_files} file(s) allowed'
                })
        
        return data

class QuizAttemptSerializer(serializers.ModelSerializer):
    """Serializer for quiz attempts"""
    quiz = QuizSerializer(read_only=True)
    student = UserSerializer(read_only=True)
    graded_by = UserSerializer(read_only=True)
    time_remaining = serializers.FloatField(read_only=True)
    is_time_up = serializers.BooleanField(read_only=True)
    
    class Meta:
        model = QuizAttempt
        fields = '__all__'
        read_only_fields = [
            'started_at', 'submitted_at', 'graded_at', 'graded_by',
            'time_spent', 'created_at', 'updated_at'
        ]

class AssignmentGroupSerializer(serializers.ModelSerializer):
    """Serializer for assignment groups"""
    assignment = AssignmentSerializer(read_only=True)
    members = UserSerializer(many=True, read_only=True)
    created_by = UserSerializer(read_only=True)
    
    class Meta:
        model = AssignmentGroup
        fields = '__all__'
        read_only_fields = ['created_by', 'created_at', 'updated_at']