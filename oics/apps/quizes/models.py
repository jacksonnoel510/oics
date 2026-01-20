from datetime import timezone
from django.db import models
from django.utils.translation import gettext_lazy as _
from oics.apps.core.models import BaseModel

class QuestionBank(BaseModel):
    """Repository of questions for reuse"""
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    owner = models.ForeignKey('users.User', on_delete=models.CASCADE, related_name='question_banks')
    
    # Sharing
    is_public = models.BooleanField(default=False)
    shared_with = models.ManyToManyField('users.User', blank=True, related_name='shared_question_banks')
    
    # Categories
    categories = models.JSONField(default=list, blank=True)
    tags = models.JSONField(default=list, blank=True)
    
    # Statistics
    total_questions = models.IntegerField(default=0)
    average_difficulty = models.FloatField(default=0.0)  # 1-5
    usage_count = models.IntegerField(default=0)
    
    class Meta:
        verbose_name = _('Question Bank')
        verbose_name_plural = _('Question Banks')
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['owner']),
            models.Index(fields=['is_public']),
        ]
    
    def __str__(self):
        return self.name
    
    def update_statistics(self):
        """Update question bank statistics"""
        questions = self.questions.filter(is_active=True)
        
        self.total_questions = questions.count()
        
        if self.total_questions > 0:
            total_difficulty = sum(q.difficulty for q in questions if q.difficulty)
            self.average_difficulty = total_difficulty / self.total_questions
        
        self.save()

class QuestionBankQuestion(BaseModel):
    """Questions in question bank"""
    question_bank = models.ForeignKey(QuestionBank, on_delete=models.CASCADE, related_name='questions')
    
    # Question content (reusing Question model fields)
    question_type = models.CharField(
        max_length=20,
        choices=(
            ('multiple_choice', 'Multiple Choice'),
            ('true_false', 'True/False'),
            ('short_answer', 'Short Answer'),
            ('essay', 'Essay'),
            ('matching', 'Matching'),
            ('fill_blank', 'Fill in the Blank'),
            ('ordering', 'Ordering'),
        )
    )
    text = models.TextField()
    image = models.ImageField(upload_to='question_bank/images/%Y/%m/%d/', null=True, blank=True)
    
    # Options for multiple choice
    options = models.JSONField(default=list, blank=True)
    correct_answer = models.JSONField(default=list, blank=True)
    
    # Matching questions
    matching_pairs = models.JSONField(default=list, blank=True)
    
    # Metadata
    difficulty = models.FloatField(default=3.0)  # 1-5 scale
    points = models.DecimalField(max_digits=5, decimal_places=2, default=1.0)
    explanation = models.TextField(blank=True)
    
    # Categorization
    category = models.CharField(max_length=100, blank=True)
    subcategory = models.CharField(max_length=100, blank=True)
    tags = models.JSONField(default=list, blank=True)
    
    # Bloom's taxonomy
    bloom_level = models.CharField(
        max_length=50,
        choices=(
            ('remember', 'Remember'),
            ('understand', 'Understand'),
            ('apply', 'Apply'),
            ('analyze', 'Analyze'),
            ('evaluate', 'Evaluate'),
            ('create', 'Create'),
        ),
        default='understand'
    )
    
    # Usage tracking
    times_used = models.IntegerField(default=0)
    average_time_spent = models.FloatField(default=0.0)  # in seconds
    success_rate = models.FloatField(default=0.0)  # percentage
    
    # Versions
    version = models.IntegerField(default=1)
    previous_version = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True)
    
    class Meta:
        verbose_name = _('Question Bank Question')
        verbose_name_plural = _('Question Bank Questions')
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['question_bank', 'question_type']),
            models.Index(fields=['difficulty']),
            models.Index(fields=['category']),
            models.Index(fields=['bloom_level']),
        ]
    
    def __str__(self):
        return f"{self.text[:100]}..."
    
    def create_version(self, updated_data):
        """Create new version of question"""
        new_question = QuestionBankQuestion.objects.create(
            question_bank=self.question_bank,
            question_type=updated_data.get('question_type', self.question_type),
            text=updated_data.get('text', self.text),
            image=updated_data.get('image', self.image),
            options=updated_data.get('options', self.options),
            correct_answer=updated_data.get('correct_answer', self.correct_answer),
            matching_pairs=updated_data.get('matching_pairs', self.matching_pairs),
            difficulty=updated_data.get('difficulty', self.difficulty),
            points=updated_data.get('points', self.points),
            explanation=updated_data.get('explanation', self.explanation),
            category=updated_data.get('category', self.category),
            subcategory=updated_data.get('subcategory', self.subcategory),
            tags=updated_data.get('tags', self.tags),
            bloom_level=updated_data.get('bloom_level', self.bloom_level),
            previous_version=self,
            version=self.version + 1
        )
        
        # Deactivate old version
        self.is_active = False
        self.save()
        
        return new_question
    
    def update_usage_stats(self, is_correct, time_spent):
        """Update question usage statistics"""
        self.times_used += 1
        
        # Update average time
        total_time = (self.average_time_spent * (self.times_used - 1)) + time_spent
        self.average_time_spent = total_time / self.times_used
        
        # Update success rate
        if is_correct:
            current_success = self.success_rate * (self.times_used - 1)
            self.success_rate = (current_success + 100) / self.times_used
        else:
            current_success = self.success_rate * (self.times_used - 1)
            self.success_rate = current_success / self.times_used
        
        self.save()

