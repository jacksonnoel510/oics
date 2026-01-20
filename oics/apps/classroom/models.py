from django.db import models
from django.utils.translation import gettext_lazy as _
from django.utils import timezone
from django.core.validators import MinValueValidator, MaxValueValidator
from oics.apps.core.models import BaseModel
import json
from oics.apps.core.utils import OICSUtils
class Classroom(BaseModel):
    """Classroom model"""
    code = models.CharField(max_length=20, unique=True, db_index=True)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    
    # Relationships
    teacher = models.ForeignKey(
        'users.User', 
        on_delete=models.CASCADE,
        related_name='teaching_classrooms',
        limit_choices_to={'user_type': 'teacher'}
    )
    students = models.ManyToManyField(
        'users.User', 
        related_name='enrolled_classrooms',
        limit_choices_to={'user_type': 'student'},
        blank=True
    )
    assistants = models.ManyToManyField(
        'users.User', 
        related_name='assisting_classrooms',
        limit_choices_to={'user_type__in': ['teacher', 'assistant']},
        blank=True
    )
    
    # Settings
    max_students = models.IntegerField(
        default=50,
        validators=[MinValueValidator(1), MaxValueValidator(500)]
    )
    is_public = models.BooleanField(default=False)
    requires_approval = models.BooleanField(default=False)
    
    # Schedule
    schedule = models.JSONField(default=list, blank=True)  # Weekly schedule
    start_date = models.DateField(default=timezone.now)
    end_date = models.DateField(null=True, blank=True)
    
    # Meeting Information
    meeting_link = models.URLField(blank=True)
    meeting_password = models.CharField(max_length=100, blank=True)
    
    # Grading
    grading_system = models.JSONField(default=dict, blank=True)
    passing_grade = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=60.0,
        validators=[MinValueValidator(0), MaxValueValidator(100)]
    )
    
    # Settings
    settings = models.JSONField(default=dict, blank=True)
    
    # Statistics
    total_lectures = models.IntegerField(default=0)
    total_assignments = models.IntegerField(default=0)
    total_quizzes = models.IntegerField(default=0)
    
    class Meta:
        verbose_name = _('Classroom')
        verbose_name_plural = _('Classrooms')
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['code']),
            models.Index(fields=['teacher']),
            models.Index(fields=['is_active']),
            models.Index(fields=['start_date', 'end_date']),
        ]
    
    def __str__(self):
        return f"{self.code}: {self.name}"
    
    @property
    def student_count(self):
        return self.students.count()
    
    @property
    def assistant_count(self):
        return self.assistants.count()
    
    @property
    def is_active_session(self):
        """Check if class is currently in session based on schedule"""
        if not self.schedule:
            return False
        
        now = timezone.now()
        current_day = now.strftime('%A').lower()
        current_time = now.time()
        
        for session in self.schedule:
            if session.get('day', '').lower() == current_day:
                start_time = session.get('start_time')
                end_time = session.get('end_time')
                
                if start_time and end_time:
                    start = timezone.datetime.strptime(start_time, '%H:%M').time()
                    end = timezone.datetime.strptime(end_time, '%H:%M').time()
                    
                    if start <= current_time <= end:
                        return True
        
        return False
    
    def get_upcoming_sessions(self, days=7):
        """Get upcoming class sessions"""
        if not self.schedule:
            return []
        
        upcoming = []
        today = timezone.now().date()
        
        for i in range(days):
            date = today + timezone.timedelta(days=i)
            day_name = date.strftime('%A').lower()
            
            for session in self.schedule:
                if session.get('day', '').lower() == day_name:
                    session_copy = session.copy()
                    session_copy['date'] = date
                    upcoming.append(session_copy)
        
        return upcoming
    
    def can_enroll(self, user):
        """Check if user can enroll in this classroom"""
        if not user.is_student:
            return False, "Only students can enroll"
        
        if self.students.filter(id=user.id).exists():
            return False, "Already enrolled"
        
        if self.student_count >= self.max_students:
            return False, "Classroom is full"
        
        if self.requires_approval:
            return False, "Requires teacher approval"
        
        return True, "Can enroll"
    
    def save(self, *args, **kwargs):
        # Generate unique code if not provided
        if not self.code:
          
            self.code = OICSUtils.generate_classroom_code()
        
        # Ensure settings is a dict
        if isinstance(self.settings, str):
            try:
                self.settings = json.loads(self.settings)
            except:
                self.settings = {}
        
        super().save(*args, **kwargs)

