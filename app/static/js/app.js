// Theme Switcher: dark | light | paper (Reading mode)
window.setTheme = function (theme) {
  if (theme !== "dark" && theme !== "light" && theme !== "paper") theme = "dark";
  document.documentElement.setAttribute("data-theme", theme);
  localStorage.setItem("pagepulse_theme", theme);

  const metaTheme = document.getElementById("meta-theme-color");
  if (metaTheme) {
    const colors = { dark: "#0f172a", light: "#f8fafc", paper: "#f4ecd8" };
    metaTheme.setAttribute("content", colors[theme]);
  }

  document.querySelectorAll(".theme-btn").forEach((btn) => {
    btn.classList.toggle("active-theme", btn.dataset.setTheme === theme);
  });
};

document.addEventListener("DOMContentLoaded", () => {
  const saved = localStorage.getItem("pagepulse_theme") || "dark";
  window.setTheme(saved);
});

// Register PWA Service Worker
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch((err) => {
      console.warn("SW registration failed:", err);
    });
  });
}

// PWA Install Prompt
let deferredInstallPrompt = null;
window.addEventListener("beforeinstallprompt", (e) => {
  e.preventDefault();
  deferredInstallPrompt = e;
  const installBtn = document.getElementById("pwa-install-btn");
  if (installBtn) installBtn.classList.remove("hidden");
});

window.installPWA = async function () {
  if (!deferredInstallPrompt) return;
  deferredInstallPrompt.prompt();
  await deferredInstallPrompt.userChoice;
  deferredInstallPrompt = null;
  const installBtn = document.getElementById("pwa-install-btn");
  if (installBtn) installBtn.classList.add("hidden");
};

// Open Library Book Search
window.searchOpenLibrary = async function () {
  const input = document.getElementById("ol-search-input");
  const container = document.getElementById("ol-search-results");
  if (!input || !container) return;

  const q = input.value.trim();
  if (q.length < 2) {
    container.innerHTML = '<p class="text-xs text-slate-400">Type at least 2 characters...</p>';
    return;
  }

  container.innerHTML = '<p class="text-xs text-indigo-400">Searching Open Library...</p>';
  try {
    const res = await fetch("/api/books/search?q=" + encodeURIComponent(q));
    const data = await res.json();
    if (!data.results || data.results.length === 0) {
      container.innerHTML = '<p class="text-xs text-slate-400">No books found. You can enter details manually below.</p>';
      return;
    }

    container.innerHTML = "";
    data.results.forEach((book) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "w-full flex items-center gap-3 p-2 rounded-lg bg-slate-800/80 hover:bg-slate-700 text-left transition";
      btn.innerHTML = `
        ${book.cover_url
          ? `<img src="${book.cover_url}" alt="" class="w-9 h-12 object-cover rounded shadow shrink-0">`
          : `<div class="w-9 h-12 rounded book-cover-fallback flex items-center justify-center text-xs font-bold shrink-0">📖</div>`
        }
        <div class="min-w-0">
          <div class="text-sm font-medium text-white truncate">${book.title}</div>
          <div class="text-xs text-slate-400 truncate">${book.author} · ${book.total_pages} pages</div>
        </div>
      `;
      btn.addEventListener("click", () => {
        document.getElementById("add-title").value = book.title;
        document.getElementById("add-author").value = book.author;
        document.getElementById("add-total-pages").value = book.total_pages;
        document.getElementById("add-cover-url").value = book.cover_url;
        container.innerHTML = '<p class="text-xs text-emerald-400">✓ Filled book details below!</p>';
      });
      container.appendChild(btn);
    });
  } catch (err) {
    container.innerHTML = '<p class="text-xs text-rose-400">Search unavailable offline. Enter details manually below.</p>';
  }
};

// Web Push & Browser Notification Helper
function urlBase64ToUint8Array(base64String) {
  const padding = "=".repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, "+").replace(/_/g, "/");
  const rawData = window.atob(base64);
  const outputArray = new Uint8Array(rawData.length);
  for (let i = 0; i < rawData.length; ++i) {
    outputArray[i] = rawData.charCodeAt(i);
  }
  return outputArray;
}

window.enableNotifications = async function (vapidPublicKey) {
  const statusEl = document.getElementById("push-status");
  if (!("Notification" in window)) {
    if (statusEl) statusEl.textContent = "Notifications are not supported in this browser.";
    return;
  }

  const permission = await Notification.requestPermission();
  if (permission !== "granted") {
    if (statusEl) statusEl.textContent = "Permission denied. Please allow notifications in browser settings.";
    return;
  }

  // Send immediate test notification
  new Notification("PagePulse Reminders Active!", {
    body: "You're all set to receive reading reminders on this device.",
    icon: "/static/icons/icon.svg"
  });

  if (vapidPublicKey && "serviceWorker" in navigator && "PushManager" in window) {
    try {
      const reg = await navigator.serviceWorker.ready;
      const sub = await reg.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: urlBase64ToUint8Array(vapidPublicKey)
      });
      const subJson = sub.toJSON();
      await fetch("/api/push/subscribe", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          endpoint: subJson.endpoint,
          keys: subJson.keys,
          device_label: navigator.userAgent.slice(0, 80)
        })
      });
      if (statusEl) statusEl.textContent = "✓ Background Push Notifications enabled for this device!";
    } catch (err) {
      if (statusEl) statusEl.textContent = "Local alerts enabled (Web Push setup failed: " + err.message + ").";
    }
  } else {
    if (statusEl) statusEl.textContent = "✓ Browser alerts enabled! Add VAPID keys in Vercel to enable background push when closed.";
  }
};

// Lightweight in-app reminder check when tab is open
(function scheduleLocalReminderCheck() {
  const cfg = window.PAGEPULSE_REMINDER;
  if (!cfg || !cfg.enabled || !cfg.time) return;

  setInterval(() => {
    if (!("Notification" in window) || Notification.permission !== "granted") return;
    const now = new Date();
    const hh = String(now.getHours()).padStart(2, "0");
    const mm = String(now.getMinutes()).padStart(2, "0");
    const key = "pagepulse_reminded_" + now.toISOString().slice(0, 10);
    if (`${hh}:${mm}` === cfg.time && !localStorage.getItem(key)) {
      localStorage.setItem(key, "1");
      new Notification("Time to Read! 📚", {
        body: "Open PagePulse and log today's reading session to protect your streak.",
        icon: "/static/icons/icon.svg"
      });
    }
  }, 30000);
})();
