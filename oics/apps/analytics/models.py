from datetime import timezone
from django.db import models
from django.utils.translation import gettext_lazy as _
from oics.apps.core.models import BaseModel
# from oics.apps.core.task import generate_report_task

class ClassroomAnalytics(BaseModel):
    """Classroom-level analytics"""
    classroom = models.ForeignKey('classroom.Classroom', on_delete=models.CASCADE, related_name='analytics')
    date = models.DateField()
    
    # Attendance
    total_students = models.IntegerField(default=0)
    present_count = models.IntegerField(default=0)
    absent_count = models.IntegerField(default=0)
    late_count = models.IntegerField(default=0)
    attendance_rate = models.FloatField(default=0.0)  # percentage
    
    # Engagement
    active_students = models.IntegerField(default=0)
    messages_sent = models.IntegerField(default=0)
    questions_asked = models.IntegerField(default=0)
    participation_rate = models.FloatField(default=0.0)
    
    # Content
    lectures_viewed = models.IntegerField(default=0)
    assignments_submitted = models.IntegerField(default=0)
    quizzes_taken = models.IntegerField(default=0)
    
    # Performance
    average_quiz_score = models.FloatField(default=0.0)
    average_assignment_score = models.FloatField(default=0.0)
    
    # Time tracking
    total_class_duration = models.IntegerField(default=0)  # in minutes
    average_student_time = models.IntegerField(default=0)  # in minutes
    
    # Detailed breakdown
    hourly_engagement = models.JSONField(default=dict, blank=True)
    daily_summary = models.JSONField(default=dict, blank=True)
    
    class Meta:
        verbose_name = _('Classroom Analytics')
        verbose_name_plural = _('Classroom Analytics')
        unique_together = ['classroom', 'date']
        indexes = [
            models.Index(fields=['classroom', 'date']),
            models.Index(fields=['date']),
        ]
    
    def __str__(self):
        return f"Analytics for {self.classroom} on {self.date}"
    
    def update_attendance(self):
        """Update attendance statistics"""
        from apps.classroom.models import Attendance
        from django.utils import timezone
        
        today = timezone.now().date()
        attendances = Attendance.objects.filter(
            classroom=self.classroom,
            date=today
        )
        
        self.total_students = self.classroom.student_count
        self.present_count = attendances.filter(status='present').count()
        self.absent_count = attendances.filter(status='absent').count()
        self.late_count = attendances.filter(status='late').count()
        
        if self.total_students > 0:
            self.attendance_rate = (self.present_count / self.total_students) * 100
        
        self.save()
    
    def update_engagement(self):
        """Update engagement statistics"""
        from apps.realtime.models import ChatMessage, RealtimeAnalytics
        from django.utils import timezone
        
        today = timezone.now().date()
        
        # Get messages sent today
        messages = ChatMessage.objects.filter(
            classroom=self.classroom,
            created_at__date=today
        )
        self.messages_sent = messages.count()
        
        # Get unique users who sent messages
        active_users = messages.values('user').distinct().count()
        self.active_students = active_users
        
        if self.total_students > 0:
            self.participation_rate = (active_users / self.total_students) * 100
        
        self.save()