class ClassroomEnrollmentRequest(BaseModel):
    """Enrollment requests for classrooms requiring approval"""
    classroom = models.ForeignKey(Classroom, on_delete=models.CASCADE)
    student = models.ForeignKey('users.User', on_delete=models.CASCADE)
    status = models.CharField(
        max_length=20,
        choices=(
            ('pending', 'Pending'),
            ('approved', 'Approved'),
            ('rejected', 'Rejected'),
        ),
        default='pending'
    )
    requested_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)
    processed_by = models.ForeignKey(
        'users.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='processed_enrollments'
    )
    reason = models.TextField(blank=True)
    
    class Meta:
        verbose_name = _('Enrollment Request')
        verbose_name_plural = _('Enrollment Requests')
        unique_together = ['classroom', 'student']
        ordering = ['-requested_at']
    
    def __str__(self):
        return f"{self.student} -> {self.classroom} ({self.status})"
    
    def approve(self, processed_by):
        """Approve enrollment request"""
        self.status = 'approved'
        self.processed_at = timezone.now()
        self.processed_by = processed_by
        self.save()
        
        # Add student to classroom
        self.classroom.students.add(self.student)
    
    def reject(self, processed_by, reason=""):
        """Reject enrollment request"""
        self.status = 'rejected'
        self.processed_at = timezone.now()
        self.processed_by = processed_by
        self.reason = reason
        self.save()

class Lecture(BaseModel):
    """Lecture model"""
    LECTURE_TYPES = (
        ('video', 'Video Lecture'),
        ('audio', 'Audio Lecture'),
        ('slide', 'Slide Presentation'),
        ('document', 'Document'),
        ('quiz', 'Quiz'),
        ('assignment', 'Assignment'),
        ('text', 'Text Content'),
        ('link', 'External Link'),
    )
    
    classroom = models.ForeignKey(Classroom, on_delete=models.CASCADE, related_name='lectures')
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    content = models.TextField(blank=True)  # For text content
    lecture_type = models.CharField(max_length=20, choices=LECTURE_TYPES)
    
    # Media
    media_file = models.FileField(
        upload_to='lectures/%Y/%m/%d/', 
        null=True, 
        blank=True
    )
    thumbnail = models.ImageField(
        upload_to='lectures/thumbnails/%Y/%m/%d/',
        null=True,
        blank=True
    )
    external_url = models.URLField(blank=True)
    
    # Metadata
    duration = models.IntegerField(
        help_text="Duration in minutes",
        default=0,
        validators=[MinValueValidator(0)]
    )
    file_size = models.BigIntegerField(default=0)  # in bytes
    file_format = models.CharField(max_length=50, blank=True)
    
    # Ordering
    order = models.IntegerField(default=0)
    section = models.CharField(max_length=100, blank=True)  # For grouping lectures
    
    # Publication
    is_published = models.BooleanField(default=False)
    published_at = models.DateTimeField(null=True, blank=True)
    publish_schedule = models.DateTimeField(null=True, blank=True)
    
    # Access Control
    is_preview = models.BooleanField(default=False)  # Free preview
    requires_completion = models.BooleanField(default=True)  # Must complete before next
    
    # Progress Tracking
    completion_criteria = models.JSONField(default=dict, blank=True)
    
    # Metadata
    metadata = models.JSONField(default=dict, blank=True)
    
    # Statistics
    view_count = models.IntegerField(default=0)
    download_count = models.IntegerField(default=0)
    average_rating = models.FloatField(default=0.0)
    
    class Meta:
        verbose_name = _('Lecture')
        verbose_name_plural = _('Lectures')
        ordering = ['order', 'created_at']
        unique_together = ['classroom', 'order']
        indexes = [
            models.Index(fields=['classroom', 'is_published']),
            models.Index(fields=['lecture_type']),
            models.Index(fields=['published_at']),
            models.Index(fields=['section']),
        ]
    
    def __str__(self):
        return f"{self.title} ({self.get_lecture_type_display()})"
    
    @property
    def is_available(self):
        """Check if lecture is available for viewing"""
        if not self.is_published:
            return False
        
        if self.publish_schedule and timezone.now() < self.publish_schedule:
            return False
        
        return True
    
    @property
    def formatted_duration(self):
        """Get formatted duration string"""
        if self.duration < 60:
            return f"{self.duration} min"
        else:
            hours = self.duration // 60
            minutes = self.duration % 60
            if minutes:
                return f"{hours}h {minutes}m"
            else:
                return f"{hours}h"
    
    @property
    def formatted_file_size(self):
        """Get formatted file size"""
        from oics.apps.core.utils import OICSUtils
        return OICSUtils.format_file_size(self.file_size)
    
    def increment_view_count(self):
        """Increment view count"""
        self.view_count += 1
        self.save(update_fields=['view_count'])
    
    def increment_download_count(self):
        """Increment download count"""
        self.download_count += 1
        self.save(update_fields=['download_count'])
    
    def update_rating(self, new_rating):
        """Update average rating"""
        from apps.analytics.models import LectureRating
        ratings = LectureRating.objects.filter(lecture=self)
        total_ratings = ratings.count()
        
        if total_ratings == 0:
            self.average_rating = new_rating
        else:
            total_score = sum(r.rating for r in ratings)
            self.average_rating = (total_score + new_rating) / (total_ratings + 1)
        
        self.save(update_fields=['average_rating'])
    
    def save(self, *args, **kwargs):
        # Set published_at if publishing for first time
        if self.is_published and not self.published_at:
            self.published_at = timezone.now()
        
        # Update file size if media file exists
        if self.media_file and hasattr(self.media_file, 'size'):
            self.file_size = self.media_file.size
        
        # Extract file format from filename
        if self.media_file and self.media_file.name:
            import os
            _, ext = os.path.splitext(self.media_file.name)
            self.file_format = ext.lower().lstrip('.')
        
        super().save(*args, **kwargs)