class QuizTemplate(BaseModel):
    """Reusable quiz templates"""
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    owner = models.ForeignKey('users.User', on_delete=models.CASCADE, related_name='quiz_templates')
    
    # Structure
    sections = models.JSONField(default=list, blank=True)
    total_questions = models.IntegerField(default=0)
    total_points = models.DecimalField(max_digits=6, decimal_places=2, default=0.0)
    
    # Settings
    time_limit = models.IntegerField(default=0)  # in minutes
    shuffle_questions = models.BooleanField(default=False)
    shuffle_answers = models.BooleanField(default=False)
    show_correct_answers = models.BooleanField(default=False)
    show_results_immediately = models.BooleanField(default=False)
    
    # Grading
    passing_score = models.DecimalField(max_digits=5, decimal_places=2, default=60.0)
    grading_rubric = models.JSONField(default=dict, blank=True)
    
    # Categories
    categories = models.JSONField(default=list, blank=True)
    tags = models.JSONField(default=list, blank=True)
    
    # Sharing
    is_public = models.BooleanField(default=False)
    shared_with = models.ManyToManyField('users.User', blank=True, related_name='shared_quiz_templates')
    
    # Usage
    times_used = models.IntegerField(default=0)
    average_score = models.FloatField(default=0.0)
    
    class Meta:
        verbose_name = _('Quiz Template')
        verbose_name_plural = _('Quiz Templates')
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['owner']),
            models.Index(fields=['is_public']),
        ]
    
    def __str__(self):
        return self.name
    
    def create_quiz_from_template(self, classroom, user, customizations=None):
        """Create a quiz from this template"""
        from apps.classroom.models import Quiz, Question
        
        # Create quiz
        quiz = Quiz.objects.create(
            classroom=classroom,
            title=f"{self.name} - {timezone.now().strftime('%Y-%m-%d')}",
            description=self.description,
            time_limit=self.time_limit,
            shuffle_questions=self.shuffle_questions,
            shuffle_answers=self.shuffle_answers,
            show_correct_answers=self.show_correct_answers,
            show_results_immediately=self.show_results_immediately,
            passing_score=self.passing_score,
            total_points=self.total_points,
        )
        
        # Apply customizations
        if customizations:
            for key, value in customizations.items():
                setattr(quiz, key, value)
        
        quiz.save()
        
        # Add questions from template
        question_order = 0
        for section in self.sections:
            if section.get('type') == 'question_bank':
                # Get questions from question bank
                question_bank_id = section.get('question_bank_id')
                count = section.get('count', 1)
                difficulty = section.get('difficulty')
                category = section.get('category')
                
                # Filter questions
                questions = QuestionBankQuestion.objects.filter(
                    question_bank_id=question_bank_id,
                    is_active=True
                )
                
                if difficulty:
                    questions = questions.filter(difficulty=difficulty)
                
                if category:
                    questions = questions.filter(category=category)
                
                # Randomly select questions
                selected_questions = questions.order_by('?')[:count]
                
                for qb_question in selected_questions:
                    question_order += 1
                    
                    # Create quiz question from bank question
                    Question.objects.create(
                        quiz=quiz,
                        question_type=qb_question.question_type,
                        text=qb_question.text,
                        image=qb_question.image,
                        options=qb_question.options,
                        correct_answer=qb_question.correct_answer,
                        matching_pairs=qb_question.matching_pairs,
                        points=qb_question.points,
                        order=question_order,
                        explanation=qb_question.explanation,
                    )
            
            elif section.get('type') == 'manual':
                # Manual questions
                for question_data in section.get('questions', []):
                    question_order += 1
                    
                    Question.objects.create(
                        quiz=quiz,
                        question_type=question_data.get('type', 'multiple_choice'),
                        text=question_data.get('text', ''),
                        options=question_data.get('options', []),
                        correct_answer=question_data.get('correct_answer', []),
                        points=question_data.get('points', 1.0),
                        order=question_order,
                        explanation=question_data.get('explanation', ''),
                    )
        
        # Update template usage
        self.times_used += 1
        self.save()
        
        return quiz

