import csv
import json

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Avg, Count, Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView

from .models import BehaviorEvent, Classroom, LessonPresence, LessonSession, Person, StudentGroup
from .services import (
    decode_image_data_url,
    finalize_session,
    record_behavior_event,
    upsert_presence,
    valid_descriptor,
)


def _parse_json(request):
    try:
        data = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _serialize_persons(group_id=None):
    qs = Person.objects.filter(is_active=True).exclude(face_descriptor__isnull=True)
    if group_id:
        qs = qs.filter(Q(role=Person.ROLE_TEACHER) | Q(group_id=group_id) | Q(group__isnull=True))
    items = []
    for p in qs.select_related("group"):
        if valid_descriptor(p.face_descriptor):
            items.append({
                "id": p.pk,
                "role": p.role,
                "label": p.display_label,
                "full_name": p.full_name,
                "group": p.group.name if p.group else "",
                "descriptor": p.face_descriptor,
            })
    return items


def _serialize_session_snapshot(session):
    presences = [
        {
            "student_id": pr.student_id,
            "name": pr.student.display_label,
            "full_name": pr.student.full_name,
            "status": pr.status,
            "status_display": pr.get_status_display(),
            "attention_score": pr.attention_score,
            "violation_count": pr.violation_count,
        }
        for pr in session.presences.select_related("student").order_by("student__full_name")
    ]
    events = [
        {
            "id": ev.pk,
            "track_label": ev.track_label,
            "student_id": ev.student_id,
            "event_type": ev.event_type,
            "event_display": ev.get_event_type_display(),
            "time_str": ev.video_time_str,
            "details": ev.details,
            "snapshot_url": ev.snapshot.url if ev.snapshot else "",
        }
        for ev in session.events.select_related("student")[:60]
    ]
    return {
        "status": session.status,
        "status_display": session.get_status_display(),
        "teacher_name": session.teacher.display_label if session.teacher else "",
        "presences": presences,
        "events": events,
    }


class DashboardView(LoginRequiredMixin, TemplateView):
    template_name = "monitor/dashboard.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        sessions = LessonSession.objects.select_related("classroom", "group", "teacher").annotate(
            present_total=Count("presences", distinct=True),
            event_total=Count("events", distinct=True),
        )[:25]
        avg_att = LessonPresence.objects.aggregate(avg=Avg("attention_score"))["avg"]
        ctx.update({
            "sessions": sessions,
            "classrooms": Classroom.objects.all(),
            "groups": StudentGroup.objects.all(),
            "total_sessions": LessonSession.objects.count(),
            "total_students": Person.objects.filter(role=Person.ROLE_STUDENT, is_active=True).count(),
            "total_teachers": Person.objects.filter(role=Person.ROLE_TEACHER, is_active=True).count(),
            "total_events": BehaviorEvent.objects.count(),
            "avg_attention": round(avg_att) if avg_att is not None else 100,
        })
        return ctx


class SessionCreateView(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request):
        title = (request.POST.get("title") or "").strip()[:150] or "Dars nazorati"
        classroom_id = request.POST.get("classroom") or ""
        group_id = request.POST.get("group") or ""
        source_type = request.POST.get("source_type")
        if source_type not in (LessonSession.SOURCE_LIVE, LessonSession.SOURCE_VIDEO):
            source_type = LessonSession.SOURCE_VIDEO

        classroom = Classroom.objects.filter(pk=classroom_id).first() if classroom_id.isdigit() else None
        group = StudentGroup.objects.filter(pk=group_id).first() if group_id.isdigit() else None

        session = LessonSession.objects.create(
            title=title,
            classroom=classroom,
            group=group,
            source_type=source_type,
            created_by=request.user,
        )
        return redirect("monitor_session", pk=session.pk)