class Assignment(BaseModel):
    """Assignment model"""
    classroom = models.ForeignKey(Classroom, on_delete=models.CASCADE, related_name='assignments')
    title = models.CharField(max_length=200)
    description = models.TextField()
    
    # Submission Details
    submission_type = models.CharField(
        max_length=20,
        choices=(
            ('file', 'File Upload'),
            ('text', 'Text Submission'),
            ('both', 'Both File and Text'),
        ),
        default='file'
    )
    allowed_file_types = models.JSONField(
        default=list,
        blank=True,
        help_text="List of allowed file extensions"
    )
    max_file_size = models.IntegerField(
        default=10,  # MB
        help_text="Maximum file size in MB"
    )
    max_files = models.IntegerField(default=1)
    
    # Dates
    publish_date = models.DateTimeField(default=timezone.now)
    due_date = models.DateTimeField()
    allow_late_submission = models.BooleanField(default=False)
    late_submission_deadline = models.DateTimeField(null=True, blank=True)
    late_submission_penalty = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0.0,
        help_text="Percentage penalty for late submission"
    )
    
    # Grading
    total_points = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=100.0
    )
    grading_rubric = models.JSONField(default=dict, blank=True)
    
    # Settings
    is_group_assignment = models.BooleanField(default=False)
    max_group_size = models.IntegerField(default=1)
    requires_peer_review = models.BooleanField(default=False)
    peer_review_deadline = models.DateTimeField(null=True, blank=True)
    
    # Statistics
    total_submissions = models.IntegerField(default=0)
    average_score = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=0.0
    )
    
    class Meta:
        verbose_name = _('Assignment')
        verbose_name_plural = _('Assignments')
        ordering = ['-due_date', '-created_at']
        indexes = [
            models.Index(fields=['classroom', 'due_date']),
            models.Index(fields=['publish_date']),
            models.Index(fields=['is_group_assignment']),
        ]
    
    def __str__(self):
        return f"{self.title} - {self.classroom}"
    
    @property
    def is_published(self):
        return timezone.now() >= self.publish_date
    
    @property
    def is_active(self):
        now = timezone.now()
        if now < self.publish_date:
            return False
        if now > self.due_date and not self.allow_late_submission:
            return False
        if self.allow_late_submission and self.late_submission_deadline:
            return now <= self.late_submission_deadline
        return True
    
    @property
    def is_late_submission(self):
        now = timezone.now()
        return now > self.due_date and self.is_active
    
    def calculate_late_penalty(self, submission_time):
        """Calculate penalty for late submission"""
        if not self.is_late_submission or not self.late_submission_penalty:
            return 0.0
        
        hours_late = (submission_time - self.due_date).total_seconds() / 3600
        # Example: 5% penalty per day (24 hours)
        penalty_days = hours_late / 24
        penalty = penalty_days * float(self.late_submission_penalty)
        
        return min(penalty, 100.0)  # Cap at 100%
    
    def can_submit(self, user):
        """Check if user can submit assignment"""
        from .models import AssignmentSubmission
        
        # Check if assignment is active
        if not self.is_active:
            return False, "Assignment is not active"
        
        # Check if user is enrolled
        if not self.classroom.students.filter(id=user.id).exists():
            return False, "You are not enrolled in this classroom"
        
        # Check for existing submission
        existing = AssignmentSubmission.objects.filter(
            assignment=self,
            student=user,
            status__in=['submitted', 'graded']
        ).exists()
        
        if existing:
            return False, "You have already submitted this assignment"
        
        return True, "Can submit"

