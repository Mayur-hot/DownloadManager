document.getElementById("closeBtn").onclick = () => window.close();

function loadTarget() {
  chrome.storage.local.get("xdm_target", ({ xdm_target }) => {
    const st = document.getElementById("st"), list = document.getElementById("list");
    if (!xdm_target || !xdm_target.url) { st.textContent = "Waiting for video stream..."; return; }
    st.textContent = "Scanning qualities...";
    list.innerHTML = "";
    chrome.runtime.sendMessage({ type: "probe_target", ...xdm_target }, (res) => {
      if (!res || res.error) { st.textContent = res?.error || "Disconnected"; return; }
      if (!res.app_running) { st.textContent = "Start DManager app first!"; return; }
      const items = res.list || [];
      st.textContent = items.length ? "Select quality to download:" : "No playable streams found.";
      items.forEach((it) => {
        const b = document.createElement("button");
        b.className = "fmt"; b.textContent = it.label;
        b.onclick = () => {
          chrome.runtime.sendMessage({ type: "start_dl", referer: xdm_target.url, item: it }, () => window.close());
        };
        list.appendChild(b);
      });
    });
  });
}

chrome.storage.onChanged.addListener((ch) => { if (ch.xdm_target) loadTarget(); });
loadTarget();
