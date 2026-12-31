/* JARVIS AI — SmartRoom AI Frontend Controller (Phase 12) */

const stateStore = {
  latest: null,
  latestSeq: 0,
  rulesLoaded: false,
  chartPoints: [],
  token: localStorage.getItem("nova_access_token") || "",
  micMuted: false,
  ttsEnabled: true,
  onlineTtsOptIn: true,
  privacyMode: false,
  privateChat: false,
  voiceGender: "male",
  speechSpeed: 1.0,
  micSensitivity: 1.0,
  volume: 0.9,
  audioUnlocked: false,
  continuousListening: false,
  sessionActive: false,
  sessionUntil: 0,
  followupUntil: 0,
  pendingLaptop: null,
  voiceState: "ready", // ready | listening | thinking | working | speaking | sleeping | emergency | error
  ttsSpeaking: false,
  ttsCooldownUntil: 0,
  activeAudio: null,
  activeRec: null,
  voiceAbortController: null,
  voiceRequestSeq: 0,
  lastChartUpdateTs: null,
  lastKpiTemp: null,
  lastKpiHum: null,
  lastKpiGas: null,
  waveCtx: null,
  waveAnalyser: null,
  waveStream: null,
  waveData: null,
  waveRaf: null,
};

const SECTION_TITLES = {
  overview: "Home",
  controls: "Room Controls",
  environment: "Environment",
  voice: "JARVIS",
  more: "More",
};

const IST_TIME_FMT = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata",
  dateStyle: "medium",
  timeStyle: "medium",
});

const IST_SHORT_FMT = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});

function formatIST(isoStr) {
  if (!isoStr) return "--";
  const d = new Date(isoStr);
  return Number.isNaN(d.getTime()) ? "--" : IST_TIME_FMT.format(d);
}

function updateISTClock() {
  const el = document.getElementById("ist-clock");
  if (el) el.textContent = IST_TIME_FMT.format(new Date());
}
setInterval(updateISTClock, 1000);
updateISTClock();

function authHeaders(isJson = true) {
  const h = {};
  if (isJson) h["Content-Type"] = "application/json";
  if (stateStore.token) h["Authorization"] = `Bearer ${stateStore.token}`;
  return h;
}

async function apiFetch(url, options = {}) {
  const isForm = options.body instanceof FormData;
  const res = await fetch(url, {
    ...options,
    headers: { ...authHeaders(!isForm), ...(options.headers || {}) },
    credentials: "include",
  });
  if (res.status === 401) {
    const authBtn = document.getElementById("auth-btn");
    if (authBtn) {
      authBtn.textContent = "Unlock Controls";
      authBtn.className = "btn btn-primary";
    }
    const errEl = document.getElementById("login-error");
    if (errEl) {
      errEl.textContent = "Authentication required or session expired. Sign in to unlock controls.";
      errEl.classList.remove("hidden");
    }
    openAuthModal();
    throw new Error("Authentication required — click Unlock Controls to sign in.");
  }
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "Request failed");
  }
  return res.json();
}

async function syncAuthStatus() {
  try {
    const res = await fetch("/api/auth/status", { headers: authHeaders(false), credentials: "include" });
    if (!res.ok) return;
    const data = await res.json();
    const authBtn = document.getElementById("auth-btn");
    if (!authBtn) return;
    if (data.authenticated) {
      authBtn.textContent = "Controls Unlocked";
      authBtn.className = "btn btn-glass";
    } else {
      authBtn.textContent = "Unlock Controls";
      authBtn.className = "btn btn-primary";
    }
  } catch {}
}

function selectMorePane(subKey) {
  const pane = ["history", "rules", "alerts", "wiring", "advanced"].includes(subKey) ? subKey : "history";
  document.querySelectorAll(".more-tab").forEach((b) => b.classList.toggle("active", b.dataset.more === pane));
  document.querySelectorAll(".more-pane").forEach((p) => p.classList.toggle("active", p.id === `more-${pane}`));
  if (pane === "history") loadHistory();
  if (pane === "alerts") { loadAlerts(); loadEvents(); }
  if (pane === "rules") loadRules();
  if (pane === "advanced") loadAIStatusBadge();
}

function navigateToSection(sec) {
  let targetSec = sec;
  let moreSub = null;
  if (targetSec === "diagnostics" || targetSec === "settings") {
    targetSec = "more";
    moreSub = "advanced";
  } else if (["rules", "history", "alerts", "wiring", "advanced"].includes(targetSec)) {
    moreSub = targetSec;
    targetSec = "more";
  } else if (targetSec === "circuit") {
    targetSec = "more";
    moreSub = "wiring";
  } else if (targetSec === "assistant") {
    targetSec = "voice";
  }
  if (!SECTION_TITLES[targetSec]) targetSec = "overview";

  document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.section === targetSec));
  document.querySelectorAll(".panel").forEach((p) => p.classList.toggle("active", p.id === `sec-${targetSec}`));
  document.getElementById("page-title").textContent = SECTION_TITLES[targetSec] || "JARVIS AI";

  if (targetSec === "more") selectMorePane(moreSub || "history");
  if (targetSec === "voice") { loadVoiceHistory(); loadMemories(); loadAIStatusBadge(); }
}

/* Navigation */
document.querySelectorAll(".nav-btn").forEach((btn) => {
  btn.addEventListener("click", () => navigateToSection(btn.dataset.section));
});
document.querySelectorAll(".more-tab").forEach((btn) => {
  btn.addEventListener("click", () => selectMorePane(btn.dataset.more));
});

/* Theme Toggle */
document.getElementById("theme-toggle").addEventListener("click", () => {
  const html = document.documentElement;
  const next = html.getAttribute("data-theme") === "dark" ? "light" : "dark";
  html.setAttribute("data-theme", next);
  localStorage.setItem("nova_theme", next);
});
const savedTheme = localStorage.getItem("nova_theme");
if (savedTheme) document.documentElement.setAttribute("data-theme", savedTheme);

/* Auth Modal */
function openAuthModal() {
  document.getElementById("auth-modal").classList.remove("hidden");
}
function closeAuthModal() {
  document.getElementById("auth-modal").classList.add("hidden");
  document.getElementById("login-error").classList.add("hidden");
}
document.getElementById("auth-btn").addEventListener("click", openAuthModal);
document.getElementById("login-cancel").addEventListener("click", closeAuthModal);

document.getElementById("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const username = document.getElementById("login-user").value.trim();
  const password = document.getElementById("login-pass").value;
  try {
    const data = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
      credentials: "include",
    }).then(async (r) => {
      if (!r.ok) throw new Error((await r.json()).detail || "Login failed");
      return r.json();
    });
    stateStore.token = data.access_token;
    localStorage.setItem("nova_access_token", data.access_token);
    const ab = document.getElementById("auth-btn");
    if (ab) {
      ab.textContent = "Controls Unlocked";
      ab.className = "btn btn-glass";
    }
    closeAuthModal();
    loadAIStatusBadge();
  } catch (err) {
    const errEl = document.getElementById("login-error");
    errEl.textContent = err.message;
    errEl.classList.remove("hidden");
  }
});

function setSvgGauge(arcId, value, minVal, maxVal) {
  const arc = document.getElementById(arcId);
  if (!arc) return;
  const maxLen = 144.5;
  if (value == null || Number.isNaN(Number(value))) {
    arc.style.strokeDashoffset = `${maxLen}`;
    return;
  }
  const pct = Math.max(0, Math.min(1, (Number(value) - minVal) / (maxVal - minVal)));
  arc.style.strokeDashoffset = `${(maxLen * (1 - pct)).toFixed(1)}`;
}

function pulseElementIfChanged(el, prevVal, nextVal) {
  if (!el || prevVal === nextVal) return nextVal;
  el.classList.remove("kpi-pulse");
  void el.offsetWidth;
  el.classList.add("kpi-pulse");
  return nextVal;
}

/* Reusable 7-Blade Metallic Cooling Fan SVG Component & Smooth Rotor Physics */
const FAN_BLADE_ANGLES = [0, 51.43, 102.86, 154.29, 205.71, 257.14, 308.57];

function buildCoolingFanSvgHtml(uidPrefix) {
  const blades = FAN_BLADE_ANGLES.map(
    (deg) => `<path d="M 100 100 C 89 80 81 56 91 34 C 99 24 116 28 122 44 C 127 60 118 82 104 98 Z" fill="url(#${uidPrefix}-blade)" stroke="rgba(148,163,184,0.32)" stroke-width="0.9" transform="rotate(${deg} 100 100)" />`
  ).join("");
  return `
    <svg class="fan-svg" viewBox="0 0 200 200" aria-hidden="true">
      <defs>
        <radialGradient id="${uidPrefix}-shell" cx="50%" cy="45%" r="55%">
          <stop offset="0%" stop-color="#1e293b"/>
          <stop offset="72%" stop-color="#0f172a"/>
          <stop offset="100%" stop-color="#020617"/>
        </radialGradient>
        <linearGradient id="${uidPrefix}-blade" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stop-color="#cbd5e1"/>
          <stop offset="55%" stop-color="#64748b"/>
          <stop offset="100%" stop-color="#334155"/>
        </linearGradient>
        <radialGradient id="${uidPrefix}-hub" cx="35%" cy="35%" r="65%">
          <stop offset="0%" stop-color="#e2e8f0"/>
          <stop offset="55%" stop-color="#475569"/>
          <stop offset="100%" stop-color="#0f172a"/>
        </radialGradient>
      </defs>
      <circle cx="100" cy="100" r="94" fill="url(#${uidPrefix}-shell)" stroke="#334155" stroke-width="3.5"/>
      <circle class="fan-housing-glow" cx="100" cy="100" r="89" fill="none" stroke="#22d3ee" stroke-width="2.4" stroke-opacity="0.82"/>
      <circle cx="100" cy="100" r="84" fill="none" stroke="rgba(148,163,184,0.22)" stroke-width="1.5" stroke-dasharray="6 4"/>
      <g class="fan-rotor" data-rotor="true" transform="rotate(0 100 100)">
        ${blades}
        <circle cx="100" cy="100" r="21" fill="url(#${uidPrefix}-hub)" stroke="#94a3b8" stroke-width="2"/>
        <circle cx="100" cy="100" r="7" fill="#0f172a" stroke="#38bdf8" stroke-width="1.5" stroke-opacity="0.6"/>
      </g>
      <circle cx="100" cy="100" r="92" fill="none" stroke="rgba(255,255,255,0.08)" stroke-width="1"/>
    </svg>
    <span class="fan-state-badge hidden" data-fan-badge="true" aria-hidden="true">🔒</span>
  `;
}

document.querySelectorAll("[data-fan-component]").forEach((wrap) => {
  const key = wrap.dataset.fanComponent || "fan";
  wrap.innerHTML = buildCoolingFanSvgHtml(`fan-${key}`);
});

const fanAnimator = {
  targetOn: false,
  speed: 0, // deg per ms (0 -> 0.42 deg/ms = ~70 rpm smooth visible motion)
  angle: 0,
  lastTs: 0,
  rafId: null,
};

function stepFanAnimation(ts) {
  if (document.hidden) {
    fanAnimator.lastTs = 0;
    fanAnimator.rafId = null;
    return;
  }
  const dt = fanAnimator.lastTs ? Math.min(64, Math.max(1, ts - fanAnimator.lastTs)) : 16;
  fanAnimator.lastTs = ts;

  const reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reduced) {
    fanAnimator.speed = 0;
    fanAnimator.rafId = null;
    return;
  }

  const maxSpeed = 0.44;
  if (fanAnimator.targetOn) {
    // ~800ms smooth acceleration ramp
    fanAnimator.speed = Math.min(maxSpeed, fanAnimator.speed + (maxSpeed / 800) * dt);
  } else {
    // ~1200ms smooth coast-down deceleration
    fanAnimator.speed = Math.max(0, fanAnimator.speed - (maxSpeed / 1200) * dt);
  }

  if (fanAnimator.targetOn || fanAnimator.speed > 0.0005) {
    fanAnimator.angle = (fanAnimator.angle + fanAnimator.speed * dt) % 360;
    document.querySelectorAll("[data-fan-component] [data-rotor]").forEach((g) => {
      g.setAttribute("transform", `rotate(${fanAnimator.angle.toFixed(2)} 100 100)`);
    });
    fanAnimator.rafId = requestAnimationFrame(stepFanAnimation);
  } else {
    fanAnimator.speed = 0;
    fanAnimator.lastTs = 0;
    fanAnimator.rafId = null;
  }
}

function setFanVisualState({ spinning, offline, locked }) {
  fanAnimator.targetOn = Boolean(spinning);
  document.querySelectorAll("[data-fan-component]").forEach((wrap) => {
    wrap.classList.toggle("is-on", Boolean(spinning));
    wrap.classList.toggle("is-disconnected", Boolean(offline));
    wrap.classList.toggle("is-locked", Boolean(!offline && locked));
    const badge = wrap.querySelector("[data-fan-badge]");
    if (badge) {
      if (offline) {
        badge.textContent = "OFF";
        badge.className = "fan-state-badge is-offline";
      } else if (locked) {
        badge.textContent = "LOCK";
        badge.className = "fan-state-badge";
      } else {
        badge.className = "fan-state-badge hidden";
      }
    }
  });
  if ((spinning || fanAnimator.speed > 0) && !fanAnimator.rafId && !document.hidden) {
    fanAnimator.lastTs = 0;
    fanAnimator.rafId = requestAnimationFrame(stepFanAnimation);
  }
}