class SessionDeleteView(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        session = get_object_or_404(LessonSession, pk=pk)
        session.delete()
        messages.success(request, "Dars sessiyasi o'chirildi.")
        return redirect("dashboard")


class MonitorView(LoginRequiredMixin, TemplateView):
    template_name = "monitor/monitor.html"

    def get(self, request, *args, **kwargs):
        pk = kwargs.get("pk")
        if pk is None:
            latest = LessonSession.objects.exclude(status=LessonSession.STATUS_FINISHED).first()
            if latest is None:
                latest = LessonSession.objects.create(
                    title=f"Dars nazorati ({timezone.localtime():%d.%m %H:%M})",
                    classroom=Classroom.objects.first(),
                    group=StudentGroup.objects.first(),
                    source_type=LessonSession.SOURCE_VIDEO,
                    created_by=request.user,
                )
            return redirect("monitor_session", pk=latest.pk)
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        session = get_object_or_404(
            LessonSession.objects.select_related("classroom", "group", "teacher"),
            pk=self.kwargs["pk"],
        )
        ctx.update({
            "session": session,
            "groups": StudentGroup.objects.all(),
            "persons_data": _serialize_persons(session.group_id),
            "initial_state": _serialize_session_snapshot(session),
        })
        return ctx


class SessionDetailView(LoginRequiredMixin, TemplateView):
    template_name = "monitor/session_detail.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        session = get_object_or_404(
            LessonSession.objects.select_related("classroom", "group", "teacher"),
            pk=self.kwargs["pk"],
        )
        event_filter = (self.request.GET.get("type") or "").strip()
        presences = list(
            session.presences.select_related("student", "student__group").order_by("student__full_name")
        )
        events_qs = session.events.select_related("student").order_by("video_second", "occurred_at", "id")
        if event_filter:
            events_qs = events_qs.filter(event_type=event_filter)
        events = list(events_qs)

        counts = {
            "on_time": sum(1 for p in presences if p.status == LessonPresence.STATUS_ON_TIME),
            "late": sum(1 for p in presences if p.status == LessonPresence.STATUS_LATE),
            "left_early": sum(1 for p in presences if p.status == LessonPresence.STATUS_LEFT_EARLY),
            "absent": sum(1 for p in presences if p.status == LessonPresence.STATUS_ABSENT),
        }
        avg_att = (
            round(sum(p.attention_score for p in presences) / len(presences))
            if presences else 100
        )
        ctx.update({
            "session": session,
            "presences": presences,
            "events": events,
            "event_filter": event_filter,
            "event_choices": BehaviorEvent.EVENT_CHOICES,
            "counts": counts,
            "avg_attention": avg_att,
        })
        return ctx