class StudentAnalytics(BaseModel):
    """Student-level analytics"""
    student = models.ForeignKey('users.User', on_delete=models.CASCADE, related_name='analytics')
    classroom = models.ForeignKey('classroom.Classroom', on_delete=models.CASCADE)
    date = models.DateField()
    
    # Attendance
    attendance_status = models.CharField(
        max_length=20,
        choices=(
            ('present', 'Present'),
            ('absent', 'Absent'),
            ('late', 'Late'),
            ('excused', 'Excused'),
        ),
        blank=True
    )
    check_in_time = models.TimeField(null=True, blank=True)
    check_out_time = models.TimeField(null=True, blank=True)
    
    # Engagement
    messages_sent = models.IntegerField(default=0)
    questions_asked = models.IntegerField(default=0)
    polls_voted = models.IntegerField(default=0)
    quizzes_taken = models.IntegerField(default=0)
    
    # Time tracking
    time_spent = models.IntegerField(default=0)  # in minutes
    active_time = models.IntegerField(default=0)  # in minutes
    idle_time = models.IntegerField(default=0)    # in minutes
    
    # Performance
    quiz_scores = models.JSONField(default=dict, blank=True)
    assignment_scores = models.JSONField(default=dict, blank=True)
    average_score = models.FloatField(default=0.0)
    
    # Behavior
    login_count = models.IntegerField(default=0)
    last_login = models.DateTimeField(null=True, blank=True)
    device_usage = models.JSONField(default=dict, blank=True)
    
    # Focus metrics
    attention_score = models.FloatField(default=0.0)  # 0-100
    distraction_count = models.IntegerField(default=0)
    
    # Recommendations
    recommended_content = models.JSONField(default=list, blank=True)
    areas_for_improvement = models.JSONField(default=list, blank=True)
    
    class Meta:
        verbose_name = _('Student Analytics')
        verbose_name_plural = _('Student Analytics')
        unique_together = ['student', 'classroom', 'date']
        indexes = [
            models.Index(fields=['student', 'date']),
            models.Index(fields=['classroom', 'date']),
            models.Index(fields=['attendance_status']),
        ]
    
    def __str__(self):
        return f"Analytics for {self.student} in {self.classroom} on {self.date}"
    
    def update_attendance(self):
        """Update attendance data"""
        from apps.classroom.models import Attendance
        from django.utils import timezone
        
        today = timezone.now().date()
        
        try:
            attendance = Attendance.objects.get(
                student=self.student,
                classroom=self.classroom,
                date=today
            )
            self.attendance_status = attendance.status
            self.check_in_time = attendance.check_in_time.time() if attendance.check_in_time else None
            self.check_out_time = attendance.check_out_time.time() if attendance.check_out_time else None
        except Attendance.DoesNotExist:
            self.attendance_status = 'absent'
        
        self.save()
    
    def update_performance(self):
        """Update performance data"""
        from apps.classroom.models import QuizAttempt, AssignmentSubmission
        
        # Quiz scores
        quiz_attempts = QuizAttempt.objects.filter(
            quiz__classroom=self.classroom,
            student=self.student,
            status='graded'
        )
        
        quiz_scores = {}
        total_quiz_score = 0
        quiz_count = 0
        
        for attempt in quiz_attempts:
            quiz_scores[str(attempt.quiz_id)] = {
                'score': float(attempt.score or 0),
                'percentage': float(attempt.percentage or 0),
                'date': attempt.created_at.date().isoformat()
            }
            
            if attempt.percentage:
                total_quiz_score += float(attempt.percentage)
                quiz_count += 1
        
        # Assignment scores
        assignments = AssignmentSubmission.objects.filter(
            assignment__classroom=self.classroom,
            student=self.student,
            status='graded'
        )
        
        assignment_scores = {}
        total_assignment_score = 0
        assignment_count = 0
        
        for submission in assignments:
            assignment_scores[str(submission.assignment_id)] = {
                'grade': float(submission.grade or 0),
                'percentage': float(submission.grade_percentage or 0),
                'date': submission.graded_at.date().isoformat() if submission.graded_at else None
            }
            
            if submission.grade_percentage:
                total_assignment_score += float(submission.grade_percentage)
                assignment_count += 1
        
        self.quiz_scores = quiz_scores
        self.assignment_scores = assignment_scores
        
        # Calculate overall average
        total_count = quiz_count + assignment_count
        total_score = total_quiz_score + total_assignment_score
        
        if total_count > 0:
            self.average_score = total_score / total_count
        
        self.save()

