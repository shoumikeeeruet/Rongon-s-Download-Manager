// Rongon's Download Manager - floating "Download this video" button on video players (like IDM).
(() => {
  if (window.__rdmInjected) return;
  window.__rdmInjected = true;

  let enabled = true;
  chrome.storage.local.get({ showButton: true }, (s) => (enabled = s.showButton));
  chrome.storage.onChanged.addListener((c) => {
    if (c.showButton) {
      enabled = c.showButton.newValue;
      if (!enabled) hideNow();
    }
  });

  const QUALITIES = [
    ["best", "Best quality"],
    ["1080", "1080p (Full HD)"],
    ["720", "720p (HD)"],
    ["480", "480p"],
    ["360", "360p"],
    ["audio", "Audio only (MP3)"],
  ];

  // ---------- the button (inside a closed shadow DOM so page CSS can't break it) ----------
  const host = document.createElement("rdm-video-button");
  host.style.cssText = "all:initial;position:fixed;z-index:2147483647;top:0;left:0;display:none;";
  const root = host.attachShadow({ mode: "closed" });
  root.innerHTML = `
  <style>
    * { box-sizing: border-box; font-family: "Segoe UI", Arial, sans-serif; }
    .wrap { position: absolute; top: 0; right: 0; display: flex; flex-direction: column; align-items: flex-end; }
    .bar { display: flex; border-radius: 8px; overflow: hidden; box-shadow: 0 4px 14px rgba(0,0,0,.45);
           opacity: .96; transition: opacity .15s; }
    .bar:hover { opacity: 1; }
    button { border: 0; margin: 0; cursor: pointer; color: #fff; background: #1f8ef1; font-size: 13px;
             font-weight: 600; padding: 8px 12px; display: flex; align-items: center; gap: 7px; line-height: 1; white-space: nowrap; }
    button:hover { background: #3aa0ff; }
    .more { padding: 7px 9px; border-left: 1px solid rgba(255,255,255,.3); }
    .close { background: #2a3040; padding: 7px 9px; font-weight: 400; }
    .close:hover { background: #3a4256; }
    svg { width: 15px; height: 15px; }
    .menu { display: none; margin-top: 6px; min-width: 230px; background: #1c2029; color: #e6e9ef; border-radius: 8px;
            padding: 5px; box-shadow: 0 6px 20px rgba(0,0,0,.5); max-height: 340px; overflow: auto; }
    .menu.open { display: block; }
    .menu .h { font-size: 11px; color: #9aa3b2; text-transform: uppercase; letter-spacing: .5px; padding: 6px 9px 3px; }
    .menu button { width: 100%; background: transparent; font-weight: 400; padding: 7px 9px; border-radius: 5px;
                   justify-content: space-between; }
    .menu button:hover { background: #1f8ef1; }
    .menu small { color: #9aa3b2; font-size: 11px; }
    .menu button:hover small { color: #fff; }
    .toast { margin-top: 6px; background: #1c2029; color: #e6e9ef; font-size: 12px; padding: 7px 11px; border-radius: 7px;
             box-shadow: 0 4px 14px rgba(0,0,0,.45); display: none; }
    .toast.ok { border-left: 3px solid #4cd07d; } .toast.bad { border-left: 3px solid #ff6b6b; }
  </style>
  <div class="wrap">
    <div class="bar">
      <button class="main" title="Download this video with Rongon's Download Manager">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
          <path d="M12 3v12M6 10l6 6 6-6M5 21h14"/></svg>
        Download this video
      </button>
      <button class="more" title="Choose quality">&#9662;</button>
      <button class="close" title="Hide">&#10005;</button>
    </div>
    <div class="menu"></div>
    <div class="toast"></div>
  </div>`;

  const $ = (s) => root.querySelector(s);
  const menu = $(".menu");
  const toast = $(".toast");
  let current = null;
  let hideTimer = null;
  let overButton = false;
  let dismissed = new WeakSet();

  function attach() {
    const parent = document.fullscreenElement || document.documentElement;
    if (host.parentNode !== parent) parent.appendChild(host);
  }

  function visibleRect(v) {
    const r = v.getBoundingClientRect();
    if (r.width < 180 || r.height < 100) return null;
    if (r.bottom < 0 || r.right < 0 || r.top > innerHeight || r.left > innerWidth) return null;
    return r;
  }

  function place() {
    if (!current) return;
    const r = visibleRect(current);
    if (!r) return hideNow();
    host.style.top = Math.max(6, r.top + 10) + "px";
    host.style.left = Math.min(innerWidth - 6, r.right - 10) + "px";
  }

  function show(v) {
    if (!enabled || dismissed.has(v)) return;
    current = v;
    attach();
    place();
    host.style.display = "block";
    scheduleHide();
  }

  function scheduleHide() {
    clearTimeout(hideTimer);
    hideTimer = setTimeout(() => {
      if (!overButton && !menu.classList.contains("open")) host.style.display = "none";
    }, 3500);
  }

  function hideNow() {
    host.style.display = "none";
    menu.classList.remove("open");
  }

  // Show the button when the mouse is over a video, or when a video starts playing.
  let pending = false;
  document.addEventListener(
    "mousemove",
    (e) => {
      if (pending || !enabled) return;
      pending = true;
      requestAnimationFrame(() => {
        pending = false;
        for (const v of document.querySelectorAll("video")) {
          const r = visibleRect(v);
          if (r && e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom) {
            show(v);
            return;
          }
        }
      });
    },
    { passive: true, capture: true }
  );
  document.addEventListener("play", (e) => e.target instanceof HTMLVideoElement && show(e.target), true);
  addEventListener("scroll", () => host.style.display !== "none" && place(), { passive: true, capture: true });
  addEventListener("resize", () => host.style.display !== "none" && place(), { passive: true });
  document.addEventListener("fullscreenchange", () => {
    if (host.style.display !== "none") {
      attach();
      place();
    }
  });
  host.addEventListener("mouseenter", () => (overButton = true));
  host.addEventListener("mouseleave", () => {
    overButton = false;
    scheduleHide();
  });

  // ---------- sending ----------
  function directSrc(v) {
    const src = (v && (v.currentSrc || v.src)) || "";
    return /^https?:/i.test(src) && !/\.m3u8|\.mpd/i.test(src) ? src : "";
  }

  function flash(text, ok) {
    toast.textContent = text;
    toast.className = "toast " + (ok ? "ok" : "bad");
    toast.style.display = "block";
    setTimeout(() => (toast.style.display = "none"), 3500);
  }

  function send(payload) {
    menu.classList.remove("open");
    payload.referrer = location.href;
    try {
      chrome.runtime.sendMessage({ type: "send", payload }, (r) => {
        if (chrome.runtime.lastError || !r || !r.ok) {
          flash("Could not reach the app. Open Rongon's Download Manager first.", false);
        } else {
          flash("Sent to Rongon's Download Manager ✓", true);
        }
      });
    } catch (e) {
      flash("Extension was updated. Please reload this page.", false);
    }
  }

  function pageVideo(quality) {
    send({ url: location.href, kind: "video", quality });
  }

  $(".main").addEventListener("click", (e) => {
    e.stopPropagation();
    const src = directSrc(current);
    if (src) send({ url: src, kind: "file" });   // plain video file: download it directly
    else pageVideo("best");                      // streaming site (YouTube, Facebook...): use the grabber
  });

  $(".close").addEventListener("click", (e) => {
    e.stopPropagation();
    if (current) dismissed.add(current);
    hideNow();
  });

  $(".more").addEventListener("click", (e) => {
    e.stopPropagation();
    if (menu.classList.contains("open")) return menu.classList.remove("open");
    buildMenu();
    menu.classList.add("open");
  });

  function item(label, note, onClick) {
    const b = document.createElement("button");
    const l = document.createElement("span");
    l.textContent = label;
    b.append(l);
    if (note) {
      const s = document.createElement("small");
      s.textContent = note;
      b.append(s);
    }
    b.addEventListener("click", (e) => {
      e.stopPropagation();
      onClick();
    });
    menu.append(b);
  }

  function header(text) {
    const d = document.createElement("div");
    d.className = "h";
    d.textContent = text;
    menu.append(d);
  }

  function size(n) {
    if (!n || n < 0) return "";
    const u = ["B", "KB", "MB", "GB"];
    let i = 0;
    while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
    return n.toFixed(i ? 1 : 0) + " " + u[i];
  }

  function buildMenu() {
    menu.textContent = "";
    header("Quality");
    for (const [q, label] of QUALITIES) item(label, "", () => pageVideo(q));
    const src = directSrc(current);
    if (src) {
      header("This player's file");
      item(decodeURIComponent(src.split("?")[0].split("/").pop() || "video").slice(0, 34), "direct", () =>
        send({ url: src, kind: "file" })
      );
    }
    try {
      chrome.runtime.sendMessage({ type: "mediaForTab" }, (r) => {
        if (chrome.runtime.lastError || !r || !r.media || !r.media.length) return;
        header("Media found on this page");
        for (const m of r.media.slice(-6).reverse()) {
          const name = decodeURIComponent(m.url.split("?")[0].split("/").pop() || "media").slice(0, 30);
          item(name, m.mime === "stream" ? "stream" : size(m.size), () =>
            send({ url: m.url, kind: m.mime === "stream" ? "video" : "file" })
          );
        }
      });
    } catch (e) {}
  }

  document.addEventListener("click", () => menu.classList.remove("open"), true);
})();
