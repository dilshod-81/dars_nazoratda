from django.conf import settings
from django.db import models
from django.utils import timezone


class Classroom(models.Model):
    name = models.CharField("Xona nomi", max_length=60, unique=True)
    camera_name = models.CharField("Kamera nomi", max_length=80, default="Asosiy kamera")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Sinf xonasi"
        verbose_name_plural = "Sinf xonalari"

    def __str__(self):
        return self.name


class StudentGroup(models.Model):
    name = models.CharField("Guruh nomi", max_length=60, unique=True)
    description = models.CharField("Izoh", max_length=160, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Guruh"
        verbose_name_plural = "Guruhlar"

    def __str__(self):
        return self.name


class Person(models.Model):
    ROLE_TEACHER = "teacher"
    ROLE_STUDENT = "student"
    ROLE_CHOICES = [
        (ROLE_TEACHER, "O'qituvchi"),
        (ROLE_STUDENT, "Talaba"),
    ]

    role = models.CharField("Rol", max_length=16, choices=ROLE_CHOICES, default=ROLE_STUDENT)
    full_name = models.CharField("F.I.SH.", max_length=120)
    code = models.CharField(
        "Qisqa belgi / ID",
        max_length=40,
        blank=True,
        help_text="Kamerada chiqadigan qisqa nom, masalan: O'qituvchi, Ozodbek, 1_Shaxzod",
    )
    group = models.ForeignKey(
        StudentGroup,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="students",
        verbose_name="Guruh",
    )
    photo = models.ImageField("Rasm", upload_to="faces/", null=True, blank=True)
    face_descriptor = models.JSONField("Yuz vektori (128)", null=True, blank=True)
    is_active = models.BooleanField("Faol", default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["role", "full_name"]
        verbose_name = "Shaxs (O'qituvchi / Talaba)"
        verbose_name_plural = "O'qituvchi va talabalar"

    @property
    def display_label(self):
        return (self.code or self.full_name).strip()

    @property
    def has_face(self):
        return isinstance(self.face_descriptor, list) and len(self.face_descriptor) == 128

    def __str__(self):
        prefix = "O'qituvchi" if self.role == self.ROLE_TEACHER else "Talaba"
        return f"{self.display_label} ({prefix})"


class LessonSession(models.Model):
    SOURCE_LIVE = "live"
    SOURCE_VIDEO = "video"
    SOURCE_CHOICES = [
        (SOURCE_LIVE, "Jonli kamera"),
        (SOURCE_VIDEO, "Video fayl"),
    ]

    STATUS_WAITING = "waiting"
    STATUS_ACTIVE = "active"
    STATUS_FINISHED = "finished"
    STATUS_CHOICES = [
        (STATUS_WAITING, "O'qituvchi kutilmoqda"),
        (STATUS_ACTIVE, "Dars ketmoqda"),
        (STATUS_FINISHED, "Yakunlangan"),
    ]

    title = models.CharField("Dars nomi", max_length=150, default="Dars nazorati")
    classroom = models.ForeignKey(
        Classroom, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="sessions", verbose_name="Xona",
    )
    group = models.ForeignKey(
        StudentGroup, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="sessions", verbose_name="Guruh",
    )
    teacher = models.ForeignKey(
        Person, on_delete=models.SET_NULL, null=True, blank=True,
        limit_choices_to={"role": Person.ROLE_TEACHER},
        related_name="taught_sessions", verbose_name="O'qituvchi",
    )
    source_type = models.CharField("Manba", max_length=16, choices=SOURCE_CHOICES, default=SOURCE_VIDEO)
    video_name = models.CharField("Video fayl nomi", max_length=255, blank=True)
    status = models.CharField("Holat", max_length=16, choices=STATUS_CHOICES, default=STATUS_WAITING)
    started_at = models.DateTimeField("Boshlangan vaqt", null=True, blank=True)
    ended_at = models.DateTimeField("Tugagan vaqt", null=True, blank=True)
    started_video_sec = models.FloatField("Boshlanish (video sek)", null=True, blank=True)
    ended_video_sec = models.FloatField("Tugash (video sek)", null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Dars sessiyasi"
        verbose_name_plural = "Dars sessiyalari"

    @property
    def violation_count(self):
        return self.events.exclude(event_type=BehaviorEvent.EVENT_LATE).count()

    def __str__(self):
        return f"{self.title} ({self.get_status_display()})"


class LessonPresence(models.Model):
    STATUS_ON_TIME = "on_time"
    STATUS_LATE = "late"
    STATUS_LEFT_EARLY = "left_early"
    STATUS_ABSENT = "absent"
    STATUS_CHOICES = [
        (STATUS_ON_TIME, "Vaqtida keldi"),
        (STATUS_LATE, "Kechikib keldi"),
        (STATUS_LEFT_EARLY, "Vaqtli chiqib ketdi"),
        (STATUS_ABSENT, "Kelmadi"),
    ]

    session = models.ForeignKey(LessonSession, on_delete=models.CASCADE, related_name="presences")
    student = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="lesson_presences")
    status = models.CharField("Davomat holati", max_length=20, choices=STATUS_CHOICES, default=STATUS_ON_TIME)
    first_seen_sec = models.FloatField("Kirgan vaqti (sek)", null=True, blank=True)
    first_seen_at = models.DateTimeField(default=timezone.now)
    last_seen_at = models.DateTimeField(default=timezone.now)
    attention_score = models.PositiveSmallIntegerField("Diqqat balli (%)", default=100)
    violation_count = models.PositiveIntegerField("Qoidabuzarliklar", default=0)

    class Meta:
        unique_together = ("session", "student")
        ordering = ["student__full_name"]
        verbose_name = "Dars davomati"
        verbose_name_plural = "Dars davomatlari"

    def __str__(self):
        return f"{self.student.display_label} — {self.get_status_display()}"


class BehaviorEvent(models.Model):
    EVENT_LATE = "late"
    EVENT_SLEEPING = "sleeping"
    EVENT_TURNING = "turning"
    EVENT_INTERACTION = "interaction"
    EVENT_LEFT_EARLY = "left_early"
    EVENT_CHOICES = [
        (EVENT_LATE, "Kechikib keldi"),
        (EVENT_SLEEPING, "Partaga bosh qo'ydi / uxladi"),
        (EVENT_TURNING, "Yon/orqaga burildi / gaplashdi"),
        (EVENT_INTERACTION, "Narsa uzatdi / chalg'idi"),
        (EVENT_LEFT_EARLY, "Darsdan chiqib ketdi"),
    ]
    PENALTIES = {
        EVENT_LATE: 10,
        EVENT_SLEEPING: 15,
        EVENT_TURNING: 8,
        EVENT_INTERACTION: 10,
        EVENT_LEFT_EARLY: 20,
    }

    session = models.ForeignKey(LessonSession, on_delete=models.CASCADE, related_name="events")
    student = models.ForeignKey(
        Person, on_delete=models.SET_NULL, null=True, blank=True, related_name="behavior_events"
    )
    track_label = models.CharField("Kuzatuv yorlig'i", max_length=80)
    event_type = models.CharField("Hodisa turi", max_length=24, choices=EVENT_CHOICES)
    video_second = models.FloatField("Video vaqti (sek)", null=True, blank=True)
    occurred_at = models.DateTimeField(default=timezone.now)
    details = models.CharField("Tafsilot", max_length=255, blank=True)
    snapshot = models.ImageField("Dalil rasmi", upload_to="snapshots/", null=True, blank=True)

    class Meta:
        ordering = ["-occurred_at", "-id"]
        indexes = [models.Index(fields=["session", "event_type"])]
        verbose_name = "Intizom hodisasi"
        verbose_name_plural = "Intizom hodisalari"

    @property
    def video_time_str(self):
        if self.video_second is None:
            return timezone.localtime(self.occurred_at).strftime("%H:%M:%S")
        sec = max(0, int(self.video_second))
        return f"{sec // 60:02d}:{sec % 60:02d}"

    def __str__(self):
        return f"{self.track_label}: {self.get_event_type_display()}"