class LectureAnalytics(BaseModel):
    """Lecture-level analytics"""
    lecture = models.ForeignKey('classroom.Lecture', on_delete=models.CASCADE, related_name='analytics')
    date = models.DateField()
    
    # View statistics
    total_views = models.IntegerField(default=0)
    unique_viewers = models.IntegerField(default=0)
    completion_count = models.IntegerField(default=0)
    average_completion_rate = models.FloatField(default=0.0)  # percentage
    
    # Time statistics
    average_view_time = models.IntegerField(default=0)  # in seconds
    total_view_time = models.IntegerField(default=0)    # in seconds
    
    # Engagement
    replay_count = models.IntegerField(default=0)
    download_count = models.IntegerField(default=0)
    share_count = models.IntegerField(default=0)
    
    # Performance
    quiz_completion_rate = models.FloatField(default=0.0)
    assignment_completion_rate = models.FloatField(default=0.0)
    
    # User feedback
    average_rating = models.FloatField(default=0.0)
    rating_count = models.IntegerField(default=0)
    feedback_comments = models.JSONField(default=list, blank=True)
    
    # Technical metrics
    buffering_events = models.IntegerField(default=0)
    average_buffer_time = models.FloatField(default=0.0)
    playback_errors = models.IntegerField(default=0)
    
    # Detailed tracking
    view_timeline = models.JSONField(default=dict, blank=True)
    drop_off_points = models.JSONField(default=list, blank=True)
    
    class Meta:
        verbose_name = _('Lecture Analytics')
        verbose_name_plural = _('Lecture Analytics')
        unique_together = ['lecture', 'date']
        indexes = [
            models.Index(fields=['lecture', 'date']),
            models.Index(fields=['date']),
        ]
    
    def __str__(self):
        return f"Analytics for {self.lecture} on {self.date}"
    
    def update_view_stats(self):
        """Update view statistics"""
        # In a real implementation, this would track actual views
        # For now, use the lecture's view_count
        self.total_views = self.lecture.view_count
        
        # Estimate unique viewers (simplified)
        self.unique_viewers = min(self.total_views, self.lecture.classroom.student_count)
        
        # Calculate completion rate (simplified)
        if self.unique_viewers > 0:
            self.completion_count = int(self.unique_viewers * 0.7)  # 70% completion estimate
            self.average_completion_rate = (self.completion_count / self.unique_viewers) * 100
        
        self.save()

class SystemAnalytics(BaseModel):
    """System-wide analytics"""
    date = models.DateField()
    
    # User statistics
    total_users = models.IntegerField(default=0)
    active_users = models.IntegerField(default=0)
    new_users = models.IntegerField(default=0)
    
    # Classroom statistics
    total_classrooms = models.IntegerField(default=0)
    active_classrooms = models.IntegerField(default=0)
    average_class_size = models.FloatField(default=0.0)
    
    # Content statistics
    total_lectures = models.IntegerField(default=0)
    total_assignments = models.IntegerField(default=0)
    total_quizzes = models.IntegerField(default=0)
    
    # Engagement statistics
    total_messages = models.IntegerField(default=0)
    total_attendance_records = models.IntegerField(default=0)
    average_attendance_rate = models.FloatField(default=0.0)
    
    # Performance statistics
    system_uptime = models.FloatField(default=100.0)  # percentage
    average_response_time = models.FloatField(default=0.0)  # in milliseconds
    error_rate = models.FloatField(default=0.0)  # percentage
    
    # Storage statistics
    storage_used = models.BigIntegerField(default=0)  # in bytes
    storage_total = models.BigIntegerField(default=0)  # in bytes
    media_files_count = models.IntegerField(default=0)
    
    # Network statistics
    bandwidth_used = models.BigIntegerField(default=0)  # in bytes
    peak_concurrent_users = models.IntegerField(default=0)
    
    # Detailed breakdown
    user_growth = models.JSONField(default=dict, blank=True)
    classroom_activity = models.JSONField(default=dict, blank=True)
    peak_hours = models.JSONField(default=list, blank=True)
    
    class Meta:
        verbose_name = _('System Analytics')
        verbose_name_plural = _('System Analytics')
        unique_together = ['date']
        indexes = [
            models.Index(fields=['date']),
        ]
    
    def __str__(self):
        return f"System analytics for {self.date}"
    
    def update_user_stats(self):
        """Update user statistics"""
        from apps.users.models import User
        from django.utils import timezone
        
        today = timezone.now().date()
        yesterday = today - timezone.timedelta(days=1)
        
        self.total_users = User.objects.filter(is_active=True).count()
        self.active_users = User.objects.filter(
            last_login__date=today,
            is_active=True
        ).count()
        self.new_users = User.objects.filter(
            date_joined__date=today,
            is_active=True
        ).count()
        
        self.save()
    
    def update_classroom_stats(self):
        """Update classroom statistics"""
        from apps.classroom.models import Classroom
        
        self.total_classrooms = Classroom.objects.filter(is_active=True).count()
        self.active_classrooms = Classroom.objects.filter(
            is_active=True,
            schedule__isnull=False
        ).count()
        
        # Calculate average class size
        classrooms = Classroom.objects.filter(is_active=True)
        total_students = sum(c.student_count for c in classrooms)
        
        if self.total_classrooms > 0:
            self.average_class_size = total_students / self.total_classrooms
        
        self.save()