// Single shared Phase 30 display-only Fan state mapper (keeps backend/UNO polarity & handlers untouched)
function getFanDisplayState(s) {
  const isLocked = !s.is_simulated && s.actuator_locked !== false;
  const offline = !s.is_simulated && !s.uno_connected;
  const unavailable = offline || isLocked;
  const hasRaw = s.is_simulated ? (s.fan_on !== undefined && s.fan_on !== null) : (s.relay_commanded !== undefined && s.relay_commanded !== null);
  const rawCmdOn = s.is_simulated ? Boolean(s.fan_on) : Boolean(s.relay_commanded);
  // Display-only inversion: controller OFF -> Displayed ON, controller ON -> Displayed OFF; OFFLINE/LOCKED/UNKNOWN unchanged.
  const displayedOn = (unavailable || !hasRaw) ? false : !rawCmdOn;
  const isAuto = s.fan_auto !== undefined ? Boolean(s.fan_auto) : Boolean(s.auto_mode);
  const statusLabel = offline ? "OFFLINE" : isLocked ? "LOCKED" : !hasRaw ? "UNKNOWN" : displayedOn ? "ON" : "OFF";
  return {
    offline,
    isLocked,
    unavailable,
    rawCmdOn,
    displayedOn,
    isAuto,
    statusLabel,
    modeLabel: isAuto ? "Automatic" : "Manual",
    disabledReason: offline
      ? "Controller disconnected (Relay UNO USB offline)"
      : isLocked
        ? "Safety lock active — unlock after wiring verification"
        : "",
  };
}

function syncStateButtons(s) {
  const isLightAuto = s.light_auto !== undefined ? Boolean(s.light_auto) : Boolean(s.auto_mode);
  const fanDisp = getFanDisplayState(s);
  const lightDisabled = !s.is_simulated && !s.esp32_connected;
  const lightIsOn = Boolean(s.light_on);

  document.querySelectorAll("[data-state-role]").forEach((btn) => {
    const role = btn.dataset.stateRole;
    btn.classList.remove("is-on", "is-off", "is-auto", "is-manual", "is-silenced", "is-test", "is-pending");
    switch (role) {
      case "light-on":
        btn.disabled = lightDisabled;
        if (!lightDisabled && lightIsOn) btn.classList.add("is-on");
        break;
      case "light-off":
        btn.disabled = lightDisabled;
        if (!lightDisabled && !lightIsOn) btn.classList.add("is-off");
        break;
      case "light-auto":
        btn.disabled = lightDisabled;
        if (!lightDisabled && isLightAuto) btn.classList.add("is-auto");
        break;
      case "fan-display-on":
        btn.disabled = fanDisp.unavailable;
        btn.textContent = "Turn ON";
        btn.setAttribute("aria-label", "Turn ON cooling fan");
        if (!fanDisp.unavailable && fanDisp.displayedOn) btn.classList.add("is-on");
        break;
      case "fan-display-off":
        btn.disabled = fanDisp.unavailable;
        btn.textContent = "Turn OFF";
        btn.setAttribute("aria-label", "Turn OFF cooling fan");
        if (!fanDisp.unavailable && !fanDisp.displayedOn) btn.classList.add("is-off");
        break;
      case "fan-auto":
        btn.disabled = fanDisp.unavailable;
        if (!fanDisp.unavailable && fanDisp.isAuto) btn.classList.add("is-auto");
        break;
      default:
        break;
    }
  });

  // Sync OLED buttons
  const oledOffline = !s.is_simulated && !s.esp32_connected;
  const oledOn = Boolean(s.oled_on);
  const oledAuto = s.oled_auto !== false;
  const oledPage = Number(s.oled_page || 0);
  document.querySelectorAll("[data-oled-act]").forEach((btn) => {
    const act = btn.dataset.oledAct;
    btn.classList.remove("is-on", "is-off", "is-auto", "is-pending");
    btn.disabled = oledOffline;
    if (!oledOffline) {
      if (act === "on" && oledOn) btn.classList.add("is-on");
      if (act === "off" && !oledOn) btn.classList.add("is-off");
      if (act === "auto" && oledAuto) btn.classList.add("is-auto");
    }
  });
  document.querySelectorAll("[data-oled-page]").forEach((btn) => {
    const p = Number(btn.dataset.oledPage);
    btn.classList.remove("is-manual", "is-pending");
    btn.disabled = oledOffline;
    if (!oledOffline && !oledAuto && p === oledPage) btn.classList.add("is-manual");
  });

  // Sync Buzzer buttons
  const buzOff = !s.is_simulated && !s.esp32_connected;
  const buzOn = Boolean(s.buzzer_on);
  const buzAuto = s.buzzer_auto !== false;
  const buzSilenced = Boolean(s.buzzer_silenced);
  const buzMode = String(s.buzzer_mode || "OFF").toUpperCase();
  document.querySelectorAll("[data-buzzer-act]").forEach((btn) => {
    const act = btn.dataset.buzzerAct;
    btn.classList.remove("is-on", "is-off", "is-auto", "is-silenced", "is-test", "is-pending");
    btn.disabled = buzOff && !["off", "silence"].includes(act);
    if (act === "on" && buzOn && buzMode === "ON") btn.classList.add("is-on");
    if (act === "off" && !buzOn && !buzSilenced && !buzAuto) btn.classList.add("is-off");
    if (act === "auto" && buzAuto) btn.classList.add("is-auto");
    if (act === "silence" && buzSilenced) btn.classList.add("is-silenced");
    if (["beep1", "beep3", "beep4"].includes(act) && buzMode === act.toUpperCase()) btn.classList.add("is-test");
  });
}

