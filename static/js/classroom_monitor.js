// Sinf xonasini video fayl (Final.mp4) yoki jonli kamera orqali kuzatish
(async () => {
  const Engine = window.DarsFaceEngine;
  const cfg = document.getElementById("monCfg").dataset;
  const csrf = document.querySelector("[name=csrfmiddlewaretoken]").value;

  const persons = JSON.parse(document.getElementById("persons-data").textContent || "[]");
  const initState = JSON.parse(document.getElementById("initial-state").textContent || "{}");

  const video = document.getElementById("stageVideo");
  const stageWrap = document.getElementById("stageWrap");
  const overlay = document.getElementById("stageOverlay");
  const statusBar = document.getElementById("statusBar");
  const sessionBadge = document.getElementById("sessionBadge");
  const teacherLine = document.getElementById("teacherLine");
  const presenceList = document.getElementById("presenceList");
  const eventList = document.getElementById("eventList");

  const modeVideoBtn = document.getElementById("modeVideoBtn");
  const modeLiveBtn = document.getElementById("modeLiveBtn");
  const videoControls = document.getElementById("videoControls");
  const liveControls = document.getElementById("liveControls");
  const videoFileInput = document.getElementById("videoFileInput");
  const playPauseBtn = document.getElementById("playPauseBtn");
  const speedSelect = document.getElementById("speedSelect");
  const cameraSelect = document.getElementById("cameraSelect");
  const mirrorCheck = document.getElementById("mirrorCheck");
  const startCamBtn = document.getElementById("startCamBtn");
  const stopCamBtn = document.getElementById("stopCamBtn");
  const manualStartBtn = document.getElementById("manualStartBtn");
  const manualFinishBtn = document.getElementById("manualFinishBtn");
  const fullscreenBtn = document.getElementById("fullscreenBtn");
  const fsPlayBtn = document.getElementById("fsPlayBtn");
  const fsExitBtn = document.getElementById("fsExitBtn");

  const qePanel = document.getElementById("quickEnrollPanel");
  const qeTrackLabel = document.getElementById("qeTrackLabel");
  const qeFullName = document.getElementById("qeFullName");
  const qeCode = document.getElementById("qeCode");
  const qeRole = document.getElementById("qeRole");
  const qeGroup = document.getElementById("qeGroup");
  const qeSaveBtn = document.getElementById("qeSaveBtn");
  const qeCancelBtn = document.getElementById("qeCancelBtn");
  const qeMsg = document.getElementById("qeMsg");

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  let mode = cfg.sourceType === "live" ? "live" : "video";
  let lessonStatus = cfg.sessionStatus || "waiting";
  let lessonStartedAtMs = lessonStatus === "active" ? Date.now() : null;
  let lessonStartVideoSec = null;
  let liveRunning = false;
  let videoObjectUrl = null;
  let nextTrackNum = 21;
  let tracks = [];
  let hudLogs = [];
  let selectedTrackForEnroll = null;
  const knownPresenceSent = new Set();
  const lastEventSentAt = new Map();
  let lastTeacherSeenAt = 0;
  let teacherEverEntered = lessonStatus === "active";
  let ignoreLateUntilMs = Date.now() + 3000;

  const snapCanvas = document.createElement("canvas");
  const snapCtx = snapCanvas.getContext("2d");
  const detCanvas = document.createElement("canvas");
  const detCtx = detCanvas.getContext("2d", { willReadFrequently: true });

  function esc(t) {
    const d = document.createElement("div");
    d.textContent = t == null ? "" : t;
    return d.innerHTML;
  }

  function addHudLog(timeStr, msg, level) {
    hudLogs.unshift({ timeStr, msg, level: level || "info" });
    if (hudLogs.length > 5) hudLogs.length = 5;
  }

  function currentVideoSec() {
    return mode === "video" && isFinite(video.currentTime) ? Number(video.currentTime.toFixed(1)) : null;
  }

  function formatSec(sec) {
    if (sec == null) {
      return new Date().toLocaleTimeString("uz", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    }
    const s = Math.max(0, Math.floor(sec));
    const hh = String(Math.floor(s / 3600)).padStart(2, "0");
    const mm = String(Math.floor((s % 3600) / 60)).padStart(2, "0");
    const ss = String(s % 60).padStart(2, "0");
    return `${hh}:${mm}:${ss}`;
  }

  async function postJson(url, payload) {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
      body: JSON.stringify(payload),
    });
    return res.json();
  }

  function renderSidebar(snapshot) {
    if (!snapshot) return;
    lessonStatus = snapshot.status || lessonStatus;
    sessionBadge.textContent = snapshot.status_display || lessonStatus;
    sessionBadge.className =
      "badge " + (lessonStatus === "active" ? "ok" : lessonStatus === "finished" ? "muted" : "warn");
    teacherLine.innerHTML =
      `O'qituvchi: <strong>${esc(snapshot.teacher_name || "Kutilmoqda")}</strong>`;

    const pres = snapshot.presences || [];
    presenceList.innerHTML = pres.length
      ? pres
          .map((p) => {
            const cls = p.violation_count > 0 ? "is-bad" : "is-ok";
            const badgeCls = p.status === "on_time" ? "ok" : p.status === "late" ? "warn" : "bad";
            return (
              `<li class="mon-item ${cls}">` +
                `<div><strong>${esc(p.name)}</strong><div class="muted">Diqqat: ${p.attention_score}%</div></div>` +
                `<span class="badge ${badgeCls}">${esc(p.status_display)}</span>` +
              `</li>`
            );
          })
          .join("")
      : `<li class="muted">Hali davomat qayd etilmadi.</li>`;

    const evs = snapshot.events || [];
    eventList.innerHTML = evs.length
      ? evs
          .map(
            (e) =>
              `<li class="mon-item is-bad">` +
                `<div><strong>${esc(e.track_label)}</strong> — ${esc(e.event_display)}` +
                `<div class="muted">${esc(e.time_str)} ${e.details ? "· " + esc(e.details) : ""}</div></div>` +
                (e.snapshot_url
                  ? `<a href="${esc(e.snapshot_url)}" target="_blank" class="btn btn-sm">Rasm</a>`
                  : "") +
              `</li>`
          )
          .join("")
      : `<li class="muted">Qoidabuzarlik aniqlanmadi.</li>`;
  }

  renderSidebar(initState);

  function captureSnapshot(box) {
    if (!video.videoWidth || !video.videoHeight) return "";
    snapCanvas.width = 640;
    snapCanvas.height = Math.round((video.videoHeight / video.videoWidth) * 640);
    snapCtx.drawImage(video, 0, 0, snapCanvas.width, snapCanvas.height);
    if (box) {
      const sx = snapCanvas.width / video.videoWidth;
      const sy = snapCanvas.height / video.videoHeight;
      snapCtx.lineWidth = 3;
      snapCtx.strokeStyle = "#ef4444";
      snapCtx.strokeRect(box.x * sx, box.y * sy, box.width * sx, box.height * sy);
    }
    return snapCanvas.toDataURL("image/jpeg", 0.75);
  }

  async function setLessonState(newStatus, extra) {
    const payload = Object.assign(
      { status: newStatus, video_second: currentVideoSec(), source_type: mode },
      extra || {}
    );
    try {
      const resp = await postJson(cfg.stateUrl, payload);
      if (resp && resp.ok) renderSidebar(resp.snapshot);
    } catch (e) {}
  }

  async function sendPresenceBatch(items) {
    if (!items.length) return;
    try {
      const resp = await postJson(cfg.presenceUrl, {
        students: items,
        video_second: currentVideoSec(),
      });
      if (resp && resp.ok) renderSidebar(resp.snapshot);
    } catch (e) {}
  }

  async function sendViolation(tr, eventType, details, overrideBox) {
    const key = `${tr.person ? tr.person.id : tr.tempLabel}:${eventType}`;
    const vSec = currentVideoSec();
    const nowTs = vSec != null ? vSec * 1000 : Date.now();
    const prevTs = lastEventSentAt.get(key) || -99999;
    if (nowTs - prevTs < 9000) return;
    lastEventSentAt.set(key, nowTs);

    const timeStr = formatSec(vSec);
    addHudLog(timeStr, `${tr.person ? tr.person.label : tr.tempLabel}: ${details}`, "bad");

    try {
      const resp = await postJson(cfg.eventUrl, {
        student_id: tr.person && tr.person.role === "student" ? tr.person.id : null,
        track_label: tr.person ? tr.person.label : tr.tempLabel,
        event_type: eventType,
        video_second: vSec,
        details,
        snapshot: captureSnapshot(overrideBox || tr.box),
      });
      if (resp && resp.ok) renderSidebar(resp.snapshot);
    } catch (e) {}
  }

  function matchOrCreateTracks(dets) {
    const now = Date.now();
    const vSec = currentVideoSec();
    // O'tirgan talaba boshini egib ko'tarsa ham eski ID/ismi saqlanib qolishi uchun 30 soniya ushlab turamiz
    tracks = tracks.filter((t) => now - t.lastSeen < 30000);
    const usedIds = new Set();

    for (const det of dets) {
      const box = det.detection.box;
      if (box.width > video.videoWidth * 0.25 || box.height > video.videoHeight * 0.40) {
        continue;
      }
      const cx = box.x + box.width / 2;
      const cy = box.y + box.height / 2;
      const desc = det.descriptor;
      const matchedPerson = Engine.matchPerson(desc, persons);

      let bestTrack = null;
      let bestScore = Infinity;

      for (const tr of tracks) {
        if (usedIds.has(tr.id)) continue;
        if (matchedPerson && tr.person && matchedPerson.person.id === tr.person.id) {
          bestTrack = tr;
          bestScore = 0;
          break;
        }
        const tcx = tr.box.x + tr.box.width / 2;
        const tcy = tr.box.y + tr.box.height / 2;
        const spaceDist = Math.hypot(cx - tcx, cy - tcy);
        const ageMs = now - tr.lastSeen;
        const maxJump = Math.max(58, box.width * 1.45);
        const dDist = tr.avgDesc ? Engine.descDist(desc, tr.avgDesc) : 1.0;

        // Yaqin kadrda bir joyda o'tirgan odam boshini bursa ham uzilmaydi; uzoqroq yo'qolsa yuz o'xshashligi ham tekshiriladi
        const sameSeat = ageMs <= 2500 && spaceDist < Math.max(48, box.width * 1.05);
        const faceMatch = spaceDist < maxJump && dDist < 0.50;
        if (sameSeat || faceMatch) {
          const score = spaceDist + dDist * 55;
          if (score < bestScore) {
            bestScore = score;
            bestTrack = tr;
          }
        }
      }

      const pose = Engine.estimateHeadPose(det.landmarks);
      const isFrontal = Math.abs(pose.yaw) < 0.25;

      if (!bestTrack) {
        const num = nextTrackNum++;
        bestTrack = {
          id: num,
          tempLabel: `ID:${String(num).padStart(3, "0")}`,
          person: matchedPerson ? matchedPerson.person : null,
          box,
          avgDesc: Array.from(desc),
          descCount: 1,
          frames: 1,
          missedFrames: 0,
          firstSeenAt: now,
          firstSeenSec: vSec,
          lastSeen: now,
          baselineY: cy,
          baselineYaw: pose.yaw,
          baselinePitch: pose.pitchRatio,
          yawStreak: 0,
          pitchStreak: 0,
          alertUntil: 0,
          alertReason: "",
          lateFlagged: false,
          earlyExitFlagged: false,
          sleepMissingFlagged: false,
        };
        tracks.push(bestTrack);
      } else {
        bestTrack.frames++;
        bestTrack.missedFrames = 0;
        bestTrack.sleepMissingFlagged = false;
        // Yon tomonga qaragan kadrlar yuz vektorini buzmasligi uchun faqat to'g'ri qaragan kadrda o'rtachalanadi
        if (isFrontal && (!matchedPerson || !bestTrack.person || matchedPerson.person.id === bestTrack.person.id)) {
          bestTrack.descCount = (bestTrack.descCount || 1) + 1;
          const alpha = 1 / Math.min(bestTrack.descCount, 12);
          for (let i = 0; i < 128; i++) {
            bestTrack.avgDesc[i] = bestTrack.avgDesc[i] * (1 - alpha) + desc[i] * alpha;
          }
        }
        if (!bestTrack.person && matchedPerson) bestTrack.person = matchedPerson.person;
        bestTrack.box = box;
        bestTrack.lastSeen = now;
        // Faqat tinch holatda bazaviy o'tirish burchagi yangilanadi (chalg'iganda bazani buzmaslik uchun)
        if (bestTrack.yawStreak === 0 && bestTrack.pitchStreak === 0) {
          const bAlpha = bestTrack.frames <= 5 ? 0.35 : 0.05;
          bestTrack.baselineY = bestTrack.baselineY * (1 - bAlpha) + cy * bAlpha;
          bestTrack.baselineYaw = bestTrack.baselineYaw * (1 - bAlpha) + pose.yaw * bAlpha;
          bestTrack.baselinePitch = bestTrack.baselinePitch * (1 - bAlpha) + pose.pitchRatio * bAlpha;
        }
      }

      usedIds.add(bestTrack.id);
      bestTrack.pose = pose;
      bestTrack.activeInFrame = true;
    }

    // Dars boshlanishi: O'qituvchi ko'ringanda
    const teacherTrack = tracks.find((t) => t.activeInFrame && t.person && t.person.role === "teacher");
    if (teacherTrack) {
      lastTeacherSeenAt = now;
      if (!teacherEverEntered && lessonStatus === "waiting") {
        teacherEverEntered = true;
        lessonStartedAtMs = now;
        lessonStartVideoSec = vSec;
        ignoreLateUntilMs = now + 8000;
        addHudLog(formatSec(vSec), `${teacherTrack.person.label} kirdi — dars boshlandi`, "ok");
        setLessonState("active", { teacher_id: teacherTrack.person.id });
      }
    }

    // Faol dars paytida davomat va qoidabuzarliklarni tahlil qilish
    const activeStudents = tracks.filter(
      (t) => t.activeInFrame && (!t.person || t.person.role === "student")
    );

    if (lessonStatus === "active") {
      const presenceBatch = [];
      for (const tr of activeStudents) {
        // 1) Kechikish: video sakralmagan bo'lsa, darsdan >= 12s o'tgach va eshik/yo'lak hududida yoki yangi tanilgan talaba kirsa
        const elapsedSinceStart =
          lessonStartVideoSec != null && vSec != null
            ? vSec - lessonStartVideoSec
            : lessonStartedAtMs
            ? (now - lessonStartedAtMs) / 1000
            : 0;

        const nearDoor = tr.box.x < video.videoWidth * 0.35;
        const canCheckLate = now > ignoreLateUntilMs && elapsedSinceStart >= 12;
        const isLateEntry =
          canCheckLate &&
          tr.frames <= 2 &&
          !tr.lateFlagged &&
          (nearDoor || (tr.person && !knownPresenceSent.has(tr.person.id)));
        if (isLateEntry) {
          tr.lateFlagged = true;
          tr.alertUntil = now + 4500;
          tr.alertReason = "Kechikdi";
          sendViolation(tr, "late", "Darsga kechikib kirdi");
        }

        if (tr.person && !knownPresenceSent.has(tr.person.id)) {
          knownPresenceSent.add(tr.person.id);
          presenceBatch.push({
            student_id: tr.person.id,
            is_late: tr.lateFlagged,
          });
        }

        // Kalibrlash tugagach (kamida 4 kadrdan keyin) intizomni tekshirish
        if (tr.frames < 4) continue;

        // 2) O'zining odatiy holatiga nisbatan yonga/orqaga keskin burilish
        const yawDelta = Math.abs(tr.pose.yaw - tr.baselineYaw);
        if (yawDelta > 0.28) {
          tr.yawStreak++;
        } else {
          tr.yawStreak = 0;
        }
        if (tr.yawStreak >= 3) {
          tr.alertUntil = now + 2600;
          tr.alertReason = "Chalg'idi / burildi";
          sendViolation(tr, "turning", "Yon/orqaga burilib gaplashdi");
        }

        // 3) Partaga bosh qo'yish / uxlash
        const headDrop = (tr.box.y + tr.box.height / 2) - tr.baselineY;
        const pitchDelta = tr.pose.pitchRatio - tr.baselinePitch;
        if (pitchDelta > 0.28 || headDrop > tr.box.height * 0.34) {
          tr.pitchStreak++;
        } else {
          tr.pitchStreak = 0;
        }
        if (tr.pitchStreak >= 3) {
          tr.alertUntil = now + 2600;
          tr.alertReason = "Boshini egdi / uxladi";
          sendViolation(tr, "sleeping", "Partaga bosh qo'ydi / charchadi");
        }
      }

      // 4) Qo'shnilar orasida narsa uzatish / o'zaro chalg'ish (ikkalasi ham chalg'isa)
      for (let i = 0; i < activeStudents.length; i++) {
        for (let j = i + 1; j < activeStudents.length; j++) {
          const a = activeStudents[i];
          const b = activeStudents[j];
          if (a.frames < 4 || b.frames < 4) continue;
          const acx = a.box.x + a.box.width / 2;
          const bcx = b.box.x + b.box.width / 2;
          const acy = a.box.y + a.box.height / 2;
          const bcy = b.box.y + b.box.height / 2;
          const dist = Math.hypot(acx - bcx, acy - bcy);
          const avgW = (a.box.width + b.box.width) / 2;
          if (dist < avgW * 2.2 && a.yawStreak >= 2 && b.yawStreak >= 2) {
            a.alertUntil = now + 2600;
            b.alertUntil = now + 2600;
            a.alertReason = "O'zaro chalg'ish";
            b.alertReason = "O'zaro chalg'ish";
            sendViolation(
              a,
              "interaction",
              `${b.person ? b.person.label : b.tempLabel} bilan chalg'idi / narsa uzatdi`
            );
          }
        }
      }

      if (presenceBatch.length) sendPresenceBatch(presenceBatch);

      // 5) Partada o'tirgan talaba boshini butunlay yashirib partaga qo'ysa (yuz yo'qolsa) -> uxlash
      // hamda darsdan vaqtli chiqib ketish tekshiruvi
      for (const tr of tracks) {
        if (tr.activeInFrame) continue;
        const missingMs = now - tr.lastSeen;
        if (
          !tr.sleepMissingFlagged &&
          tr.frames >= 5 &&
          missingMs >= 2000 &&
          missingMs <= 6500 &&
          tr.box.x >= video.videoWidth * 0.25 &&
          (!tr.person || tr.person.role === "student")
        ) {
          tr.sleepMissingFlagged = true;
          tr.alertUntil = now + 3500;
          tr.alertReason = "Boshini partaga qo'ydi";
          tr.sleepBox = {
            x: tr.box.x + tr.box.width * 0.2,
            y: Math.min(video.videoHeight - tr.box.height * 1.1, tr.box.y + tr.box.height * 1.15),
            width: tr.box.width * 1.35,
            height: tr.box.height * 1.15,
          };
          sendViolation(tr, "sleeping", "Partaga bosh qo'ydi / uxladi", tr.sleepBox);
        }

        if (
          tr.person &&
          tr.person.role === "student" &&
          !tr.earlyExitFlagged &&
          tr.frames >= 6 &&
          missingMs > 5000 &&
          missingMs < 12000 &&
          tr.box.x < video.videoWidth * 0.28
        ) {
          tr.earlyExitFlagged = true;
          sendViolation(tr, "left_early", "Dars tugamasdan chiqib ketdi");
        }
      }
    }

    for (const tr of tracks) {
      if (!tr.activeInFrame) tr.missedFrames = (tr.missedFrames || 0) + 1;
      tr.activeInFrame = false;
    }
  }

  function drawOverlay() {
    if (!video.videoWidth || !video.videoHeight) return;
    if (overlay.width !== video.videoWidth || overlay.height !== video.videoHeight) {
      overlay.width = video.videoWidth;
      overlay.height = video.videoHeight;
    }
    const ctx = overlay.getContext("2d");
    ctx.clearRect(0, 0, overlay.width, overlay.height);

    const now = Date.now();
    const mirror = mode === "live" && mirrorCheck.checked;

    // Tepada REC va vaqt HUD
    const vSec = currentVideoSec();
    ctx.fillStyle = "rgba(15, 23, 42, 0.72)";
    ctx.fillRect(14, 14, 330, 34);
    ctx.beginPath();
    ctx.arc(32, 31, 6, 0, Math.PI * 2);
    ctx.fillStyle = lessonStatus === "active" ? "#ef4444" : "#94a3b8";
    ctx.fill();
    ctx.fillStyle = "#f8fafc";
    ctx.font = "700 15px monospace";
    ctx.fillText(`REC  ${formatSec(vSec)}`, 46, 36);
    ctx.font = "600 13px system-ui, sans-serif";
    const stateTxt =
      lessonStatus === "active" ? "DARS KETMOQDA" : lessonStatus === "finished" ? "YAKUNLANDI" : "KUTILMOQDA";
    ctx.fillStyle = lessonStatus === "active" ? "#4ade80" : "#fbbf24";
    ctx.fillText(stateTxt, 210, 36);

    // Yuz ramkalari (faqat joriy kadrda bor shaxslar yoki boshini partaga qo'yib uxlayotgan talaba chiziladi)
    for (const tr of tracks) {
      const keepSleepAlert = tr.sleepMissingFlagged && tr.alertUntil > now;
      if ((tr.missedFrames || 0) > 0 && !keepSleepAlert) continue;
      const box = keepSleepAlert && tr.sleepBox ? tr.sleepBox : tr.box;
      const { x, y, width, height } = box;
      const drawX = mirror ? overlay.width - x - width : x;

      let color = "#cbd5e1"; // neytral (kutish yoki yakun)
      if (lessonStatus === "active") {
        color = tr.alertUntil > now ? "#ef4444" : "#22c55e";
      }

      ctx.lineWidth = 3;
      ctx.strokeStyle = color;
      ctx.strokeRect(drawX, y, width, height);

      const label = tr.person ? tr.person.label : tr.tempLabel;
      const fullLabel = tr.alertUntil > now && tr.alertReason ? `${label} · ${tr.alertReason}` : label;
      ctx.font = "700 14px system-ui, sans-serif";
      const tw = ctx.measureText(fullLabel).width;
      const lblY = Math.max(24, y);
      ctx.fillStyle = color;
      ctx.fillRect(drawX, lblY - 24, tw + 14, 24);
      ctx.fillStyle = "#0f172a";
      ctx.fillText(fullLabel, drawX + 7, lblY - 7);
    }

    // Pastki chap burchakda jonli log oynasi
    if (hudLogs.length) {
      const boxW = Math.min(540, overlay.width - 28);
      const boxH = 22 + hudLogs.length * 20;
      const boxY = overlay.height - boxH - 14;
      ctx.fillStyle = "rgba(15, 23, 42, 0.78)";
      ctx.fillRect(14, boxY, boxW, boxH);
      ctx.strokeStyle = "rgba(74, 222, 128, 0.45)";
      ctx.lineWidth = 1;
      ctx.strokeRect(14, boxY, boxW, boxH);
      ctx.font = "500 13px monospace";
      hudLogs.forEach((item, idx) => {
        ctx.fillStyle = item.level === "bad" ? "#fca5a5" : "#86efac";
        ctx.fillText(`[${item.timeStr}] ${item.msg}`.slice(0, 66), 24, boxY + 22 + idx * 20);
      });
    }
  }

  // Kadrdagi yuz ustiga bosib tezkor bazaga qo'shish
  overlay.addEventListener("click", (e) => {
    if (!overlay.width || !overlay.height) return;
    const rect = overlay.getBoundingClientRect();
    const clickX = ((e.clientX - rect.left) / rect.width) * overlay.width;
    const clickY = ((e.clientY - rect.top) / rect.height) * overlay.height;
    const mirror = mode === "live" && mirrorCheck.checked;
    const now = Date.now();

    const hit = tracks.find((tr) => {
      if (now - tr.lastSeen > 5000) return false;
      const drawX = mirror ? overlay.width - tr.box.x - tr.box.width : tr.box.x;
      return (
        clickX >= drawX &&
        clickX <= drawX + tr.box.width &&
        clickY >= tr.box.y &&
        clickY <= tr.box.y + tr.box.height
      );
    });
    if (!hit) return;

    selectedTrackForEnroll = hit;
    qeTrackLabel.textContent = hit.person ? hit.person.label : hit.tempLabel;
    qeFullName.value = hit.person ? hit.person.full_name : "";
    qeCode.value = hit.person ? hit.person.label : "";
    qeMsg.textContent = "";
    qePanel.classList.remove("hidden");
    qeFullName.focus();
  });

  qeCancelBtn.addEventListener("click", () => {
    selectedTrackForEnroll = null;
    qePanel.classList.add("hidden");
  });

  qeSaveBtn.addEventListener("click", async () => {
    if (!selectedTrackForEnroll) return;
    const fullName = qeFullName.value.trim();
    if (!fullName) {
      qeMsg.textContent = "Ismni kiriting.";
      return;
    }
    qeSaveBtn.disabled = true;
    try {
      const resp = await postJson(cfg.quickEnrollUrl, {
        full_name: fullName,
        code: qeCode.value.trim() || fullName,
        role: qeRole.value,
        group_id: qeGroup.value,
        descriptor: selectedTrackForEnroll.avgDesc,
        snapshot: captureSnapshot(selectedTrackForEnroll.box),
      });
      if (resp && resp.ok && resp.person) {
        persons.push(resp.person);
        selectedTrackForEnroll.person = resp.person;
        addHudLog(formatSec(currentVideoSec()), `Bazaga saqlandi: ${resp.person.label}`, "ok");
        qePanel.classList.add("hidden");
        selectedTrackForEnroll = null;
        drawOverlay();
      } else {
        qeMsg.textContent = (resp && resp.error) || "Xatolik";
      }
    } catch (e) {
      qeMsg.textContent = "Tarmoq xatosi";
    } finally {
      qeSaveBtn.disabled = false;
    }
  });

  // Modellarni yuklash
  try {
    await Engine.loadModels();
    statusBar.textContent = `Modellar tayyor (${Engine.getBackend() || "tayyor"}). Videoni tanlang yoki kamerani yoqing.`;
  } catch (e) {
    statusBar.textContent = "Modellarni yuklab bo'lmadi: " + e.message;
    return;
  }

  // Rejimlarni almashtirish
  modeVideoBtn.addEventListener("click", () => {
    mode = "video";
    liveRunning = false;
    if (video.srcObject) {
      video.srcObject.getTracks().forEach((t) => t.stop());
      video.srcObject = null;
    }
    video.controls = true;
    video.classList.remove("mirrored");
    modeVideoBtn.classList.add("primary");
    modeLiveBtn.classList.remove("primary");
    videoControls.classList.remove("hidden");
    liveControls.classList.add("hidden");
  });

  modeLiveBtn.addEventListener("click", () => {
    mode = "live";
    if (videoObjectUrl) {
      URL.revokeObjectURL(videoObjectUrl);
      videoObjectUrl = null;
    }
    video.removeAttribute("src");
    video.controls = false;
    modeLiveBtn.classList.add("primary");
    modeVideoBtn.classList.remove("primary");
    liveControls.classList.remove("hidden");
    videoControls.classList.add("hidden");
  });

  mirrorCheck.addEventListener("change", () => {
    video.classList.toggle("mirrored", mode === "live" && mirrorCheck.checked);
  });

  speedSelect.addEventListener("change", () => {
    video.playbackRate = Number(speedSelect.value) || 1;
  });

  videoFileInput.addEventListener("change", () => {
    const f = videoFileInput.files && videoFileInput.files[0];
    if (!f) return;
    if (videoObjectUrl) URL.revokeObjectURL(videoObjectUrl);
    videoObjectUrl = URL.createObjectURL(f);
    video.src = videoObjectUrl;
    video.playbackRate = Number(speedSelect.value) || 1;
    tracks = [];
    hudLogs = [];
    playPauseBtn.disabled = false;
    playPauseBtn.textContent = "▶ O'ynatish";
    const octx = overlay.getContext("2d");
    if (octx) octx.clearRect(0, 0, overlay.width, overlay.height);
    if (lessonStatus === "finished") {
      lessonStatus = "waiting";
      teacherEverEntered = false;
    }
    setLessonState(lessonStatus, { source_type: "video", video_name: f.name });
    statusBar.textContent = `Video yuklandi: ${f.name}. "▶ O'ynatish" tugmasini bosing.`;
  });

  function setPlayBtnLabel(label) {
    playPauseBtn.textContent = label;
    if (fsPlayBtn) fsPlayBtn.textContent = label;
  }

  function toggleVideoPlayback() {
    if (!video.src) return;
    if (video.paused || video.ended) {
      video.play().catch(() => {});
    } else {
      video.pause();
    }
  }

  playPauseBtn.addEventListener("click", toggleVideoPlayback);
  if (fsPlayBtn) fsPlayBtn.addEventListener("click", toggleVideoPlayback);

  manualStartBtn.addEventListener("click", () => {
    teacherEverEntered = true;
    lessonStatus = "active";
    lessonStartedAtMs = Date.now();
    lessonStartVideoSec = currentVideoSec();
    addHudLog(formatSec(lessonStartVideoSec), "Dars qo'lda boshlandi", "ok");
    drawOverlay();
    setLessonState("active");
  });

  manualFinishBtn.addEventListener("click", () => {
    lessonStatus = "finished";
    addHudLog(formatSec(currentVideoSec()), "Dars yakunlandi", "ok");
    drawOverlay();
    setLessonState("finished");
  });

  function toggleFullscreen() {
    if (document.fullscreenElement) {
      document.exitFullscreen().catch(() => {});
    } else if (stageWrap.requestFullscreen) {
      stageWrap.requestFullscreen().catch(() => {});
    }
  }
  fullscreenBtn.addEventListener("click", toggleFullscreen);
  if (fsExitBtn) fsExitBtn.addEventListener("click", toggleFullscreen);
  overlay.addEventListener("dblclick", toggleFullscreen);
  document.addEventListener("fullscreenchange", async () => {
    if (document.fullscreenElement === video && stageWrap.requestFullscreen) {
      try {
        await document.exitFullscreen();
        await stageWrap.requestFullscreen();
      } catch (e) {}
    }
    fullscreenBtn.textContent = document.fullscreenElement ? "✕ Chiqish" : "⛶ To'liq ekran";
  });

  async function processOneFrame() {
    if (video.readyState < 2 || !video.videoWidth) return 0;
    const t0 = performance.now();
    const targetW = Engine.getBackend() === "webgl" ? 1440 : 960;
    const scale = Math.min(1, targetW / video.videoWidth);
    detCanvas.width = Math.round(video.videoWidth * scale);
    detCanvas.height = Math.round(video.videoHeight * scale);
    detCtx.drawImage(video, 0, 0, detCanvas.width, detCanvas.height);

    const rawDets = await Engine.detectFaces(detCanvas, { minConfidence: 0.34, maxResults: 30 });
    const inv = 1 / scale;
    const dets = scale < 1
      ? rawDets.map((d) => {
          const b = d.detection.box;
          return {
            descriptor: d.descriptor,
            landmarks: d.landmarks,
            detection: {
              box: { x: b.x * inv, y: b.y * inv, width: b.width * inv, height: b.height * inv },
            },
          };
        })
      : rawDets;
    matchOrCreateTracks(dets);
    drawOverlay();
    return performance.now() - t0;
  }

  // Video fayl o'ynayotganda tahlil
  let videoLoopActive = false;
  async function runVideoLoop() {
    if (videoLoopActive) return;
    videoLoopActive = true;
    while (mode === "video" && !video.paused && !video.ended) {
      try {
        const elapsed = await processOneFrame();
        await sleep(Math.max(180, Math.min(700, Math.round(elapsed))));
      } catch (e) {
        await sleep(250);
      }
    }
    videoLoopActive = false;
  }
  video.addEventListener("loadeddata", () => {
    if (mode === "video") drawOverlay();
  });
  video.addEventListener("play", () => {
    setPlayBtnLabel("⏸ Pauza");
    if (mode === "video") runVideoLoop();
  });
  video.addEventListener("pause", () => {
    setPlayBtnLabel("▶ O'ynatish");
  });
  video.addEventListener("seeked", () => {
    ignoreLateUntilMs = Date.now() + 3500;
    tracks = [];
    if (mode === "video" && video.paused) processOneFrame().catch(() => {});
  });
  video.addEventListener("ended", () => {
    setPlayBtnLabel("▶ O'ynatish");
    if (mode === "video" && lessonStatus === "active") {
      lessonStatus = "finished";
      addHudLog(formatSec(currentVideoSec()), "Video tugadi — dars yakunlandi", "ok");
      drawOverlay();
      setLessonState("finished");
    }
  });

  // Jonli kamera oqimi
  async function populateCameras() {
    const devs = await navigator.mediaDevices.enumerateDevices();
    const cams = devs.filter((d) => d.kind === "videoinput");
    cameraSelect.innerHTML = "";
    cams.forEach((c, idx) => {
      const opt = document.createElement("option");
      opt.value = c.deviceId;
      opt.textContent = c.label || `Kamera ${idx + 1}`;
      cameraSelect.appendChild(opt);
    });
    return cams;
  }

  startCamBtn.addEventListener("click", async () => {
    try {
      const isGpu = Engine.getBackend() === "webgl";
      const vc = isGpu
        ? { width: { ideal: 1280 }, height: { ideal: 720 } }
        : { width: { ideal: 640 }, height: { ideal: 480 } };
      if (cameraSelect.value) vc.deviceId = { exact: cameraSelect.value };
      video.srcObject = await navigator.mediaDevices.getUserMedia({ video: vc });
      const cams = await populateCameras();
      const track = video.srcObject.getVideoTracks()[0];
      if (!cameraSelect.value && track && Engine.isVirtualCamera(track.label)) {
        const real = Engine.pickRealCamera(cams);
        if (real && real.deviceId && real.deviceId !== track.getSettings().deviceId) {
          video.srcObject.getTracks().forEach((t) => t.stop());
          video.srcObject = await navigator.mediaDevices.getUserMedia({
            video: { ...vc, deviceId: { exact: real.deviceId } },
          });
        }
      }
      await video.play();
      liveRunning = true;
      startCamBtn.disabled = true;
      stopCamBtn.disabled = false;
      video.classList.toggle("mirrored", mirrorCheck.checked);
      statusBar.textContent = "Jonli kamera ishlamoqda...";
      while (liveRunning && mode === "live") {
        const elapsed = await processOneFrame();
        await sleep(Math.max(80, Math.min(700, Math.round(elapsed))));
      }
    } catch (e) {
      statusBar.textContent = "Kamera ochilmadi: " + e.message;
    }
  });

  stopCamBtn.addEventListener("click", () => {
    liveRunning = false;
    startCamBtn.disabled = false;
    stopCamBtn.disabled = true;
    if (video.srcObject) {
      video.srcObject.getTracks().forEach((t) => t.stop());
      video.srcObject = null;
    }
  });
})();