class AssignmentSubmission(BaseModel):
    """Assignment submission model"""
    assignment = models.ForeignKey(Assignment, on_delete=models.CASCADE, related_name='submissions')
    student = models.ForeignKey('users.User', on_delete=models.CASCADE)
    group = models.ForeignKey(
        'AssignmentGroup',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='submissions'
    )
    
    # Submission
    text_content = models.TextField(blank=True)
    submitted_files = models.JSONField(default=list, blank=True)
    submission_time = models.DateTimeField(auto_now_add=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    
    # Grading
    grade = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True
    )
    grade_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True
    )
    feedback = models.TextField(blank=True)
    graded_by = models.ForeignKey(
        'users.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='graded_submissions'
    )
    graded_at = models.DateTimeField(null=True, blank=True)
    
    # Status
    status = models.CharField(
        max_length=20,
        choices=(
            ('draft', 'Draft'),
            ('submitted', 'Submitted'),
            ('late', 'Submitted Late'),
            ('graded', 'Graded'),
            ('rejected', 'Rejected'),
        ),
        default='draft'
    )
    
    # Late submission
    is_late = models.BooleanField(default=False)
    late_penalty = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0.0
    )
    
    # Peer review
    requires_peer_review = models.BooleanField(default=False)
    peer_review_completed = models.BooleanField(default=False)
    
    class Meta:
        verbose_name = _('Assignment Submission')
        verbose_name_plural = _('Assignment Submissions')
        unique_together = ['assignment', 'student']
        ordering = ['-submission_time']
        indexes = [
            models.Index(fields=['assignment', 'student']),
            models.Index(fields=['status']),
            models.Index(fields=['submission_time']),
        ]
    
    def __str__(self):
        return f"{self.student} - {self.assignment}"
    
    @property
    def final_grade(self):
        """Calculate final grade after penalties"""
        if not self.grade:
            return None
        
        final = float(self.grade) - float(self.late_penalty)
        return max(final, 0.0)
    
    @property
    def final_percentage(self):
        """Calculate final percentage"""
        if not self.grade_percentage:
            return None
        
        final = float(self.grade_percentage) - float(self.late_penalty)
        return max(final, 0.0)
    
    def submit(self, request=None):
        """Mark submission as submitted"""
        self.status = 'submitted'
        self.submission_time = timezone.now()
        
        # Check if late
        if self.submission_time > self.assignment.due_date:
            self.is_late = True
            self.status = 'late'
            
            # Calculate late penalty
            if self.assignment.allow_late_submission:
                self.late_penalty = self.assignment.calculate_late_penalty(
                    self.submission_time
                )
        
        # Save IP address
        if request:
            x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
            if x_forwarded_for:
                ip = x_forwarded_for.split(',')[0]
            else:
                ip = request.META.get('REMOTE_ADDR')
            self.ip_address = ip
        
        self.save()
        
        # Update assignment statistics
        self.assignment.total_submissions += 1
        self.assignment.save(update_fields=['total_submissions'])
    
    def grade_submission(self, grade, feedback, graded_by):
        """Grade the submission"""
        self.grade = grade
        self.grade_percentage = (float(grade) / float(self.assignment.total_points)) * 100
        self.feedback = feedback
        self.graded_by = graded_by
        self.graded_at = timezone.now()
        self.status = 'graded'
        self.save()
        
        # Update assignment average
        self.update_assignment_average()
    
    def update_assignment_average(self):
        """Update assignment average score"""
        from django.db.models import Avg
        submissions = AssignmentSubmission.objects.filter(
            assignment=self.assignment,
            status='graded'
        )
        
        if submissions.exists():
            avg = submissions.aggregate(Avg('grade_percentage'))['grade_percentage__avg']
            self.assignment.average_score = avg or 0.0
            self.assignment.save(update_fields=['average_score'])

