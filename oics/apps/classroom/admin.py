# apps/classroom/admin.py
from django.contrib import admin
from django.utils.html import format_html
from django.urls import reverse
from .models import Classroom, Lecture, Attendance

@admin.register(Classroom)
class ClassroomAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'teacher', 'student_count', 'is_active', 'created_at')
    list_filter = ('is_active', 'teacher', 'created_at')
    search_fields = ('code', 'name', 'teacher__username')
    readonly_fields = ('created_at', 'updated_at')
    filter_horizontal = ('students',)
    actions = ['activate_classrooms', 'deactivate_classrooms']
    
    fieldsets = (
        ('Basic Information', {
            'fields': ('code', 'name', 'description', 'teacher')
        }),
        ('Students', {
            'fields': ('students',)
        }),
        ('Settings', {
            'fields': ('is_active', 'settings', 'schedule')
        }),
        ('Metadata', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )
    
    def student_count(self, obj):
        return obj.students.count()
    student_count.short_description = 'Students'
    
    def activate_classrooms(self, request, queryset):
        queryset.update(is_active=True)
        self.message_user(request, f"{queryset.count()} classrooms activated.")
    activate_classrooms.short_description = "Activate selected classrooms"
    
    def deactivate_classrooms(self, request, queryset):
        queryset.update(is_active=False)
        self.message_user(request, f"{queryset.count()} classrooms deactivated.")
    deactivate_classrooms.short_description = "Deactivate selected classrooms"

@admin.register(Lecture)
class LectureAdmin(admin.ModelAdmin):
    list_display = ('title', 'classroom', 'lecture_type', 'duration', 'order', 'is_published')
    list_filter = ('lecture_type', 'is_published', 'classroom')
    search_fields = ('title', 'description', 'classroom__name')
    readonly_fields = ('published_at', 'created_at', 'updated_at')
    
    fieldsets = (
        ('Lecture Information', {
            'fields': ('classroom', 'title', 'description', 'lecture_type')
        }),
        ('Content', {
            'fields': ('content_file', 'duration', 'order', 'metadata')
        }),
        ('Publication', {
            'fields': ('is_published', 'published_at')
        }),
        ('Metadata', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )
    
    def save_model(self, request, obj, form, change):
        if 'is_published' in form.changed_data and obj.is_published:
            from django.utils import timezone
            obj.published_at = timezone.now()
        super().save_model(request, obj, form, change)

@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = ('student', 'classroom', 'date', 'status', 'check_in_time')
    list_filter = ('status', 'date', 'classroom')
    search_fields = ('student__username', 'classroom__name')
    readonly_fields = ('created_at', 'updated_at')
    date_hierarchy = 'date'