/* Render Hardware/Simulation State */
function renderState(s, forceUpdate = false) {
  if (!s) return;
  if (!forceUpdate && s.state_seq != null && s.state_seq < stateStore.latestSeq) {
    return; // Ignore older WebSocket snapshot that arrived after a newer confirmed command
  }
  if (s.state_seq != null) stateStore.latestSeq = Math.max(stateStore.latestSeq, Number(s.state_seq));
  stateStore.latest = s;

  const banner = document.getElementById("mode-banner");
  const bannerText = document.getElementById("mode-banner-text");
  const espPill = document.getElementById("esp32-pill");
  const unoPill = document.getElementById("uno-pill");
  const ovEspBadge = document.getElementById("overview-esp32-badge");
  const ovUnoBadge = document.getElementById("overview-uno-badge");

  banner.classList.remove("simulation", "hardware-ok", "hardware-err");
  if (s.is_simulated) {
    banner.classList.add("simulation");
    bannerText.textContent =
      "SIMULATION MODE ACTIVE — Displayed sensor readings and fan/light states are simulated.";
    espPill.textContent = "ESP32: Simulation Sandbox";
    espPill.className = "pill pill-warn";
    unoPill.textContent = "Relay UNO: Simulation Sandbox";
    unoPill.className = "pill pill-warn";
    ovEspBadge.textContent = "SIMULATED";
    ovEspBadge.className = "pill pill-warn";
    ovUnoBadge.textContent = "SIMULATED";
    ovUnoBadge.className = "pill pill-warn";
  } else {
    if (s.esp32_connected) {
      banner.classList.add("hardware-ok");
      bannerText.textContent = `HARDWARE MODE ACTIVE — Live ESP32 telemetry on ${s.esp32_port || "serial"} (Relay DRY TEST).`;
      espPill.textContent = `ESP32 (${s.esp32_port || "Serial"}): Connected`;
      espPill.className = "pill pill-ok";
      ovEspBadge.textContent = `ONLINE (${s.esp32_port || "USB"})`;
      ovEspBadge.className = "pill pill-ok";
    } else {
      banner.classList.add("hardware-err");
      bannerText.textContent =
        s.hardware_error || "HARDWARE MODE — ESP32 disconnected (no silent simulation fallback).";
      espPill.textContent = "ESP32: Disconnected";
      espPill.className = "pill pill-err";
      ovEspBadge.textContent = "DISCONNECTED";
      ovEspBadge.className = "pill pill-err";
    }

    if (s.uno_connected) {
      unoPill.textContent = `Relay UNO (${s.uno_port || "Serial"} DRY TEST): Connected`;
      unoPill.className = "pill pill-ok";
      ovUnoBadge.textContent = `ONLINE (${s.uno_port || "USB"})`;
      ovUnoBadge.className = "pill pill-ok";
    } else {
      const reasonShort = s.relay_reason && s.relay_reason !== "UNO_OFFLINE" ? ` (${s.relay_reason})` : "";
      unoPill.textContent = `Relay Controller: OFFLINE${reasonShort}`;
      unoPill.className = "pill pill-err";
      ovUnoBadge.textContent = "OFFLINE";
      ovUnoBadge.className = "pill pill-err";
    }
  }

  if (s.ignored_ports && s.ignored_ports.length) {
    const names = s.ignored_ports.map((p) =>
      typeof p === "string" ? p : `${p.device} (5V Power Only — Ignored)`
    );
    const ignEl = document.getElementById("ignored-ports-meta");
    if (ignEl) ignEl.textContent = `Ignored 5V Power Port(s): ${names.join(", ")}`;
  }

  document.getElementById("btn-mode-sim").classList.toggle("active", s.mode === "simulation");
  document.getElementById("btn-mode-hw").classList.toggle("active", s.mode === "hardware");
  document.getElementById("sim-tools-card").classList.toggle("hidden", s.mode !== "simulation");

  const tempStr = s.temperature_c != null ? `${s.temperature_c.toFixed(1)} °C` : "-- °C";
  const humStr = s.humidity_pct != null ? `${s.humidity_pct.toFixed(1)} %` : "-- %";
  const gasStr = s.gas_relative_pct != null ? `${s.gas_relative_pct.toFixed(1)} %` : "-- %";

  const kpiTempEl = document.getElementById("kpi-temp");
  const kpiHumEl = document.getElementById("kpi-hum");
  const kpiGasEl = document.getElementById("kpi-gas");
  if (kpiTempEl.textContent !== tempStr) {
    kpiTempEl.textContent = tempStr;
    stateStore.lastKpiTemp = pulseElementIfChanged(kpiTempEl, stateStore.lastKpiTemp, tempStr);
  }
  if (kpiHumEl.textContent !== humStr) {
    kpiHumEl.textContent = humStr;
    stateStore.lastKpiHum = pulseElementIfChanged(kpiHumEl, stateStore.lastKpiHum, humStr);
  }
  if (kpiGasEl.textContent !== gasStr) {
    kpiGasEl.textContent = gasStr;
    stateStore.lastKpiGas = pulseElementIfChanged(kpiGasEl, stateStore.lastKpiGas, gasStr);
  }
  setSvgGauge("gauge-temp-arc", s.temperature_c, 0, 50);
  setSvgGauge("gauge-hum-arc", s.humidity_pct, 0, 100);

  const hwOnline = Boolean(s.is_simulated || s.esp32_connected);
  const mvStr = s.mq_mv != null ? `${s.mq_mv.toFixed(0)} mV` : "-- mV";
  document.getElementById("kpi-gas-raw").textContent =
    s.gas_raw != null ? `Uncalibrated ADC: ${s.gas_raw} / 4095 | ${mvStr}` : "Sensor disconnected / Unavailable";
  document.getElementById("kpi-mq-diag").textContent = hwOnline ? (s.mq_diag || (s.is_simulated ? "SIM" : "RAW")) : "OFFLINE";

  const pirReady = s.pir_ready !== false;
  const pirPill = document.getElementById("kpi-pir-ready");
  pirPill.textContent = !hwOnline ? "OFFLINE" : pirReady ? "READY" : `WARMUP ${s.warmup_rem_s || 0}s`;
  pirPill.className = !hwOnline ? "pill pill-warn" : pirReady ? "pill pill-ok" : "pill pill-warn";

  // Never show false CLEAR when hardware sensors are disconnected
  document.getElementById("kpi-motion").textContent = !hwOnline
    ? "UNAVAILABLE"
    : s.motion_detected
      ? "DETECTED"
      : "CLEAR";
  document.getElementById("kpi-sound").textContent = !hwOnline
    ? "Sensor disconnected"
    : s.auto_off_rem_s > 0
      ? `Auto-Off Countdown: ${s.auto_off_rem_s}s`
      : s.sound_detected
        ? "Clap Detected!"
        : "Auto-Off Timer: Idle";

  const emergBanner = document.getElementById("home-emergency-banner");
  const emergBannerTxt = document.getElementById("home-emergency-text");
  if (emergBanner && emergBannerTxt) {
    if (s.emergency_active) {
      emergBannerTxt.textContent = `EMERGENCY: ${s.emergency_reason || "Hazard detected"}`;
      emergBanner.classList.remove("hidden");
    } else {
      emergBanner.classList.add("hidden");
    }
  }

  document.getElementById("env-temp").textContent = tempStr;
  document.getElementById("env-hum").textContent = humStr;
  const miniT = document.getElementById("asst-mini-temp");
  const miniH = document.getElementById("asst-mini-hum");
  const miniM = document.getElementById("asst-mini-mot");
  const miniL = document.getElementById("asst-mini-light");
  if (miniT) miniT.textContent = tempStr;
  if (miniH) miniH.textContent = humStr;
  if (miniM) miniM.textContent = s.motion_detected ? "DETECTED" : "CLEAR";
  if (miniL) miniL.textContent = s.light_on ? "ON" : "OFF";
  document.getElementById("env-gas-pct").textContent = gasStr;
  document.getElementById("env-gas-raw").textContent =
    s.gas_raw != null ? `${s.gas_raw} / 4095` : "-- / 4095";
  document.getElementById("env-gas-mv").textContent = mvStr;
  document.getElementById("env-gas-diag").textContent = s.mq_diag || "--";
  const mq2El = document.getElementById("env-mq2");
  if (mq2El) {
    mq2El.textContent = s.mq2_raw != null
      ? `${s.mq2_raw}/4095 (${Number(s.mq2_relative_pct || 0).toFixed(1)}% rel, Uncal)`
      : (s.mq2_diag || "Not Connected / Unavailable");
  }
  const nodeEl = document.getElementById("env-node-label");
  if (nodeEl) {
    const locs = s.locations || [];
    nodeEl.textContent = locs.length > 0 ? `${locs[0].node_id} (${locs[0].label})` : (s.location_id || "NODE_01 (Room 1)");
  }
  renderLocationsList(s.locations || []);
  document.getElementById("env-pm25").textContent =
    s.pm25_ugm3 != null ? `${s.pm25_ugm3} µg/m³` : "Not Installed";
  document.getElementById("env-co2").textContent =
    s.co2_ppm != null ? `${s.co2_ppm} ppm` : "Not Installed";

  const dhtOk = s.sensor_health?.dht_temperature?.ok;
  document.getElementById("health-temp").textContent = dhtOk ? "Sensor OK" : "Invalid / Offline";
  document.getElementById("health-hum").textContent =
    s.sensor_health?.dht_humidity?.ok ? "Sensor OK" : "Invalid / Offline";
  document.getElementById("env-dht-status").textContent = dhtOk ? "Healthy" : "Fault / Missing";

  // Smart Lighting + Unified Yellow LED visualizer
  document.getElementById("status-light").textContent = s.light_on ? "ON" : "OFF";
  const bulbEl = document.getElementById("led-bulb-visual");
  if (bulbEl) {
    bulbEl.classList.toggle("is-on", Boolean(s.light_on));
    bulbEl.classList.toggle("is-offline", !hwOnline);
  }
  const lightModePill = document.getElementById("light-mode-pill");
  const isLightAuto = s.light_auto !== undefined ? Boolean(s.light_auto) : Boolean(s.auto_mode);
  if (lightModePill) {
    lightModePill.textContent = isLightAuto ? "Automatic" : "Manual";
    lightModePill.className = isLightAuto ? "pill pill-info" : "pill pill-manual";
  }
  const ctrlLightModePill = document.getElementById("ctrl-light-mode-pill");
  if (ctrlLightModePill) {
    ctrlLightModePill.textContent = isLightAuto ? "Automatic" : "Manual";
    ctrlLightModePill.className = isLightAuto ? "pill pill-info" : "pill pill-manual";
  }
  document.getElementById("light-countdown-text").textContent =
    s.auto_off_rem_s > 0
      ? `${s.auto_off_rem_s}s auto-off remaining`
      : s.motion_detected && isLightAuto
        ? "Motion active"
        : isLightAuto
          ? "Armed for PIR motion"
          : "Manual mode";

  const fanDisp = getFanDisplayState(s);
  const isLocked = fanDisp.isLocked;
  const relayOffline = fanDisp.offline;
  const isFanAuto = fanDisp.isAuto;
  const fanStatusText = fanDisp.statusLabel;
  const fanModeText = fanDisp.modeLabel;

  const stFanEl = document.getElementById("status-fan");
  if (stFanEl) stFanEl.textContent = fanStatusText;
  const stFanModeEl = document.getElementById("status-fan-mode");
  if (stFanModeEl) stFanModeEl.textContent = fanModeText;
  for (const rId of ["quick-fan-disable-reason", "ctrl-fan-disable-reason"]) {
    const rEl = document.getElementById(rId);
    if (rEl) rEl.textContent = fanDisp.disabledReason;
  }
  const ctrlLightDis = document.getElementById("ctrl-light-disable-reason");
  if (ctrlLightDis) ctrlLightDis.textContent = (!s.is_simulated && !s.esp32_connected) ? "Controller disconnected (ESP32 COM4 offline)" : "";
  const advUnoDet = document.getElementById("adv-uno-detail");
  if (advUnoDet) {
    advUnoDet.textContent = relayOffline
      ? (s.uno_error || "Relay UNO offline — check CH340 USB")
      : `Controller Command: ${s.fan_controller_command || "FAN_OFF"} | Display Status: ${fanStatusText} | Polarity: ${s.uno_firmware_polarity || "ACTIVE_HIGH"} • ${s.relay_reason || "ACTIVE"}`;
  }
  const buzOutDev = s.buzzer_output_device || "Laptop Speaker";
  const buzTimeoutRem = Number(s.buzzer_timeout_rem_s || 0);
  const buzTesting = s.buzzer_cmd === "BEEP3" || s.buzzer_cmd === "BEEP4" || String(s.buzzer_mode || "").includes("BEEP");
  const buzLabel = buzTesting
    ? (s.buzzer_cmd === "BEEP4" ? "TESTING (4 Beeps)" : "TESTING (3 Beeps)")
    : s.buzzer_silenced
      ? "SILENCED"
      : s.buzzer_on
        ? "ON (Alarm)"
        : "OFF";
  const stBuzEl = document.getElementById("status-buzzer");
  if (stBuzEl) stBuzEl.textContent = buzLabel;
  const ovBuzDev = document.getElementById("overview-buzzer-device");
  if (ovBuzDev) ovBuzDev.textContent = buzOutDev;
  const ctrlBuzOut = document.getElementById("ctrl-buzzer-output");
  if (ctrlBuzOut) {
    const suffix = s.is_simulated ? "(winsound)" : "(GPIO5 Hardware)";
    ctrlBuzOut.innerHTML = `Output Device: <strong>${escapeHtml(buzOutDev)}</strong> ${suffix}`;
  }
  for (const pillId of ["buzzer-mode-pill", "ctrl-buzzer-mode-pill"]) {
    const pillEl = document.getElementById(pillId);
    if (pillEl) {
      pillEl.textContent = s.buzzer_mode || (s.buzzer_on ? "ON" : "OFF");
      pillEl.className = buzTesting
        ? "pill pill-info"
        : s.buzzer_on
          ? "pill pill-ok"
          : s.buzzer_silenced
            ? "pill pill-warn"
            : "pill pill-err";
    }
  }
  const ctrlBuzState = document.getElementById("ctrl-buzzer-state");
  if (ctrlBuzState) ctrlBuzState.textContent = buzLabel;
  const buzSpeaker = document.getElementById("buzzer-speaker-visual");
  if (buzSpeaker) {
    buzSpeaker.classList.toggle("buzzing", Boolean(s.buzzer_on));
    buzSpeaker.classList.remove("is-disconnected");
  }
  const buzTimeoutEl = document.getElementById("buzzer-timeout-text");
  if (buzTimeoutEl) {
    buzTimeoutEl.textContent = buzTimeoutRem > 0
      ? `Output: ${buzOutDev} (${buzTimeoutRem}s auto-stop)`
      : `Output: ${buzOutDev}`;
  }
  const buzReasonEl = document.getElementById("ctrl-buzzer-reason");
  if (buzReasonEl) {
    const fallbackSuffix = s.is_simulated ? "ready (winsound)" : "ready (GPIO5)";
    buzReasonEl.textContent = s.buzzer_reason || `${buzOutDev} ${fallbackSuffix}`;
  }

  const buzModeLbl = document.getElementById("ctrl-buzzer-mode-label");
  if (buzModeLbl) buzModeLbl.textContent = s.buzzer_auto !== false ? "Automatic" : (s.buzzer_silenced ? "Silenced" : "Manual");

  const spinBlades = !fanDisp.unavailable && fanDisp.displayedOn;
  setFanVisualState({ spinning: spinBlades, offline: relayOffline, locked: isLocked });

  // OLED Display Card sync
  const oledOffline = !s.is_simulated && !s.esp32_connected;
  const oledPages = [
    "Page 1/5 — Temperature & Humidity",
    "Page 2/5 — Air Quality Sensors",
    "Page 3/5 — Motion & Lighting",
    "Page 4/5 — Fan & Connectivity",
    "Page 5/5 — JARVIS System Status",
  ];
  const oledSt = document.getElementById("ctrl-oled-state");
  if (oledSt) oledSt.textContent = oledOffline ? "OFFLINE" : (s.oled_on !== false ? "ON" : "OFF");
  const oledModeLbl = document.getElementById("ctrl-oled-mode-label");
  if (oledModeLbl) oledModeLbl.textContent = s.oled_auto !== false ? "Automatic Rotation" : "Manual Page";
  const oledModePill = document.getElementById("ctrl-oled-mode-pill");
  if (oledModePill) {
    oledModePill.textContent = s.oled_auto !== false ? "Automatic" : "Manual";
    oledModePill.className = s.oled_auto !== false ? "pill pill-info" : "pill pill-manual";
  }
  const oledPageLbl = document.getElementById("ctrl-oled-page-label");
  if (oledPageLbl) oledPageLbl.textContent = oledPages[Number(s.oled_page || 0)] || oledPages[0];
  const oledDis = document.getElementById("ctrl-oled-disable-reason");
  if (oledDis) oledDis.textContent = oledOffline ? "Controller disconnected (ESP32 offline)" : "";

  // Environment sensor diagnostics & saved thresholds
  const pirLiveEl = document.getElementById("env-pir-live");
  if (pirLiveEl) pirLiveEl.textContent = !hwOnline ? "OFFLINE" : (s.motion_detected ? "DETECTED" : "CLEAR");
  const pirWarmEl = document.getElementById("env-pir-warmup");
  if (pirWarmEl) pirWarmEl.textContent = !hwOnline ? "Offline" : (s.pir_ready !== false ? "Ready" : `${s.warmup_rem_s || 0}s`);
  if (!stateStore.rulesLoaded && s.rules) {
    stateStore.rulesLoaded = true;
    const tOn = Number(s.rules.temp_threshold_c ?? 30);
    const tHyst = Number(s.rules.temp_hysteresis_c ?? 2);
    const cOn = document.getElementById("cfg-fan-on-c");
    const cOff = document.getElementById("cfg-fan-off-c");
    const cGas = document.getElementById("cfg-mq-rel-thresh");
    const cPirEn = document.getElementById("cfg-pir-auto-light");
    const cPirTo = document.getElementById("cfg-pir-timeout-s");
    if (cOn) cOn.value = String(tOn);
    if (cOff) cOff.value = String(tOn - tHyst);
    if (cGas) cGas.value = String(s.rules.gas_threshold_pct ?? 45);
    if (cPirEn) cPirEn.checked = Boolean(s.rules.motion_light_enabled ?? true);
    if (cPirTo) cPirTo.value = String(s.rules.light_timeout_seconds ?? 45);
  }

  for (const pid of ["fan-mode-pill", "ctrl-fan-mode-pill"]) {
    const pEl = document.getElementById(pid);
    if (pEl) {
      pEl.textContent = isFanAuto ? "Automatic" : "Manual";
      pEl.className = isFanAuto ? "pill pill-info" : "pill pill-manual";
    }
  }

  if (s.session) syncSessionState(s.session);

  // Phase 15: Telegram, Emergency, Tri-LED, and Offline Orb indicators
  const emergPill = document.getElementById("voice-emergency-pill");
  const ackBtn = document.getElementById("ack-emergency-btn");
  if (emergPill) {
    if (s.emergency_active) {
      emergPill.textContent = s.emergency_acknowledged ? "EMERGENCY (ACK)" : "EMERGENCY";
      emergPill.className = "pill pill-err";
      ackBtn?.classList.remove("hidden");
    } else {
      emergPill.textContent = "NORMAL";
      emergPill.className = "pill pill-ok";
      ackBtn?.classList.add("hidden");
    }
  }
  const ledEl = document.getElementById("voice-led-state");
  const ledColor = String(s.led_color || "GREEN").toUpperCase();
  const realEmergency = Boolean(s.emergency_active || s.mq_alert);
  const manualRedTest = Boolean(s.led_manual_test && !realEmergency);
  const ledBlinking = realEmergency || (ledColor === "RED" && !manualRedTest);
  if (ledEl) {
    ledEl.textContent = ledBlinking ? "RED (BLINKING)" : ledColor;
    ledEl.classList.toggle("led-red-blink", ledBlinking);
  }
  const ctrlLedPill = document.getElementById("ctrl-led-pill");
  const ctrlLedState = document.getElementById("ctrl-led-state");
  if (ctrlLedPill) {
    ctrlLedPill.textContent = !hwOnline
      ? "OFFLINE"
      : realEmergency
        ? "EMERGENCY RED BLINK"
        : manualRedTest
          ? "MANUAL RED TEST"
          : (s.green_led_mode === "AUTO" && s.yellow_led_mode === "AUTO" && s.red_led_mode === "AUTO")
            ? "AUTO PRIORITY"
            : "MIXED / MANUAL";
    ctrlLedPill.className = !hwOnline
      ? "pill pill-warn"
      : realEmergency
        ? "pill pill-err led-red-blink"
        : manualRedTest
          ? "pill pill-manual"
          : "pill pill-ok";
  }
  if (ctrlLedState) {
    ctrlLedState.textContent = !hwOnline
      ? "HARDWARE OFFLINE (UNVERIFIED)"
      : realEmergency
        ? "REAL EMERGENCY ACTIVE • Blinking Red priority suppresses manual overrides"
        : manualRedTest
          ? "Manual Red test indicator active (not a room emergency)"
          : "Independent GPIO18/23/19 controls synced";
  }

  const ledFwWarn = document.getElementById("led-fw-warning");
  if (ledFwWarn) {
    ledFwWarn.textContent = (!s.is_simulated && s.esp32_connected && s.esp32_phase30_ready === false)
      ? `Firmware command unsupported on currently flashed '${s.installed_board || "pre-Phase-30"}' ESP32 (flash updated Phase 30 COM4 sketch for independent Green/Red/All LEDs).`
      : "";
  }

  // Render each individual LED card (Green GPIO18, Yellow GPIO23 == Light, Red GPIO19)
  const ledChannels = [
    {
      ch: "green",
      on: Boolean(s.green_led_on),
      mode: String(s.green_led_mode || "AUTO").toUpperCase(),
      note: realEmergency ? "Suppressed during active emergency" : "Healthy room indicator in AUTO",
      blink: !realEmergency && String(s.green_led_mode || "").toUpperCase() === "BLINK",
    },
    {
      ch: "yellow",
      on: Boolean(s.yellow_led_on !== undefined ? s.yellow_led_on : s.light_on),
      mode: String(s.yellow_led_mode || (isLightAuto ? "AUTO" : "MANUAL")).toUpperCase(),
      note: s.auto_off_rem_s > 0 ? `Motion timer: ${s.auto_off_rem_s}s left` : "Unified with Room Light (GPIO23)",
      blink: !realEmergency && String(s.yellow_led_mode || "").toUpperCase() === "BLINK",
    },
    {
      ch: "red",
      on: Boolean(s.red_led_on),
      mode: String(s.red_led_mode || "AUTO").toUpperCase(),
      note: realEmergency ? "EMERGENCY ALERT (350ms Blink)" : manualRedTest ? "Manual Test Indicator Only" : "OFF when healthy in AUTO",
      blink: realEmergency || String(s.red_led_mode || "").toUpperCase() === "BLINK",
    },
  ];
  const needsPhase30 = !s.is_simulated && s.esp32_connected && s.esp32_phase30_ready === false;
  ledChannels.forEach((info) => {
    const icon = document.getElementById(`led-icon-${info.ch}`);
    if (icon) {
      icon.classList.toggle("is-on", hwOnline && info.on);
      icon.classList.toggle("is-offline", !hwOnline);
      icon.classList.toggle("is-emergency-blink", hwOnline && realEmergency && info.ch === "red");
      icon.classList.toggle("is-blink", hwOnline && info.blink);
    }
    const stText = document.getElementById(`led-${info.ch}-state`);
    if (stText) {
      stText.textContent = !hwOnline
        ? "OFFLINE"
        : (realEmergency && info.ch === "red")
          ? "BLINKING (EMERGENCY)"
          : info.blink
            ? "BLINKING"
            : info.on
              ? "ON"
              : "OFF";
    }
    const modeText = info.mode === "AUTO" ? "Automatic" : (info.mode === "BLINK" ? "Blink" : (info.mode === "TEST" ? "Test (3s)" : "Manual"));
    const mTxtEl = document.getElementById(`led-${info.ch}-mode-text`);
    if (mTxtEl) mTxtEl.textContent = (realEmergency && info.ch === "red") ? "Emergency Override" : modeText;

    const modeBadge = document.getElementById(`led-${info.ch}-mode-badge`);
    if (modeBadge) {
      modeBadge.textContent = (realEmergency && info.ch === "red") ? "EMERGENCY" : modeText;
      modeBadge.className = (realEmergency && info.ch === "red") ? "pill pill-err" : (info.mode === "AUTO" ? "pill pill-info" : (info.mode === "BLINK" || info.mode === "TEST" ? "pill pill-warn" : "pill pill-manual"));
    }
    const noteEl = document.getElementById(`led-${info.ch}-note`);
    if (noteEl) noteEl.textContent = info.note;

    const disReason = document.getElementById(`led-${info.ch}-disable-reason`);
    if (disReason) {
      disReason.textContent = !hwOnline
        ? "Controller disconnected (ESP32 offline)"
        : (realEmergency && info.ch !== "yellow")
          ? "Emergency override active"
          : (needsPhase30 && info.ch !== "yellow")
            ? "Firmware command unsupported — flash updated Phase 30 COM4 firmware"
            : "";
    }

    const bOn = document.getElementById(`ctrl-led-${info.ch}-on-btn`);
    const bOff = document.getElementById(`ctrl-led-${info.ch}-off-btn`);
    const bAuto = document.getElementById(`ctrl-led-${info.ch}-auto-btn`);
    const bBlink = document.getElementById(`ctrl-led-${info.ch}-blink-btn`);
    const bTest = document.getElementById(`ctrl-led-${info.ch}-test-btn`);
    [bOn, bOff, bAuto, bBlink, bTest].forEach((b) => {
      if (!b) return;
      b.classList.remove("is-on", "is-off", "is-red-on", "is-off-grey", "is-auto", "is-test", "is-pending");
      b.disabled = !hwOnline || (realEmergency && info.ch !== "yellow");
    });
    if (hwOnline) {
      if (info.mode === "AUTO" && bAuto) bAuto.classList.add("is-auto");
      if (info.mode === "BLINK" && bBlink) bBlink.classList.add("is-test");
      if (info.mode === "TEST" && bTest) bTest.classList.add("is-test");
      if (info.ch === "red") {
        if (info.on && bOn) bOn.classList.add("is-red-on");
        else if (!info.on && info.mode === "OFF" && bOff) bOff.classList.add("is-off-grey");
      } else {
        if (info.on && bOn) bOn.classList.add("is-on");
        else if (!info.on && info.mode === "OFF" && bOff) bOff.classList.add("is-off");
      }
    }
  });
  const allAutoBtn = document.getElementById("led-all-auto-btn");
  if (allAutoBtn) {
    allAutoBtn.classList.toggle("is-auto", ledChannels.every((c) => c.mode === "AUTO"));
  }
  if (s.telegram) {
    const lastRepEl = document.getElementById("tg-last-report");
    const nextRepEl = document.getElementById("tg-next-report");
    const qEl = document.getElementById("tg-queued-count");
    const tgDetEl = document.getElementById("tg-status-detail");
    if (lastRepEl) lastRepEl.textContent = s.telegram.last_report_ts ? formatIST(s.telegram.last_report_ts) : "Not sent yet";
    if (nextRepEl) nextRepEl.textContent = s.telegram.next_report_ist || "--";
    if (qEl) qEl.textContent = String(s.telegram.queued_count ?? 0);
    if (tgDetEl) {
      tgDetEl.textContent = s.telegram.enabled
        ? `Telegram Active (every ${Math.round((s.telegram.report_interval_seconds || 300) / 60)}m IST) • Chat ${s.telegram.chat_id_masked || ""}`
        : (s.telegram.configured ? "Telegram configured in .env (TELEGRAM_ENABLED=false)" : "Telegram not configured yet — run scripts/setup_telegram.py");
    }
  }
  if (s.emergency_active && !s.emergency_acknowledged && stateStore.voiceState === "ready") {
    setVoiceVisualState("emergency");
  } else if (!s.emergency_active && stateStore.voiceState === "emergency") {
    setVoiceVisualState("ready");
  }
  for (const [id, extra] of [["toggle-actuator-lock-btn", " btn-sm"], ["ctrl-actuator-lock-btn", ""]]) {
    const lb = document.getElementById(id);
    if (lb) {
      lb.textContent = isLocked ? "Confirm Wiring & Unlock" : "Engage Safety Lock";
      lb.className = (isLocked ? "btn btn-danger" : "btn btn-glass") + extra;
      lb.classList.toggle("hidden", Boolean(s.is_simulated));
    }
  }
  const rDryEl = document.getElementById("relay-dry-badge");
  if (rDryEl) {
    if (s.is_simulated) {
      rDryEl.textContent = "SIMULATION";
      rDryEl.className = "pill pill-warn";
    } else if (relayOffline) {
      rDryEl.textContent = "OFFLINE";
      rDryEl.className = "pill pill-err";
    } else if (isLocked) {
      rDryEl.textContent = "LOCKED";
      rDryEl.className = "pill pill-warn";
    } else {
      rDryEl.className = "pill hidden";
    }
  }

  const ctrlFanState = document.getElementById("ctrl-fan-state");
  if (ctrlFanState) ctrlFanState.textContent = fanStatusText;
  const ctrlFanMode = document.getElementById("ctrl-fan-mode");
  if (ctrlFanMode) ctrlFanMode.textContent = fanModeText;
  const opMode = String(s.operating_mode || (s.auto_mode ? "AUTOMATIC" : "MANUAL")).toUpperCase();
  document.getElementById("ctrl-light-state").textContent = s.light_on ? "ON" : "OFF";
  document.getElementById("ctrl-auto-state").textContent = opMode;
  const opMap = [
    ["op-fan-mode", isFanAuto ? "AUTO" : "MANUAL"],
    ["op-green-mode", String(s.green_led_mode || "AUTO")],
    ["op-yellow-mode", String(s.yellow_led_mode || "AUTO")],
    ["op-red-mode", String(s.red_led_mode || "AUTO")],
    ["op-alarm-mode", s.buzzer_auto !== false ? "AUTO" : "MANUAL"],
    ["op-oled-mode", s.oled_auto !== false ? "AUTO" : "MANUAL"],
  ];
  opMap.forEach(([id, txt]) => { const el = document.getElementById(id); if (el) el.textContent = txt; });

  const autoPill = document.getElementById("auto-pill");
  autoPill.textContent = opMode;
  autoPill.className = opMode === "AUTOMATIC" ? "pill pill-ok" : opMode === "MIXED" ? "pill pill-warn" : "pill pill-manual";

  document.getElementById("overview-mode-tag").textContent = s.is_simulated ? "SIMULATION" : "HARDWARE";
  document.getElementById("last-update").textContent = formatIST(s.last_update);

  syncStateButtons(s);

  const badge = document.getElementById("alert-badge");
  if ((s.unacked_alerts || 0) > 0) {
    badge.textContent = s.unacked_alerts;
    badge.classList.remove("hidden");
  } else {
    badge.classList.add("hidden");
  }

  const updateKey = s.last_update || `${s.temperature_c}-${s.humidity_pct}-${s.gas_relative_pct}`;
  if ((s.temperature_c != null || s.gas_relative_pct != null) && updateKey !== stateStore.lastChartUpdateTs) {
    stateStore.lastChartUpdateTs = updateKey;
    stateStore.chartPoints.push({
      t: s.temperature_c,
      h: s.humidity_pct,
      g: s.gas_relative_pct,
    });
    if (stateStore.chartPoints.length > 60) stateStore.chartPoints.shift();
    if (!document.hidden) drawSeriesCanvas("live-chart", stateStore.chartPoints);
  }
}