class AssignmentGroup(BaseModel):
    """Group for group assignments"""
    assignment = models.ForeignKey(Assignment, on_delete=models.CASCADE, related_name='groups')
    name = models.CharField(max_length=100)
    members = models.ManyToManyField('users.User', related_name='assignment_groups')
    created_by = models.ForeignKey('users.User', on_delete=models.CASCADE, related_name='created_groups')
    
    class Meta:
        verbose_name = _('Assignment Group')
        verbose_name_plural = _('Assignment Groups')
        unique_together = ['assignment', 'name']
    
    def __str__(self):
        return f"{self.name} - {self.assignment}"

class Quiz(BaseModel):
    """Quiz model"""
    classroom = models.ForeignKey(Classroom, on_delete=models.CASCADE, related_name='quizzes')
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    
    # Timing
    start_time = models.DateTimeField()
    end_time = models.DateTimeField()
    time_limit = models.IntegerField(
        help_text="Time limit in minutes (0 for no limit)",
        default=0
    )
    
    # Settings
    quiz_type = models.CharField(
        max_length=20,
        choices=(
            ('practice', 'Practice Quiz'),
            ('graded', 'Graded Quiz'),
            ('survey', 'Survey'),
        ),
        default='graded'
    )
    max_attempts = models.IntegerField(default=1)
    show_correct_answers = models.BooleanField(default=False)
    show_results_immediately = models.BooleanField(default=False)
    shuffle_questions = models.BooleanField(default=False)
    shuffle_answers = models.BooleanField(default=False)
    
    # Grading
    total_points = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=100.0
    )
    passing_score = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=60.0
    )
    
    # Access
    require_password = models.BooleanField(default=False)
    password = models.CharField(max_length=100, blank=True)
    
    # Statistics
    total_attempts = models.IntegerField(default=0)
    average_score = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=0.0
    )
    
    class Meta:
        verbose_name = _('Quiz')
        verbose_name_plural = _('Quizzes')
        ordering = ['-start_time']
        indexes = [
            models.Index(fields=['classroom', 'start_time']),
            models.Index(fields=['quiz_type']),
            models.Index(fields=['start_time', 'end_time']),
        ]
    
    def __str__(self):
        return f"{self.title} - {self.classroom}"
    
    @property
    def is_active(self):
        now = timezone.now()
        return self.start_time <= now <= self.end_time
    
    @property
    def is_upcoming(self):
        return timezone.now() < self.start_time
    
    @property
    def is_ended(self):
        return timezone.now() > self.end_time
    
    @property
    def question_count(self):
        return self.questions.count()
    
    def can_take_quiz(self, user):
        """Check if user can take the quiz"""
        from .models import QuizAttempt
        
        # Check if quiz is active
        if not self.is_active:
            return False, "Quiz is not active"
        
        # Check if user is enrolled
        if not self.classroom.students.filter(id=user.id).exists():
            return False, "You are not enrolled in this classroom"
        
        # Check max attempts
        attempts = QuizAttempt.objects.filter(quiz=self, student=user).count()
        if attempts >= self.max_attempts:
            return False, "Maximum attempts reached"
        
        # Check password if required
        if self.require_password:
            # Password would be verified in the view
            pass
        
        return True, "Can take quiz"

class Question(BaseModel):
    """Quiz question model"""
    QUIZ_TYPES = (
        ('multiple_choice', 'Multiple Choice'),
        ('true_false', 'True/False'),
        ('short_answer', 'Short Answer'),
        ('essay', 'Essay'),
        ('matching', 'Matching'),
        ('fill_blank', 'Fill in the Blank'),
        ('ordering', 'Ordering'),
    )
    
    quiz = models.ForeignKey(Quiz, on_delete=models.CASCADE, related_name='questions')
    question_type = models.CharField(max_length=20, choices=QUIZ_TYPES)
    text = models.TextField()
    image = models.ImageField(
        upload_to='questions/%Y/%m/%d/',
        null=True,
        blank=True
    )
    points = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=1.0
    )
    order = models.IntegerField(default=0)
    explanation = models.TextField(blank=True)
    
    # For multiple choice/true false
    options = models.JSONField(default=list, blank=True)
    correct_answer = models.JSONField(default=list, blank=True)
    
    # For matching
    matching_pairs = models.JSONField(default=list, blank=True)
    
    # Settings
    is_required = models.BooleanField(default=True)
    
    class Meta:
        verbose_name = _('Question')
        verbose_name_plural = _('Questions')
        ordering = ['order']
        indexes = [
            models.Index(fields=['quiz', 'order']),
            models.Index(fields=['question_type']),
        ]
    
    def __str__(self):
        return f"Q{self.order}: {self.text[:50]}..."
    
    def check_answer(self, user_answer):
        """Check if user answer is correct"""
        if self.question_type in ['multiple_choice', 'true_false']:
            # For multiple choice, correct_answer is list of correct option indices
            if isinstance(user_answer, list):
                return sorted(user_answer) == sorted(self.correct_answer)
            else:
                return [user_answer] == self.correct_answer
        
        elif self.question_type == 'short_answer':
            # For short answer, compare case-insensitive
            correct_answers = [ans.lower().strip() for ans in self.correct_answer]
            return user_answer.lower().strip() in correct_answers
        
        elif self.question_type == 'matching':
            # For matching, check if all pairs match
            return user_answer == self.correct_answer
        
        elif self.question_type == 'ordering':
            # For ordering, check if sequence matches
            return user_answer == self.correct_answer
        
        elif self.question_type == 'fill_blank':
            # For fill in blank, check each blank
            if isinstance(user_answer, list):
                return all(u.lower().strip() in [c.lower().strip() for c in correct]
                          for u, correct in zip(user_answer, self.correct_answer))
        
        # Essay questions are manually graded
        return None

