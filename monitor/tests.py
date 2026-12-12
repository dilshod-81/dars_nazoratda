import base64
import io
import json
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from .models import BehaviorEvent, Classroom, LessonPresence, LessonSession, Person, StudentGroup

User = get_user_model()


def _desc(val):
    v = [0.0] * 128
    v[0] = val
    return v


def _tiny_jpeg_data_url():
    im = Image.new("RGB", (32, 32), (20, 120, 40))
    buf = io.BytesIO()
    im.save(buf, format="JPEG")
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


_TMP_MEDIA = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=_TMP_MEDIA)
class DarsNazoratTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(_TMP_MEDIA, ignore_errors=True)
    def setUp(self):
        self.user = User.objects.create_user("ustoz", password="Kuchli-Parol-2026")
        self.room = Classroom.objects.create(name="101-xona")
        self.group = StudentGroup.objects.create(name="AT-101")
        self.teacher = Person.objects.create(
            role=Person.ROLE_TEACHER,
            full_name="O'qituvchi Ali",
            code="O'qituvchi",
            face_descriptor=_desc(0.1),
        )
        self.s1 = Person.objects.create(
            role=Person.ROLE_STUDENT,
            full_name="Ozodbek Karimov",
            code="Ozodbek",
            group=self.group,
            face_descriptor=_desc(1.0),
        )
        self.s2 = Person.objects.create(
            role=Person.ROLE_STUDENT,
            full_name="Diyorbek Valiyev",
            code="Diyor",
            group=self.group,
            face_descriptor=_desc(2.0),
        )
        self.s_absent = Person.objects.create(
            role=Person.ROLE_STUDENT,
            full_name="Kelmagan Talaba",
            code="Kelmagan",
            group=self.group,
            face_descriptor=_desc(3.0),
        )
        self.session = LessonSession.objects.create(
            title="AI nazorati",
            classroom=self.room,
            group=self.group,
            source_type=LessonSession.SOURCE_VIDEO,
            created_by=self.user,
        )

    def _post_json(self, url, payload):
        return self.client.post(
            url, data=json.dumps(payload), content_type="application/json"
        )

    def test_auth_required_and_security_headers(self):
        r = self.client.get(reverse("dashboard"))
        self.assertEqual(r.status_code, 302)
        self.assertIn("/login/", r.url)

        r_login = self.client.get(reverse("login"))
        self.assertEqual(r_login.status_code, 200)
        csp = r_login.headers.get("Content-Security-Policy", "")
        self.assertIn("'wasm-unsafe-eval'", csp)
        self.assertNotIn("'unsafe-inline'", csp)
        self.assertEqual(r_login.headers.get("X-Frame-Options"), "DENY")

    def test_full_lesson_lifecycle_events_and_finalize(self):
        self.client.login(username="ustoz", password="Kuchli-Parol-2026")

        # 1. O'qituvchi kirishi -> dars boshlanadi
        r_start = self._post_json(
            reverse("api_session_state", args=[self.session.pk]),
            {"status": "active", "teacher_id": self.teacher.pk, "video_second": 34.0, "video_name": "Final.mp4"},
        )
        self.assertEqual(r_start.status_code, 200)
        self.session.refresh_from_db()
        self.assertEqual(self.session.status, LessonSession.STATUS_ACTIVE)
        self.assertEqual(self.session.teacher_id, self.teacher.pk)
        self.assertEqual(self.session.started_video_sec, 34.0)

        # 2. Ozodbek vaqtida, Diyor kechikib keldi
        r_pres = self._post_json(
            reverse("api_session_presence", args=[self.session.pk]),
            {
                "video_second": 60.0,
                "students": [
                    {"student_id": self.s1.pk, "is_late": False},
                    {"student_id": self.s2.pk, "is_late": True, "snapshot": _tiny_jpeg_data_url()},
                ],
            },
        )
        self.assertEqual(r_pres.status_code, 200)
        p1 = LessonPresence.objects.get(session=self.session, student=self.s1)
        p2 = LessonPresence.objects.get(session=self.session, student=self.s2)
        self.assertEqual(p1.status, LessonPresence.STATUS_ON_TIME)
        self.assertEqual(p1.attention_score, 100)
        self.assertEqual(p2.status, LessonPresence.STATUS_LATE)
        self.assertEqual(p2.attention_score, 90)

        # 3. Uxlash hodisasi + dalil rasmi + 8 soniya ichida spam filtr
        r_ev1 = self._post_json(
            reverse("api_session_events", args=[self.session.pk]),
            {
                "student_id": self.s1.pk,
                "event_type": BehaviorEvent.EVENT_SLEEPING,
                "video_second": 95.0,
                "details": "Partaga bosh qo'ydi",
                "snapshot": _tiny_jpeg_data_url(),
            },
        ).json()
        self.assertTrue(r_ev1["created"])
        r_ev_dup = self._post_json(
            reverse("api_session_events", args=[self.session.pk]),
            {
                "student_id": self.s1.pk,
                "event_type": BehaviorEvent.EVENT_SLEEPING,
                "video_second": 97.0,
                "details": "Takror",
            },
        ).json()
        self.assertFalse(r_ev_dup["created"])

        p1.refresh_from_db()
        self.assertEqual(p1.attention_score, 85)
        self.assertEqual(p1.violation_count, 1)
        ev_sleep = BehaviorEvent.objects.get(session=self.session, event_type=BehaviorEvent.EVENT_SLEEPING)
        self.assertTrue(bool(ev_sleep.snapshot))

        # 4. Vaqtli chiqib ketish
        self._post_json(
            reverse("api_session_events", args=[self.session.pk]),
            {
                "student_id": self.s2.pk,
                "event_type": BehaviorEvent.EVENT_LEFT_EARLY,
                "video_second": 220.0,
                "details": "Dars tugamasdan chiqib ketdi",
            },
        )
        p2.refresh_from_db()
        self.assertEqual(p2.status, LessonPresence.STATUS_LEFT_EARLY)
        self.assertEqual(p2.attention_score, 70)

        # 5. Dars yakunlanganda kelmagan talaba 'absent' bo'lib qayd etiladi
        self._post_json(
            reverse("api_session_state", args=[self.session.pk]),
            {"status": "finished", "video_second": 240.0},
        )
        self.session.refresh_from_db()
        self.assertEqual(self.session.status, LessonSession.STATUS_FINISHED)
        p_abs = LessonPresence.objects.get(session=self.session, student=self.s_absent)
        self.assertEqual(p_abs.status, LessonPresence.STATUS_ABSENT)
        self.assertEqual(p_abs.attention_score, 0)

        # 6. Hisobot va CSV eksport
        r_rep = self.client.get(reverse("session_detail", args=[self.session.pk]))
        self.assertContains(r_rep, "Ozodbek Karimov")
        self.assertContains(r_rep, "Partaga bosh qo&#x27;ydi")
        r_csv = self.client.get(reverse("session_export", args=[self.session.pk]))
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("Ozodbek Karimov", r_csv.content.decode("utf-8-sig"))

    def test_quick_enroll_from_frame(self):
        self.client.login(username="ustoz", password="Kuchli-Parol-2026")
        r_bad = self._post_json(
            reverse("api_quick_enroll"),
            {"full_name": "Madina", "descriptor": [1.0, 2.0]},
        )
        self.assertEqual(r_bad.status_code, 400)

        r_ok = self._post_json(
            reverse("api_quick_enroll"),
            {
                "full_name": "Madina Olimova",
                "code": "Madina",
                "role": "student",
                "group_id": self.group.pk,
                "descriptor": _desc(4.5),
                "snapshot": _tiny_jpeg_data_url(),
            },
        )
        self.assertEqual(r_ok.status_code, 200)
        data = r_ok.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["person"]["label"], "Madina")
        p = Person.objects.get(pk=data["person"]["id"])
        self.assertTrue(p.has_face)
        self.assertTrue(bool(p.photo))

    def test_pages_create_group_room_person_and_open_monitor(self):
        self.client.login(username="ustoz", password="Kuchli-Parol-2026")
        r_dash = self.client.get(reverse("dashboard"))
        self.assertEqual(r_dash.status_code, 200)

        r_grp = self.client.post(reverse("groups"), {"action": "add_group", "name": "KI-202", "description": "Test"})
        self.assertEqual(r_grp.status_code, 302)
        self.assertTrue(StudentGroup.objects.filter(name="KI-202").exists())

        r_per = self.client.post(
            reverse("persons"),
            {"full_name": "Zarina Alimova", "code": "Zarina", "role": "student", "group": self.group.pk},
        )
        self.assertEqual(r_per.status_code, 302)
        zarina = Person.objects.get(code="Zarina")

        r_enr = self.client.post(
            reverse("person_enroll", args=[zarina.pk]),
            {"descriptor": json.dumps(_desc(5.5))},
        )
        self.assertEqual(r_enr.status_code, 200)
        zarina.refresh_from_db()
        self.assertTrue(zarina.has_face)

        r_mon = self.client.get(reverse("monitor_session", args=[self.session.pk]))
        self.assertEqual(r_mon.status_code, 200)
        self.assertContains(r_mon, "Zarina")
