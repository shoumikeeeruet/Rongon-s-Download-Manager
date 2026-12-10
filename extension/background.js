// Rongon's Download Manager - browser extension (Chrome / Edge / Brave, Manifest V3)
const APP = "http://127.0.0.1:47800";

const CATCH_EXTS = new Set(("zip rar 7z tar gz bz2 xz iso img exe msi apk msix appx dmg deb rpm " +
  "mp4 mkv avi mov wmv flv webm m4v 3gp mpeg mpg ts mp3 m4a aac flac wav ogg opus wma " +
  "pdf doc docx xls xlsx ppt pptx epub odt bin torrent").split(" "));
const CATCH_MIME = /(octet-stream|zip|rar|7z|x-msdownload|x-msi|android\.package|^video\/|^audio\/|pdf|msword|officedocument|x-iso9660)/i;
const MEDIA_MIME = /^(video\/|audio\/)|mpegurl|dash\+xml/i;

const skipOnce = new Set();      // URLs we gave back to the browser
const media = {};                // tabId -> [{url, mime, size, title}]

function extOf(name) {
  const clean = (name || "").split(/[?#]/)[0];
  const m = clean.match(/\.([a-z0-9]{1,5})$/i);
  return m ? m[1].toLowerCase() : "";
}
function baseName(p) {
  return (p || "").split(/[\\/]/).pop();
}

async function settings() {
  return chrome.storage.local.get({ enabled: true, minSizeKB: 0, showButton: true });
}

async function appAlive() {
  try {
    const r = await fetch(APP + "/ping", { signal: AbortSignal.timeout(900) });
    return r.ok;
  } catch (e) {
    return false;
  }
}

async function cookiesFor(url) {
  try {
    const list = await chrome.cookies.getAll({ url });
    return list.map((c) => c.name + "=" + c.value).join("; ");
  } catch (e) {
    return "";
  }
}

async function sendToApp(payload) {
  if (!payload.cookies) payload.cookies = await cookiesFor(payload.url);
  payload.useragent = navigator.userAgent;
  try {
    const r = await fetch(APP + "/add", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-RDM": "1" },
      body: JSON.stringify(payload),
    });
    return r.ok;
  } catch (e) {
    return false;
  }
}

// ---------- catch browser downloads ----------
chrome.downloads.onDeterminingFilename.addListener((item, suggest) => {
  (async () => {
    const url = item.finalUrl || item.url || "";
    const s = await settings();
    const name = baseName(item.filename) || baseName(url);
    const wanted =
      s.enabled &&
      /^https?:/i.test(url) &&
      !skipOnce.has(url) &&
      item.byExtensionId !== chrome.runtime.id &&
      (CATCH_EXTS.has(extOf(name)) || CATCH_MIME.test(item.mime || "")) &&
      !(s.minSizeKB > 0 && item.totalBytes > 0 && item.totalBytes < s.minSizeKB * 1024);

    if (skipOnce.has(url)) skipOnce.delete(url);
    if (!wanted || !(await appAlive())) {
      suggest();
      return;
    }
    try {
      await chrome.downloads.cancel(item.id);
      await chrome.downloads.erase({ id: item.id });
    } catch (e) {}
    const ok = await sendToApp({
      url,
      filename: name,
      referrer: item.referrer || "",
      size: item.totalBytes || item.fileSize || -1,
    });
    if (!ok) {
      skipOnce.add(url);
      chrome.downloads.download({ url });
    }
  })();
  return true; // we call suggest() later
});

// ---------- right-click menu ----------
function makeMenus() {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({ id: "rdm-link", title: "Download link with RDM", contexts: ["link"] });
    chrome.contextMenus.create({ id: "rdm-all", title: "Download all links on this page with RDM", contexts: ["page"] });
    chrome.contextMenus.create({ id: "rdm-media", title: "Download this video/audio with RDM", contexts: ["video", "audio"] });
    chrome.contextMenus.create({ id: "rdm-page", title: "Grab video from this page with RDM", contexts: ["page", "frame"] });
  });
}
chrome.runtime.onInstalled.addListener(async () => {
  makeMenus();
  // Put the video button into tabs that were already open.
  const tabs = await chrome.tabs.query({ url: ["http://*/*", "https://*/*"] });
  for (const t of tabs) {
    chrome.scripting.executeScript({ target: { tabId: t.id, allFrames: true }, files: ["content.js"] }).catch(() => {});
  }
});
chrome.runtime.onStartup.addListener(makeMenus);

chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  const ref = info.pageUrl || (tab && tab.url) || "";
  if (info.menuItemId === "rdm-link" && info.linkUrl) {
    await sendToApp({ url: info.linkUrl, referrer: ref, kind: "file" });
  } else if (info.menuItemId === "rdm-media") {
    const src = info.srcUrl || "";
    if (/^https?:/i.test(src) && !/\.m3u8|\.mpd/i.test(src)) {
      await sendToApp({ url: src, referrer: ref, kind: "file" });
    } else {
      await sendToApp({ url: ref, referrer: ref, kind: "video" });   // blob: or stream -> let the grabber handle the page
    }
  } else if (info.menuItemId === "rdm-page") {
    await sendToApp({ url: ref, referrer: ref, kind: "video" });
  } else if (info.menuItemId === "rdm-all" && tab) {
    try {
      const [res] = await chrome.scripting.executeScript({
        target: { tabId: tab.id },
        func: () => [...document.links].map((a) => a.href),
      });
      const links = (res && res.result) || [];
      const items = [...new Set(links)].filter((u) => CATCH_EXTS.has(extOf(u))).map((u) => ({ url: u, referrer: ref }));
      if (items.length) {
        await fetch(APP + "/add", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-RDM": "1" },
          body: JSON.stringify({ items }),
        });
      }
    } catch (e) {}
  }
});

// ---------- find video/audio files that pages load ----------
chrome.webRequest.onHeadersReceived.addListener(
  (d) => {
    if (d.tabId < 0) return;
    const h = {};
    for (const x of d.responseHeaders || []) h[x.name.toLowerCase()] = x.value || "";
    const mime = (h["content-type"] || "").split(";")[0];
    const isPlaylist = /\.m3u8|\.mpd/i.test(d.url) || /mpegurl|dash\+xml/i.test(mime);
    if (!MEDIA_MIME.test(mime) && !isPlaylist) return;
    if (/\.(ts|m4s|aac)(\?|$)/i.test(d.url)) return; // stream pieces, not useful alone
    let size = parseInt(h["content-length"] || "-1", 10);
    const cr = (h["content-range"] || "").match(/\/(\d+)$/);
    if (cr) size = parseInt(cr[1], 10);
    if (!isPlaylist && size > 0 && size < 300 * 1024) return; // tiny clips / ads
    const clean = d.url.replace(/([?&])(range|bytestart|byteend)=[^&]*/gi, "$1");
    const list = (media[d.tabId] = media[d.tabId] || []);
    if (list.some((m) => m.url === clean)) return;
    list.push({ url: clean, mime: isPlaylist ? "stream" : mime, size });
    if (list.length > 30) list.shift();
    chrome.action.setBadgeText({ tabId: d.tabId, text: String(list.length) });
    chrome.action.setBadgeBackgroundColor({ tabId: d.tabId, color: "#1f8ef1" });
  },
  { urls: ["<all_urls>"], types: ["media", "xmlhttprequest", "other"] },
  ["responseHeaders"]
);

chrome.tabs.onUpdated.addListener((tabId, info) => {
  if (info.status === "loading" && info.url) {
    delete media[tabId];
    chrome.action.setBadgeText({ tabId, text: "" });
  }
});
chrome.tabs.onRemoved.addListener((tabId) => delete media[tabId]);

// ---------- popup messages ----------
chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  (async () => {
    if (msg.type === "status") {
      reply({ alive: await appAlive(), media: media[msg.tabId] || [], ...(await settings()) });
    } else if (msg.type === "toggle") {
      await chrome.storage.local.set({ enabled: msg.enabled });
      reply({ ok: true });
    } else if (msg.type === "send") {
      reply({ ok: await sendToApp(msg.payload) });
    } else if (msg.type === "mediaForTab") {
      reply({ media: (sender.tab && media[sender.tab.id]) || [] });
    } else if (msg.type === "toggleButton") {
      await chrome.storage.local.set({ showButton: msg.enabled });
      reply({ ok: true });
    }
  })();
  return true;
});