class QuizAttempt(BaseModel):
    """Quiz attempt model"""
    quiz = models.ForeignKey(Quiz, on_delete=models.CASCADE, related_name='attempts')
    student = models.ForeignKey('users.User', on_delete=models.CASCADE)
    
    # Timing
    started_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    
    # Answers
    answers = models.JSONField(default=dict, blank=True)
    
    # Grading
    score = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True
    )
    percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True
    )
    is_passed = models.BooleanField(default=False)
    graded_by = models.ForeignKey(
        'users.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='graded_attempts'
    )
    graded_at = models.DateTimeField(null=True, blank=True)
    
    # Status
    status = models.CharField(
        max_length=20,
        choices=(
            ('in_progress', 'In Progress'),
            ('submitted', 'Submitted'),
            ('graded', 'Graded'),
            ('expired', 'Expired'),
        ),
        default='in_progress'
    )
    
    # Time tracking
    time_spent = models.IntegerField(default=0)  # in seconds
    
    class Meta:
        verbose_name = _('Quiz Attempt')
        verbose_name_plural = _('Quiz Attempts')
        ordering = ['-started_at']
        indexes = [
            models.Index(fields=['quiz', 'student']),
            models.Index(fields=['status']),
            models.Index(fields=['started_at']),
        ]
    
    def __str__(self):
        return f"{self.student} - {self.quiz} ({self.status})"
    
    @property
    def is_completed(self):
        return self.status in ['submitted', 'graded']
    
    @property
    def time_remaining(self):
        if not self.quiz.time_limit or self.is_completed:
            return None
        
        elapsed = (timezone.now() - self.started_at).total_seconds()
        remaining = (self.quiz.time_limit * 60) - elapsed
        return max(remaining, 0)
    
    @property
    def is_time_up(self):
        remaining = self.time_remaining
        return remaining is not None and remaining <= 0
    
    def submit(self, answers=None):
        """Submit quiz attempt"""
        if answers:
            self.answers = answers
        
        self.submitted_at = timezone.now()
        self.status = 'submitted'
        
        # Calculate time spent
        self.time_spent = (self.submitted_at - self.started_at).seconds
        
        # Auto-grade if possible
        if self.quiz.quiz_type != 'survey' and self.quiz.show_results_immediately:
            self.auto_grade()
        
        self.save()
        
        # Update quiz statistics
        self.quiz.total_attempts += 1
        self.quiz.save(update_fields=['total_attempts'])
    
    def auto_grade(self):
        """Auto-grade the quiz attempt"""
        total_points = 0
        earned_points = 0
        
        for question_id, user_answer in self.answers.items():
            try:
                question = Question.objects.get(id=question_id)
                total_points += float(question.points)
                
                # Skip essay questions (require manual grading)
                if question.question_type == 'essay':
                    continue
                
                is_correct = question.check_answer(user_answer)
                if is_correct:
                    earned_points += float(question.points)
            except Question.DoesNotExist:
                continue
        
        self.score = earned_points
        self.percentage = (earned_points / total_points * 100) if total_points > 0 else 0
        self.is_passed = self.percentage >= float(self.quiz.passing_score)
        self.status = 'graded'
        self.graded_at = timezone.now()
        
        # Update quiz average
        self.update_quiz_average()
    
    def update_quiz_average(self):
        """Update quiz average score"""
        from django.db.models import Avg
        attempts = QuizAttempt.objects.filter(
            quiz=self.quiz,
            status='graded'
        )
        
        if attempts.exists():
            avg = attempts.aggregate(Avg('percentage'))['percentage__avg']
            self.quiz.average_score = avg or 0.0
            self.quiz.save(update_fields=['average_score'])