class LearningPathAnalytics(BaseModel):
    """Learning path and progression analytics"""
    student = models.ForeignKey('users.User', on_delete=models.CASCADE, related_name='learning_paths')
    classroom = models.ForeignKey('classroom.Classroom', on_delete=models.CASCADE)
    
    # Progress tracking
    completed_lectures = models.JSONField(default=list, blank=True)
    completed_assignments = models.JSONField(default=list, blank=True)
    completed_quizzes = models.JSONField(default=list, blank=True)
    
    # Progress metrics
    overall_progress = models.FloatField(default=0.0)  # percentage
    lecture_progress = models.FloatField(default=0.0)  # percentage
    assignment_progress = models.FloatField(default=0.0)  # percentage
    quiz_progress = models.FloatField(default=0.0)  # percentage
    
    # Performance metrics
    knowledge_gaps = models.JSONField(default=list, blank=True)
    strengths = models.JSONField(default=list, blank=True)
    recommended_topics = models.JSONField(default=list, blank=True)
    
    # Time metrics
    estimated_completion_time = models.IntegerField(default=0)  # in hours
    time_spent = models.IntegerField(default=0)  # in hours
    pace_vs_schedule = models.FloatField(default=0.0)  # percentage ahead/behind
    
    # Engagement metrics
    consistency_score = models.FloatField(default=0.0)  # 0-100
    engagement_trend = models.JSONField(default=dict, blank=True)
    
    # Predictions
    predicted_final_grade = models.FloatField(default=0.0)
    at_risk_score = models.FloatField(default=0.0)  # 0-100, higher = more at risk
    intervention_needed = models.BooleanField(default=False)
    
    class Meta:
        verbose_name = _('Learning Path Analytics')
        verbose_name_plural = _('Learning Path Analytics')
        unique_together = ['student', 'classroom']
        indexes = [
            models.Index(fields=['student', 'classroom']),
            models.Index(fields=['overall_progress']),
            models.Index(fields=['at_risk_score']),
        ]
    
    def __str__(self):
        return f"Learning path for {self.student} in {self.classroom}"
    
    def update_progress(self):
        """Update learning progress"""
        from apps.classroom.models import Lecture, Assignment, Quiz
        from apps.classroom.models import QuizAttempt, AssignmentSubmission
        
        classroom = self.classroom
        
        # Total counts
        total_lectures = Lecture.objects.filter(classroom=classroom, is_published=True).count()
        total_assignments = Assignment.objects.filter(classroom=classroom).count()
        total_quizzes = Quiz.objects.filter(classroom=classroom).count()
        
        # Completed counts
        # Note: In a real implementation, you would track actual completion
        # For now, we'll use simplified logic
        
        # Calculate progress percentages
        if total_lectures > 0:
            self.lecture_progress = (len(self.completed_lectures) / total_lectures) * 100
        
        if total_assignments > 0:
            completed_assignments = AssignmentSubmission.objects.filter(
                assignment__classroom=classroom,
                student=self.student,
                status__in=['submitted', 'graded']
            ).count()
            self.assignment_progress = (completed_assignments / total_assignments) * 100
        
        if total_quizzes > 0:
            completed_quizzes = QuizAttempt.objects.filter(
                quiz__classroom=classroom,
                student=self.student,
                status__in=['submitted', 'graded']
            ).count()
            self.quiz_progress = (completed_quizzes / total_quizzes) * 100
        
        # Overall progress (weighted average)
        weights = {'lecture': 0.4, 'assignment': 0.3, 'quiz': 0.3}
        self.overall_progress = (
            self.lecture_progress * weights['lecture'] +
            self.assignment_progress * weights['assignment'] +
            self.quiz_progress * weights['quiz']
        )
        
        # Calculate at-risk score
        self.calculate_at_risk_score()
        
        self.save()
    
    def calculate_at_risk_score(self):
        """Calculate at-risk score for student"""
        # Factors affecting at-risk score:
        # 1. Progress behind schedule (> 20% behind = risk)
        # 2. Low quiz scores (< 60% average)
        # 3. Low attendance (< 70%)
        # 4. Low engagement (messages, questions)
        
        risk_factors = []
        
        # Progress risk
        if self.pace_vs_schedule < -20:  # More than 20% behind schedule
            risk_factors.append(('progress', 30))
        
        # Performance risk (using average score from StudentAnalytics)
        try:
            latest_analytics = StudentAnalytics.objects.filter(
                student=self.student,
                classroom=self.classroom
            ).order_by('-date').first()
            
            if latest_analytics and latest_analytics.average_score < 60:
                risk_factors.append(('performance', 40))
        except:
            pass
        
        # Attendance risk
        try:
            from apps.analytics.models import ClassroomAnalytics
            classroom_stats = ClassroomAnalytics.objects.filter(
                classroom=self.classroom
            ).order_by('-date').first()
            
            if classroom_stats and classroom_stats.attendance_rate < 70:
                risk_factors.append(('attendance', 20))
        except:
            pass
        
        # Engagement risk
        if self.consistency_score < 50:
            risk_factors.append(('engagement', 10))
        
        # Calculate weighted risk score
        total_weight = sum(weight for _, weight in risk_factors)
        self.at_risk_score = min(total_weight, 100)
        
        # Flag intervention needed
        self.intervention_needed = self.at_risk_score > 50
        
        self.save()