class AdvancedQuizAnalytics(BaseModel):
    """Advanced quiz analytics"""
    quiz = models.ForeignKey('classroom.Quiz', on_delete=models.CASCADE, related_name='advanced_analytics')
    
    # Overall statistics
    total_attempts = models.IntegerField(default=0)
    completion_rate = models.FloatField(default=0.0)  # percentage
    average_time_spent = models.FloatField(default=0.0)  # in minutes
    
    # Question-level analytics
    question_analytics = models.JSONField(default=dict, blank=True)
    
    # Difficulty analysis
    item_difficulty = models.JSONField(default=dict, blank=True)  # p-values
    discrimination_index = models.JSONField(default=dict, blank=True)
    
    # Reliability
    cronbach_alpha = models.FloatField(null=True, blank=True)  # Reliability coefficient
    standard_error = models.FloatField(null=True, blank=True)
    
    # Score distribution
    score_distribution = models.JSONField(default=dict, blank=True)
    percentile_ranks = models.JSONField(default=dict, blank=True)
    
    # Time analysis
    time_distribution = models.JSONField(default=dict, blank=True)
    speed_accuracy_tradeoff = models.FloatField(null=True, blank=True)
    
    # Feedback analysis
    common_mistakes = models.JSONField(default=list, blank=True)
    concept_mastery = models.JSONField(default=dict, blank=True)
    
    class Meta:
        verbose_name = _('Advanced Quiz Analytics')
        verbose_name_plural = _('Advanced Quiz Analytics')
        unique_together = ['quiz']
        indexes = [
            models.Index(fields=['quiz']),
        ]
    
    def __str__(self):
        return f"Advanced analytics for {self.quiz}"
    
    def calculate_item_difficulty(self):
        """Calculate item difficulty (p-value) for each question"""
        from apps.classroom.models import QuizAttempt, Question
        
        attempts = QuizAttempt.objects.filter(
            quiz=self.quiz,
            status='graded'
        )
        
        question_analytics = {}
        questions = self.quiz.questions.all()
        
        for question in questions:
            correct_count = 0
            total_attempts = 0
            
            for attempt in attempts:
                answer = attempt.answers.get(str(question.id))
                if answer:
                    total_attempts += 1
                    
                    # Check if answer is correct
                    if question.check_answer(answer):
                        correct_count += 1
            
            # Calculate p-value (difficulty)
            p_value = correct_count / total_attempts if total_attempts > 0 else 0
            
            question_analytics[str(question.id)] = {
                'p_value': p_value,
                'correct_count': correct_count,
                'total_attempts': total_attempts,
                'difficulty': 'Easy' if p_value > 0.7 else 'Medium' if p_value > 0.3 else 'Hard'
            }
        
        self.question_analytics = question_analytics
        self.save()
    
    def calculate_discrimination_index(self):
        """Calculate discrimination index for each question"""
        from apps.classroom.models import QuizAttempt, Question
        
        attempts = QuizAttempt.objects.filter(
            quiz=self.quiz,
            status='graded'
        ).order_by('-percentage')
        
        if attempts.count() < 20:  # Need sufficient data
            return
        
        # Split into high and low groups (27% each)
        n = attempts.count()
        group_size = int(n * 0.27)
        
        high_group = attempts[:group_size]
        low_group = attempts[-group_size:]
        
        questions = self.quiz.questions.all()
        discrimination_data = {}
        
        for question in questions:
            # Calculate correct counts in high and low groups
            high_correct = 0
            low_correct = 0
            
            for attempt in high_group:
                answer = attempt.answers.get(str(question.id))
                if answer and question.check_answer(answer):
                    high_correct += 1
            
            for attempt in low_group:
                answer = attempt.answers.get(str(question.id))
                if answer and question.check_answer(answer):
                    low_correct += 1
            
            # Calculate discrimination index
            discrimination = (high_correct - low_correct) / group_size
            
            discrimination_data[str(question.id)] = {
                'discrimination_index': discrimination,
                'high_correct': high_correct,
                'low_correct': low_correct,
                'quality': 'Excellent' if discrimination > 0.3 else 
                         'Good' if discrimination > 0.2 else
                         'Fair' if discrimination > 0.1 else
                         'Poor' if discrimination > 0 else
                         'Negative'
            }
        
        self.discrimination_index = discrimination_data
        self.save()
    
    def calculate_cronbach_alpha(self):
        """Calculate Cronbach's alpha for quiz reliability"""
        from apps.classroom.models import QuizAttempt, Question
        import numpy as np
        
        attempts = QuizAttempt.objects.filter(
            quiz=self.quiz,
            status='graded'
        )
        
        if attempts.count() < 2:  # Need at least 2 attempts
            return
        
        questions = self.quiz.questions.all()
        
        # Create score matrix
        scores = []
        for attempt in attempts:
            attempt_scores = []
            for question in questions:
                answer = attempt.answers.get(str(question.id))
                if answer and question.check_answer(answer):
                    attempt_scores.append(float(question.points))
                else:
                    attempt_scores.append(0.0)
            scores.append(attempt_scores)
        
        if not scores:
            return
        
        scores = np.array(scores)
        
        # Calculate Cronbach's alpha
        k = scores.shape[1]  # number of questions
        item_variances = np.var(scores, axis=0, ddof=1)
        total_variances = np.var(np.sum(scores, axis=1), ddof=1)
        
        if total_variances > 0:
            alpha = (k / (k - 1)) * (1 - np.sum(item_variances) / total_variances)
            self.cronbach_alpha = alpha
            self.save()