class SessionExportCsvView(LoginRequiredMixin, View):
    def get(self, request, pk):
        session = get_object_or_404(LessonSession, pk=pk)
        resp = HttpResponse(content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = f'attachment; filename="dars_nazorat_{session.pk}.csv"'
        resp.write("\ufeff")  # Excel uchun UTF-8 BOM
        writer = csv.writer(resp)
        writer.writerow(["Dars", session.title, "Holat", session.get_status_display()])
        writer.writerow([])
        writer.writerow(["Talaba", "Belgi", "Davomat holati", "Diqqat (%)", "Qoidabuzarliklar"])
        for pr in session.presences.select_related("student"):
            writer.writerow([
                pr.student.full_name,
                pr.student.display_label,
                pr.get_status_display(),
                pr.attention_score,
                pr.violation_count,
            ])
        writer.writerow([])
        writer.writerow(["Vaqt", "Shaxs", "Hodisa", "Tafsilot"])
        for ev in session.events.order_by("video_second", "occurred_at"):
            writer.writerow([
                ev.video_time_str,
                ev.track_label,
                ev.get_event_type_display(),
                ev.details,
            ])
        return resp


class PersonsView(LoginRequiredMixin, TemplateView):
    template_name = "monitor/persons.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        role_filter = (self.request.GET.get("role") or "").strip()
        group_filter = (self.request.GET.get("group") or "").strip()
        qs = Person.objects.filter(is_active=True).select_related("group")
        if role_filter in (Person.ROLE_TEACHER, Person.ROLE_STUDENT):
            qs = qs.filter(role=role_filter)
        if group_filter.isdigit():
            qs = qs.filter(group_id=int(group_filter))
        ctx.update({
            "persons": qs,
            "groups": StudentGroup.objects.all(),
            "role_filter": role_filter,
            "group_filter": int(group_filter) if group_filter.isdigit() else None,
        })
        return ctx

    def post(self, request):
        full_name = (request.POST.get("full_name") or "").strip()[:120]
        code = (request.POST.get("code") or "").strip()[:40]
        role = request.POST.get("role")
        if role not in (Person.ROLE_TEACHER, Person.ROLE_STUDENT):
            role = Person.ROLE_STUDENT
        group_id = request.POST.get("group") or ""
        group = (
            StudentGroup.objects.filter(pk=int(group_id)).first()
            if role == Person.ROLE_STUDENT and group_id.isdigit()
            else None
        )
        if not full_name:
            messages.error(request, "F.I.SH. kiritilishi shart.")
            return redirect("persons")
        person = Person.objects.create(
            role=role,
            full_name=full_name,
            code=code or full_name.split()[0],
            group=group,
        )
        messages.success(request, f"{person.display_label} qo'shildi. Endi yuzini kiriting.")
        return redirect("person_enroll", pk=person.pk)


class PersonEnrollView(LoginRequiredMixin, TemplateView):
    template_name = "monitor/person_enroll.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["person"] = get_object_or_404(Person, pk=self.kwargs["pk"], is_active=True)
        return ctx

    def post(self, request, pk):
        person = get_object_or_404(Person, pk=pk, is_active=True)
        raw_desc = request.POST.get("descriptor") or ""
        try:
            desc = json.loads(raw_desc)
        except json.JSONDecodeError:
            return JsonResponse({"ok": False, "error": "Yuz vektori noto'g'ri."}, status=400)
        if not valid_descriptor(desc):
            return JsonResponse({"ok": False, "error": "128 o'lchamli yuz aniqlanmadi."}, status=400)

        person.face_descriptor = desc
        update_fields = ["face_descriptor"]
        photo = request.FILES.get("photo")
        if photo and photo.size <= 5 * 1024 * 1024:
            person.photo = photo
            update_fields.append("photo")
        person.save(update_fields=update_fields)
        return JsonResponse({"ok": True, "redirect": reverse("persons")})


class PersonDeleteView(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        person = get_object_or_404(Person, pk=pk)
        person.is_active = False
        person.save(update_fields=["is_active"])
        messages.info(request, f"{person.display_label} o'chirildi.")
        return redirect("persons")


class GroupsRoomsView(LoginRequiredMixin, TemplateView):
    template_name = "monitor/groups.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update({
            "groups": StudentGroup.objects.annotate(student_count=Count("students", filter=Q(students__is_active=True))),
            "classrooms": Classroom.objects.all(),
        })
        return ctx

    def post(self, request):
        action = request.POST.get("action")
        if action == "add_group":
            name = (request.POST.get("name") or "").strip()[:60]
            desc = (request.POST.get("description") or "").strip()[:160]
            if name:
                StudentGroup.objects.get_or_create(name=name, defaults={"description": desc})
                messages.success(request, f"Guruh '{name}' saqlandi.")
        elif action == "add_classroom":
            name = (request.POST.get("name") or "").strip()[:60]
            cam = (request.POST.get("camera_name") or "").strip()[:80] or "Asosiy kamera"
            if name:
                Classroom.objects.get_or_create(name=name, defaults={"camera_name": cam})
                messages.success(request, f"Xona '{name}' saqlandi.")
        return redirect("groups")


# ---------- Monitor API ----------