class PredictiveAnalytics(BaseModel):
    """Predictive analytics for forecasting"""
    classroom = models.ForeignKey('classroom.Classroom', on_delete=models.CASCADE, null=True, blank=True)
    student = models.ForeignKey('users.User', on_delete=models.CASCADE, null=True, blank=True)
    
    # Prediction type
    prediction_type = models.CharField(
        max_length=50,
        choices=(
            ('grade_prediction', 'Grade Prediction'),
            ('dropout_risk', 'Dropout Risk'),
            ('engagement_trend', 'Engagement Trend'),
            ('content_recommendation', 'Content Recommendation'),
            ('intervention_effectiveness', 'Intervention Effectiveness'),
        )
    )
    
    # Prediction data
    input_features = models.JSONField(default=dict, blank=True)
    prediction_result = models.JSONField(default=dict, blank=True)
    confidence_score = models.FloatField(default=0.0)  # 0-100
    
    # Time horizon
    time_horizon = models.CharField(
        max_length=20,
        choices=(
            ('short_term', 'Short Term (1 week)'),
            ('medium_term', 'Medium Term (1 month)'),
            ('long_term', 'Long Term (3 months)'),
        ),
        default='short_term'
    )
    
    # Model info
    model_version = models.CharField(max_length=50)
    model_metadata = models.JSONField(default=dict, blank=True)
    
    # Status
    is_active = models.BooleanField(default=True)
    last_updated = models.DateTimeField(auto_now=True)
    
    # Validation
    actual_outcome = models.JSONField(null=True, blank=True)
    prediction_error = models.FloatField(null=True, blank=True)
    validated_at = models.DateTimeField(null=True, blank=True)
    
    class Meta:
        verbose_name = _('Predictive Analytics')
        verbose_name_plural = _('Predictive Analytics')
        indexes = [
            models.Index(fields=['prediction_type']),
            models.Index(fields=['classroom', 'prediction_type']),
            models.Index(fields=['student', 'prediction_type']),
            models.Index(fields=['is_active']),
        ]
    
    def __str__(self):
        target = self.classroom or self.student
        return f"Prediction for {target} - {self.get_prediction_type_display()}"
    
    def validate_prediction(self, actual_data):
        """Validate prediction against actual outcome"""
        # Calculate prediction error
        # This would be specific to the prediction type
        # For example, for grade prediction:
        # error = abs(predicted_grade - actual_grade)
        
        self.actual_outcome = actual_data
        self.validated_at = timezone.now()
        
        # Calculate error (simplified)
        if 'predicted_value' in self.prediction_result and 'actual_value' in actual_data:
            predicted = self.prediction_result['predicted_value']
            actual = actual_data['actual_value']
            self.prediction_error = abs(predicted - actual)
        
        self.save()