class QuizSession(BaseModel):
    """Live quiz sessions with proctoring"""
    quiz = models.ForeignKey('classroom.Quiz', on_delete=models.CASCADE, related_name='sessions')
    
    # Session info
    session_id = models.CharField(max_length=100, unique=True)
    started_by = models.ForeignKey('users.User', on_delete=models.CASCADE, related_name='started_quiz_sessions')
    
    # Timing
    start_time = models.DateTimeField()
    end_time = models.DateTimeField()
    
    # Proctoring settings
    require_webcam = models.BooleanField(default=False)
    require_microphone = models.BooleanField(default=False)
    require_screen_share = models.BooleanField(default=False)
    prevent_copy_paste = models.BooleanField(default=True)
    prevent_new_tabs = models.BooleanField(default=True)
    enable_face_detection = models.BooleanField(default=False)
    enable_voice_detection = models.BooleanField(default=False)
    
    # Participants
    participants = models.ManyToManyField('users.User', through='QuizSessionParticipant', related_name='quiz_sessions')
    
    # Status
    status = models.CharField(
        max_length=20,
        choices=(
            ('scheduled', 'Scheduled'),
            ('active', 'Active'),
            ('ended', 'Ended'),
            ('cancelled', 'Cancelled'),
        ),
        default='scheduled'
    )
    
    # Results
    results_published = models.BooleanField(default=False)
    
    class Meta:
        verbose_name = _('Quiz Session')
        verbose_name_plural = _('Quiz Sessions')
        ordering = ['-start_time']
        indexes = [
            models.Index(fields=['quiz', 'status']),
            models.Index(fields=['session_id']),
            models.Index(fields=['start_time', 'end_time']),
        ]
    
    def __str__(self):
        return f"Quiz session: {self.quiz.title} - {self.session_id}"
    
    @property
    def is_active(self):
        now = timezone.now()
        return (
            self.status == 'active' and
            self.start_time <= now <= self.end_time
        )
    
    def start_session(self):
        """Start the quiz session"""
        self.status = 'active'
        self.start_time = timezone.now()
        self.save()
    
    def end_session(self):
        """End the quiz session"""
        self.status = 'ended'
        self.end_time = timezone.now()
        self.save()
    
    def add_participant(self, user):
        """Add participant to session"""
        QuizSessionParticipant.objects.get_or_create(
            session=self,
            user=user
        )