/* Lightweight Offline Canvas Chart */
function drawSeriesCanvas(canvasId, pts) {
  const canvas = document.getElementById(canvasId);
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const w = (canvas.width = canvas.clientWidth || 640);
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  if (!pts || pts.length < 2) {
    ctx.font = "13px sans-serif";
    ctx.fillStyle = "#94a3b8";
    ctx.fillText("Waiting for at least 2 live samples...", 16, h / 2);
    return;
  }

  const drawSeries = (key, color) => {
    ctx.beginPath();
    ctx.strokeStyle = color;
    ctx.lineWidth = 2.2;
    let started = false;
    pts.forEach((p, idx) => {
      if (p[key] == null) return;
      const x = (idx / (pts.length - 1)) * (w - 20) + 10;
      const y = h - 18 - (Math.max(0, Math.min(100, Number(p[key]))) / 100) * (h - 40);
      if (!started) { ctx.moveTo(x, y); started = true; } else { ctx.lineTo(x, y); }
    });
    ctx.stroke();
  };

  drawSeries("t", "#38bdf8");
  drawSeries("h", "#34d399");
  drawSeries("g", "#fbbf24");

  ctx.font = "12px sans-serif";
  ctx.fillStyle = "#38bdf8"; ctx.fillText("Temp (°C)", 14, 16);
  ctx.fillStyle = "#34d399"; ctx.fillText("Humidity (%)", 96, 16);
  ctx.fillStyle = "#fbbf24"; ctx.fillText("MQ-135 Rel (%)", 196, 16);
}

/* Controls & Triggers */
async function sendDeviceCommand(device, stateVal, triggerEl = null) {
  if (triggerEl) triggerEl.classList.add("is-pending");
  try {
    const s = await apiFetch(`/api/devices/${device}`, {
      method: "POST",
      body: JSON.stringify({ state: stateVal }),
    });
    renderState(s, true);
  } catch (err) {
    if (stateStore.latest) renderState(stateStore.latest, true);
    throw err;
  } finally {
    if (triggerEl) triggerEl.classList.remove("is-pending");
  }
}

async function sendLedControl(channel, action, triggerEl = null) {
  if (triggerEl) triggerEl.classList.add("is-pending");
  try {
    const s = await apiFetch(`/api/leds/${channel}`, {
      method: "POST",
      body: JSON.stringify({ action }),
    });
    renderState(s, true);
  } catch (err) {
    if (stateStore.latest) renderState(stateStore.latest, true);
    throw err;
  } finally {
    if (triggerEl) triggerEl.classList.remove("is-pending");
  }
}