class Attendance(BaseModel):
    """Attendance model"""
    classroom = models.ForeignKey(Classroom, on_delete=models.CASCADE, related_name='attendances')
    lecture = models.ForeignKey(
        Lecture, 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True,
        related_name='attendances'
    )
    student = models.ForeignKey('users.User', on_delete=models.CASCADE)
    date = models.DateField()
    
    # Status
    status = models.CharField(
        max_length=20,
        choices=(
            ('present', 'Present'),
            ('absent', 'Absent'),
            ('late', 'Late'),
            ('excused', 'Excused'),
            ('half_day', 'Half Day'),
        ),
        default='present'
    )
    
    # Time tracking
    check_in_time = models.DateTimeField()
    check_out_time = models.DateTimeField(null=True, blank=True)
    
    # Method
    check_in_method = models.CharField(
        max_length=20,
        choices=(
            ('manual', 'Manual'),
            ('qr_code', 'QR Code'),
            ('rfid', 'RFID'),
            ('biometric', 'Biometric'),
            ('geo_fence', 'Geo-fencing'),
        ),
        default='manual'
    )
    
    # Device info
    device_info = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    location = models.JSONField(null=True, blank=True)  # GPS coordinates
    
    # Notes
    notes = models.TextField(blank=True)
    verified_by = models.ForeignKey(
        'users.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='verified_attendances'
    )
    
    class Meta:
        verbose_name = _('Attendance')
        verbose_name_plural = _('Attendance Records')
        unique_together = ['classroom', 'student', 'date']
        ordering = ['-date', '-check_in_time']
        indexes = [
            models.Index(fields=['classroom', 'date']),
            models.Index(fields=['student', 'date']),
            models.Index(fields=['status']),
            models.Index(fields=['check_in_method']),
        ]
    
    def __str__(self):
        return f"{self.student} - {self.classroom} - {self.date} ({self.status})"
    
    @property
    def duration(self):
        """Calculate attendance duration in hours"""
        if self.check_in_time and self.check_out_time:
            duration = (self.check_out_time - self.check_in_time).total_seconds() / 3600
            return round(duration, 2)
        return None
    
    @property
    def is_late(self):
        """Check if student was late"""
        if not self.lecture or not self.lecture.schedule:
            return False
        
        # Check against lecture start time
        lecture_start = getattr(self.lecture, 'start_time', None)
        if lecture_start and self.check_in_time:
            # Consider late if > 15 minutes after start
            late_threshold = 15  # minutes
            minutes_late = (self.check_in_time - lecture_start).total_seconds() / 60
            return minutes_late > late_threshold
        
        return False
    
    def check_out(self, check_out_time=None):
        """Record check-out time"""
        self.check_out_time = check_out_time or timezone.now()
        self.save()
    
    def mark_excused(self, verified_by, notes=""):
        """Mark attendance as excused"""
        self.status = 'excused'
        self.verified_by = verified_by
        self.notes = notes
        self.save()

class Notice(BaseModel):
    """Notice/Announcement model"""
    classroom = models.ForeignKey(Classroom, on_delete=models.CASCADE, related_name='notices')
    title = models.CharField(max_length=200)
    content = models.TextField()
    
    # Priority
    priority = models.CharField(
        max_length=20,
        choices=(
            ('low', 'Low'),
            ('normal', 'Normal'),
            ('high', 'High'),
            ('urgent', 'Urgent'),
        ),
        default='normal'
    )
    
    # Audience
    audience = models.CharField(
        max_length=20,
        choices=(
            ('all', 'All Users'),
            ('students', 'Students Only'),
            ('teachers', 'Teachers Only'),
            ('specific', 'Specific Users'),
        ),
        default='all'
    )
    specific_users = models.ManyToManyField(
        'users.User',
        blank=True,
        related_name='specific_notices'
    )
    
    # Visibility
    is_published = models.BooleanField(default=True)
    publish_date = models.DateTimeField(default=timezone.now)
    expiry_date = models.DateTimeField(null=True, blank=True)
    
    # Attachments
    attachments = models.JSONField(default=list, blank=True)
    
    # Tracking
    views = models.IntegerField(default=0)
    important = models.BooleanField(default=False)
    requires_acknowledgment = models.BooleanField(default=False)
    
    class Meta:
        verbose_name = _('Notice')
        verbose_name_plural = _('Notices')
        ordering = ['-priority', '-publish_date']
        indexes = [
            models.Index(fields=['classroom', 'is_published']),
            models.Index(fields=['priority']),
            models.Index(fields=['publish_date', 'expiry_date']),
        ]
    
    def __str__(self):
        return self.title
    
    @property
    def is_active(self):
        """Check if notice is currently active"""
        now = timezone.now()
        
        if not self.is_published:
            return False
        
        if now < self.publish_date:
            return False
        
        if self.expiry_date and now > self.expiry_date:
            return False
        
        return True
    
    def increment_views(self):
        """Increment view count"""
        self.views += 1
        self.save(update_fields=['views'])