class MonitorApiStateView(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        session = get_object_or_404(LessonSession, pk=pk)
        data = _parse_json(request)
        if data is None:
            return JsonResponse({"ok": False, "error": "Noto'g'ri JSON"}, status=400)

        new_status = data.get("status")
        video_sec = data.get("video_second")
        if not isinstance(video_sec, (int, float)) or isinstance(video_sec, bool):
            video_sec = None

        if data.get("source_type") in (LessonSession.SOURCE_LIVE, LessonSession.SOURCE_VIDEO):
            session.source_type = data["source_type"]
        if isinstance(data.get("video_name"), str) and data["video_name"].strip():
            session.video_name = data["video_name"].strip()[:255]

        teacher_id = data.get("teacher_id")
        if teacher_id:
            teacher = Person.objects.filter(pk=teacher_id, role=Person.ROLE_TEACHER, is_active=True).first()
            if teacher:
                session.teacher = teacher

        now = timezone.now()
        if new_status == LessonSession.STATUS_ACTIVE:
            session.status = LessonSession.STATUS_ACTIVE
            if session.started_at is None:
                session.started_at = now
            if session.started_video_sec is None and video_sec is not None:
                session.started_video_sec = video_sec
            session.ended_at = None
            session.save()
        elif new_status == LessonSession.STATUS_FINISHED:
            session.save()
            finalize_session(session, video_sec=video_sec, now=now)
        elif new_status == LessonSession.STATUS_WAITING:
            session.status = LessonSession.STATUS_WAITING
            session.save()
        else:
            session.save()

        return JsonResponse({"ok": True, "snapshot": _serialize_session_snapshot(session)})


class MonitorApiPresenceView(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        session = get_object_or_404(LessonSession, pk=pk)
        data = _parse_json(request)
        if data is None:
            return JsonResponse({"ok": False, "error": "Noto'g'ri JSON"}, status=400)

        items = data.get("students")
        if not isinstance(items, list):
            return JsonResponse({"ok": False, "error": "students ro'yxati kerak"}, status=400)

        video_sec = data.get("video_second")
        if not isinstance(video_sec, (int, float)) or isinstance(video_sec, bool):
            video_sec = None

        for item in items[:50]:
            if not isinstance(item, dict):
                continue
            sid = item.get("student_id")
            if not sid:
                continue
            student = Person.objects.filter(pk=sid, role=Person.ROLE_STUDENT, is_active=True).first()
            if not student:
                continue
            is_late = bool(item.get("is_late"))
            _, created = upsert_presence(session, student, is_late=is_late, video_sec=video_sec)
            if created and is_late:
                record_behavior_event(
                    session,
                    event_type=BehaviorEvent.EVENT_LATE,
                    track_label=student.display_label,
                    student=student,
                    video_sec=video_sec,
                    details="Dars boshlangandan keyin kirdi",
                    snapshot_data_url=item.get("snapshot") or "",
                )

        return JsonResponse({"ok": True, "snapshot": _serialize_session_snapshot(session)})


class MonitorApiEventView(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        session = get_object_or_404(LessonSession, pk=pk)
        data = _parse_json(request)
        if data is None:
            return JsonResponse({"ok": False, "error": "Noto'g'ri JSON"}, status=400)

        event_type = data.get("event_type")
        valid_types = {c[0] for c in BehaviorEvent.EVENT_CHOICES}
        if event_type not in valid_types:
            return JsonResponse({"ok": False, "error": "Hodisa turi noto'g'ri"}, status=400)

        track_label = str(data.get("track_label") or "Noma'lum").strip()[:80]
        student = None
        sid = data.get("student_id")
        if sid:
            student = Person.objects.filter(pk=sid, role=Person.ROLE_STUDENT, is_active=True).first()
            if student:
                track_label = student.display_label

        video_sec = data.get("video_second")
        if not isinstance(video_sec, (int, float)) or isinstance(video_sec, bool):
            video_sec = None

        details = str(data.get("details") or "").strip()[:255]
        snapshot_url = data.get("snapshot") or ""

        _, created = record_behavior_event(
            session,
            event_type=event_type,
            track_label=track_label,
            student=student,
            video_sec=video_sec,
            details=details,
            snapshot_data_url=snapshot_url,
        )
        return JsonResponse({
            "ok": True,
            "created": created,
            "snapshot": _serialize_session_snapshot(session),
        })


class QuickEnrollApiView(LoginRequiredMixin, View):
    """Pauza qilingan kadr yoki kameradan to'g'ridan-to'g'ri O'qituvchi / Talabani yuz bazasiga qo'shish."""
    http_method_names = ["post"]

    def post(self, request):
        data = _parse_json(request)
        if data is None:
            return JsonResponse({"ok": False, "error": "Noto'g'ri JSON"}, status=400)

        full_name = str(data.get("full_name") or "").strip()[:120]
        code = str(data.get("code") or "").strip()[:40]
        role = data.get("role")
        if role not in (Person.ROLE_TEACHER, Person.ROLE_STUDENT):
            role = Person.ROLE_STUDENT
        desc = data.get("descriptor")
        if not full_name:
            return JsonResponse({"ok": False, "error": "Ism kiritilishi shart"}, status=400)
        if not valid_descriptor(desc):
            return JsonResponse({"ok": False, "error": "Yuz vektori noto'g'ri"}, status=400)

        group = None
        gid = data.get("group_id")
        if role == Person.ROLE_STUDENT and str(gid or "").isdigit():
            group = StudentGroup.objects.filter(pk=int(gid)).first()

        person = Person.objects.create(
            role=role,
            full_name=full_name,
            code=code or full_name,
            group=group,
            face_descriptor=desc,
        )
        snap = decode_image_data_url(data.get("snapshot") or "", prefix=f"face_{person.pk}")
        if snap:
            person.photo.save(snap.name, snap, save=True)

        return JsonResponse({
            "ok": True,
            "person": {
                "id": person.pk,
                "role": person.role,
                "label": person.display_label,
                "full_name": person.full_name,
                "group": person.group.name if person.group else "",
                "descriptor": person.face_descriptor,
            },
        })