async function sendOledControl(action, page = null, triggerEl = null) {
  if (triggerEl) triggerEl.classList.add("is-pending");
  try {
    const payload = page !== null ? { action, page } : { action };
    const s = await apiFetch("/api/oled/control", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    renderState(s, true);
  } catch (err) {
    if (stateStore.latest) renderState(stateStore.latest, true);
    throw err;
  } finally {
    if (triggerEl) triggerEl.classList.remove("is-pending");
  }
}

async function sendBuzzerControl(action, triggerEl = null) {
  if (triggerEl) triggerEl.classList.add("is-pending");
  try {
    const s = await apiFetch("/api/buzzer/control", {
      method: "POST",
      body: JSON.stringify({ action }),
    });
    renderState(s, true);
  } catch (err) {
    if (stateStore.latest) renderState(stateStore.latest, true);
    throw err;
  } finally {
    if (triggerEl) triggerEl.classList.remove("is-pending");
  }
}

document.querySelectorAll("[data-led-ch]").forEach((btn) => {
  btn.addEventListener("click", () => {
    sendLedControl(btn.dataset.ledCh, btn.dataset.ledAct, btn).catch((err) => alert(err.message));
  });
});
document.querySelectorAll("[data-oled-act]").forEach((btn) => {
  btn.addEventListener("click", () => {
    sendOledControl(btn.dataset.oledAct, null, btn).catch((err) => alert(err.message));
  });
});
document.querySelectorAll("[data-oled-page]").forEach((btn) => {
  btn.addEventListener("click", () => {
    sendOledControl("page", Number(btn.dataset.oledPage), btn).catch((err) => alert(err.message));
  });
});
document.querySelectorAll("[data-buzzer-act]").forEach((btn) => {
  btn.addEventListener("click", () => {
    sendBuzzerControl(btn.dataset.buzzerAct, btn).catch((err) => alert(err.message));
  });
});
document.getElementById("restore-all-auto-btn")?.addEventListener("click", async (e) => {
  const b = e.currentTarget;
  b.classList.add("is-pending");
  try {
    const s = await apiFetch("/api/system/restore-all-auto", { method: "POST" });
    renderState(s, true);
  } catch (err) {
    alert(err.message);
  } finally {
    b.classList.remove("is-pending");
  }
});

// Individual Sensor Management handlers
document.querySelectorAll(".sensor-refresh-btn").forEach((btn) => {
  btn.addEventListener("click", async () => {
    btn.classList.add("is-pending");
    try {
      const res = await apiFetch(`/api/sensors/${btn.dataset.sensor}/refresh`, { method: "POST" });
      if (res.state) renderState(res.state, true);
    } catch (err) {
      alert(err.message);
    } finally {
      btn.classList.remove("is-pending");
    }
  });
});
document.querySelectorAll(".sensor-history-btn").forEach((btn) => {
  btn.addEventListener("click", () => navigateToSection("history"));
});
document.getElementById("save-dht-thresh-btn")?.addEventListener("click", async () => {
  const onC = Number(document.getElementById("cfg-fan-on-c").value);
  const offC = Number(document.getElementById("cfg-fan-off-c").value);
  if (Number.isNaN(onC) || Number.isNaN(offC) || onC <= offC) {
    return alert("Fan ON temperature must be strictly greater than Fan OFF temperature.");
  }
  try {
    await apiFetch("/api/rules", { method: "PUT", body: JSON.stringify({ temp_threshold_c: onC, temp_hysteresis_c: Math.max(0.5, onC - offC) }) });
    alert(`Saved DHT22 fan thresholds: ON >= ${onC}°C, OFF <= ${offC}°C`);
  } catch (err) { alert(err.message); }
});
document.getElementById("save-mq-thresh-btn")?.addEventListener("click", async () => {
  const pct = Number(document.getElementById("cfg-mq-rel-thresh").value);
  try {
    await apiFetch("/api/rules", { method: "PUT", body: JSON.stringify({ gas_threshold_pct: pct }) });
    alert(`Saved uncalibrated relative alert threshold: ${pct}%`);
  } catch (err) { alert(err.message); }
});
document.getElementById("save-pir-cfg-btn")?.addEventListener("click", async () => {
  const en = Boolean(document.getElementById("cfg-pir-auto-light").checked);
  const sec = Number(document.getElementById("cfg-pir-timeout-s").value);
  try {
    await apiFetch("/api/rules", { method: "PUT", body: JSON.stringify({ motion_light_enabled: en, light_timeout_seconds: sec }) });
    alert(`Saved PIR lighting settings (enabled=${en}, timeout=${sec}s)`);
  } catch (err) { alert(err.message); }
});

document.querySelectorAll("[data-device]").forEach((btn) => {
  btn.addEventListener("click", () => {
    sendDeviceCommand(btn.dataset.device, btn.dataset.val === "true", btn).catch((e) => alert(e.message));
  });
});

document.getElementById("quick-fan-on-btn")?.addEventListener("click", (e) => {
  sendDeviceCommand("fan", true, e.currentTarget).catch((err) => alert(err.message));
});
document.getElementById("quick-fan-off-btn")?.addEventListener("click", (e) => {
  sendDeviceCommand("fan", false, e.currentTarget).catch((err) => alert(err.message));
});
document.getElementById("quick-fan-auto-btn")?.addEventListener("click", (e) => {
  sendDeviceCommand("fan_auto", true, e.currentTarget).catch((err) => alert(err.message));
});
async function handleToggleActuatorLock() {
  if (!stateStore.latest) return;
  const currentlyLocked = stateStore.latest.actuator_locked !== false;
  if (currentlyLocked) {
    const ok = confirm(
      "Confirm physical wiring before unlocking COM3 D7 relay?\n" +
      "- 12V fan adapter polarity + COM/NO relay wiring verified\n" +
      "- Relay COM/NO isolated from UNO/ESP32 GPIO pins"
    );
    if (!ok) return;
  }
  try {
    const s = await apiFetch("/api/safety/actuator-lock", {
      method: "POST",
      body: JSON.stringify({ locked: !currentlyLocked, confirm_wiring: currentlyLocked }),
    });
    renderState(s);
  } catch (e) {
    alert(e.message);
  }
}
document.getElementById("toggle-actuator-lock-btn")?.addEventListener("click", handleToggleActuatorLock);
document.getElementById("ctrl-actuator-lock-btn")?.addEventListener("click", handleToggleActuatorLock);
document.getElementById("quick-light-on-btn")?.addEventListener("click", (e) => {
  sendDeviceCommand("light", true, e.currentTarget).catch((err) => alert(err.message));
});
document.getElementById("quick-light-off-btn")?.addEventListener("click", (e) => {
  sendDeviceCommand("light", false, e.currentTarget).catch((err) => alert(err.message));
});
document.getElementById("quick-light-auto-btn")?.addEventListener("click", (e) => {
  sendDeviceCommand("light_auto", true, e.currentTarget).catch((err) => alert(err.message));
});
document.getElementById("ctrl-room-auto-btn")?.addEventListener("click", (e) => {
  sendDeviceCommand("auto_mode", true, e.currentTarget).catch((err) => alert(err.message));
});
document.getElementById("ctrl-room-manual-btn")?.addEventListener("click", (e) => {
  sendDeviceCommand("auto_mode", false, e.currentTarget).catch((err) => alert(err.message));
});

document.getElementById("btn-mode-sim").addEventListener("click", async () => {
  const s = await apiFetch("/api/mode", { method: "POST", body: JSON.stringify({ mode: "simulation" }) });
  stateStore.chartPoints = [];
  renderState(s);
});
document.getElementById("btn-mode-hw").addEventListener("click", async () => {
  const s = await apiFetch("/api/mode", { method: "POST", body: JSON.stringify({ mode: "hardware" }) });
  stateStore.chartPoints = [];
  renderState(s);
});

document.querySelectorAll(".sim-trigger").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const res = await apiFetch("/api/simulation/trigger", {
      method: "POST",
      body: JSON.stringify({ event: btn.dataset.ev }),
    });
    renderState(res.state);
  });
});

/* Phase 11: JARVIS Voice Studio (6 Orb States, Waveform, Echo Guard, 600s Session, Memory) */
function syncSessionState(sess) {
  if (!sess) return;
  stateStore.sessionActive = Boolean(sess.active);
  stateStore.sessionUntil = sess.active && sess.remaining_s > 0 ? Date.now() + sess.remaining_s * 1000 : 0;
  renderSessionCountdown();
}

function renderSessionCountdown() {
  const rem = stateStore.sessionActive ? Math.max(0, Math.ceil((stateStore.sessionUntil - Date.now()) / 1000)) : 0;
  if (stateStore.sessionActive && rem <= 0) {
    stateStore.sessionActive = false;
    stateStore.sessionUntil = 0;
    document.getElementById("nova-last-reply").textContent = "Sir, I am entering standby mode.";
    document.getElementById("live-transcript-text").textContent = "Sir, I am entering standby mode.";
    setVoiceVisualState("idle");
    playNovaReplyAudio("Sir, I am entering standby mode.", "en");
  }
  const mm = String(Math.floor(rem / 60)).padStart(2, "0");
  const ss = String(rem % 60).padStart(2, "0");
  const label = stateStore.sessionActive ? `ACTIVE • ${mm}:${ss}` : "READY";
  const cls = stateStore.sessionActive ? "pill pill-ok" : "pill pill-info";
  const pill = document.getElementById("jarvis-session-pill");
  if (pill && pill.textContent !== label) {
    pill.textContent = label;
    pill.className = cls;
  }
}

function setTaskProgressText(txt) {
  for (const id of ["quick-task-progress", "studio-task-progress"]) {
    const el = document.getElementById(id);
    if (!el) continue;
    if (txt) {
      el.textContent = txt;
      el.classList.remove("hidden");
    } else {
      el.textContent = "";
      el.classList.add("hidden");
    }
  }
}

function setVoiceVisualState(stateName) {
  const norm = stateName === "idle" ? "ready" : stateName;
  stateStore.voiceState = norm;
  const orbs = [document.getElementById("nova-orb"), document.getElementById("voice-studio-orb")];
  for (const orb of orbs) {
    if (!orb) continue;
    orb.classList.remove("ready", "wake", "listening", "thinking", "working", "speaking", "sleeping", "offline", "emergency", "error");
    orb.classList.add(norm);
  }
  const badgeText = stateStore.privacyMode
    ? "SLEEPING"
    : norm === "wake" || norm === "listening"
      ? "LISTENING"
      : norm === "working"
        ? "WORKING"
        : norm === "thinking"
          ? "THINKING"
          : norm === "speaking"
            ? "SPEAKING"
            : norm === "sleeping"
              ? "SLEEPING"
              : norm === "emergency"
                ? "EMERGENCY"
                : norm === "error"
                  ? "ERROR"
                  : "READY";
  const badgeClass = (stateStore.privacyMode || norm === "error" || norm === "emergency")
    ? "pill pill-err"
    : (norm === "listening" || norm === "wake" || norm === "speaking")
      ? "pill pill-ok"
      : (norm === "thinking" || norm === "working")
        ? "pill pill-warn"
        : "pill pill-info";
  const micActive = !stateStore.privacyMode && (norm === "listening" || norm === "wake" || Boolean(stateStore.activeRec));
  const micDot = document.getElementById("overview-mic-dot");
  if (micDot) micDot.classList.toggle("is-active", micActive);
  for (const id of ["assistant-single-status", "studio-single-status"]) {
    const el = document.getElementById(id);
    if (el) {
      el.textContent = badgeText;
      el.className = badgeClass;
    }
  }
}

function drawVoiceWaveformLoop() {
  if (document.hidden) {
    stateStore.waveRaf = null;
    return;
  }
  const canvas = document.getElementById("voice-waveform");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const w = (canvas.width = canvas.clientWidth || 420);
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  const bars = 28;
  const step = w / bars;
  const now = performance.now() / 120;
  let freqBins = null;
  if (stateStore.waveAnalyser && stateStore.waveData && stateStore.voiceState === "listening") {
    stateStore.waveAnalyser.getByteFrequencyData(stateStore.waveData);
    freqBins = stateStore.waveData;
  }

  for (let i = 0; i < bars; i++) {
    let amp = 0.08;
    if (freqBins) {
      const val = freqBins[Math.min(freqBins.length - 1, i * 2)] || 0;
      amp = Math.max(0.1, val / 255);
    } else if (stateStore.voiceState === "speaking") {
      amp = 0.25 + 0.55 * Math.abs(Math.sin(now + i * 0.45));
    } else if (stateStore.voiceState === "thinking") {
      amp = 0.18 + 0.22 * Math.abs(Math.sin(now * 0.7 + i * 0.3));
    } else if (stateStore.voiceState === "listening") {
      amp = 0.22 + 0.35 * Math.abs(Math.sin(now * 1.3 + i * 0.5));
    }
    const barH = Math.max(4, amp * (h - 14));
    ctx.fillStyle = stateStore.voiceState === "listening" ? "#34d399" : stateStore.voiceState === "speaking" ? "#818cf8" : "#38bdf8";
    ctx.fillRect(i * step + 3, (h - barH) / 2, Math.max(4, step - 6), barH);
  }
  stateStore.waveRaf = requestAnimationFrame(drawVoiceWaveformLoop);
}
drawVoiceWaveformLoop();

function unlockBrowserAudio() {
  try {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (AC) {
      const ctx = stateStore.waveCtx || new AC();
      if (ctx.state === "suspended") ctx.resume().catch(() => {});
    }
    stateStore.audioUnlocked = true;
    document.getElementById("enable-sound-btn")?.classList.add("hidden");
    document.getElementById("studio-enable-sound-btn")?.classList.add("hidden");
  } catch {}
}

function showEnableSoundPrompt() {
  document.getElementById("enable-sound-btn")?.classList.remove("hidden");
  document.getElementById("studio-enable-sound-btn")?.classList.remove("hidden");
}