class Report(BaseModel):
    """Analytics reports"""
    REPORT_TYPES = (
        ('attendance', 'Attendance Report'),
        ('performance', 'Performance Report'),
        ('engagement', 'Engagement Report'),
        ('progress', 'Progress Report'),
        ('system', 'System Report'),
        ('custom', 'Custom Report'),
    )
    
    FORMATS = (
        ('pdf', 'PDF'),
        ('excel', 'Excel'),
        ('csv', 'CSV'),
        ('html', 'HTML'),
        ('json', 'JSON'),
    )
    
    name = models.CharField(max_length=200)
    report_type = models.CharField(max_length=20, choices=REPORT_TYPES)
    format = models.CharField(max_length=10, choices=FORMATS, default='pdf')
    
    # Scope
    classroom = models.ForeignKey('classroom.Classroom', on_delete=models.CASCADE, null=True, blank=True)
    student = models.ForeignKey('users.User', on_delete=models.CASCADE, null=True, blank=True)
    
    # Date range
    start_date = models.DateField()
    end_date = models.DateField()
    
    # Content
    filters = models.JSONField(default=dict, blank=True)
    columns = models.JSONField(default=list, blank=True)
    summary = models.TextField(blank=True)
    
    # Generation
    generated_by = models.ForeignKey('users.User', on_delete=models.SET_NULL, null=True, related_name='generated_reports')
    generated_at = models.DateTimeField(auto_now_add=True)
    file = models.FileField(upload_to='reports/%Y/%m/%d/', null=True, blank=True)
    
    # Status
    status = models.CharField(
        max_length=20,
        choices=(
            ('pending', 'Pending'),
            ('processing', 'Processing'),
            ('completed', 'Completed'),
            ('failed', 'Failed'),
        ),
        default='pending'
    )
    
    # Schedule
    is_scheduled = models.BooleanField(default=False)
    schedule_frequency = models.CharField(
        max_length=20,
        choices=(
            ('daily', 'Daily'),
            ('weekly', 'Weekly'),
            ('monthly', 'Monthly'),
            ('quarterly', 'Quarterly'),
        ),
        blank=True
    )
    recipients = models.JSONField(default=list, blank=True)
    
    class Meta:
        verbose_name = _('Report')
        verbose_name_plural = _('Reports')
        ordering = ['-generated_at']
        indexes = [
            models.Index(fields=['report_type']),
            models.Index(fields=['classroom', 'generated_at']),
            models.Index(fields=['status']),
            models.Index(fields=['is_scheduled']),
        ]
    
    def __str__(self):
        return self.name
    
    # def generate_report(self):
    #     """Generate report file"""
    #     generate_report_task.delay(self.id)
    
    # def send_to_recipients(self):
    #     """Send report to recipients"""
    #     send_report_task.delay(self.id)

