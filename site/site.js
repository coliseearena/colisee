// Langue, thème, boutons « copier », section courante dans la barre latérale.
(function () {
  var root = document.documentElement;
  var PUBLIC = "https://colisee.guardianiq.cloud";

  function setLang(l) {
    root.dataset.lang = l; root.lang = l; localStorage.setItem("colisee.lang", l);
    document.querySelectorAll("[data-set-lang]").forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.setLang === l)); });
    document.title = l === "fr" ? "Colisée — l'arène des modèles locaux" : "Colisée — the arena for local models";
  }
  document.querySelectorAll("[data-set-lang]").forEach(function (b) { b.addEventListener("click", function () { setLang(b.dataset.setLang); }); });
  setLang(root.dataset.lang || "en");

  document.getElementById("theme").addEventListener("click", function () {
    var t = root.dataset.theme === "dark" ? "light" : "dark";
    root.dataset.theme = t;
    var saved = {}; try { saved = JSON.parse(localStorage.getItem("colisee.theme") || "{}"); } catch (e) {}
    saved.mode = t; localStorage.setItem("colisee.theme", JSON.stringify(saved));
  });

  // Servie par l'application (/docs/) : le classement communautaire est sur le site public.
  if (location.pathname.indexOf("/docs") === 0) {
    document.querySelectorAll('a[href="leaderboard"]').forEach(function (a) { a.href = PUBLIC + "/leaderboard"; a.target = "_blank"; a.rel = "noopener"; });
  }

  document.querySelectorAll("pre").forEach(function (pre) {
    var b = document.createElement("button"); b.className = "copy"; b.type = "button"; b.textContent = "copy";
    b.addEventListener("click", function () {
      var text = pre.innerText.replace(/^copy$/m, "").split("\n").map(function (l) { return l.replace(/^\$ /, ""); })
        .filter(function (l) { return !/^\s*#/.test(l); }).join("\n").trim();
      navigator.clipboard && navigator.clipboard.writeText(text).then(function () { b.textContent = "✓"; setTimeout(function () { b.textContent = "copy"; }, 1200); });
    });
    pre.appendChild(b);
  });

  var links = Array.prototype.slice.call(document.querySelectorAll(".side a"));
  if ("IntersectionObserver" in window) {
    var obs = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) {
        if (!e.isIntersecting) return;
        links.forEach(function (a) { a.classList.toggle("on", a.getAttribute("href") === "#" + e.target.id); });
      });
    }, { rootMargin: "-30% 0px -60% 0px" });
    document.querySelectorAll("article section[id]").forEach(function (s) { obs.observe(s); });
  }
})();
