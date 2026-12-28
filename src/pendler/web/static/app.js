"use strict";

/* Task 11: Mini App frontend.
 * - Все запросы относительные: fetch("api/" + path) — ни абсолютных путей, ни хоста.
 * - Каждый запрос с заголовком X-Telegram-Init-Data: Telegram.WebApp.initData.
 * - Хеш-роутинг: #main, #week, #settings + Telegram.WebApp.BackButton.
 * - Ошибки API — строкой на экране (#error-banner), никаких alert().
 * - «Сохранить» в настройках — через Telegram.WebApp.MainButton.
 */

const tg = window.Telegram && window.Telegram.WebApp;

// ---------- тема ----------
// Цвета только var(--tg-theme-*); вне Telegram выставляем фолбэки здесь.
function applyTheme() {
  const tp = tg && tg.themeParams;
  if (tp && Object.keys(tp).length) return; // внутри Telegram всё задает клиент
  const d = document.documentElement.style;
  const fallback = {
    "bg-color": "#17212b",
    "text-color": "#f5f5f5",
    "hint-color": "#8a9aa9",
    "link-color": "#6ab3f3",
    "accent-text-color": "#4bb34b",
    "button-color": "#4082bc",
    "button-text-color": "#ffffff",
    "secondary-bg-color": "#232e3c",
    "destructive-text-color": "#ec6363",
  };
  for (const name of Object.keys(fallback)) {
    d.setProperty("--tg-theme-" + name, fallback[name]);
  }
}

// ---------- API ----------
// Единая точка: относительный путь "api/" + ... и initData-заголовок.
async function api(path, options) {
  const opts = options || {};
  const headers = { "Content-Type": "application/json" };
  if (tg && tg.initData) headers["X-Telegram-Init-Data"] = tg.initData;
  const resp = await fetch("api/" + path, {
    method: opts.method || "GET",
    headers: headers,
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  });
  if (!resp.ok) {
    let message = "Ошибка запроса: HTTP " + resp.status;
    try {
      const data = await resp.json();
      message = data.detail || data.error || message;
    } catch (e) {
      /* тело не JSON — оставляем сообщение по статусу */
    }
    throw new Error(message);
  }
  return resp.status === 204 ? null : resp.json();
}

// ---------- баннер ошибок ----------
const banner = document.getElementById("error-banner");
let bannerTimer = null;

function showError(message) {
  banner.textContent = message;
  banner.classList.remove("hidden", "success");
  if (bannerTimer) clearTimeout(bannerTimer);
}

function showSuccess(message) {
  banner.textContent = message;
  banner.classList.remove("hidden");
  banner.classList.add("success");
  if (bannerTimer) clearTimeout(bannerTimer);
  bannerTimer = setTimeout(hideError, 2500);
}

function hideError() {
  banner.classList.add("hidden");
  banner.classList.remove("success");
  banner.textContent = "";
}

// ---------- роутинг ----------
let currentScreen = "main";
let navStack = [];