class Dashboard(BaseModel):
    """Analytics dashboards"""
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    
    # Owner
    owner = models.ForeignKey('users.User', on_delete=models.CASCADE, related_name='dashboards')
    
    # Scope
    is_public = models.BooleanField(default=False)
    shared_with = models.ManyToManyField('users.User', blank=True, related_name='shared_dashboards')
    
    # Layout
    layout_config = models.JSONField(default=dict, blank=True)
    widgets = models.JSONField(default=list, blank=True)
    
    # Settings
    refresh_interval = models.IntegerField(default=300)  # in seconds
    auto_refresh = models.BooleanField(default=True)
    
    # Filters
    default_filters = models.JSONField(default=dict, blank=True)
    date_range = models.JSONField(default=dict, blank=True)
    
    class Meta:
        verbose_name = _('Dashboard')
        verbose_name_plural = _('Dashboards')
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['owner']),
            models.Index(fields=['is_public']),
        ]
    
    def __str__(self):
        return self.name
    
    def add_widget(self, widget_type, config):
        """Add widget to dashboard"""
        if not self.widgets:
            self.widgets = []
        
        widget = {
            'id': len(self.widgets) + 1,
            'type': widget_type,
            'config': config,
            'created_at': timezone.now().isoformat()
        }
        
        self.widgets.append(widget)
        self.save()
    
    def remove_widget(self, widget_id):
        """Remove widget from dashboard"""
        if self.widgets:
            self.widgets = [w for w in self.widgets if w.get('id') != widget_id]
            self.save()
    
    def update_widget(self, widget_id, config):
        """Update widget configuration"""
        if self.widgets:
            for widget in self.widgets:
                if widget.get('id') == widget_id:
                    widget['config'] = config
                    widget['updated_at'] = timezone.now().isoformat()
                    break
            self.save()

class Widget(BaseModel):
    """Dashboard widgets"""
    WIDGET_TYPES = (
        ('attendance_chart', 'Attendance Chart'),
        ('performance_gauge', 'Performance Gauge'),
        ('engagement_timeline', 'Engagement Timeline'),
        ('progress_bar', 'Progress Bar'),
        ('leaderboard', 'Leaderboard'),
        ('activity_feed', 'Activity Feed'),
        ('heatmap', 'Heatmap'),
        ('pie_chart', 'Pie Chart'),
        ('line_chart', 'Line Chart'),
        ('bar_chart', 'Bar Chart'),
        ('stat_card', 'Stat Card'),
        ('table', 'Table'),
    )
    
    name = models.CharField(max_length=200)
    widget_type = models.CharField(max_length=50, choices=WIDGET_TYPES)
    
    # Data source
    data_source = models.CharField(max_length=100)
    query = models.JSONField(default=dict, blank=True)
    
    # Configuration
    config = models.JSONField(default=dict, blank=True)
    size = models.CharField(
        max_length=20,
        choices=(
            ('small', 'Small'),
            ('medium', 'Medium'),
            ('large', 'Large'),
            ('full', 'Full Width'),
        ),
        default='medium'
    )
    
    # Refresh
    refresh_interval = models.IntegerField(default=0)  # 0 = use dashboard setting
    
    # Owner
    created_by = models.ForeignKey('users.User', on_delete=models.CASCADE, related_name='widgets')
    
    # Sharing
    is_template = models.BooleanField(default=False)
    is_public = models.BooleanField(default=False)
    
    class Meta:
        verbose_name = _('Widget')
        verbose_name_plural = _('Widgets')
        ordering = ['name']
        indexes = [
            models.Index(fields=['widget_type']),
            models.Index(fields=['is_template']),
            models.Index(fields=['is_public']),
        ]
    
    def __str__(self):
        return f"{self.name} ({self.get_widget_type_display()})"
    
    def get_data(self, filters=None):
        """Get widget data based on filters"""
        # This would be implemented based on widget type and data source
        # For now, return placeholder data
        return {
            'labels': ['Jan', 'Feb', 'Mar', 'Apr', 'May'],
            'datasets': [{
                'label': 'Sample Data',
                'data': [65, 59, 80, 81, 56],
                'backgroundColor': 'rgba(54, 162, 235, 0.2)',
                'borderColor': 'rgba(54, 162, 235, 1)',
            }]
        }