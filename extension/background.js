const HOST = "com.dmanager.host";
const MEDIA_RE = /\.(mp4|m3u8|webm|mkv)(\?|$)/i;
const IGNORE_RE = /(\.(ts|m4s|key)(\?|$))|(preview|thumb|sprite|teaser|ad_|ads\/|intro)/i;
const VIDEO_PAGE_RE = /(youtube\.com\/watch|youtu\.be\/|vimeo\.com\/|dailymotion\.com\/video|twitch\.tv\/|xvideos\.com\/video|pornhub\.com\/view_video)/i;
let tabMedia = {}, winId = null, lastPopupUrl = "", isAppRunning = false, autoPopup = true;
chrome.storage.local.get({ auto_popup: true }, (d) => { autoPopup = d.auto_popup; });
chrome.storage.onChanged.addListener((ch) => { if (ch.auto_popup) autoPopup = ch.auto_popup.newValue; });

function updateIcon(connected) {
  try {
    const c = new OffscreenCanvas(32, 32), ctx = c.getContext("2d");
    ctx.fillStyle = connected ? "#2ecc71" : "#e74c3c";
    ctx.beginPath(); ctx.arc(16, 16, 14, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = "#fff"; ctx.font = "bold 18px sans-serif";
    ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillText("↓", 16, 17);
    chrome.action.setIcon({ imageData: { 32: ctx.getImageData(0, 0, 32, 32) } });
  } catch (e) {}
}

function pingHost() {
  chrome.runtime.sendNativeMessage(HOST, { action: "ping" }, (res) => {
    isAppRunning = Boolean(!chrome.runtime.lastError && res && res.app_running === true);
    updateIcon(isAppRunning);
  });
}
setInterval(pingHost, 5000);
chrome.alarms.create("ping", { periodInMinutes: 0.5 });
chrome.alarms.onAlarm.addListener(pingHost);
chrome.tabs.onActivated.addListener(pingHost);
pingHost();

async function getLiveCookies(url) {
  try {
    const list = await chrome.cookies.getAll({ url });
    const hdr = list.map((c) => `${c.name}=${c.value}`).join("; ");
    const netscape = "# Netscape HTTP Cookie File\n" + list.map((c) =>
      `${c.domain}\t${c.domain.startsWith(".") ? "TRUE" : "FALSE"}\t${c.path}\t${c.secure ? "TRUE" : "FALSE"}\t${Math.floor(c.expirationDate || 0)}\t${c.name}\t${c.value}`
    ).join("\n");
    return { cookie_hdr: hdr, cookie_txt: netscape };
  } catch { return { cookie_hdr: "", cookie_txt: "" }; }
}

function openXdmWindow(pageUrl, tabId) {
  if (!isAppRunning || !autoPopup || !pageUrl || !pageUrl.startsWith("http") || pageUrl === lastPopupUrl) return;
  lastPopupUrl = pageUrl;
  const cap = tabMedia[tabId] || [];
  chrome.storage.local.set({ xdm_target: { url: pageUrl, m3u8_urls: cap.filter((x) => x.ext === "m3u8").map((x) => x.url), direct: cap.filter((x) => x.ext !== "m3u8") } }, () => {
    const u = chrome.runtime.getURL("xdm_float.html");
    if (winId) {
      chrome.windows.update(winId, { focused: true }, (w) => {
        if (chrome.runtime.lastError || !w) chrome.windows.create({ url: u, type: "popup", width: 350, height: 300 }, (nw) => (winId = nw?.id));
      });
    } else {
      chrome.windows.create({ url: u, type: "popup", width: 350, height: 300 }, (nw) => (winId = nw?.id));
    }
  });
}

chrome.windows.onRemoved.addListener((id) => { if (id === winId) winId = null; });

chrome.webRequest.onBeforeRequest.addListener((d) => {
  if (d.tabId > 0 && !IGNORE_RE.test(d.url) && MEDIA_RE.test(d.url)) {
    tabMedia[d.tabId] = tabMedia[d.tabId] || [];
    if (!tabMedia[d.tabId].some((x) => x.url === d.url)) {
      const ext = d.url.match(MEDIA_RE)[1].toLowerCase();
      tabMedia[d.tabId].push({ ext, url: d.url, label: `Direct [${ext}]`, filename: `video_${Date.now()}.mp4` });
      chrome.tabs.get(d.tabId, (t) => { if (t?.url) openXdmWindow(t.url, d.tabId); });
    }
  }
}, { urls: ["<all_urls>"] });

chrome.tabs.onUpdated.addListener((id, info, tab) => {
  if (info.url) { delete tabMedia[id]; lastPopupUrl = ""; }
  if (info.status === "complete" && tab?.url && VIDEO_PAGE_RE.test(tab.url)) openXdmWindow(tab.url, id);
});
chrome.tabs.onRemoved.addListener((id) => delete tabMedia[id]);

chrome.runtime.onMessage.addListener((msg, _s, sendResponse) => {
  if (msg.type === "probe_target" || msg.type === "get_videos") {
    const cap = msg.tabId ? (tabMedia[msg.tabId] || []) : [];
    const m3u8 = msg.m3u8_urls || cap.filter((x) => x.ext === "m3u8").map((x) => x.url);
    const direct = msg.direct || cap.filter((x) => x.ext !== "m3u8");
    getLiveCookies(msg.url).then((ck) => {
      chrome.runtime.sendNativeMessage(HOST, { action: "probe", url: msg.url, m3u8_urls: m3u8, ...ck }, (res) => {
        if (chrome.runtime.lastError || !res) return sendResponse({ error: "Native disconnected" });
        if (!res.app_running) return sendResponse({ app_running: false });
        sendResponse({ app_running: true, list: [...(res.formats || []), ...direct] });
      });
    });
    return true;
  }
  if (msg.type === "start_dl") {
    getLiveCookies(msg.referer || msg.item.url).then((ck) => {
      chrome.runtime.sendNativeMessage(HOST, { action: "download", referer: msg.referer || "", ...ck, ...msg.item }, (res) => sendResponse(res));
    });
    return true;
  }
});
