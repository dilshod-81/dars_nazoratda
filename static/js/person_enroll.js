// O'qituvchi / talaba yuzini kamera yoki rasm faylidan saqlash
(async () => {
  const Engine = window.DarsFaceEngine;
  const saveUrl = document.getElementById("enrollCfg").dataset.saveUrl;
  const csrf = document.querySelector("[name=csrfmiddlewaretoken]").value;

  const video = document.getElementById("enrollVideo");
  const camMsg = document.getElementById("camMsg");
  const captureBtn = document.getElementById("captureBtn");
  const photoFileInput = document.getElementById("photoFileInput");
  const uploadFaceBtn = document.getElementById("uploadFaceBtn");
  const fileMsg = document.getElementById("fileMsg");

  async function saveDescriptor(descriptor, blob, msgEl) {
    const fd = new FormData();
    fd.append("descriptor", JSON.stringify(Array.from(descriptor)));
    if (blob) fd.append("photo", blob, "face.jpg");
    const res = await fetch(saveUrl, {
      method: "POST",
      headers: { "X-CSRFToken": csrf },
      body: fd,
    });
    const data = await res.json();
    if (data.ok) {
      msgEl.textContent = "Yuz muvaffaqiyatli saqlandi!";
      window.location.href = data.redirect;
    } else {
      msgEl.textContent = data.error || "Saqlashda xato.";
    }
  }

  try {
    await Engine.loadModels();
    camMsg.textContent = "Modellar tayyor. Kameraga qarang.";
    uploadFaceBtn.disabled = false;
  } catch (e) {
    camMsg.textContent = "Modellarni yuklab bo'lmadi: " + e.message;
    return;
  }

  try {
    video.srcObject = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "user" } });
    await video.play();
    captureBtn.disabled = false;
  } catch (e) {
    camMsg.textContent = "Kamera ulanmadi. Rasm fayli orqali kiriting.";
  }

  captureBtn.addEventListener("click", async () => {
    captureBtn.disabled = true;
    camMsg.textContent = "Yuz o'qilmoqda...";
    try {
      const det = await Engine.detectSingleFace(video, { minConfidence: 0.4 });
      if (!det) {
        camMsg.textContent = "Yuz aniqlanmadi. Kameraga to'g'ri qarang.";
        captureBtn.disabled = false;
        return;
      }
      const c = document.createElement("canvas");
      c.width = video.videoWidth;
      c.height = video.videoHeight;
      c.getContext("2d").drawImage(video, 0, 0);
      const blob = await new Promise((res) => c.toBlob(res, "image/jpeg", 0.85));
      await saveDescriptor(det.descriptor, blob, camMsg);
    } catch (e) {
      camMsg.textContent = "Xato: " + e.message;
      captureBtn.disabled = false;
    }
  });

  uploadFaceBtn.addEventListener("click", async () => {
    const file = photoFileInput.files && photoFileInput.files[0];
    if (!file) {
      fileMsg.textContent = "Avval rasm faylini tanlang.";
      return;
    }
    uploadFaceBtn.disabled = true;
    fileMsg.textContent = "Rasm tahlil qilinmoqda...";
    try {
      const url = URL.createObjectURL(file);
      const img = new Image();
      img.src = url;
      await new Promise((res, rej) => {
        img.onload = res;
        img.onerror = rej;
      });
      const dets = await Engine.detectFaces(img, { minConfidence: 0.45 });
      URL.revokeObjectURL(url);
      if (!dets.length) {
        fileMsg.textContent = "Rasmda yuz topilmadi.";
        uploadFaceBtn.disabled = false;
        return;
      }
      if (dets.length > 1) {
        fileMsg.textContent = "Rasmda bittadan ortiq yuz bor. Yolg'iz tushgan rasm tanlang.";
        uploadFaceBtn.disabled = false;
        return;
      }
      await saveDescriptor(dets[0].descriptor, file, fileMsg);
    } catch (e) {
      fileMsg.textContent = "Xato: " + e.message;
      uploadFaceBtn.disabled = false;
    }
  });
})();
