function size(n) {
  if (!n || n < 0) return "";
  const u = ["B", "KB", "MB", "GB"];
  let i = 0;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return n.toFixed(i ? 1 : 0) + " " + u[i];
}

(async () => {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const st = await chrome.runtime.sendMessage({ type: "status", tabId: tab.id });
  const state = document.getElementById("state");
  state.textContent = st.alive ? "Connected to the app" : "App is not running - open it first";
  state.className = st.alive ? "ok" : "bad";

  const en = document.getElementById("enabled");
  en.checked = st.enabled;
  en.onchange = () => chrome.runtime.sendMessage({ type: "toggle", enabled: en.checked });

  const sb = document.getElementById("showButton");
  sb.checked = st.showButton;
  sb.onchange = () => chrome.runtime.sendMessage({ type: "toggleButton", enabled: sb.checked });

  document.getElementById("grab").onclick = async () => {
    const r = await chrome.runtime.sendMessage({ type: "send", payload: { url: tab.url, referrer: tab.url, kind: "video" } });
    if (r.ok) window.close(); else state.textContent = "Could not reach the app";
  };

  const list = document.getElementById("list");
  if (st.media.length) list.innerHTML = "";
  for (const m of st.media) {
    const row = document.createElement("div");
    row.className = "m";
    const name = decodeURIComponent((m.url.split("?")[0].split("/").pop() || "media")).slice(0, 60);
    const label = document.createElement("span");
    label.title = m.url;
    label.textContent = name;
    const info = document.createElement("small");
    info.textContent = m.mime === "stream" ? "stream" : size(m.size);
    const btn = document.createElement("button");
    btn.textContent = "Download";
    btn.onclick = async () => {
      const kind = m.mime === "stream" ? "video" : "file";
      const r = await chrome.runtime.sendMessage({ type: "send", payload: { url: m.url, referrer: tab.url, kind } });
      btn.textContent = r.ok ? "Sent" : "Failed";
    };
    row.append(label, info, btn);
    list.append(row);
  }
})();
