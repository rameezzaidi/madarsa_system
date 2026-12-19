// طالب علم کے صفحے پر AI بٹن: خلاصہ / پیغام کا مسودہ
(function () {
  document.querySelectorAll("[data-ai-student]").forEach(function (btn) {
    btn.addEventListener("click", async function () {
      var out = document.getElementById("ai-out");
      var csrf = document.querySelector('meta[name="csrf"]').content;
      out.hidden = false; out.textContent = "AI سوچ رہا ہے…";
      var fd = new FormData(); fd.append("mode", btn.dataset.mode);
      try {
        var r = await fetch(btn.dataset.aiStudent, { method: "POST", headers: { "X-CSRF-Token": csrf }, body: fd });
        var j = await r.json();
        out.textContent = j.text || "";
        if (j.ok && j.wa) {
          var a = document.createElement("a"); a.href = j.wa; a.target = "_blank"; a.className = "btn sm pri";
          a.textContent = "واٹس ایپ پر بھیجیں"; out.appendChild(document.createElement("br")); out.appendChild(a);
        }
      } catch (e) { out.textContent = "رابطہ نہیں ہو سکا"; }
    });
  });
})();
