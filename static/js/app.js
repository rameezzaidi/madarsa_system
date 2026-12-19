(function () {
  "use strict";
  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));

  /* تھیم (ڈارک / لائٹ) */
  const root = document.documentElement;
  try { const t = localStorage.getItem("theme"); if (t) root.setAttribute("data-theme", t); } catch (e) {}
  $$("[data-toggle-theme]").forEach(b => b.addEventListener("click", () => {
    const n = root.getAttribute("data-theme") === "light" ? "dark" : "light";
    root.setAttribute("data-theme", n);
    try { localStorage.setItem("theme", n); } catch (e) {}
  }));

  /* موبائل مینو (ڈراور) */
  const side = $(".hnav"), bd = $(".backdrop");
  const toggle = (open) => {
    if (!side) return;
    side.classList.toggle("open", open); bd && bd.classList.toggle("show", open);
    $$("[data-burger]").forEach(b => b.setAttribute("aria-expanded", open ? "true" : "false"));
  };
  $$("[data-burger]").forEach(b => b.addEventListener("click", () => toggle(!side.classList.contains("open"))));
  bd && bd.addEventListener("click", () => toggle(false));

  /* ڈراپ ڈاؤن مینو: کلک، ہوور (ڈیسک ٹاپ)، Esc، باہر کلک */
  const dds = $$("[data-dd]").filter(d => !d.closest(".hnav"));
  // سائیڈ بار گروپس: سادہ ایکارڈین (کلک سے کھلیں/بند)
  $$(".hnav [data-dd]").forEach(dd => {
    $(".dd-btn", dd).addEventListener("click", () => {
      const o = !dd.classList.contains("open"); dd.classList.toggle("open", o);
      $(".dd-btn", dd).setAttribute("aria-expanded", o ? "true" : "false");
    });
  });
  const wide = () => window.innerWidth > 980;
  const place = (dd) => {
    const m = $(".dd-menu", dd); if (!m) return;
    m.style.left = m.style.right = "";
    const r = m.getBoundingClientRect();
    if (r.left < 8) { m.style.right = "auto"; m.style.left = "0"; }
    else if (r.right > window.innerWidth - 8) { m.style.left = "auto"; m.style.right = "0"; }
  };
  const setOpen = (dd, open) => {
    dd.classList.toggle("open", open);
    const b = $(".dd-btn", dd); b && b.setAttribute("aria-expanded", open ? "true" : "false");
    if (open && wide()) place(dd);
  };
  const closeAll = (except) => dds.forEach(d => { if (d !== except) setOpen(d, false); });
  dds.forEach(dd => {
    const btn = $(".dd-btn", dd); let t = null;
    btn.addEventListener("click", e => {
      e.stopPropagation();
      let willOpen = !dd.classList.contains("open");
      if (dd._hov) { willOpen = true; dd._hov = false; }   // ہوور سے کھلا تھا: کلک پر کھلا رہے
      if (wide()) closeAll(dd);
      setOpen(dd, willOpen);
    });
    dd.addEventListener("pointerenter", e => {
      if (e.pointerType !== "mouse" || !wide()) return;
      clearTimeout(t); closeAll(dd); if (!dd.classList.contains("open")) dd._hov = true; setOpen(dd, true);
    });
    dd.addEventListener("pointerleave", e => {
      if (e.pointerType !== "mouse" || !wide()) return;
      t = setTimeout(() => { dd._hov = false; setOpen(dd, false); }, 200);
    });
    dd.addEventListener("keydown", e => {
      const items = $$(".dd-menu a", dd);
      if (e.key === "ArrowDown" && items.length) { e.preventDefault(); setOpen(dd, true); const i = items.indexOf(document.activeElement); (items[i + 1] || items[0]).focus(); }
      if (e.key === "ArrowUp" && items.length) { e.preventDefault(); const i = items.indexOf(document.activeElement); (items[i - 1] || items[items.length - 1]).focus(); }
    });
  });
  document.addEventListener("click", e => { if (!e.target.closest("[data-dd]")) closeAll(); });
  document.addEventListener("keydown", e => {
    if (e.key === "Escape") { const o = dds.find(d => d.classList.contains("open")); closeAll(); toggle(false); o && $(".dd-btn", o).focus(); }
  });
  window.addEventListener("resize", () => { if (wide()) { toggle(false); closeAll(); } });
  // موجودہ صفحے والا گروپ موبائل ڈراور میں کھلا رہے
  $$(".hnav .dd.on").forEach(d => { d.classList.add("open"); $(".dd-btn", d).setAttribute("aria-expanded", "true"); });

  /* ڈیجیٹل گھڑی */
  const clocks = $$("[data-clock]");
  if (clocks.length) {
    const tick = () => {
      const d = new Date();
      const s = d.toLocaleTimeString("en-GB", { hour12: false });
      clocks.forEach(c => (c.textContent = s));
    };
    tick(); setInterval(tick, 1000);
  }

  /* تصدیق */
  document.addEventListener("submit", e => {
    const m = e.target.getAttribute("data-confirm");
    if (m && !confirm(m)) e.preventDefault();
  });

  /* فلیش خودکار بند */
  setTimeout(() => $$(".flash").forEach(f => { f.style.transition = ".5s"; f.style.opacity = 0; setTimeout(() => f.remove(), 600); }), 6000);

  /* سب حاضر / سب غیر حاضر */
  $$("[data-markall]").forEach(b => b.addEventListener("click", () => {
    const v = b.getAttribute("data-markall");
    $$('.att-row input[type=radio][value="' + v + '"]').forEach(r => (r.checked = true));
    updateCount();
  }));
  function updateCount() {
    const el = $("#attCount"); if (!el) return;
    const c = {}; $$(".att-row input[type=radio]:checked").forEach(r => c[r.value] = (c[r.value] || 0) + 1);
    el.textContent = "حاضر " + (c.present || 0) + " • غیر حاضر " + (c.absent || 0) + " • رخصت " + (c.leave || 0) + " • دیر " + (c.late || 0);
  }
  $$(".att-row input[type=radio]").forEach(r => r.addEventListener("change", updateCount));
  updateCount();

  /* ٹیبل کے اندر تلاش */
  const ls = $("[data-live-search]");
  if (ls) ls.addEventListener("input", () => {
    const q = ls.value.trim().toLowerCase();
    $$(ls.getAttribute("data-live-search")).forEach(r => { r.style.display = r.textContent.toLowerCase().includes(q) ? "" : "none"; });
  });

  /* لاگ ان: آیات کی تبدیلی */
  const box = $("#ayat");
  if (box) {
    const items = JSON.parse($("#ayatData").textContent);
    const ar = $(".ayat-ar", box), ur = $(".ayat-ur", box), ref = $(".ayat-ref", box), dots = $$("#dots i");
    let i = 0;
    const show = (n) => {
      box.classList.add("fade");
      setTimeout(() => {
        const a = items[n];
        ar.textContent = a.ar; ur.textContent = a.ur; ref.textContent = a.ref;
        dots.forEach((d, k) => d.classList.toggle("on", k === n));
        box.classList.remove("fade");
      }, 600);
    };
    show(0);
    setInterval(() => { i = (i + 1) % items.length; show(i); }, 8000);
  }

  /* PWA: سروس ورکر + انسٹال بٹن */
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
  }
  let deferred = null;
  const inst = $$("[data-install]");
  window.addEventListener("beforeinstallprompt", e => { e.preventDefault(); deferred = e; inst.forEach(b => (b.hidden = false)); });
  inst.forEach(b => b.addEventListener("click", async () => {
    if (!deferred) return; deferred.prompt(); await deferred.userChoice; deferred = null; b.hidden = true;
  }));
  window.addEventListener("appinstalled", () => inst.forEach(b => (b.hidden = true)));
  // iOS (Safari) کے لیے ہدایت
  const isIOS = /iphone|ipad|ipod/i.test(navigator.userAgent) && !window.navigator.standalone;
  $$("[data-ios-hint]").forEach(el => { if (isIOS) el.hidden = false; });
})();