class QuizSessionParticipant(BaseModel):
    """Participants in quiz sessions"""
    session = models.ForeignKey(QuizSession, on_delete=models.CASCADE)
    user = models.ForeignKey('users.User', on_delete=models.CASCADE)
    
    # Joining
    joined_at = models.DateTimeField(null=True, blank=True)
    left_at = models.DateTimeField(null=True, blank=True)
    
    # Proctoring data
    webcam_feed = models.JSONField(default=dict, blank=True)
    audio_feed = models.JSONField(default=dict, blank=True)
    screen_share_feed = models.JSONField(default=dict, blank=True)
    
    # Violations
    violations = models.JSONField(default=list, blank=True)
    violation_count = models.IntegerField(default=0)
    is_disqualified = models.BooleanField(default=False)
    
    # Attempt
    attempt = models.ForeignKey('classroom.QuizAttempt', on_delete=models.SET_NULL, null=True, blank=True)
    
    class Meta:
        unique_together = ['session', 'user']
        indexes = [
            models.Index(fields=['session', 'user']),
            models.Index(fields=['is_disqualified']),
        ]
    
    def __str__(self):
        return f"{self.user} in {self.session}"
    
    def join_session(self):
        """Mark participant as joined"""
        self.joined_at = timezone.now()
        self.save()
    
    def leave_session(self):
        """Mark participant as left"""
        self.left_at = timezone.now()
        self.save()
    
    def add_violation(self, violation_type, evidence=None):
        """Add proctoring violation"""
        self.violations.append({
            'type': violation_type,
            'timestamp': timezone.now().isoformat(),
            'evidence': evidence
        })
        
        self.violation_count += 1
        
        # Auto-disqualify if too many violations
        if self.violation_count >= 3:
            self.is_disqualified = True
        
        self.save()

class QuizReport(BaseModel):
    """Quiz reports and insights"""
    quiz = models.ForeignKey('classroom.Quiz', on_delete=models.CASCADE, related_name='reports')
    
    # Report type
    report_type = models.CharField(
        max_length=50,
        choices=(
            ('performance', 'Performance Report'),
            ('item_analysis', 'Item Analysis Report'),
            ('proctoring', 'Proctoring Report'),
            ('comparative', 'Comparative Report'),
            ('detailed', 'Detailed Analytics Report'),
        )
    )
    
    # Content
    title = models.CharField(max_length=200)
    summary = models.TextField(blank=True)
    insights = models.JSONField(default=list, blank=True)
    recommendations = models.JSONField(default=list, blank=True)
    
    # Data
    data = models.JSONField(default=dict, blank=True)
    charts = models.JSONField(default=list, blank=True)
    tables = models.JSONField(default=list, blank=True)
    
    # Generation
    generated_by = models.ForeignKey('users.User', on_delete=models.SET_NULL, null=True)
    generated_at = models.DateTimeField(auto_now_add=True)
    
    # File
    file = models.FileField(upload_to='quiz_reports/%Y/%m/%d/', null=True, blank=True)
    file_format = models.CharField(
        max_length=10,
        choices=(
            ('pdf', 'PDF'),
            ('excel', 'Excel'),
            ('html', 'HTML'),
            ('json', 'JSON'),
        ),
        default='pdf'
    )
    
    # Sharing
    is_public = models.BooleanField(default=False)
    shared_with = models.JSONField(default=list, blank=True)
    
    class Meta:
        verbose_name = _('Quiz Report')
        verbose_name_plural = _('Quiz Reports')
        ordering = ['-generated_at']
        indexes = [
            models.Index(fields=['quiz', 'report_type']),
            models.Index(fields=['generated_at']),
        ]
    
    def __str__(self):
        return f"{self.title} - {self.quiz}"
    
    # def generate_report(self):
    #     """Generate report file"""
    #     generate_quiz_report.delay(self.id)