from django.contrib import admin

from .models import BehaviorEvent, Classroom, LessonPresence, LessonSession, Person, StudentGroup


@admin.register(Classroom)
class ClassroomAdmin(admin.ModelAdmin):
    list_display = ("name", "camera_name", "created_at")
    search_fields = ("name",)


@admin.register(StudentGroup)
class StudentGroupAdmin(admin.ModelAdmin):
    list_display = ("name", "description", "created_at")
    search_fields = ("name",)


@admin.register(Person)
class PersonAdmin(admin.ModelAdmin):
    list_display = ("display_label", "full_name", "role", "group", "has_face_icon", "is_active")
    list_filter = ("role", "group", "is_active")
    search_fields = ("full_name", "code")

    @admin.display(description="Yuz", boolean=True)
    def has_face_icon(self, obj):
        return obj.has_face


@admin.register(LessonSession)
class LessonSessionAdmin(admin.ModelAdmin):
    list_display = ("title", "classroom", "group", "teacher", "source_type", "status", "started_at", "ended_at")
    list_filter = ("status", "source_type", "classroom", "group")
    search_fields = ("title", "video_name")


@admin.register(LessonPresence)
class LessonPresenceAdmin(admin.ModelAdmin):
    list_display = ("student", "session", "status", "attention_score", "violation_count", "first_seen_at")
    list_filter = ("status", "session")
    search_fields = ("student__full_name", "student__code")


@admin.register(BehaviorEvent)
class BehaviorEventAdmin(admin.ModelAdmin):
    list_display = ("track_label", "event_type", "session", "video_time_str", "occurred_at")
    list_filter = ("event_type", "session")
    search_fields = ("track_label", "details")