function stripTechnicalForSpeech(raw) {
  return String(raw || "")
    .replace(/\[[a-z0-9_:-]{2,40}\]/gi, " ")
    .replace(/[*_`#>~]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

async function stopAllTTS() {
  stateStore.voiceRequestSeq += 1;
  if (stateStore.voiceAbortController) {
    try { stateStore.voiceAbortController.abort(); } catch {}
    stateStore.voiceAbortController = null;
  }
  stateStore.ttsSpeaking = false;
  stateStore.ttsCooldownUntil = Date.now() + 350;
  if (stateStore.activeAudio) {
    try { stateStore.activeAudio.pause(); } catch {}
    stateStore.activeAudio = null;
  }
  if ("speechSynthesis" in window) {
    try { window.speechSynthesis.cancel(); } catch {}
  }
  try {
    if (stateStore.token) {
      await fetch("/api/voice/stop", { method: "POST", headers: authHeaders(), credentials: "include" });
    }
  } catch {}
  setVoiceVisualState("ready");
}

function speakOfflineBrowserVoice(reply, lang) {
  return new Promise((resolve) => {
    const clean = stripTechnicalForSpeech(reply);
    if (!clean || !("speechSynthesis" in window)) {
      stateStore.ttsSpeaking = false;
      setVoiceVisualState("ready");
      return resolve(false);
    }
    try { window.speechSynthesis.cancel(); } catch {}
    const utter = new SpeechSynthesisUtterance(clean);
    utter.volume = stateStore.volume;
    utter.rate = stateStore.speechSpeed || 1.0;
    utter.lang = lang === "kn" ? "kn-IN" : lang === "hi" ? "hi-IN" : "en-IN";
    const voices = window.speechSynthesis.getVoices() || [];
    const wantFemale = stateStore.voiceGender === "female";
    const pat = wantFemale ? /female|zira|swara|neerja|amy|hazel|jenny/i : /male|david|prabhat|ryan|madhur|gagan|ravi|mark/i;
    const pickedVoice =
      voices.find((v) => v.lang.toLowerCase().startsWith(lang) && pat.test(v.name)) ||
      voices.find((v) => pat.test(v.name));
    if (pickedVoice) utter.voice = pickedVoice;

    let settled = false;
    const done = (ok) => {
      if (settled) return;
      settled = true;
      stateStore.ttsSpeaking = false;
      stateStore.ttsCooldownUntil = Date.now() + 650;
      setVoiceVisualState("ready");
      if (stateStore.continuousListening && !stateStore.micMuted && !stateStore.privacyMode) {
        setTimeout(() => { if (!isEchoGuarded() && !stateStore.activeRec) startBrowserPTT(true); }, 700);
      }
      resolve(ok);
    };
    utter.onstart = () => {
      stateStore.ttsSpeaking = true;
      setVoiceVisualState("speaking");
    };
    utter.onend = () => done(true);
    utter.onerror = () => done(false);
    setTimeout(() => done(false), 16000);
    window.speechSynthesis.speak(utter);
  });
}

async function playNovaReplyAudio(reply, lang, options = {}) {
  const clean = stripTechnicalForSpeech(reply);
  if (!clean || !stateStore.ttsEnabled || stateStore.volume <= 0.01) {
    setVoiceVisualState("ready");
    return;
  }
  await stopAllTTS();
  stateStore.ttsSpeaking = true;
  setVoiceVisualState("speaking");

  // Pause mic recognition cleanly during speech playback to prevent self-listening
  if (stateStore.activeRec) {
    try { stateStore.activeRec.stop(); } catch {}
  }

  const ttsCtrl = new AbortController();
  const ttsTimeout = setTimeout(() => ttsCtrl.abort(), 9000);
  try {
    const res = await fetch("/api/voice/tts", {
      method: "POST",
      headers: authHeaders(),
      credentials: "include",
      signal: ttsCtrl.signal,
      body: JSON.stringify({
        text: clean,
        language: lang || "en",
        gender: stateStore.voiceGender,
        speed: stateStore.speechSpeed,
      }),
    });
    clearTimeout(ttsTimeout);
    if (res.ok) {
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      audio.volume = stateStore.volume;
      stateStore.activeAudio = audio;
      await new Promise((resolve) => {
        audio.onended = audio.onerror = () => {
          URL.revokeObjectURL(url);
          stateStore.activeAudio = null;
          stateStore.ttsSpeaking = false;
          stateStore.ttsCooldownUntil = Date.now() + 650;
          setVoiceVisualState("ready");
          if (stateStore.continuousListening && !stateStore.micMuted && !stateStore.privacyMode) {
            setTimeout(() => { if (!isEchoGuarded() && !stateStore.activeRec) startBrowserPTT(true); }, 700);
          }
          resolve(true);
        };
        audio.play().catch(async (err) => {
          URL.revokeObjectURL(url);
          stateStore.activeAudio = null;
          if (err && err.name === "NotAllowedError") {
            showEnableSoundPrompt();
          }
          const ok = await speakOfflineBrowserVoice(clean, lang || "en");
          if (!ok && options.fallbackLocalSpeaker) {
            fetch("/api/voice/preview", {
              method: "POST",
              headers: authHeaders(),
              credentials: "include",
              body: JSON.stringify({ text: clean, language: lang || "en", gender: stateStore.voiceGender, speed: stateStore.speechSpeed }),
            }).catch(() => {});
          }
          resolve(false);
        });
      });
      return;
    }
  } catch {
    clearTimeout(ttsTimeout);
  }
  await speakOfflineBrowserVoice(clean, lang || "en");
}

function isEchoGuarded() {
  const synthBusy = "speechSynthesis" in window && window.speechSynthesis.speaking;
  return stateStore.ttsSpeaking || synthBusy || Date.now() < stateStore.ttsCooldownUntil;
}

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function updateActiveEngineBadges(provider, model, latencyMs, fallbackUsed) {
  const pill = document.getElementById("ai-active-pill");
  const meta = document.getElementById("voice-engine-meta");
  const pLabel = (provider || "hybrid").toUpperCase();
  const latStr = latencyMs > 0 ? ` • ${Math.round(latencyMs)} ms` : "";
  const fbStr = fallbackUsed ? " (Fallback)" : "";
  if (pill) pill.textContent = `AI: ${pLabel}${latStr}`;
  if (meta) meta.textContent = `Engine: ${provider || "hybrid"}${model ? ` (${model})` : ""}${latStr}${fbStr}`;
}

async function submitVoiceText(text, source = "dashboard_text", confirmed = false) {
  if (stateStore.voiceAbortController) {
    try { stateStore.voiceAbortController.abort(); } catch {}
  }
  const abortCtrl = new AbortController();
  stateStore.voiceAbortController = abortCtrl;
  const reqSeq = ++stateStore.voiceRequestSeq;

  setVoiceVisualState("thinking");
  const liveBox = document.getElementById("live-transcript-text");
  const lastReplyEl = document.getElementById("nova-last-reply");
  liveBox.textContent = text;
  const selLang = document.getElementById("voice-lang")?.value || "auto";
  const langArg = selLang === "auto" ? null : selLang.split("-")[0];

  const handleFinalResponse = async (res) => {
    if (reqSeq !== stateStore.voiceRequestSeq) return;
    const cleanReply = stripTechnicalForSpeech(res.reply || "");
    lastReplyEl.textContent = cleanReply || res.reply || "";
    liveBox.textContent = cleanReply || text;
    setTaskProgressText("");
    updateActiveEngineBadges(res.provider, res.model, res.latency_ms, res.fallback_used);
    if (res.preferences) applyPreferencesToUI(res.preferences);
    if (res.state) renderState(res.state);
    loadVoiceHistory();
    loadMemories();

    if (res.session) syncSessionState(res.session);
    if (res.followup_window_s > 0 && !res.session) {
      stateStore.followupUntil = Date.now() + res.followup_window_s * 1000;
    }

    for (const [barId, txtId] of [["laptop-confirm-bar", "laptop-confirm-text"], ["quick-confirm-bar", "quick-confirm-text"]]) {
      const barEl = document.getElementById(barId);
      const txtEl = document.getElementById(txtId);
      if (res.pending_confirmation && barEl && txtEl) {
        stateStore.pendingLaptop = { text, source, ...res.pending_confirmation };
        txtEl.textContent = cleanReply;
        barEl.classList.remove("hidden");
      } else if (barEl) {
        barEl.classList.add("hidden");
      }
    }
    if (!res.pending_confirmation) stateStore.pendingLaptop = null;

    if (res.ui_action === "open_dashboard") navigateToSection("overview");
    if (res.ui_action === "show_history") navigateToSection("history");
    if (res.ui_action === "export_report") window.location.href = "/api/history/export.csv?limit=1000";
    if (res.ui_action === "stop_speaking") {
      await stopAllTTS();
      return;
    }
    if (cleanReply) {
      await playNovaReplyAudio(cleanReply, res.language || "en", { fallbackLocalSpeaker: true });
    } else {
      setVoiceVisualState("ready");
    }
  };

  try {
    const streamRes = await fetch("/api/voice/stream", {
      method: "POST",
      headers: authHeaders(true),
      credentials: "include",
      signal: abortCtrl.signal,
      body: JSON.stringify({
        text,
        source,
        language: langArg,
        confirmed,
        private_chat: stateStore.privateChat,
      }),
    });
    if (streamRes.status === 401) {
      openAuthModal();
      throw new Error("Authentication required");
    }
    if (!streamRes.ok || !streamRes.body) {
      const err = await streamRes.json().catch(() => ({ detail: streamRes.statusText }));
      throw new Error(err.detail || "Streaming request failed");
    }

    const reader = streamRes.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let accText = "";
    let donePayload = null;
    let currentProvider = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done || reqSeq !== stateStore.voiceRequestSeq) break;
      buffer += decoder.decode(value, { stream: true });
      const events = buffer.split("\n\n");
      buffer = events.pop() || "";
      for (const rawEv of events) {
        const line = rawEv.split("\n").find((l) => l.startsWith("data:"));
        if (!line) continue;
        const ev = JSON.parse(line.slice(5).trim());
        if (ev.type === "meta") {
          if (ev.state) renderState(ev.state);
          if (ev.task_progress) {
            setVoiceVisualState("working");
            setTaskProgressText(ev.task_progress);
          }
        } else if (ev.type === "chunk") {
          accText += ev.text || "";
          currentProvider = ev.provider || currentProvider;
          lastReplyEl.textContent = accText;
          liveBox.textContent = accText;
          if (currentProvider) updateActiveEngineBadges(currentProvider, "", 0, false);
        } else if (ev.type === "done") {
          donePayload = ev;
        }
      }
    }

    if (reqSeq !== stateStore.voiceRequestSeq) return;
    if (donePayload) {
      await handleFinalResponse(donePayload);
    } else {
      await handleFinalResponse({ reply: accText, intent: "general_chat", language: langArg || "en", followup_window_s: 15 });
    }
  } catch (err) {
    if (err.name === "AbortError") return;
    setVoiceVisualState("error");
    throw err;
  }
}

document.getElementById("quick-voice-form")?.addEventListener("submit", (e) => {
  e.preventDefault();
  unlockBrowserAudio();
  const inp = document.getElementById("quick-voice-input");
  if (!inp.value.trim()) return;
  submitVoiceText(inp.value.trim()).then(() => { inp.value = ""; }).catch((err) => alert(err.message));
});

document.getElementById("voice-form")?.addEventListener("submit", (e) => {
  e.preventDefault();
  unlockBrowserAudio();
  const inp = document.getElementById("voice-input");
  if (!inp.value.trim()) return;
  submitVoiceText(inp.value.trim()).then(() => { inp.value = ""; }).catch((err) => alert(err.message));
});

async function saveVoicePreferences(updates) {
  try {
    const prefs = await apiFetch("/api/voice/preferences", {
      method: "PUT",
      body: JSON.stringify(updates),
    });
    applyPreferencesToUI(prefs);
  } catch {}
}

function applyVoiceGenderUI(gender) {
  const g = gender === "female" ? "female" : "male";
  stateStore.voiceGender = g;
  document.querySelectorAll(".voice-choice-btn").forEach((btn) => {
    const isFemaleBtn = btn.dataset.voiceGender === "female";
    const active = (g === "female") === isFemaleBtn;
    btn.setAttribute("aria-pressed", String(active));
    btn.textContent = isFemaleBtn ? (active ? "Female ✓" : "Female") : (active ? "Male ✓" : "Male");
  });
  const gEl = document.getElementById("voice-gender");
  if (gEl) gEl.value = g;
}

function applyPreferencesToUI(prefs) {
  if (!prefs) return;
  stateStore.micMuted = Boolean(prefs.privacy_mode);
  stateStore.ttsEnabled = prefs.tts_enabled !== false;
  stateStore.onlineTtsOptIn = prefs.online_tts_opt_in !== false;
  stateStore.privacyMode = Boolean(prefs.privacy_mode);
  stateStore.privateChat = Boolean(prefs.private_chat);
  stateStore.voiceGender = prefs.voice_gender || "male";
  stateStore.speechSpeed = prefs.speech_speed != null ? Number(prefs.speech_speed) : 1.0;
  stateStore.micSensitivity = prefs.mic_sensitivity != null ? Number(prefs.mic_sensitivity) : 1.0;
  stateStore.volume = prefs.volume != null ? Number(prefs.volume) : 0.9;
  stateStore.continuousListening = Boolean(prefs.continuous_listening);
  applyVoiceGenderUI(stateStore.voiceGender);
  const onlineTtsEl = document.getElementById("online-tts-opt-in-toggle");
  if (onlineTtsEl) onlineTtsEl.checked = stateStore.onlineTtsOptIn;
  const volEl = document.getElementById("voice-volume");
  const volLbl = document.getElementById("voice-volume-label");
  if (volEl) volEl.value = Math.round(stateStore.volume * 100);
  if (volLbl) volLbl.textContent = `${Math.round(stateStore.volume * 100)}%`;
  const spdEl = document.getElementById("voice-speed");
  const spdLbl = document.getElementById("voice-speed-label");
  if (spdEl) spdEl.value = Math.round(stateStore.speechSpeed * 100);
  if (spdLbl) spdLbl.textContent = `${stateStore.speechSpeed.toFixed(1)}x`;
  const sensEl = document.getElementById("mic-sensitivity");
  const sensLbl = document.getElementById("mic-sens-label");
  if (sensEl) sensEl.value = Math.round(stateStore.micSensitivity * 100);
  if (sensLbl) sensLbl.textContent = `${stateStore.micSensitivity.toFixed(1)}x`;
  const contEl = document.getElementById("continuous-listen-toggle");
  if (contEl) contEl.checked = stateStore.continuousListening;
  const privMicEl = document.getElementById("privacy-mode-toggle");
  if (privMicEl) privMicEl.checked = stateStore.privacyMode;
  const privChatEl = document.getElementById("private-chat-toggle");
  if (privChatEl) privChatEl.checked = stateStore.privateChat;
  const aiEl = document.getElementById("voice-ai-mode");
  if (aiEl && prefs.ai_mode) {
    const modeAliasMap = {
      auto_local: "auto",
      online_api: "online",
      offline_only: "offline",
      ollama_local: "offline",
    };
    const normMode = modeAliasMap[prefs.ai_mode] || prefs.ai_mode;
    aiEl.value = normMode;
    updateActiveEngineBadges(prefs.preferred_provider || normMode, "", 0, false);
  }
  setVoiceVisualState(stateStore.voiceState);
}

document.querySelectorAll(".voice-choice-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    unlockBrowserAudio();
    const g = btn.dataset.voiceGender || "male";
    applyVoiceGenderUI(g);
    saveVoicePreferences({ voice_gender: g });
  });
});

document.getElementById("voice-gender")?.addEventListener("change", (e) => {
  applyVoiceGenderUI(e.target.value);
  saveVoicePreferences({ voice_gender: e.target.value });
});
document.getElementById("online-tts-opt-in-toggle")?.addEventListener("change", (e) => {
  stateStore.onlineTtsOptIn = e.target.checked;
  saveVoicePreferences({ online_tts_opt_in: e.target.checked });
});

async function testJarvisVoiceSample() {
  unlockBrowserAudio();
  const sample = stateStore.voiceGender === "female"
    ? "Hello Sir. I am JARVIS speaking in my female voice."
    : "Hello Sir. I am JARVIS speaking in my male voice.";
  document.getElementById("nova-last-reply").textContent = sample;
  document.getElementById("live-transcript-text").textContent = sample;
  const prevTts = stateStore.ttsEnabled;
  stateStore.ttsEnabled = true;
  await playNovaReplyAudio(sample, "en", { fallbackLocalSpeaker: true });
  stateStore.ttsEnabled = prevTts;
}
document.getElementById("quick-test-voice-btn")?.addEventListener("click", () => testJarvisVoiceSample().catch(() => {}));
document.getElementById("studio-test-voice-btn")?.addEventListener("click", () => testJarvisVoiceSample().catch(() => {}));
document.getElementById("enable-sound-btn")?.addEventListener("click", () => testJarvisVoiceSample().catch(() => {}));
document.getElementById("studio-enable-sound-btn")?.addEventListener("click", () => testJarvisVoiceSample().catch(() => {}));
document.getElementById("quick-stop-btn")?.addEventListener("click", () => stopAllTTS().catch(() => {}));
document.getElementById("studio-stop-btn")?.addEventListener("click", () => stopAllTTS().catch(() => {}));

document.getElementById("voice-speed")?.addEventListener("input", (e) => {
  const s = Number(e.target.value) / 100;
  stateStore.speechSpeed = s;
  document.getElementById("voice-speed-label").textContent = `${s.toFixed(1)}x`;
});
document.getElementById("voice-speed")?.addEventListener("change", (e) => {
  saveVoicePreferences({ speech_speed: Number(e.target.value) / 100 });
});
document.getElementById("mic-sensitivity")?.addEventListener("input", (e) => {
  const s = Number(e.target.value) / 100;
  stateStore.micSensitivity = s;
  document.getElementById("mic-sens-label").textContent = `${s.toFixed(1)}x`;
});
document.getElementById("mic-sensitivity")?.addEventListener("change", (e) => {
  saveVoicePreferences({ mic_sensitivity: Number(e.target.value) / 100 });
});
document.getElementById("privacy-mode-toggle")?.addEventListener("change", (e) => {
  stateStore.privacyMode = e.target.checked;
  if (stateStore.privacyMode && stateStore.activeRec) {
    try { stateStore.activeRec.stop(); } catch {}
  }
  saveVoicePreferences({ privacy_mode: e.target.checked });
});
document.getElementById("private-chat-toggle")?.addEventListener("change", (e) => {
  stateStore.privateChat = e.target.checked;
  saveVoicePreferences({ private_chat: e.target.checked });
});
async function confirmPendingDesktop(yes) {
  const p = stateStore.pendingLaptop;
  for (const barId of ["laptop-confirm-bar", "quick-confirm-bar"]) {
    document.getElementById(barId)?.classList.add("hidden");
  }
  stateStore.pendingLaptop = null;
  if (yes && p) await submitVoiceText(p.text, p.source, true);
}
document.getElementById("laptop-confirm-yes")?.addEventListener("click", () => confirmPendingDesktop(true));
document.getElementById("laptop-confirm-no")?.addEventListener("click", () => confirmPendingDesktop(false));
document.getElementById("quick-confirm-yes")?.addEventListener("click", () => confirmPendingDesktop(true));
document.getElementById("quick-confirm-no")?.addEventListener("click", () => confirmPendingDesktop(false));

document.getElementById("voice-volume")?.addEventListener("input", (e) => {
  const v = Number(e.target.value) / 100;
  stateStore.volume = v;
  document.getElementById("voice-volume-label").textContent = `${e.target.value}%`;
  if (stateStore.activeAudio) stateStore.activeAudio.volume = v;
});
document.getElementById("voice-volume")?.addEventListener("change", (e) => {
  saveVoicePreferences({ volume: Number(e.target.value) / 100 });
});

document.getElementById("voice-ai-mode")?.addEventListener("change", (e) => {
  const modeVal = e.target.value;
  saveVoicePreferences({ ai_mode: modeVal });
  updateActiveEngineBadges(modeVal, "", 0, false);
});

async function loadAIStatusBadge() {
  try {
    const pubRes = await fetch("/api/ai/status", { headers: authHeaders(false), credentials: "include" });
    if (!pubRes.ok) return;
    const data = await pubRes.json();
    const voiceMode = document.getElementById("voice-ai-mode");
    if (voiceMode && data.ai_mode) voiceMode.value = data.ai_mode;
    const netBadge = document.getElementById("adv-internet-badge");
    const netDet = document.getElementById("adv-net-detail");
    if (netBadge) {
      netBadge.textContent = data.internet_reachable ? "ONLINE" : "OFFLINE";
      netBadge.className = data.internet_reachable ? "pill pill-ok" : "pill pill-warn";
    }
    if (netDet) netDet.textContent = data.internet_detail || (data.internet_reachable ? "External internet reachable" : "Local network only");
    const olDet = document.getElementById("adv-ollama-detail");
    if (olDet) {
      const mods = (data.installed_ollama_models || []).join(", ") || (data.local_default_model || "llama3.2:1b");
      olDet.textContent = data.offline_ollama_ready ? `Ready: ${mods}` : "Ollama starting / standby";
    }
    const onlinePill = document.getElementById("ai-online-status-pill");
    if (onlinePill) {
      const anyOnline = (data.providers || []).some((p) => p.requires_internet && p.configured);
      const localOk = Boolean(data.offline_ollama_ready);
      if (anyOnline && data.internet_reachable) {
        onlinePill.textContent = `CLOUD (${String(data.preferred_provider || "gemini").toUpperCase()})`;
        onlinePill.className = "pill pill-ok";
      } else if (localOk) {
        onlinePill.textContent = `LOCAL OLLAMA (${data.local_default_model || "llama3.2:1b"})`;
        onlinePill.className = "pill pill-ok";
      } else {
        onlinePill.textContent = "LOCAL RULES";
        onlinePill.className = "pill pill-info";
      }
    }
  } catch {}
}

document.getElementById("continuous-listen-toggle").addEventListener("change", (e) => {
  const enabled = e.target.checked;
  stateStore.continuousListening = enabled;
  saveVoicePreferences({ continuous_listening: enabled });
  if (enabled) startBrowserPTT(true);
  else if (stateStore.activeRec) {
    try { stateStore.activeRec.stop(); } catch {}
  }
});

document.getElementById("fullscreen-voice-btn").addEventListener("click", () => {
  const shell = document.getElementById("voice-studio-shell");
  const isFull = shell.classList.toggle("voice-fullscreen");
  document.getElementById("fullscreen-voice-btn").textContent = isFull ? "Exit Full Screen" : "Full Screen";
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    const shell = document.getElementById("voice-studio-shell");
    if (shell && shell.classList.contains("voice-fullscreen")) {
      shell.classList.remove("voice-fullscreen");
      document.getElementById("fullscreen-voice-btn").textContent = "Full Screen";
    }
    const zoomModal = document.getElementById("circuit-zoom-modal");
    if (zoomModal && !zoomModal.classList.contains("hidden")) {
      zoomModal.classList.add("hidden");
    }
  }
});

document.getElementById("clear-voice-history-btn").addEventListener("click", async () => {
  await apiFetch("/api/voice/history", { method: "DELETE" });
  loadVoiceHistory();
});

async function startMicWaveformMonitor() {
  if (stateStore.waveAnalyser || !navigator.mediaDevices?.getUserMedia) return;
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    const src = audioCtx.createMediaStreamSource(stream);
    const analyser = audioCtx.createAnalyser();
    analyser.fftSize = 128;
    src.connect(analyser);
    stateStore.waveStream = stream;
    stateStore.waveCtx = audioCtx;
    stateStore.waveAnalyser = analyser;
    stateStore.waveData = new Uint8Array(analyser.frequencyBinCount);
  } catch {}
}

function encodeMonoWav(samplesFloat32, sampleRate) {
  const ratio = sampleRate / 16000;
  const outLen = Math.floor(samplesFloat32.length / ratio);
  const buffer = new ArrayBuffer(44 + outLen * 2);
  const view = new DataView(buffer);
  const writeStr = (off, str) => { for (let i = 0; i < str.length; i++) view.setUint8(off + i, str.charCodeAt(i)); };
  writeStr(0, "RIFF");
  view.setUint32(4, 36 + outLen * 2, true);
  writeStr(8, "WAVE");
  writeStr(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, 16000, true);
  view.setUint32(28, 32000, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeStr(36, "data");
  view.setUint32(40, outLen * 2, true);
  for (let i = 0; i < outLen; i++) {
    const s = Math.max(-1, Math.min(1, samplesFloat32[Math.floor(i * ratio)] || 0));
    view.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return new Blob([buffer], { type: "audio/wav" });
}

async function recordOfflineVoskPTT(seconds = 4) {
  if (stateStore.micMuted || stateStore.privacyMode) return alert("Microphone is muted or in privacy mode.");
  if (isEchoGuarded()) return;
  if (!navigator.mediaDevices?.getUserMedia) return alert("Microphone permission/API unavailable in this browser.");

  setVoiceVisualState("listening");
  document.getElementById("live-transcript-text").textContent = `Listening (${seconds}s offline Vosk capture)...`;
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const src = ctx.createMediaStreamSource(stream);
    const proc = ctx.createScriptProcessor(4096, 1, 1);
    const chunks = [];
    proc.onaudioprocess = (ev) => {
      chunks.push(new Float32Array(ev.inputBuffer.getChannelData(0)));
    };
    src.connect(proc);
    proc.connect(ctx.destination);

    await new Promise((r) => setTimeout(r, seconds * 1000));
    proc.disconnect();
    src.disconnect();
    stream.getTracks().forEach((t) => t.stop());

    const totalLen = chunks.reduce((a, c) => a + c.length, 0);
    const merged = new Float32Array(totalLen);
    let offset = 0;
    for (const c of chunks) { merged.set(c, offset); offset += c.length; }
    const wavBlob = encodeMonoWav(merged, ctx.sampleRate);
    await ctx.close();

    setVoiceVisualState("thinking");
    const selLang = document.getElementById("voice-lang")?.value || "en-IN";
    const langCode = selLang === "auto" ? "en" : selLang.split("-")[0];
    const form = new FormData();
    form.append("audio", wavBlob, "ptt.wav");
    form.append("language", langCode);

    const res = await apiFetch("/api/voice/transcribe", { method: "POST", body: form });
    if (res.ok && res.text) {
      document.getElementById("live-transcript-text").textContent = res.text;
      await submitVoiceText(res.text, "offline_vosk_ptt");
    } else {
      document.getElementById("live-transcript-text").textContent = res.error || "No speech detected cleanly.";
      setVoiceVisualState("idle");
    }
  } catch (err) {
    setVoiceVisualState("idle");
    alert(`Offline mic error: ${err.message}`);
  }
}

function startBrowserPTT(continuousMode = false) {
  if (stateStore.micMuted || stateStore.privacyMode) return alert("Microphone is muted or in privacy mode.");
  if (isEchoGuarded()) return;
  const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SpeechRec) {
    return recordOfflineVoskPTT(4);
  }
  if (stateStore.activeRec) {
    try { stateStore.activeRec.stop(); } catch {}
  }
  startMicWaveformMonitor();

  const rec = new SpeechRec();
  stateStore.activeRec = rec;
  const selLang = document.getElementById("voice-lang")?.value || "auto";
  rec.lang = selLang === "auto" ? "en-IN" : selLang;
  rec.interimResults = true;
  rec.continuous = Boolean(continuousMode);
  setVoiceVisualState("listening");

  rec.onresult = (ev) => {
    if (isEchoGuarded()) return;
    let interim = "";
    let finalText = "";
    for (let i = ev.resultIndex; i < ev.results.length; i++) {
      const t = ev.results[i][0].transcript;
      if (ev.results[i].isFinal) finalText += t;
      else interim += t;
    }
    document.getElementById("live-transcript-text").textContent = finalText || interim;
    if (finalText.trim()) {
      const inSession = stateStore.sessionActive && Date.now() < stateStore.sessionUntil;
      if (continuousMode && !inSession && !/jarvis|ಜಾರ್ವಿಸ್|जार्विस|nova|ನೋವಾ|नोवा/i.test(finalText)) {
        return; // Standby mode waits for JARVIS wake word outside the 10-minute active session
      }
      submitVoiceText(finalText.trim(), continuousMode ? (inSession ? "browser_session" : "browser_wake") : "browser_ptt").catch((err) => alert(err.message));
    }
  };
  rec.onerror = () => {
    setVoiceVisualState("idle");
  };
  rec.onend = () => {
    stateStore.activeRec = null;
    if (stateStore.continuousListening && !stateStore.micMuted && !stateStore.privacyMode && !isEchoGuarded()) {
      setTimeout(() => startBrowserPTT(true), 500);
    } else if (stateStore.voiceState === "listening") {
      setVoiceVisualState("idle");
    }
  };
  rec.start();
}

document.getElementById("nova-orb")?.addEventListener("click", () => startBrowserPTT(false));
document.getElementById("voice-studio-orb")?.addEventListener("click", () => startBrowserPTT(false));
document.getElementById("tg-link-test-btn")?.addEventListener("click", async () => {
  const tokEl = document.getElementById("tg-bot-token-input");
  const detEl = document.getElementById("tg-status-detail");
  const rawTok = (tokEl?.value || "").trim();
  if (!rawTok) {
    alert("Paste your NEW rotated @BotFather token first (after sending /start to your bot).");
    return;
  }
  try {
    if (detEl) detEl.textContent = "Saving token locally and checking Telegram /start chat...";
    await apiFetch("/api/telegram/config", {
      method: "PUT",
      body: JSON.stringify({ bot_token: rawTok, enabled: true, emergency_alerts_enabled: true }),
    });
    if (tokEl) tokEl.value = "";
    const disc = await apiFetch("/api/telegram/discover-chat", { method: "POST" });
    const chats = disc.chats || [];
    if (!chats.length) {
      if (detEl) detEl.textContent = "Token saved! Now open your bot in Telegram, press Start (/start), then click Link & Test or Send Report Now.";
      alert("No /start message found yet. Open your bot on Telegram, tap Start (/start), then click Link & Test again.");
      return;
    }
    await apiFetch("/api/telegram/config", {
      method: "PUT",
      body: JSON.stringify({ chat_id: String(chats[0].chat_id), enabled: true, emergency_alerts_enabled: true }),
    });
    const testRes = await apiFetch("/api/telegram/test", { method: "POST" });
    const st = await apiFetch("/api/state");
    renderState(st);
    alert(testRes.ok ? `Linked to @${chats[0].username || chats[0].first_name} and sent welcome message!` : `Linked, test result: ${testRes.reason || "failed"}`);
  } catch (e) {
    if (tokEl) tokEl.value = "";
    if (detEl) detEl.textContent = `Telegram setup error: ${e.message}`;
    alert(e.message);
  }
});

document.getElementById("tg-send-now-btn")?.addEventListener("click", async () => {
  try {
    const res = await apiFetch("/api/telegram/report-now", { method: "POST" });
    alert(res.sent ? "5-minute SmartRoom report sent to Telegram!" : `Report status: ${res.reason || "queued/disabled"}`);
    const st = await apiFetch("/api/state");
    renderState(st);
  } catch (e) {
    alert(e.message);
  }
});
document.getElementById("ack-emergency-btn")?.addEventListener("click", async () => {
  try {
    const s = await apiFetch("/api/emergency/ack", { method: "POST" });
    renderState(s);
  } catch (e) {
    alert(e.message);
  }
});

function renderLocationsList(locations) {
  const listEl = document.getElementById("multi-location-list");
  const selEl = document.getElementById("env-location-select");
  if (!listEl) return;
  if (selEl && selEl.options.length !== locations.length) {
    const prev = selEl.value;
    selEl.innerHTML = "";
    locations.forEach((n) => {
      const opt = document.createElement("option");
      opt.value = n.node_id;
      opt.textContent = `${n.node_id} — ${n.label}`;
      selEl.appendChild(opt);
    });
    if (prev) selEl.value = prev;
  }
  listEl.innerHTML = "";
  if (!locations.length) {
    listEl.innerHTML = '<p class="muted">No monitoring nodes registered yet.</p>';
    return;
  }
  locations.forEach((n) => {
    const snap = n.latest || {};
    const isSimNode = n.node_type === "simulated" || snap.is_simulated;
    const tagCls = n.emergency_active ? "pill pill-err" : n.online ? (isSimNode ? "pill pill-info" : "pill pill-ok") : "pill pill-warn";
    const tagTxt = n.emergency_active ? "EMERGENCY" : !n.online ? "OFFLINE" : isSimNode ? "SIMULATED ONLINE" : "HARDWARE ONLINE";
    const tStr = snap.temperature_c != null ? `${Number(snap.temperature_c).toFixed(1)} °C` : "UNAVAILABLE";
    const gStr = snap.gas_raw != null ? `${snap.gas_raw}/4095` : "UNAVAILABLE";
    const card = document.createElement("div");
    card.className = "card glass";
    card.innerHTML = `
      <div class="card-head">
        <strong>${escapeHtml(n.node_id)}</strong>
        <span class="${tagCls}">${tagTxt}</span>
      </div>
      <p class="muted">${escapeHtml(n.label)} • ${escapeHtml(n.transport || "serial")}</p>
      <p>Temp: <strong>${tStr}</strong> | MQ-135: <strong>${gStr}</strong></p>
      <p class="muted">LED: <strong>${escapeHtml(snap.led_color || (n.online ? "GREEN" : "OFFLINE"))}</strong></p>
    `;
    listEl.appendChild(card);
  });
}

document.getElementById("demo-sim-nodes-btn")?.addEventListener("click", async () => {
  try {
    await apiFetch("/api/locations/demo-sim", { method: "POST" });
    const s = await apiFetch("/api/state");
    renderState(s);
  } catch (e) {
    alert(e.message);
  }
});

async function activateJarvisSession() {
  unlockBrowserAudio();
  const res = await apiFetch("/api/session/activate", { method: "POST" });
  syncSessionState(res.session);
  document.getElementById("nova-last-reply").textContent = res.reply;
  document.getElementById("live-transcript-text").textContent = res.reply;
  await playNovaReplyAudio(res.reply, "en", { fallbackLocalSpeaker: true });
  if (!stateStore.micMuted && !stateStore.privacyMode) {
    startBrowserPTT(true);
  }
}
document.getElementById("quick-activate-btn")?.addEventListener("click", () => activateJarvisSession().catch((e) => alert(e.message)));
document.getElementById("studio-talk-btn")?.addEventListener("click", () => activateJarvisSession().catch((e) => alert(e.message)));
document.getElementById("home-ack-emergency-btn")?.addEventListener("click", () => {
  apiFetch("/api/emergency/ack", { method: "POST" }).then(renderState).catch((e) => alert(e.message));
});
document.getElementById("ack-emergency-btn")?.addEventListener("click", () => {
  apiFetch("/api/emergency/ack", { method: "POST" }).then(renderState).catch((e) => alert(e.message));
});

const circuitImg = document.getElementById("circuit-diagram-img");
const circuitZoomModal = document.getElementById("circuit-zoom-modal");
const openCircuitZoom = () => circuitZoomModal?.classList.remove("hidden");
const closeCircuitZoom = () => circuitZoomModal?.classList.add("hidden");
circuitImg?.addEventListener("click", openCircuitZoom);
circuitImg?.addEventListener("keydown", (e) => {
  if (e.key === "Enter" || e.key === " ") {
    e.preventDefault();
    openCircuitZoom();
  }
});
document.getElementById("circuit-zoom-close")?.addEventListener("click", closeCircuitZoom);
circuitZoomModal?.addEventListener("click", (e) => {
  if (e.target === circuitZoomModal) closeCircuitZoom();
});

/* Rules, History, Alerts, Events, Circuit */
async function loadRules() {
  const rules = await fetch("/api/rules").then((r) => r.json());
  const form = document.getElementById("rules-form");
  Object.entries(rules).forEach(([k, v]) => {
    const el = form.elements[k];
    if (!el) return;
    if (el.type === "checkbox") el.checked = Boolean(v);
    else el.value = v;
  });
}

document.getElementById("rules-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const form = e.target;
  const payload = {};
  for (const el of form.elements) {
    if (!el.name) continue;
    if (el.type === "checkbox") payload[el.name] = el.checked;
    else if (el.type === "number") payload[el.name] = Number(el.value);
    else payload[el.name] = el.value;
  }
  await apiFetch("/api/rules", { method: "PUT", body: JSON.stringify(payload) });
  alert("Automation rules saved.");
});

async function loadHistory() {
  const modeParam = stateStore.latest?.mode ? `&mode=${encodeURIComponent(stateStore.latest.mode)}` : "";
  const data = await fetch(`/api/history?limit=60${modeParam}`).then((r) => r.json());
  const items = data.items || [];
  const chartPts = items.map((r) => ({ t: r.temperature_c, h: r.humidity_pct, g: r.gas_relative_pct }));
  drawSeriesCanvas("history-chart", chartPts);

  const tbody = document.getElementById("history-tbody");
  tbody.innerHTML = items
    .slice()
    .reverse()
    .map(
      (r) => `<tr>
      <td>${IST_SHORT_FMT.format(new Date(r.timestamp))}</td>
      <td>${r.mode}</td>
      <td>${r.temperature_c != null ? Number(r.temperature_c).toFixed(1) : "--"}</td>
      <td>${r.humidity_pct != null ? Number(r.humidity_pct).toFixed(1) : "--"}</td>
      <td>${r.gas_raw != null ? `${r.gas_raw} (${r.mq_mv != null ? Number(r.mq_mv).toFixed(0) : "--"}mV)` : "--"}</td>
      <td>${r.motion_detected ? "Detected" : "Clear"}</td>
      <td>${r.light_on ? "ON" : "OFF"}${r.light_auto === false ? " (MAN)" : ""}</td>
      <td>${r.relay_commanded ? "FAN_ON" : "FAN_OFF"} / ${r.relay_contact_state || "--"}</td>
    </tr>`
    )
    .join("");
}
document.getElementById("refresh-history-btn").addEventListener("click", loadHistory);

async function loadAlerts() {
  const data = await fetch("/api/alerts?limit=30").then((r) => r.json());
  const list = document.getElementById("alerts-list");
  if (!data.items.length) {
    list.innerHTML = `<p class="muted">No alerts recorded.</p>`;
    return;
  }
  list.innerHTML = data.items
    .map(
      (a) => `<div class="list-item">
        <strong>[${a.severity.toUpperCase()}] ${a.code}</strong> — ${a.message}
        <div class="muted mt-8">${formatIST(a.timestamp)} • ${
          a.acknowledged ? "Acknowledged" : `<button class="btn btn-sm btn-primary" onclick="ackAlert(${a.id})">Acknowledge</button>`
        }</div>
      </div>`
    )
    .join("");
}
window.ackAlert = async (id) => {
  await apiFetch(`/api/alerts/${id}/ack`, { method: "POST" });
  loadAlerts();
};
document.getElementById("refresh-alerts-btn").addEventListener("click", loadAlerts);

async function loadEvents() {
  const data = await fetch("/api/events?limit=40").then((r) => r.json());
  const list = document.getElementById("events-list");
  const audit = data.audit || [];
  if (!audit.length) {
    list.innerHTML = `<p class="muted">No device or relay events logged yet.</p>`;
    return;
  }
  list.innerHTML = audit
    .map(
      (ev) => `<div class="list-item">
        <strong>${ev.device.toUpperCase()} -> ${ev.command}</strong> <span class="pill pill-info">${ev.actor} (${ev.mode})</span>
        <div class="muted mt-8">${formatIST(ev.timestamp)}${ev.detail ? ` • ${ev.detail}` : ""}</div>
      </div>`
    )
    .join("");
}
document.getElementById("refresh-events-btn").addEventListener("click", loadEvents);

async function loadVoiceHistory() {
  const data = await fetch("/api/voice/history?limit=30").then((r) => r.json());
  const list = document.getElementById("voice-history-list");
  if (!data.items.length) {
    list.innerHTML = `<p class="muted">No conversation messages yet, Sir.</p>`;
    return;
  }
  list.innerHTML = data.items
    .slice()
    .reverse()
    .map(
      (v) => `<div class="list-item">
        <div><strong>Sir:</strong> ${escapeHtml(v.transcript)}</div>
        <div class="muted mt-8"><strong>JARVIS:</strong> ${escapeHtml(stripTechnicalForSpeech(v.reply))}</div>
      </div>`
    )
    .join("");
}

document.addEventListener("visibilitychange", () => {
  document.body.classList.toggle("tab-hidden", document.hidden);
  if (!document.hidden) {
    if (!stateStore.waveRaf) drawVoiceWaveformLoop();
    if (stateStore.chartPoints.length >= 2) drawSeriesCanvas("live-chart", stateStore.chartPoints);
    if ((fanAnimator.targetOn || fanAnimator.speed > 0) && !fanAnimator.rafId) {
      fanAnimator.lastTs = 0;
      fanAnimator.rafId = requestAnimationFrame(stepFanAnimation);
    }
  }
});

/* WebSocket Live Feed */
function connectWebSocket() {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  const ws = new WebSocket(`${proto}//${location.host}/ws/live`);
  ws.onopen = () => { document.getElementById("ws-status").textContent = "Live"; };
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.type === "state") renderState(msg.data);
    if (msg.type === "session_timeout" && msg.message) {
      syncSessionState(msg.data);
      document.getElementById("nova-last-reply").textContent = msg.message;
      document.getElementById("live-transcript-text").textContent = msg.message;
      playNovaReplyAudio(msg.message, "en");
    }
  };
  ws.onclose = () => {
    document.getElementById("ws-status").textContent = "Reconnecting...";
    setTimeout(connectWebSocket, 2500);
  };
}

