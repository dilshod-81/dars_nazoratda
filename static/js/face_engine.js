// Yuz tanish va bosh holatini (yaw/pitch) aniqlash dvigateli
(function (global) {
  const MODEL_URL = "https://cdn.jsdelivr.net/npm/@vladmandic/face-api@1.7.12/model/";
  const VIRTUAL_CAM_RE = /virtual|manycam|\bobs\b|snap\s*camera|xsplit|youcam|droidcam|iriun/i;

  let _backendPromise = null;
  let _modelsPromise = null;

  function getBackend() {
    const tf = global.faceapi && global.faceapi.tf;
    return tf && tf.getBackend ? tf.getBackend() : "";
  }

  async function initBackend() {
    if (_backendPromise) return _backendPromise;
    _backendPromise = (async () => {
      const tf = global.faceapi && global.faceapi.tf;
      if (!tf || !tf.setBackend) return null;
      if (tf.version_core) {
        const wasmUrl = `https://cdn.jsdelivr.net/npm/@tensorflow/tfjs-backend-wasm@${tf.version_core}/dist/`;
        try {
          if (tf.wasm && tf.wasm.setWasmPaths) tf.wasm.setWasmPaths(wasmUrl);
          else if (tf.setWasmPaths) tf.setWasmPaths(wasmUrl);
        } catch (e) {}
      }
      for (const name of ["webgl", "wasm", "cpu"]) {
        try {
          if (await tf.setBackend(name)) {
            await tf.ready();
            return name;
          }
        } catch (e) {}
      }
      try { await tf.ready(); } catch (e) {}
      return getBackend() || null;
    })();
    return _backendPromise;
  }

  async function loadModels() {
    if (_modelsPromise) return _modelsPromise;
    _modelsPromise = (async () => {
      const backend = await initBackend();
      if (backend === "cpu" && global.faceapi.nets.tinyFaceDetector) {
        await global.faceapi.nets.tinyFaceDetector.loadFromUri(MODEL_URL);
      } else {
        await global.faceapi.nets.ssdMobilenetv1.loadFromUri(MODEL_URL);
      }
      await global.faceapi.nets.faceLandmark68Net.loadFromUri(MODEL_URL);
      await global.faceapi.nets.faceRecognitionNet.loadFromUri(MODEL_URL);
      return backend;
    })();
    return _modelsPromise;
  }

  function _detectorOpts(opts) {
    const cfg = opts || {};
    const faceapi = global.faceapi;
    if (getBackend() === "cpu" && faceapi.nets.tinyFaceDetector && faceapi.nets.tinyFaceDetector.isLoaded) {
      return new faceapi.TinyFaceDetectorOptions({
        inputSize: cfg.inputSize || 512,
        scoreThreshold: cfg.minConfidence || 0.34,
      });
    }
    return new faceapi.SsdMobilenetv1Options({
      minConfidence: cfg.minConfidence || 0.34,
      maxResults: cfg.maxResults || 30,
    });
  }

  function detectFaces(inputEl, opts) {
    return global.faceapi
      .detectAllFaces(inputEl, _detectorOpts(opts))
      .withFaceLandmarks()
      .withFaceDescriptors();
  }

  function detectSingleFace(inputEl, opts) {
    return global.faceapi
      .detectSingleFace(inputEl, _detectorOpts(opts))
      .withFaceLandmarks()
      .withFaceDescriptor();
  }

  function descDist(a, b) {
    if (!a || !b || a.length !== b.length) return 99;
    let sum = 0;
    for (let i = 0; i < a.length; i++) {
      const d = a[i] - b[i];
      sum += d * d;
    }
    return Math.sqrt(sum);
  }

  function matchPerson(desc, persons, threshold, margin) {
    const limit = threshold || 0.56;
    const minMargin = margin || 0.04;
    if (!desc || !persons || !persons.length) return null;

    let best = null;
    let bestD = 99;
    let secondD = 99;
    for (const p of persons) {
      if (!p.descriptor) continue;
      const d = descDist(desc, p.descriptor);
      if (d < bestD) {
        secondD = bestD;
        bestD = d;
        best = p;
      } else if (d < secondD) {
        secondD = d;
      }
    }
    if (best && bestD < limit && secondD - bestD >= minMargin) {
      return { person: best, distance: bestD };
    }
    return null;
  }

  function avgPoint(pts) {
    let x = 0, y = 0;
    for (const p of pts) {
      x += p.x;
      y += p.y;
    }
    return { x: x / pts.length, y: y / pts.length };
  }

  function estimateHeadPose(landmarks) {
    const leftEye = avgPoint(landmarks.getLeftEye());
    const rightEye = avgPoint(landmarks.getRightEye());
    const nose = landmarks.getNose()[3] || landmarks.getNose()[0];
    const jaw = landmarks.getJawOutline();
    const chin = jaw[8];
    const eyeMid = { x: (leftEye.x + rightEye.x) / 2, y: (leftEye.y + rightEye.y) / 2 };
    const eyeDist = Math.max(8, Math.hypot(rightEye.x - leftEye.x, rightEye.y - leftEye.y));

    const yaw = (nose.x - eyeMid.x) / eyeDist; // >0 o'ngga, <0 chapga burilgan
    const noseToChin = Math.max(4, chin.y - nose.y);
    const eyeToNose = Math.max(1, nose.y - eyeMid.y);
    const pitchRatio = eyeToNose / noseToChin; // bosh pastga egilsa katta bo'ladi
    return { yaw, pitchRatio, eyeDist };
  }

  function isVirtualCamera(label) {
    return VIRTUAL_CAM_RE.test(label || "");
  }

  function pickRealCamera(cams) {
    if (!cams || !cams.length) return null;
    return cams.find((c) => !isVirtualCamera(c.label)) || cams[0];
  }

  global.DarsFaceEngine = {
    MODEL_URL,
    getBackend,
    loadModels,
    detectFaces,
    detectSingleFace,
    descDist,
    matchPerson,
    estimateHeadPose,
    isVirtualCamera,
    pickRealCamera,
  };
})(window);
