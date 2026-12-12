import base64
import io
import math
from datetime import timedelta

from django.core.files.base import ContentFile
from django.utils import timezone
from PIL import Image

from .models import BehaviorEvent, LessonPresence, LessonSession, Person


MAX_SNAPSHOT_BYTES = 2 * 1024 * 1024


def valid_descriptor(desc):
    return (
        isinstance(desc, list)
        and len(desc) == 128
        and all(
            isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)
            for x in desc
        )
    )


def decode_image_data_url(data_url, prefix="snap"):
    """Brauzerdan kelgan base64 rasmni tekshirib JPEG ContentFile qaytaradi."""
    if not isinstance(data_url, str) or "," not in data_url:
        return None
    header, b64 = data_url.split(",", 1)
    if not header.startswith("data:image/"):
        return None
    try:
        raw = base64.b64decode(b64, validate=True)
    except Exception:
        return None
    if not raw or len(raw) > MAX_SNAPSHOT_BYTES:
        return None
    try:
        with Image.open(io.BytesIO(raw)) as im:
            im.verify()
        with Image.open(io.BytesIO(raw)) as im:
            rgb = im.convert("RGB")
            rgb.thumbnail((960, 720))
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=82)
            return ContentFile(buf.getvalue(), name=f"{prefix}_{int(timezone.now().timestamp() * 1000)}.jpg")
    except Exception:
        return None


def upsert_presence(session, student, is_late=False, video_sec=None, now=None):
    now = now or timezone.now()
    presence, created = LessonPresence.objects.get_or_create(
        session=session,
        student=student,
        defaults={
            "status": LessonPresence.STATUS_LATE if is_late else LessonPresence.STATUS_ON_TIME,
            "first_seen_sec": video_sec,
            "first_seen_at": now,
            "last_seen_at": now,
        },
    )
    if not created:
        presence.last_seen_at = now
        presence.save(update_fields=["last_seen_at"])
    return presence, created


def record_behavior_event(
    session,
    event_type,
    track_label,
    student=None,
    video_sec=None,
    details="",
    snapshot_data_url="",
    now=None,
):
    """Qoidabuzarlik hodisasini yozadi va talaba diqqat ballini yangilaydi (10 soniyalik spam filtr bilan)."""
    now = now or timezone.now()
    recent = BehaviorEvent.objects.filter(
        session=session,
        event_type=event_type,
        track_label=track_label[:80],
    ).order_by("-occurred_at", "-id").first()

    if recent is not None:
        if video_sec is not None and recent.video_second is not None:
            if abs(video_sec - recent.video_second) < 8.0:
                return recent, False
        elif (now - recent.occurred_at) < timedelta(seconds=8):
            return recent, False

    snap_file = decode_image_data_url(snapshot_data_url, prefix=f"ev_{session.pk}")
    event = BehaviorEvent.objects.create(
        session=session,
        student=student,
        track_label=track_label[:80],
        event_type=event_type,
        video_second=video_sec,
        occurred_at=now,
        details=details[:255],
        snapshot=snap_file,
    )

    if student is not None and student.role == Person.ROLE_STUDENT:
        presence, _ = upsert_presence(
            session,
            student,
            is_late=(event_type == BehaviorEvent.EVENT_LATE),
            video_sec=video_sec,
            now=now,
        )
        penalty = BehaviorEvent.PENALTIES.get(event_type, 8)
        presence.violation_count = (presence.violation_count or 0) + 1
        presence.attention_score = max(0, (presence.attention_score or 100) - penalty)
        update_fields = ["violation_count", "attention_score", "last_seen_at"]
        if event_type == BehaviorEvent.EVENT_LEFT_EARLY:
            presence.status = LessonPresence.STATUS_LEFT_EARLY
            update_fields.append("status")
        elif event_type == BehaviorEvent.EVENT_LATE and presence.status == LessonPresence.STATUS_ON_TIME:
            presence.status = LessonPresence.STATUS_LATE
            update_fields.append("status")
        presence.save(update_fields=update_fields)

    return event, True


def finalize_session(session, video_sec=None, now=None):
    """Darsni yakunlaydi va kelmagan guruh talabalarini 'Kelmadi' sifatida qayd etadi."""
    now = now or timezone.now()
    session.status = LessonSession.STATUS_FINISHED
    session.ended_at = session.ended_at or now
    if video_sec is not None:
        session.ended_video_sec = video_sec
    session.save(update_fields=["status", "ended_at", "ended_video_sec"])

    if session.group_id:
        present_ids = set(
            session.presences.values_list("student_id", flat=True)
        )
        missing = Person.objects.filter(
            role=Person.ROLE_STUDENT,
            is_active=True,
            group_id=session.group_id,
        ).exclude(pk__in=present_ids)
        LessonPresence.objects.bulk_create([
            LessonPresence(
                session=session,
                student=st,
                status=LessonPresence.STATUS_ABSENT,
                attention_score=0,
                violation_count=0,
                first_seen_at=now,
                last_seen_at=now,
            )
            for st in missing
        ])
    return session