async function loadMemories() {
  const data = await fetch("/api/memory").then((r) => r.json());
  const list = document.getElementById("memory-list");
  if (!list) return;
  const items = data.items || [];
  if (!items.length) {
    list.innerHTML = `<p class="muted">No personal memories stored yet.</p>`;
    return;
  }
  list.innerHTML = items
    .map(
      (m) => `<div class="list-item" style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
        <div><strong>${m.mem_key}</strong> <span class="pill pill-info">${m.category}</span><div class="muted">${m.mem_value || "(empty)"}</div></div>
        <button class="btn btn-sm btn-danger" onclick="deleteMemoryItem(${m.id})">Delete</button>
      </div>`
    )
    .join("");
}
window.deleteMemoryItem = async (id) => {
  await apiFetch(`/api/memory/${id}`, { method: "DELETE" });
  loadMemories();
};
document.getElementById("refresh-memory-btn")?.addEventListener("click", loadMemories);
document.getElementById("memory-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const k = document.getElementById("mem-key").value.trim();
  const v = document.getElementById("mem-val").value.trim();
  if (!k) return;
  await apiFetch("/api/memory", { method: "PUT", body: JSON.stringify({ mem_key: k, category: "user", mem_value: v }) });
  document.getElementById("mem-key").value = "";
  document.getElementById("mem-val").value = "";
  loadMemories();
});

/* Boot */
function handleInitialOrHashRoute() {
  const h = (location.hash || "").replace(/^#/, "").toLowerCase();
  if (!h) return;
  navigateToSection(h);
}
window.addEventListener("hashchange", handleInitialOrHashRoute);
handleInitialOrHashRoute();
setVoiceVisualState("ready");
setInterval(renderSessionCountdown, 1000);
fetch("/api/state").then((r) => r.json()).then(renderState).catch(() => {});
fetch("/api/voice/preferences").then((r) => r.json()).then(applyPreferencesToUI).catch(() => {});
syncAuthStatus().catch(() => {});
loadAIStatusBadge().catch(() => {});
setInterval(() => loadAIStatusBadge().catch(() => {}), 12000);
loadRules().catch(() => {});
connectWebSocket();
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}