class NoticeView(BaseModel):
    """Track notice views"""
    notice = models.ForeignKey(Notice, on_delete=models.CASCADE, related_name='notice_views')
    user = models.ForeignKey('users.User', on_delete=models.CASCADE)
    viewed_at = models.DateTimeField(auto_now_add=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    device_info = models.JSONField(default=dict, blank=True)
    
    class Meta:
        verbose_name = _('Notice View')
        verbose_name_plural = _('Notice Views')
        unique_together = ['notice', 'user']
        indexes = [
            models.Index(fields=['notice', 'user']),
            models.Index(fields=['viewed_at']),
        ]
    
    def __str__(self):
        return f"{self.user} viewed {self.notice}"

class Discussion(BaseModel):
    """Classroom discussion model"""
    classroom = models.ForeignKey(Classroom, on_delete=models.CASCADE, related_name='discussions')
    title = models.CharField(max_length=200)
    content = models.TextField()
    created_by = models.ForeignKey('users.User', on_delete=models.CASCADE)
    
    # Settings
    is_pinned = models.BooleanField(default=False)
    is_locked = models.BooleanField(default=False)
    allow_anonymous = models.BooleanField(default=False)
    
    # Statistics
    view_count = models.IntegerField(default=0)
    reply_count = models.IntegerField(default=0)
    last_activity = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = _('Discussion')
        verbose_name_plural = _('Discussions')
        ordering = ['-is_pinned', '-last_activity']
        indexes = [
            models.Index(fields=['classroom', 'is_pinned']),
            models.Index(fields=['created_by']),
            models.Index(fields=['last_activity']),
        ]
    
    def __str__(self):
        return self.title
    
    def increment_view_count(self):
        """Increment view count"""
        self.view_count += 1
        self.save(update_fields=['view_count'])
    
    def update_reply_count(self):
        """Update reply count"""
        self.reply_count = self.replies.count()
        self.save(update_fields=['reply_count', 'last_activity'])

class DiscussionReply(BaseModel):
    """Discussion reply model"""
    discussion = models.ForeignKey(Discussion, on_delete=models.CASCADE, related_name='replies')
    parent = models.ForeignKey(
        'self',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='children'
    )
    author = models.ForeignKey('users.User', on_delete=models.CASCADE)
    content = models.TextField()
    is_anonymous = models.BooleanField(default=False)
    
    # Moderation
    is_edited = models.BooleanField(default=False)
    edited_at = models.DateTimeField(null=True, blank=True)
    is_hidden = models.BooleanField(default=False)
    hidden_by = models.ForeignKey(
        'users.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='hidden_replies'
    )
    hidden_reason = models.TextField(blank=True)
    
    # Reactions
    upvotes = models.IntegerField(default=0)
    downvotes = models.IntegerField(default=0)
    
    class Meta:
        verbose_name = _('Discussion Reply')
        verbose_name_plural = _('Discussion Replies')
        ordering = ['created_at']
        indexes = [
            models.Index(fields=['discussion', 'parent']),
            models.Index(fields=['author']),
            models.Index(fields=['created_at']),
        ]
    
    def __str__(self):
        return f"Reply by {self.author} on {self.discussion}"
    
    @property
    def vote_score(self):
        return self.upvotes - self.downvotes
    
    def increment_upvote(self):
        """Increment upvote count"""
        self.upvotes += 1
        self.save(update_fields=['upvotes'])
    
    def increment_downvote(self):
        """Increment downvote count"""
        self.downvotes += 1
        self.save(update_fields=['downvotes'])
    
    def mark_edited(self):
        """Mark reply as edited"""
        self.is_edited = True
        self.edited_at = timezone.now()
        self.save(update_fields=['is_edited', 'edited_at'])
        
        # Update parent discussion activity
        self.discussion.last_activity = timezone.now()
        self.discussion.save(update_fields=['last_activity'])