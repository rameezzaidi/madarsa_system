(function () {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const csrf = document.querySelector('meta[name="csrf"]').content;
  const video = $("#video"), canvas = document.createElement("canvas"), ctx = canvas.getContext("2d", { willReadFrequently: true });
  const msg = $("#camMsg"), result = $("#result"), sessSel = $("#session"), manual = $("#manualToken"), list = $("#recent");
  let stream = null, running = false, lastToken = "", lastAt = 0, busy = false, facing = "environment";

  /* آواز */
  let ac;
  function beep(ok) {
    try {
      ac = ac || new (window.AudioContext || window.webkitAudioContext)();
      const o = ac.createOscillator(), g = ac.createGain();
      o.connect(g); g.connect(ac.destination);
      o.frequency.value = ok === "ok" ? 880 : ok === "dup" ? 520 : 200;
      g.gain.value = 0.15; o.start(); o.stop(ac.currentTime + (ok === "ok" ? 0.12 : 0.3));
    } catch (e) {}
    if (navigator.vibrate) navigator.vibrate(ok === "ok" ? 60 : [80, 60, 80]);
  }

  function esc(s) { const d = document.createElement("div"); d.textContent = s == null ? "" : s; return d.innerHTML; }

  function render(r, kind) {
    result.className = "card result " + kind;
    const av = r.photo ? '<img class="avatar lg" src="' + esc(r.photo) + '" alt="">'
      : '<div class="avatar lg">' + esc((r.name || "؟").charAt(0)) + "</div>";
    if (!r.name) { result.innerHTML = '<div><h2>' + esc(r.msg) + "</h2></div>"; return; }
    result.innerHTML = av + "<div><h2>" + esc(r.name) + "</h2><div class='mut'>ولدیت: " + esc(r.father || "—") +
      " • " + esc(r.category || "") + "</div><div><span class='badge b-" + (kind === "ok" ? "present" : kind === "dup" ? "leave" : "absent") + "'>" +
      esc(r.msg) + "</span> <span class='num small'>" + esc(r.time || "") + "</span></div></div>";
  }

  function addRecent(r) {
    if (!list || !r.name) return;
    const li = document.createElement("div");
    li.className = "att-row";
    li.innerHTML = "<b>" + esc(r.name) + "</b><span class='mut small'>" + esc(r.category || "") + "</span><span class='num small' style='margin-right:auto'>" + esc(r.time || "") + "</span>";
    list.prepend(li);
    while (list.children.length > 8) list.lastChild.remove();
  }

  async function submit(token) {
    token = (token || "").trim();
    if (!token || busy) return;
    const now = Date.now();
    if (token === lastToken && now - lastAt < 3500) return; // ایک ہی کارڈ بار بار نہ پڑھے
    lastToken = token; lastAt = now; busy = true;
    try {
      const res = await fetch("/api/scan", {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify({ token: token, session: sessSel.value })
      });
      const r = await res.json().catch(() => ({ ok: false, msg: "جواب درست نہیں" }));
      if (r.ok && !r.duplicate) { render(r, "ok"); beep("ok"); addRecent(r); }
      else if (r.ok && r.duplicate) { render(r, "dup"); beep("dup"); }
      else { render(r, "bad"); beep("bad"); }
    } catch (e) {
      render({ msg: "انٹرنیٹ / سرور کا مسئلہ — دوبارہ کوشش کریں" }, "bad"); beep("bad");
    } finally { busy = false; }
  }

  /* کیمرہ */
  async function start() {
    stop();
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      msg.hidden = false; msg.textContent = "کیمرہ دستیاب نہیں۔ کیمرے کے لیے HTTPS درکار ہے؛ یا نیچے QR کوڈ دستی / اسکینر مشین سے درج کریں۔"; return;
    }
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: facing, width: { ideal: 1280 }, height: { ideal: 720 } }, audio: false });
      video.srcObject = stream; await video.play(); msg.hidden = true; running = true; loop();
    } catch (e) {
      msg.hidden = false; msg.textContent = "کیمرے کی اجازت نہیں ملی۔ براؤزر میں کیمرہ Allow کریں، یا نیچے دستی طور پر درج کریں۔";
    }
  }
  function stop() { running = false; if (stream) { stream.getTracks().forEach(t => t.stop()); stream = null; } }

  const hasBD = "BarcodeDetector" in window;
  let bd = null;
  if (hasBD) { try { bd = new BarcodeDetector({ formats: ["qr_code"] }); } catch (e) { bd = null; } }

  async function loop() {
    if (!running) return;
    if (video.readyState === video.HAVE_ENOUGH_DATA) {
      try {
        let code = null;
        if (bd) {
          const found = await bd.detect(video);
          if (found && found.length) code = found[0].rawValue;
        } else {
          const w = video.videoWidth, h = video.videoHeight, sc = Math.min(1, 640 / w);
          canvas.width = Math.round(w * sc); canvas.height = Math.round(h * sc);
          ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
          const img = ctx.getImageData(0, 0, canvas.width, canvas.height);
          const q = window.jsQR && jsQR(img.data, img.width, img.height, { inversionAttempts: "dontInvert" });
          if (q) code = q.data;
        }
        if (code) await submit(code);
      } catch (e) {}
    }
    setTimeout(() => requestAnimationFrame(loop), bd ? 120 : 160);
  }

  $("#startCam").addEventListener("click", start);
  $("#stopCam").addEventListener("click", () => { stop(); msg.hidden = false; msg.textContent = "کیمرہ بند ہے"; });
  $("#flipCam").addEventListener("click", () => { facing = facing === "environment" ? "user" : "environment"; start(); });

  /* دستی / USB اسکینر (کی بورڈ کی طرح ٹائپ کرتا ہے + Enter) */
  $("#manualForm").addEventListener("submit", e => { e.preventDefault(); const v = manual.value; manual.value = ""; lastToken = ""; submit(v); manual.focus(); });

  document.addEventListener("visibilitychange", () => { if (document.hidden) stop(); });
  window.addEventListener("pagehide", stop);
  start();
})();
