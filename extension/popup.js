const chk = document.getElementById("autoPopChk");
chrome.storage.local.get({ auto_popup: true }, (d) => { chk.checked = d.auto_popup; });
chk.onchange = () => chrome.storage.local.set({ auto_popup: chk.checked });

chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
  const tab = tabs[0];
  const status = document.getElementById("status");
  const list = document.getElementById("list");
  let done = false;

  const timer = setTimeout(() => {
    if (!done) {
      status.style.color = "#ffd166";
      status.textContent = "Scan timed out. Reload extension or try refreshing the page.";
    }
  }, 12000);

  chrome.runtime.sendMessage({ type: "get_videos", tabId: tab.id, url: tab.url }, (res) => {
    done = true;
    clearTimeout(timer);
    if (chrome.runtime.lastError || !res || res.error) {
      status.style.color = "#ff6b6b";
      status.textContent = (res && res.error) || chrome.runtime.lastError?.message || "Extension error.";
      return;
    }
    if (res.app_running === false) {
      status.style.color = "#ffd166";
      status.innerHTML = "<b>DManager is not running!</b><br>Start it first: <code>dmanager</code>";
      return;
    }
    const items = res.list || [];
    status.textContent = items.length ? "Click a format to download:" : "No videos found on this tab.";
    items.forEach((item) => {
      const btn = document.createElement("button");
      btn.textContent = item.label;
      btn.onclick = () => chrome.runtime.sendMessage({ type: "start_dl", referer: tab.url, item }, () => window.close());
      list.appendChild(btn);
    });
  });
});