function screenFromHash() {
  const name = (location.hash || "").replace(/^#/, "");
  return ["main", "week", "settings"].includes(name) ? name : "main";
}

function showScreen(name) {
  for (const s of ["main", "week", "settings"]) {
    document.getElementById("screen-" + s).classList.toggle("hidden", s !== name);
  }
  if (tg) {
    if (name === "main") tg.BackButton.hide();
    else tg.BackButton.show();
    if (name === "settings") {
      tg.MainButton.setText("Сохранить");
      tg.MainButton.offClick(saveSettings);
      tg.MainButton.onClick(saveSettings);
      tg.MainButton.show();
      tg.MainButton.setParams({ is_visible: true });
    } else {
      tg.MainButton.hide();
    }
  }
}

function navigate(name) {
  if (name === currentScreen) return;
  navStack.push(currentScreen);
  currentScreen = name;
  const hash = "#" + name;
  if (location.hash !== hash) location.hash = hash; // hashchange проигнорирует дубль
  renderScreen();
}

function goBack() {
  if (navStack.length) {
    const prev = navStack.pop();
    currentScreen = prev;
    location.hash = "#" + prev;
    renderScreen();
  } else {
    navigate("main");
  }
}

function renderScreen() {
  hideError();
  showScreen(currentScreen);
  const loaders = {
    main: loadToday,
    week: loadWeek,
    settings: loadSettings,
  };
  loaders[currentScreen]().catch((e) => showError(e.message));
}

window.addEventListener("hashchange", () => {
  const name = screenFromHash();
  if (name === currentScreen) return;
  // Возврат по истории браузера: убираем шаг из стека
  if (navStack.length && navStack[navStack.length - 1] === name) navStack.pop();
  currentScreen = name;
  renderScreen();
});

if (tg) {
  tg.onEvent("backButtonClicked", goBack);
}
document.querySelectorAll(".back-button").forEach((b) => b.addEventListener("click", goBack));

// ---------- состояние ----------
let context = "office"; // офис | прогулка
let weekMonday = null; // "YYYY-MM-DD"
let weekData = null;
let settings = null;

// ---------- утилиты ----------
// Неделя, которую сейчас планируют: в выходные уже следующая (как planning_monday на сервере).
function planningMonday() {
  const d = new Date();
  d.setHours(12); // toISOString() даёт UTC: ночью сдвинул бы дату
  d.setDate(d.getDate() + 2);
  const shift = (d.getDay() + 6) % 7;
  d.setDate(d.getDate() - shift);
  return d.toISOString().slice(0, 10);
}

function dayNameRu(isoDate) {
  const names = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"];
  const d = new Date(isoDate + "T12:00:00");
  return names[(d.getDay() + 6) % 7];
}

// ---------- главный экран ----------
async function loadToday() {
  const data = await api("today?context=" + encodeURIComponent(context));
  document.getElementById("main-title").textContent =
    context === "office" ? "Сегодня — в офис" : "Сегодня — прогулка";

  const weather = data.weather || {};
  document.getElementById("weather").innerHTML = weatherCard("В офис", weather.office) +
    weatherCard("Домой", weather.home);

  document.getElementById("outfit").textContent = data.outfit || "";
  showLine("termine", data.termine.length && "Сегодня: " + data.termine.join(", "));
  showLine("routes", data.routes.join("\n"));
}

function showLine(id, text) {
  const box = document.getElementById(id);
  box.textContent = text || "";
  box.classList.toggle("hidden", !text);
}

function weatherCard(title, w) {
  if (!w) return "";
  const temp = w.temp_c !== undefined ? w.temp_c : (w.temp !== undefined ? w.temp : "?");
  return (
    '<div class="weather-card"><div>' + title + '</div><div class="temp">' + temp + "°C</div>" +
    "<div>" + (w.description || "") + "</div>" +
    (w.precip_mm > 0 || w.rain_prob > 0 ? "<div>осадки " + (w.rain_prob || w.precip_mm) + "%</div>" : "") +
    "</div>"
  );
}

document.getElementById("context-toggle").addEventListener("click", (e) => {
  const btn = e.target.closest("[data-context]");
  if (!btn) return;
  context = btn.dataset.context;
  for (const b of document.querySelectorAll("#context-toggle .toggle-btn")) {
    b.classList.toggle("active", b === btn);
  }
  loadToday().catch((err) => showError(err.message));
});

document.getElementById("btn-settings").addEventListener("click", () => navigate("settings"));

document.getElementById("btn-week").addEventListener("click", () => navigate("week"));

// ---------- неделя ----------
async function loadWeek() {
  if (!weekMonday) weekMonday = planningMonday();
  weekData = await api("week?monday=" + weekMonday);
  if (settings === null) {
    try {
      settings = await api("settings");
    } catch (e) {
      settings = {};
    }
  }
  document.getElementById("week-summary-time").textContent =
    settings.summary_time ? "сводка в " + settings.summary_time : "";
  renderWeek();
}

function renderWeek() {
  const box = document.getElementById("week-days");
  box.innerHTML = "";
  const days = (weekData && weekData.days) || [];
  for (const day of days) {
    const kind = day.office === false || day.office === "home" ? "home" : "office";
    const row = document.createElement("div");
    row.className = "week-day";
    row.innerHTML =
      '<span class="day-name">' + dayNameRu(day.date) + "</span>" +
      '<button class="day-kind ' + kind + '" data-date="' + day.date + '">' +
      (kind === "office" ? "офис" : "дома") + "</button>";
    box.appendChild(row);
  }
}

document.getElementById("week-days").addEventListener("click", async (e) => {
  const kindBtn = e.target.closest(".day-kind");
  try {
    if (kindBtn) {
      const day = findDay(kindBtn.dataset.date);
      const newKind = day && (day.office === false || day.office === "home") ? "office" : "home";
      await api("day/" + kindBtn.dataset.date, {
        method: "PUT",
        body: { office: newKind },
      });
      if (day) day.office = newKind;
      renderWeek();
    }
  } catch (err) {
    showError(err.message);
  }
});

function findDay(date) {
  return ((weekData && weekData.days) || []).find((d) => d.date === date);
}

document.getElementById("btn-copy-previous").addEventListener("click", async () => {
  try {
    await api("week/copy-previous", { method: "POST", body: { monday: weekMonday } });
    await loadWeek();
    showSuccess("Прошлая неделя скопирована");
  } catch (err) {
    showError(err.message);
  }
});

// ---------- настройки ----------
async function loadSettings() {
  settings = await api("settings");
  document.getElementById("set-summary-time").value = settings.summary_time || "";
  document.getElementById("set-sunday-time").value = settings.sunday_ask_time || "";
  document.getElementById("set-evening-time").value = settings.evening_time || "";
  document.getElementById("set-termin-lead").value = settings.termin_lead_min;
  document.getElementById("set-out-time").value = settings.default_out_time || "";
  document.getElementById("set-home-time").value = settings.default_home_time || "";
  document.getElementById("set-delay-threshold").value = settings.delay_threshold_min;
}

async function saveSettings() {
  try {
    const body = {
      summary_time: document.getElementById("set-summary-time").value || null,
      sunday_ask_time: document.getElementById("set-sunday-time").value || null,
      evening_time: document.getElementById("set-evening-time").value || null,
      termin_lead_min: document.getElementById("set-termin-lead").value,
      default_out_time: document.getElementById("set-out-time").value || null,
      default_home_time: document.getElementById("set-home-time").value || null,
      delay_threshold_min: document.getElementById("set-delay-threshold").value,
    };
    settings = await api("settings", { method: "PUT", body: body });
    showSuccess("Настройки сохранены");
  } catch (err) {
    showError(err.message);
  }
}

// ---------- старт ----------
function init() {
  applyTheme();
  if (tg) {
    tg.ready();
    tg.expand();
  }
  const first = document.querySelector('#context-toggle [data-context="office"]');
  if (first) first.classList.add("active");
  currentScreen = screenFromHash();
  renderScreen();
}

init();