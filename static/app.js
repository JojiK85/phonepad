(() => {
  "use strict";

  const STORAGE_KEY = "phonepad_settings_v2";
  const DEFAULT_SETTINGS = {
    cameraStyle: "touchpad", // "touchpad" | "stick"
    carSteerMode: "gyro",    // "gyro" | "wheel" | "touch" | "stick"
    carAutoGas: false,
    sensitivity: 1.3,
    gyroSensitivity: 1.4,
    tapShoot: false,
    autoSprint: false,
    invertY: false,
    haptics: true,
    showHints: true,
  };

  function loadSettings() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      return raw ? { ...DEFAULT_SETTINGS, ...JSON.parse(raw) } : { ...DEFAULT_SETTINGS };
    } catch {
      return { ...DEFAULT_SETTINGS };
    }
  }

  function saveSettings(s) {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(s));
    } catch {
      // Ignore storage restrictions
    }
  }

  const settings = loadSettings();
  let ws = null;
  let reconnectTimer = null;
  let pingTimer = null;
  let serverMode = "kbm";
  let xboxAvailable = false;
  let xboxReason = "";
  let httpsPort = 8766;
  let gyroMode = "off"; // "off" | "l2" | "on"
  let l2Held = false;
  let gyroEventsSeen = false;
  let gyroRotationRateSeen = false;
  let gyroHintTimer = null;
  let wakeLock = null;
  let viewMode = "trackpad"; // "gamepad" | "car" | "trackpad"

  // DOM refs
  const connPill = document.getElementById("connPill");
  const connText = document.getElementById("connText");
  const pingText = document.getElementById("pingText");
  const modeXboxBtn = document.getElementById("modeXboxBtn");
  const modeKbmBtn = document.getElementById("modeKbmBtn");
  const gyroBtn = document.getElementById("gyroBtn");
  const gyroStateLabel = document.getElementById("gyroStateLabel");
  const viewTabs = document.querySelectorAll(".view-tab");
  const rotateBtn = document.getElementById("rotateBtn");
  const fullscreenBtn = document.getElementById("fullscreenBtn");
  const reloadPageBtn = document.getElementById("reloadPageBtn");
  const settingsBtn = document.getElementById("settingsBtn");
  const settingsModal = document.getElementById("settingsModal");
  const closeSettingsBtn = document.getElementById("closeSettingsBtn");
  const gamepadView = document.getElementById("gamepadView");
  const carView = document.getElementById("carView");
  const trackpadView = document.getElementById("trackpadView");
  const trackpadCol = document.getElementById("trackpadCol");
  const quickKeyboardCol = document.getElementById("quickKeyboardCol");
  const fullKbPanel = document.getElementById("fullKbPanel");
  const openFullKbBtn = document.getElementById("openFullKbBtn");
  const closeFullKbBtn = document.getElementById("closeFullKbBtn");
  const fullKbClearModsBtn = document.getElementById("fullKbClearModsBtn");
  const fullKbModStatus = document.getElementById("fullKbModStatus");
  const carModeBtns = document.querySelectorAll("[data-car-steer]");
  const carTouchSteer = document.getElementById("carTouchSteer");
  const carStickBox = document.getElementById("carStickBox");
  const carWheelBox = document.getElementById("carWheelBox");
  const touchWheel = document.getElementById("touchWheel");
  const touchWheelSvg = document.getElementById("touchWheelSvg");
  const carLeftBrakeBtn = document.getElementById("carLeftBrakeBtn");
  const carRightBrakeBtn = document.getElementById("carRightBrakeBtn");
  const carGasBtn = document.getElementById("carGasBtn");
  const carAutoGasBtn = document.getElementById("carAutoGasBtn");
  const carAutoGasLabel = document.getElementById("carAutoGasLabel");
  const carWheelVisual = document.getElementById("carWheelVisual");
  const carSteerText = document.getElementById("carSteerText");
  const lookZone = document.getElementById("lookZone");
  const lookRipple = document.getElementById("lookRipple");
  const rightStickWrap = document.getElementById("rightStickWrap");
  const sprintBadge = document.getElementById("sprintBadge");
  const xboxStatusNote = document.getElementById("xboxStatusNote");
  const manualHostInput = document.getElementById("manualHostInput");
  const connectHostBtn = document.getElementById("connectHostBtn");
  const scanHostsBtn = document.getElementById("scanHostsBtn");
  const activeHostInfo = document.getElementById("activeHostInfo");
  const toastEl = document.getElementById("toast");

  const camTouchpadBtn = document.getElementById("camTouchpadBtn");
  const camStickBtn = document.getElementById("camStickBtn");
  const sensSlider = document.getElementById("sensSlider");
  const sensVal = document.getElementById("sensVal");
  const gyroSensSlider = document.getElementById("gyroSensSlider");
  const gyroSensVal = document.getElementById("gyroSensVal");
  const tapShootChk = document.getElementById("tapShootChk");
  const autoSprintChk = document.getElementById("autoSprintChk");
  const invertYChk = document.getElementById("invertYChk");
  const hapticsChk = document.getElementById("hapticsChk");
  const hintsChk = document.getElementById("hintsChk");
  const panicReleaseBtn = document.getElementById("panicReleaseBtn");
  const exitServerBtn = document.getElementById("exitServerBtn");

  let toastTimer = null;
  function showToast(msg, durationMs = 2600) {
    toastEl.textContent = msg;
    toastEl.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toastEl.classList.add("hidden"), durationMs);
  }

  function send(obj) {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify(obj));
    }
  }

  function vibrate(pattern) {
    if (!settings.haptics) return;
    if (window.PhonePadNative && typeof window.PhonePadNative.vibrate === "function") {
      const ms = Array.isArray(pattern) ? Number(pattern[0] || 12) : Number(pattern || 10);
      if (ms > 0) window.PhonePadNative.vibrate(ms);
      return;
    }
    if (typeof navigator.vibrate !== "function") return;
    try {
      navigator.vibrate(pattern);
    } catch {
      // Ignore browser blocks
    }
  }

  function syncSettingsToUI() {
    camTouchpadBtn.classList.toggle("active", settings.cameraStyle === "touchpad");
    camStickBtn.classList.toggle("active", settings.cameraStyle === "stick");
    lookZone.classList.toggle("hidden", settings.cameraStyle !== "touchpad");
    rightStickWrap.classList.toggle("hidden", settings.cameraStyle !== "stick");

    sensSlider.value = String(settings.sensitivity);
    sensVal.textContent = `${Number(settings.sensitivity).toFixed(1)}x`;
    gyroSensSlider.value = String(settings.gyroSensitivity);
    gyroSensVal.textContent = `${Number(settings.gyroSensitivity).toFixed(1)}x`;

    tapShootChk.checked = Boolean(settings.tapShoot);
    autoSprintChk.checked = Boolean(settings.autoSprint);
    invertYChk.checked = Boolean(settings.invertY);
    hapticsChk.checked = Boolean(settings.haptics);
    hintsChk.checked = Boolean(settings.showHints);
    document.body.classList.toggle("hide-hints", !settings.showHints);
  }

  function pushConfig() {
    send({
      t: "cfg",
      autoSprint: settings.autoSprint,
      sensitivity: Number(settings.sensitivity),
      invertY: Boolean(settings.invertY),
    });
  }

  function updateModeUI() {
    modeXboxBtn.classList.toggle("active", serverMode === "xbox");
    modeKbmBtn.classList.toggle("active", serverMode === "kbm");
    modeXboxBtn.classList.toggle("unavailable", !xboxAvailable);
    if (xboxAvailable) {
      xboxStatusNote.textContent = "Xbox 360 mode: ViGEmBus driver ready (analog sticks + triggers + rumble active).";
    } else {
      xboxStatusNote.textContent = `Xbox 360 mode unavailable: ${xboxReason || "ViGEmBus driver not installed. KB+M works out of the box."}`;
    }
  }

  // Smart Multi-Transport Connection (Wi-Fi / USB / Bluetooth / mDNS / Native UDP)
  const isNativeApp = Boolean(window.PhonePadNative);
  const HOSTS_STORAGE_KEY = "phonepad_hosts_v1";
  let httpPort = location.protocol === "http:" && location.port ? Number(location.port) : 8765;
  let activeHost = location.hostname || "10.10.94.139";
  let isScanning = false;
  let candidateQueue = [];
  let lastPhoneIps = [];

  function loadKnownHosts() {
    try {
      const saved = JSON.parse(localStorage.getItem(HOSTS_STORAGE_KEY) || "[]");
      return Array.isArray(saved) ? saved : [];
    } catch {
      return [];
    }
  }

  function rememberHosts(newHosts) {
    const defaults = [
      location.hostname,
      "10.10.94.139",
      "phonepad.local",
      "192.168.137.1",
      "192.168.42.129",
      "192.168.44.1",
      "127.0.0.1",
    ];
    const merged = [];
    for (const h of [...newHosts, ...loadKnownHosts(), ...defaults]) {
      if (typeof h === "string" && h.trim() && !merged.includes(h.trim())) {
        merged.push(h.trim());
      }
    }
    try {
      localStorage.setItem(HOSTS_STORAGE_KEY, JSON.stringify(merged.slice(0, 16)));
    } catch {
      // ignore
    }
    return merged;
  }

  function hostPortForProtocol(host) {
    if (location.protocol === "https:") {
      return `${host}:${httpsPort}`;
    }
    return `${host}:${httpPort}`;
  }

  function formatScanHint() {
    if (lastPhoneIps.length === 0) {
      return `Searching PC (${activeHost}:8765)... Turn on Wi-Fi, Hotspot or USB Tethering & run start.bat on PC`;
    }
    return `No PC answered from phone IP ${lastPhoneIps.join(", ")}. Ensure start.bat is running on PC (or use Hotspot / USB)`;
  }

  function setConnState(state, customHint = "") {
    connPill.classList.remove("connected", "disconnected");
    if (state === "connected") {
      connPill.classList.add("connected");
      connText.textContent = "Connected";
      activeHostInfo.textContent = `Connected to ${activeHost}:${httpPort}`;
    } else if (state === "disconnected") {
      connPill.classList.add("disconnected");
      connText.textContent = "Scanning";
      pingText.textContent = "-- ms";
      activeHostInfo.textContent = customHint || formatScanHint();
    } else {
      connText.textContent = "Connecting";
      activeHostInfo.textContent = `Connecting to ${activeHost}:${httpPort}...`;
    }
  }

  async function probeHost(host) {
    if (!host) return null;
    const proto = location.protocol === "https:" ? "https:" : "http:";
    const targetPort = location.protocol === "https:" ? httpsPort : httpPort;
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 1100);
    try {
      const resp = await fetch(`${proto}//${host}:${targetPort}/api/status`, {
        signal: ctrl.signal,
        cache: "no-store",
      });
      if (resp.ok) {
        const data = await resp.json();
        const found = [];
        if (data.mdnsHost) found.push(data.mdnsHost);
        if (data.hostname) found.push(data.hostname);
        if (Array.isArray(data.addresses)) {
          for (const a of data.addresses) {
            if (a && a.ip && a.category !== "apipa" && a.category !== "virtual") {
              found.push(a.ip);
            }
          }
        }
        rememberHosts([host, ...found]);
        return host;
      }
    } catch {
      // Host unreachable
    } finally {
      clearTimeout(timer);
    }
    return null;
  }

  window.__onNativeDiscovered = (payload) => {
    const ips = Array.isArray(payload)
      ? payload
      : Array.isArray(payload?.hosts)
        ? payload.hosts
        : [];
    if (payload && Array.isArray(payload.localIps)) {
      lastPhoneIps = payload.localIps.filter((x) => typeof x === "string" && x);
    }
    if (ips.length === 0) {
      if (!ws || ws.readyState !== WebSocket.OPEN) {
        setConnState("disconnected", formatScanHint());
      }
      return;
    }
    rememberHosts(ips);
    candidateQueue = ips.slice(1);
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      activeHost = ips[0];
      manualHostInput.value = activeHost;
      isScanning = false;
      connectWS(activeHost);
    }
  };

  async function autoScanAndConnect() {
    if (isScanning) return;
    isScanning = true;
    clearTimeout(reconnectTimer);
    setConnState("disconnected", `Scanning Wi-Fi, USB & Hotspot for PC (${activeHost}:8765)...`);
    const candidates = rememberHosts([activeHost]);
    if (isNativeApp && typeof window.PhonePadNative.discoverHostsAsync === "function") {
      try {
        window.PhonePadNative.discoverHostsAsync(JSON.stringify(candidates));
      } catch {
        try {
          window.PhonePadNative.discoverHostsAsync();
        } catch {
          // Ignore native async discovery error
        }
      }
    }
    try {
      const checks = candidates.map((h) =>
        probeHost(h).then((okHost) => (okHost ? okHost : Promise.reject(new Error("unreachable"))))
      );
      const winner = await Promise.any(checks);
      if (winner) {
        activeHost = winner;
        manualHostInput.value = winner;
        isScanning = false;
        connectWS(winner);
        return;
      }
    } catch {
      // Native Java HTTP/UDP/LAN scan callback or retry handles it
    }
    isScanning = false;
    setConnState("disconnected", formatScanHint());
    reconnectTimer = setTimeout(() => {
      if (!ws || ws.readyState !== WebSocket.OPEN) {
        autoScanAndConnect();
      }
    }, 2400);
  }

  function connectWS(targetHost = activeHost) {
    clearTimeout(reconnectTimer);
    if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
      try {
        ws.close();
      } catch {
        // ignore
      }
    }
    activeHost = targetHost || location.hostname || "10.10.94.139";
    setConnState("connecting");
    const wsProto = location.protocol === "https:" ? "wss" : "ws";
    const sock = new WebSocket(`${wsProto}://${hostPortForProtocol(activeHost)}/ws`);
    ws = sock;

    let opened = false;
    let lastServerReplyTs = Date.now();
    const retryNextOrScan = () => {
      if (candidateQueue.length > 0) {
        const nextHost = candidateQueue.shift();
        if (nextHost && nextHost !== activeHost) {
          connectWS(nextHost);
          return;
        }
      }
      autoScanAndConnect();
    };

    const connectTimeout = setTimeout(() => {
      if (!opened && sock === ws && sock.readyState !== WebSocket.OPEN) {
        try {
          sock.close();
        } catch {
          // ignore
        }
        retryNextOrScan();
      }
    }, 1800);

    sock.addEventListener("open", () => {
      if (sock !== ws) return;
      opened = true;
      lastServerReplyTs = Date.now();
      candidateQueue = [];
      clearTimeout(connectTimeout);
      rememberHosts([activeHost]);
      manualHostInput.value = activeHost;
      setConnState("connected");
      pushConfig();
      clearInterval(pingTimer);
      send({ t: "ping", ts: performance.now() });
      pingTimer = setInterval(() => {
        if (sock !== ws) return;
        if (Date.now() - lastServerReplyTs > 3500) {
          try {
            sock.close();
          } catch {
            // ignore
          }
          return;
        }
        send({ t: "ping", ts: performance.now() });
      }, 1000);
    });

    sock.addEventListener("message", (ev) => {
      if (sock !== ws) return;
      lastServerReplyTs = Date.now();
      let msg;
      try {
        msg = JSON.parse(ev.data);
      } catch {
        return;
      }
      if (msg.t === "pong" && typeof msg.ts === "number") {
        const rtt = Math.max(0, Math.round(performance.now() - msg.ts));
        pingText.textContent = `${rtt} ms`;
      } else if (msg.t === "status") {
        serverMode = msg.mode || "kbm";
        xboxAvailable = Boolean(msg.xboxAvailable);
        xboxReason = msg.xboxReason || "";
        if (msg.httpPort) httpPort = Number(msg.httpPort);
        if (msg.httpsPort) httpsPort = Number(msg.httpsPort);
        const discovered = [];
        if (msg.mdnsHost) discovered.push(msg.mdnsHost);
        if (msg.hostname) discovered.push(msg.hostname);
        if (Array.isArray(msg.ips)) discovered.push(...msg.ips);
        if (discovered.length > 0) rememberHosts(discovered);
        updateModeUI();
        if (msg.toast) {
          showToast(msg.toast, 3000);
        }
      } else if (msg.t === "rumble") {
        if (settings.haptics && typeof navigator.vibrate === "function") {
          const strength = Math.max(Number(msg.large || 0), Number(msg.small || 0));
          if (strength <= 5) {
            navigator.vibrate(0);
          } else {
            const ms = Math.round(12 + (strength / 255) * 45);
            navigator.vibrate(ms);
          }
        }
      }
    });

    const onDrop = () => {
      if (sock !== ws) return;
      clearTimeout(connectTimeout);
      clearInterval(pingTimer);
      setConnState("disconnected");
      resetAllLocalControls();
      retryNextOrScan();
    };

    sock.addEventListener("close", onDrop);
    sock.addEventListener("error", () => {
      try {
        sock.close();
      } catch {
        // ignore
      }
    });
  }

  // Service Worker (skipped inside native Android APK)
  if (!isNativeApp && "serviceWorker" in navigator && location.protocol !== "file:") {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }

  connPill.addEventListener("click", () => {
    settingsModal.classList.remove("hidden");
    syncCarAutoGas();
  });
  connectHostBtn.addEventListener("click", () => {
    const raw = manualHostInput.value.trim().replace(/^https?:\/\//i, "").split(":")[0].split("/")[0];
    if (!raw) return;
    rememberHosts([raw]);
    connectWS(raw);
    showToast(`Connecting to ${raw}...`, 2200);
  });
  scanHostsBtn.addEventListener("click", () => {
    showToast("Scanning Wi-Fi, USB & Bluetooth IPs...", 2200);
    autoScanAndConnect();
  });

  // Mode buttons
  modeXboxBtn.addEventListener("click", () => {
    send({ t: "mode", mode: "xbox" });
  });
  modeKbmBtn.addEventListener("click", () => {
    send({ t: "mode", mode: "kbm" });
  });

  // Car Auto-Accelerate state (pauses while Brake or Reverse is held, then resumes)
  let carGasHeld = false;
  let carBrakeHeld = false;
  let carStickReversing = false;
  let carPauseHeld = false;
  let sentGasState = false;

  function syncCarAutoGas() {
    const enabled = Boolean(settings.carAutoGas);
    carAutoGasLabel.textContent = enabled ? "On" : "Off";
    carAutoGasBtn.classList.toggle("active", enabled);

    const modalOpen = !settingsModal.classList.contains("hidden");
    const autoActive =
      viewMode === "car" &&
      enabled &&
      !carBrakeHeld &&
      !carStickReversing &&
      !carPauseHeld &&
      !modalOpen;
    const wantGas = carGasHeld || autoActive;

    carGasBtn.classList.toggle("auto-on", autoActive && !carGasHeld);
    if (wantGas !== sentGasState) {
      sentGasState = wantGas;
      send({ t: "btn", id: "CAR_GAS", down: wantGas });
    }
  }

  carAutoGasBtn.addEventListener("click", () => {
    settings.carAutoGas = !settings.carAutoGas;
    saveSettings(settings);
    vibrate(10);
    syncCarAutoGas();
  });

  // View tabs: Gamepad | Car | KB+M
  function applyCarSteerUI() {
    const mode = settings.carSteerMode || "gyro";
    carModeBtns.forEach((b) => b.classList.toggle("active", b.dataset.carSteer === mode));
    carWheelBox.classList.toggle("hidden", mode !== "wheel");
    carTouchSteer.classList.toggle("hidden", mode !== "touch");
    carStickBox.classList.toggle("hidden", mode !== "stick");
    // Split-Thumb Ergonomics:
    // - Gyro: Brake on Left, Gas on Right
    // - Wheel / Touch / Pad: Steering on Left, Brake + Gas on Right
    carLeftBrakeBtn.classList.toggle("hidden", mode !== "gyro");
    carRightBrakeBtn.classList.toggle("hidden", mode === "gyro");
    if (viewMode === "car" && mode === "gyro") {
      ensureMotionListener();
    } else {
      smoothGx = null;
      smoothGy = null;
      sendSteer(0);
    }
    syncCarAutoGas();
  }

  function setViewMode(nextView) {
    viewMode = nextView;
    viewTabs.forEach((tab) => tab.classList.toggle("active", tab.dataset.view === viewMode));
    gamepadView.classList.toggle("hidden", viewMode !== "gamepad");
    carView.classList.toggle("hidden", viewMode !== "car");
    trackpadView.classList.toggle("hidden", viewMode !== "trackpad");
    gyroBtn.classList.toggle("hidden", viewMode !== "gamepad");
    resetAllLocalControls();
    send({ t: "release" });
    applyCarSteerUI();
  }

  viewTabs.forEach((tab) => {
    tab.addEventListener("click", () => setViewMode(tab.dataset.view));
  });

  carModeBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      settings.carSteerMode = btn.dataset.carSteer;
      saveSettings(settings);
      resetAllLocalControls();
      send({ t: "release" });
      applyCarSteerUI();
    });
  });

  // Fullscreen + WakeLock (works in both Portrait and Landscape)
  let nativeFullscreen = false;
  async function enterFullscreenAndWakeLock() {
    if (isNativeApp && typeof window.PhonePadNative.setFullscreen === "function") {
      nativeFullscreen = !nativeFullscreen;
      window.PhonePadNative.setFullscreen(nativeFullscreen);
      fullscreenBtn.classList.toggle("active", nativeFullscreen);
      return;
    }
    try {
      if (!document.fullscreenElement) {
        await document.documentElement.requestFullscreen({ navigationUI: "hide" });
      }
    } catch {
      // Ignore fullscreen denial
    }
    if ("wakeLock" in navigator && !wakeLock) {
      try {
        wakeLock = await navigator.wakeLock.request("screen");
        wakeLock.addEventListener("release", () => {
          wakeLock = null;
        });
      } catch {
        // Ignore wakeLock denial
      }
    }
    fullscreenBtn.classList.toggle("active", Boolean(document.fullscreenElement));
  }

  fullscreenBtn.addEventListener("click", () => {
    if (!isNativeApp && document.fullscreenElement) {
      document.exitFullscreen().catch(() => {});
      fullscreenBtn.classList.remove("active");
    } else {
      enterFullscreenAndWakeLock();
    }
  });
  reloadPageBtn.addEventListener("click", () => {
    send({ t: "release" });
    location.reload();
  });
  rotateBtn.addEventListener("click", async () => {
    vibrate(10);
    if (isNativeApp && typeof window.PhonePadNative.toggleOrientation === "function") {
      const next = window.PhonePadNative.toggleOrientation();
      showToast(`Switched to ${next} view`, 1600);
      return;
    }
    try {
      const isLandscape = window.innerWidth > window.innerHeight;
      if (screen.orientation && typeof screen.orientation.lock === "function") {
        await screen.orientation.lock(isLandscape ? "portrait" : "landscape");
      }
    } catch {
      showToast("Rotate your phone or allow screen rotation", 2200);
    }
  });

  // Settings Modal
  settingsBtn.addEventListener("click", () => {
    settingsModal.classList.remove("hidden");
    syncCarAutoGas();
  });
  closeSettingsBtn.addEventListener("click", () => {
    settingsModal.classList.add("hidden");
    syncCarAutoGas();
  });
  settingsModal.addEventListener("click", (e) => {
    if (e.target === settingsModal) {
      settingsModal.classList.add("hidden");
      syncCarAutoGas();
    }
  });

  camTouchpadBtn.addEventListener("click", () => {
    settings.cameraStyle = "touchpad";
    saveSettings(settings);
    syncSettingsToUI();
  });
  camStickBtn.addEventListener("click", () => {
    settings.cameraStyle = "stick";
    saveSettings(settings);
    syncSettingsToUI();
  });

  sensSlider.addEventListener("input", () => {
    settings.sensitivity = Number(sensSlider.value);
    sensVal.textContent = `${settings.sensitivity.toFixed(1)}x`;
    saveSettings(settings);
    pushConfig();
  });
  gyroSensSlider.addEventListener("input", () => {
    settings.gyroSensitivity = Number(gyroSensSlider.value);
    gyroSensVal.textContent = `${settings.gyroSensitivity.toFixed(1)}x`;
    saveSettings(settings);
  });
  tapShootChk.addEventListener("change", () => {
    settings.tapShoot = tapShootChk.checked;
    saveSettings(settings);
  });
  autoSprintChk.addEventListener("change", () => {
    settings.autoSprint = autoSprintChk.checked;
    saveSettings(settings);
    pushConfig();
  });
  invertYChk.addEventListener("change", () => {
    settings.invertY = invertYChk.checked;
    saveSettings(settings);
    pushConfig();
  });
  hapticsChk.addEventListener("change", () => {
    settings.haptics = hapticsChk.checked;
    saveSettings(settings);
  });
  hintsChk.addEventListener("change", () => {
    settings.showHints = hintsChk.checked;
    saveSettings(settings);
    syncSettingsToUI();
  });
  panicReleaseBtn.addEventListener("click", () => {
    resetAllLocalControls();
    send({ t: "release" });
    settingsModal.classList.add("hidden");
  });

  let exitArmedUntil = 0;
  let exitResetTimer = null;
  exitServerBtn.addEventListener("click", async () => {
    const now = Date.now();
    if (now > exitArmedUntil) {
      exitArmedUntil = now + 3500;
      exitServerBtn.textContent = "Tap Again to Stop PhonePad on PC";
      clearTimeout(exitResetTimer);
      exitResetTimer = setTimeout(() => {
        exitServerBtn.textContent = "Exit PhonePad Server (PC)";
      }, 3600);
      return;
    }
    clearTimeout(exitResetTimer);
    exitArmedUntil = 0;
    exitServerBtn.textContent = "Stopping PhonePad...";
    resetAllLocalControls();
    send({ t: "shutdown" });
    try {
      await fetch(`${location.protocol}//${hostPortForProtocol(activeHost)}/api/shutdown`, {
        method: "POST",
      });
    } catch {
      // Server may have already closed
    }
    settingsModal.classList.add("hidden");
    showToast("PhonePad server stopped on PC", 4000);
  });

  // Multi-touch Button Binding (PointerEvents + setPointerCapture)
  const resetCallbacks = [];

  function bindButton(el) {
    const id = el.dataset.btn;
    let pointerId = null;

    const release = () => {
      if (pointerId === null) return;
      pointerId = null;
      el.classList.remove("pressed");
      if (id === "L2") l2Held = false;
      if (id === "CAR_GAS") {
        carGasHeld = false;
        syncCarAutoGas();
        return;
      }
      if (id === "CAR_BRAKE") {
        carBrakeHeld = false;
        send({ t: "btn", id, down: false });
        syncCarAutoGas();
        return;
      }
      if (id === "START") {
        carPauseHeld = false;
        send({ t: "btn", id, down: false });
        syncCarAutoGas();
        return;
      }
      send({ t: "btn", id, down: false });
    };

    el.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (pointerId !== null) return;
      pointerId = e.pointerId;
      try {
        el.setPointerCapture(e.pointerId);
      } catch {
        // ignore
      }
      el.classList.add("pressed");
      vibrate(10);
      if (id === "L2") l2Held = true;
      if (id === "CAR_GAS") {
        carGasHeld = true;
        syncCarAutoGas();
        return;
      }
      if (id === "CAR_BRAKE") {
        carBrakeHeld = true;
        syncCarAutoGas();
        send({ t: "btn", id, down: true });
        return;
      }
      if (id === "START") {
        carPauseHeld = true;
        syncCarAutoGas();
      }
      if (id === "CAR_EXIT" && settings.carAutoGas) {
        settings.carAutoGas = false;
        saveSettings(settings);
        syncCarAutoGas();
      }
      send({ t: "btn", id, down: true });
    });

    el.addEventListener("pointerup", (e) => {
      if (e.pointerId === pointerId) release();
    });
    el.addEventListener("pointercancel", (e) => {
      if (e.pointerId === pointerId) release();
    });
    el.addEventListener("lostpointercapture", (e) => {
      if (e.pointerId === pointerId) release();
    });
    resetCallbacks.push(release);
  }

  document.querySelectorAll("[data-btn]").forEach(bindButton);

  // D-Pad 4-way Capture with Smooth Thumb Slide
  (() => {
    const dpad = document.getElementById("dpadPad");
    const arms = {
      DPAD_UP: dpad.querySelector('[data-dpad="DPAD_UP"]'),
      DPAD_RIGHT: dpad.querySelector('[data-dpad="DPAD_RIGHT"]'),
      DPAD_DOWN: dpad.querySelector('[data-dpad="DPAD_DOWN"]'),
      DPAD_LEFT: dpad.querySelector('[data-dpad="DPAD_LEFT"]'),
    };
    let pointerId = null;
    let activeDir = null;

    function setDir(dir) {
      if (dir === activeDir) return;
      if (activeDir) {
        arms[activeDir].classList.remove("pressed");
        send({ t: "btn", id: activeDir, down: false });
      }
      activeDir = dir;
      if (activeDir) {
        arms[activeDir].classList.add("pressed");
        vibrate(10);
        send({ t: "btn", id: activeDir, down: true });
      }
    }

    function pickDir(clientX, clientY) {
      const rect = dpad.getBoundingClientRect();
      const dx = clientX - (rect.left + rect.width / 2);
      const dy = clientY - (rect.top + rect.height / 2);
      if (Math.hypot(dx, dy) < 12) {
        setDir(null);
        return;
      }
      if (Math.abs(dx) > Math.abs(dy)) {
        setDir(dx > 0 ? "DPAD_RIGHT" : "DPAD_LEFT");
      } else {
        setDir(dy > 0 ? "DPAD_DOWN" : "DPAD_UP");
      }
    }

    const release = () => {
      if (pointerId === null) return;
      pointerId = null;
      setDir(null);
    };

    dpad.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (pointerId !== null) return;
      pointerId = e.pointerId;
      try {
        dpad.setPointerCapture(e.pointerId);
      } catch {
        // ignore
      }
      pickDir(e.clientX, e.clientY);
    });
    dpad.addEventListener("pointermove", (e) => {
      if (e.pointerId === pointerId) pickDir(e.clientX, e.clientY);
    });
    dpad.addEventListener("pointerup", (e) => {
      if (e.pointerId === pointerId) release();
    });
    dpad.addEventListener("pointercancel", (e) => {
      if (e.pointerId === pointerId) release();
    });
    dpad.addEventListener("lostpointercapture", (e) => {
      if (e.pointerId === pointerId) release();
    });
    resetCallbacks.push(release);
  })();

  // Analog Stick Builder
  function bindAnalogStick(baseEl, knobEl, msgType, onUpdate) {
    let pointerId = null;

    function updateFromClient(clientX, clientY) {
      const rect = baseEl.getBoundingClientRect();
      const cx = rect.left + rect.width / 2;
      const cy = rect.top + rect.height / 2;
      const maxR = rect.width * 0.37;

      let dx = clientX - cx;
      let dy = clientY - cy;
      const dist = Math.hypot(dx, dy);
      if (dist > maxR && dist > 0) {
        dx = (dx / dist) * maxR;
        dy = (dy / dist) * maxR;
      }

      knobEl.style.transform = `translate(${dx}px, ${dy}px)`;
      const nx = Number((dx / maxR).toFixed(3));
      // Standard gamepad +Y is UP
      const ny = Number((-dy / maxR).toFixed(3));
      if (onUpdate) onUpdate(nx, ny);
      send({ t: msgType, x: nx, y: ny });
    }

    const release = () => {
      if (pointerId === null) return;
      pointerId = null;
      knobEl.style.transform = "translate(0px, 0px)";
      if (onUpdate) onUpdate(0, 0);
      send({ t: msgType, x: 0, y: 0 });
    };

    baseEl.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (pointerId !== null) return;
      pointerId = e.pointerId;
      try {
        baseEl.setPointerCapture(e.pointerId);
      } catch {
        // ignore
      }
      updateFromClient(e.clientX, e.clientY);
    });
    baseEl.addEventListener("pointermove", (e) => {
      if (e.pointerId === pointerId) updateFromClient(e.clientX, e.clientY);
    });
    baseEl.addEventListener("pointerup", (e) => {
      if (e.pointerId === pointerId) release();
    });
    baseEl.addEventListener("pointercancel", (e) => {
      if (e.pointerId === pointerId) release();
    });
    baseEl.addEventListener("lostpointercapture", (e) => {
      if (e.pointerId === pointerId) release();
    });
    resetCallbacks.push(release);
  }

  const leftStickEl = document.getElementById("leftStick");
  bindAnalogStick(leftStickEl, document.getElementById("leftKnob"), "ls", (nx, ny) => {
    const sprinting = settings.autoSprint && (ny > 0.8 || (Math.hypot(nx, ny) > 0.88 && ny > 0.35));
    leftStickEl.classList.toggle("sprinting", sprinting);
    sprintBadge.textContent = sprinting ? "SPRINTING" : "MOVE";
  });

  bindAnalogStick(document.getElementById("rightStick"), document.getElementById("rightKnob"), "rs");
  bindAnalogStick(document.getElementById("carStick"), document.getElementById("carKnob"), "ls", (nx, ny) => {
    carWheelVisual.style.transform = `rotate(${Math.round(nx * 45)}deg)`;
    carSteerText.textContent = nx < -0.2 ? "LEFT" : nx > 0.2 ? "RIGHT" : "LEVEL";
    const rev = ny < -0.25;
    if (rev !== carStickReversing) {
      carStickReversing = rev;
      syncCarAutoGas();
    }
  });

  // Car Touch Left / Right Steering Buttons
  (() => {
    const leftBtn = document.getElementById("carLeftBtn");
    const rightBtn = document.getElementById("carRightBtn");
    let leftHeld = false;
    let rightHeld = false;

    function syncTouchSteer() {
      const val = (rightHeld ? 1 : 0) - (leftHeld ? 1 : 0);
      sendSteer(val);
    }

    function bindSteerBtn(el, isRight) {
      let pointerId = null;
      const up = () => {
        if (pointerId === null) return;
        pointerId = null;
        el.classList.remove("pressed");
        if (isRight) rightHeld = false;
        else leftHeld = false;
        syncTouchSteer();
      };
      el.addEventListener("pointerdown", (e) => {
        e.preventDefault();
        if (pointerId !== null) return;
        pointerId = e.pointerId;
        try {
          el.setPointerCapture(e.pointerId);
        } catch {
          // ignore
        }
        el.classList.add("pressed");
        vibrate(10);
        if (isRight) rightHeld = true;
        else leftHeld = true;
        syncTouchSteer();
      });
      el.addEventListener("pointerup", (e) => {
        if (e.pointerId === pointerId) up();
      });
      el.addEventListener("pointercancel", (e) => {
        if (e.pointerId === pointerId) up();
      });
      el.addEventListener("lostpointercapture", (e) => {
        if (e.pointerId === pointerId) up();
      });
      resetCallbacks.push(up);
    }

    bindSteerBtn(leftBtn, false);
    bindSteerBtn(rightBtn, true);
  })();

  // Car Interactive Rotating Steering Wheel
  (() => {
    let pointerId = null;
    let prevAngle = 0;
    let wheelDeg = 0;

    function pointerAngleDeg(clientX, clientY) {
      const rect = touchWheel.getBoundingClientRect();
      const cx = rect.left + rect.width / 2;
      const cy = rect.top + rect.height / 2;
      return (Math.atan2(clientY - cy, clientX - cx) * 180) / Math.PI;
    }

    const release = () => {
      if (pointerId === null) return;
      pointerId = null;
      wheelDeg = 0;
      touchWheel.classList.remove("active");
      touchWheelSvg.style.transform = "rotate(0deg)";
      sendSteer(0);
    };

    touchWheel.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      if (pointerId !== null) return;
      pointerId = e.pointerId;
      try {
        touchWheel.setPointerCapture(e.pointerId);
      } catch {
        // ignore
      }
      prevAngle = pointerAngleDeg(e.clientX, e.clientY);
      touchWheel.classList.add("active");
    });

    touchWheel.addEventListener("pointermove", (e) => {
      if (e.pointerId !== pointerId) return;
      const curr = pointerAngleDeg(e.clientX, e.clientY);
      const delta = shortestAngleDiff(curr, prevAngle);
      prevAngle = curr;
      wheelDeg = Math.max(-110, Math.min(110, wheelDeg + delta));
      touchWheelSvg.style.transform = `rotate(${wheelDeg.toFixed(1)}deg)`;
      sendSteer(Math.max(-1, Math.min(1, wheelDeg / 85)));
    });

    touchWheel.addEventListener("pointerup", (e) => {
      if (e.pointerId === pointerId) release();
    });
    touchWheel.addEventListener("pointercancel", (e) => {
      if (e.pointerId === pointerId) release();
    });
    touchWheel.addEventListener("lostpointercapture", (e) => {
      if (e.pointerId === pointerId) release();
    });
    resetCallbacks.push(release);
  })();

  // Touchpad Drag Look Zone (Right side default)
  (() => {
    let pointerId = null;
    let lastX = 0;
    let lastY = 0;
    let startTs = 0;
    let totalMove = 0;

    function moveRipple(clientX, clientY) {
      const rect = lookZone.getBoundingClientRect();
      lookRipple.style.left = `${clientX - rect.left}px`;
      lookRipple.style.top = `${clientY - rect.top}px`;
    }

    const release = (allowTapShoot = false) => {
      if (pointerId === null) return;
      pointerId = null;
      lookRipple.classList.remove("active");
      if (allowTapShoot && settings.tapShoot && totalMove < 6 && performance.now() - startTs < 170) {
        vibrate(12);
        send({ t: "btn", id: "R2", down: true });
        setTimeout(() => send({ t: "btn", id: "R2", down: false }), 40);
      }
    };

    lookZone.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      if (pointerId !== null) return;
      pointerId = e.pointerId;
      lastX = e.clientX;
      lastY = e.clientY;
      startTs = performance.now();
      totalMove = 0;
      try {
        lookZone.setPointerCapture(e.pointerId);
      } catch {
        // ignore
      }
      moveRipple(e.clientX, e.clientY);
      lookRipple.classList.add("active");
    });

    lookZone.addEventListener("pointermove", (e) => {
      if (e.pointerId !== pointerId) return;
      const rawDx = e.clientX - lastX;
      const rawDy = e.clientY - lastY;
      lastX = e.clientX;
      lastY = e.clientY;
      totalMove += Math.hypot(rawDx, rawDy);
      moveRipple(e.clientX, e.clientY);
      const scale = settings.sensitivity * 1.45;
      const dx = rawDx * scale;
      const dy = rawDy * scale;
      if (Math.abs(dx) > 0.01 || Math.abs(dy) > 0.01) {
        send({ t: "look", dx, dy });
      }
    });

    lookZone.addEventListener("pointerup", (e) => {
      if (e.pointerId === pointerId) release(true);
    });
    lookZone.addEventListener("pointercancel", (e) => {
      if (e.pointerId === pointerId) release(false);
    });
    lookZone.addEventListener("lostpointercapture", (e) => {
      if (e.pointerId === pointerId) release(false);
    });
    resetCallbacks.push(() => release(false));
  })();

  // Gyro Aim (Off / Only while L2 held / Always On)
  function getScreenAngle() {
    if (screen.orientation && typeof screen.orientation.angle === "number") {
      return screen.orientation.angle;
    }
    if (typeof window.orientation === "number") {
      return window.orientation;
    }
    return 0;
  }

  let prevOrient = null;
  let smoothGx = null;
  let smoothGy = null;
  let lastSteerSent = 0;

  function shortestAngleDiff(curr, prev) {
    let d = curr - prev;
    while (d > 180) d -= 360;
    while (d < -180) d += 360;
    return d;
  }

  function sendSteer(val) {
    const rounded = Math.abs(val) < 0.08 ? 0 : Number(val.toFixed(3));
    const deg = Math.round(rounded * 45);
    carWheelVisual.style.transform = `rotate(${deg}deg)`;
    if (rounded < -0.14) carSteerText.textContent = `L ${Math.abs(Math.round(rounded * 90))}°`;
    else if (rounded > 0.14) carSteerText.textContent = `R ${Math.round(rounded * 90)}°`;
    else carSteerText.textContent = "0° LEVEL";

    if (rounded === lastSteerSent && rounded === 0) return;
    if (Math.abs(rounded - lastSteerSent) < 0.02 && rounded !== 0) return;
    lastSteerSent = rounded;
    send({ t: "steer", x: rounded });
  }

  function onDeviceMotion(e) {
    gyroEventsSeen = true;

    if (viewMode === "car" && settings.carSteerMode === "gyro") {
      const ag = e.accelerationIncludingGravity;
      if (ag && ag.x !== null && ag.y !== null) {
        const ax = ag.x || 0;
        const ay = ag.y || 0;
        smoothGx = smoothGx === null ? ax : smoothGx * 0.62 + ax * 0.38;
        smoothGy = smoothGy === null ? ay : smoothGy * 0.62 + ay * 0.38;

        const angle = ((getScreenAngle() % 360) + 360) % 360;
        let tiltDeg = 0;
        if (angle === 90) {
          tiltDeg = (Math.atan2(smoothGy, smoothGx) * 180) / Math.PI;
        } else if (angle === 270) {
          tiltDeg = (Math.atan2(-smoothGy, -smoothGx) * 180) / Math.PI;
        } else if (angle === 180) {
          tiltDeg = (Math.atan2(smoothGx, -smoothGy) * 180) / Math.PI;
        } else {
          tiltDeg = (Math.atan2(-smoothGx, smoothGy) * 180) / Math.PI;
        }

        const maxTilt = Math.max(15, Math.min(55, 36 / settings.gyroSensitivity));
        const norm = Math.max(-1, Math.min(1, tiltDeg / maxTilt));
        sendSteer(norm);
        return;
      }
    }

    if (viewMode !== "gamepad") return;
    const rr = e.rotationRate;
    if (!rr || (rr.alpha === null && rr.beta === null && rr.gamma === null)) return;
    gyroRotationRateSeen = true;

    if (gyroMode === "off") return;
    if (gyroMode === "l2" && !l2Held) return;

    const angle = ((getScreenAngle() % 360) + 360) % 360;
    const alpha = rr.alpha || 0; // Z
    const beta = rr.beta || 0;   // X
    const gamma = rr.gamma || 0; // Y

    let yawRate = 0;
    let pitchRate = 0;
    if (angle === 90) {
      yawRate = -beta;
      pitchRate = -gamma;
    } else if (angle === 270) {
      yawRate = beta;
      pitchRate = gamma;
    } else if (angle === 180) {
      yawRate = -alpha;
      pitchRate = beta;
    } else {
      yawRate = -gamma;
      pitchRate = -beta;
    }

    // Deadzone against hand tremor (deg/s)
    if (Math.abs(yawRate) < 1.2) yawRate = 0;
    if (Math.abs(pitchRate) < 1.2) pitchRate = 0;
    if (yawRate === 0 && pitchRate === 0) return;

    const gain = settings.gyroSensitivity * 0.35;
    send({ t: "look", dx: yawRate * gain, dy: pitchRate * gain });
  }

  function onDeviceOrientation(e) {
    if (e.alpha === null && e.beta === null && e.gamma === null) return;
    gyroEventsSeen = true;
    if (viewMode === "car" && settings.carSteerMode === "gyro") {
      if (smoothGx !== null) return; // Prefer gravity steering when accelerationIncludingGravity works
      const angle = ((getScreenAngle() % 360) + 360) % 360;
      let tiltDeg = 0;
      if (angle === 90) tiltDeg = e.beta || 0;
      else if (angle === 270) tiltDeg = -(e.beta || 0);
      else tiltDeg = e.gamma || 0;
      const maxTilt = Math.max(15, Math.min(55, 36 / settings.gyroSensitivity));
      sendSteer(Math.max(-1, Math.min(1, tiltDeg / maxTilt)));
      return;
    }
    if (viewMode !== "gamepad" || gyroRotationRateSeen) return; // Prefer rotationRate when available

    if (gyroMode === "off" || (gyroMode === "l2" && !l2Held)) {
      prevOrient = null;
      return;
    }
    if (!prevOrient) {
      prevOrient = { a: e.alpha || 0, b: e.beta || 0, g: e.gamma || 0 };
      return;
    }
    const da = shortestAngleDiff(e.alpha || 0, prevOrient.a);
    const db = shortestAngleDiff(e.beta || 0, prevOrient.b);
    const dg = shortestAngleDiff(e.gamma || 0, prevOrient.g);
    prevOrient = { a: e.alpha || 0, b: e.beta || 0, g: e.gamma || 0 };

    const angle = ((getScreenAngle() % 360) + 360) % 360;
    let dxDeg = -da;
    let dyDeg = 0;
    if (angle === 90) {
      dyDeg = -dg;
    } else if (angle === 270) {
      dyDeg = dg;
    } else {
      dyDeg = -db;
    }
    if (Math.abs(dxDeg) < 0.04 && Math.abs(dyDeg) < 0.04) return;
    const gain = settings.gyroSensitivity * 14.0;
    send({ t: "look", dx: dxDeg * gain, dy: dyDeg * gain });
  }

  let motionListenerAttached = false;
  window.__onNativeMotion = (rxDeg, ryDeg, rzDeg, ax, ay, az) => {
    onDeviceMotion({
      rotationRate: { alpha: rzDeg, beta: rxDeg, gamma: ryDeg },
      accelerationIncludingGravity: { x: ax, y: ay, z: az },
    });
  };

  async function ensureMotionListener() {
    if (isNativeApp && typeof window.PhonePadNative.setSensorsEnabled === "function") {
      window.PhonePadNative.setSensorsEnabled(true);
      return true;
    }
    if (typeof DeviceMotionEvent !== "undefined" && typeof DeviceMotionEvent.requestPermission === "function") {
      try {
        const res = await DeviceMotionEvent.requestPermission();
        if (res !== "granted") {
          showToast("Motion sensor permission denied", 3000);
          return false;
        }
      } catch {
        return false;
      }
    }
    if (!motionListenerAttached) {
      window.addEventListener("devicemotion", onDeviceMotion);
      window.addEventListener("deviceorientation", onDeviceOrientation);
      motionListenerAttached = true;
    }
    return true;
  }

  gyroBtn.addEventListener("click", async () => {
    const order = ["off", "l2", "on"];
    const next = order[(order.indexOf(gyroMode) + 1) % order.length];
    if (next !== "off") {
      const ok = await ensureMotionListener();
      if (!ok) return;
      clearTimeout(gyroHintTimer);
      gyroEventsSeen = false;
      gyroHintTimer = setTimeout(() => {
        if (gyroMode !== "off" && !gyroEventsSeen) {
          showToast("No gyro sensor data received on this device.", 3500);
        }
      }, 1400);
    } else {
      prevOrient = null;
    }
    gyroMode = next;
    const labels = { off: "Off", l2: "L2 Hold", on: "On" };
    gyroStateLabel.textContent = labels[gyroMode];
    gyroBtn.classList.toggle("active", gyroMode !== "off");
  });

  // Prevent browser double-tap / pinch zoom anywhere in the controller UI
  document.addEventListener(
    "dblclick",
    (e) => {
      e.preventDefault();
    },
    { passive: false }
  );
  let lastDocTouchEnd = 0;
  document.addEventListener(
    "touchend",
    (e) => {
      if (e.target && e.target.tagName === "INPUT") return;
      const now = performance.now();
      if (now - lastDocTouchEnd < 350) {
        e.preventDefault();
      }
      lastDocTouchEnd = now;
    },
    { passive: false }
  );

  // Trackpad + Quick Keyboard View
  (() => {
    const surface = document.getElementById("trackpadSurface");
    const helpEl = document.getElementById("trackpadHelp");
    const pointers = new Map();
    let gestureStartTime = 0;
    let totalMove = 0;
    let maxFingers = 0;
    let cursorUnlocked = false;
    let singleTapTimer = null;
    let pendingFirstTap = false;
    let pendingSecondTap = false;
    let secondTapTimer = null;
    let dragHold = false;
    let startPinchDist = null;
    let prevPinchDist = null;
    let scrollAccY = 0;
    let scrollAccX = 0;
    let zoomAcc = 0;

    function getPinchDist() {
      const pts = Array.from(pointers.values());
      if (pts.length < 2) return null;
      return Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y);
    }

    function clearPendingFirstTap() {
      clearTimeout(singleTapTimer);
      singleTapTimer = null;
      pendingFirstTap = false;
    }

    function startDragHold() {
      if (dragHold) return;
      clearPendingFirstTap();
      clearTimeout(secondTapTimer);
      secondTapTimer = null;
      pendingSecondTap = false;
      dragHold = true;
      surface.classList.add("dragging");
      helpEl.querySelector("strong").textContent = "HOLDING LEFT CLICK (DRAG)";
      vibrate(12);
      send({ t: "mouse", action: "left", down: true });
    }

    function releaseDragHold() {
      clearTimeout(secondTapTimer);
      secondTapTimer = null;
      pendingSecondTap = false;
      if (!dragHold) return;
      dragHold = false;
      surface.classList.remove("dragging");
      helpEl.querySelector("strong").textContent = "PC Trackpad";
      send({ t: "mouse", action: "left", down: false });
    }

    surface.addEventListener(
      "touchstart",
      (e) => {
        e.preventDefault();
      },
      { passive: false }
    );

    surface.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      try {
        surface.setPointerCapture(e.pointerId);
      } catch {
        // ignore
      }
      const now = performance.now();
      if (pointers.size === 0) {
        gestureStartTime = now;
        totalMove = 0;
        maxFingers = 0;
        cursorUnlocked = false;
        startPinchDist = null;
        prevPinchDist = null;
        scrollAccY = 0;
        scrollAccX = 0;
        zoomAcc = 0;
        if (pendingFirstTap) {
          // Cancel pending single click until we know if tap #2 is double-click or Hold+Drag
          clearPendingFirstTap();
          pendingSecondTap = true;
          clearTimeout(secondTapTimer);
          secondTapTimer = setTimeout(() => {
            if (pendingSecondTap && pointers.size === 1) {
              startDragHold();
            }
          }, 185);
        }
      }
      pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      maxFingers = Math.max(maxFingers, pointers.size);
      if (pointers.size >= 2) {
        clearPendingFirstTap();
        if (dragHold || pendingSecondTap) releaseDragHold();
        startPinchDist = getPinchDist();
        prevPinchDist = startPinchDist;
      }
    });

    surface.addEventListener("pointermove", (e) => {
      const prev = pointers.get(e.pointerId);
      if (!prev) return;
      const dx = e.clientX - prev.x;
      const dy = e.clientY - prev.y;
      prev.x = e.clientX;
      prev.y = e.clientY;
      totalMove += Math.hypot(dx, dy);

      if (pointers.size === 1) {
        if (maxFingers >= 2) {
          // Do not jump cursor when lifting one finger at the end of a 2-finger scroll/pinch
          return;
        }
        if (pendingSecondTap) {
          if (totalMove < 10) {
            // Keep cursor locked on the exact double-click pixel until tap #2 resolves
            return;
          }
          startDragHold();
        }
        if (!cursorUnlocked) {
          if (totalMove < 5 && performance.now() - gestureStartTime < 100) {
            return;
          }
          cursorUnlocked = true;
        }
        const speed = Math.hypot(dx, dy);
        const accel = 1.0 + Math.min(1.5, speed * 0.045);
        const sens = (settings.sensitivity || 1.3) * 1.25 * accel;
        send({ t: "mouse", action: "move", dx: dx * sens, dy: dy * sens });
      } else if (pointers.size >= 2) {
        const currDist = getPinchDist();
        if (currDist !== null && prevPinchDist !== null && startPinchDist !== null) {
          const totalPinch = Math.abs(currDist - startPinchDist);
          const dPinch = currDist - prevPinchDist;
          prevPinchDist = currDist;
          if (totalPinch > 20 && Math.abs(dPinch) > 3.5) {
            zoomAcc += dPinch * 0.032;
            if (Math.abs(zoomAcc) >= 0.45) {
              send({ t: "mouse", action: "zoom", dy: zoomAcc });
              zoomAcc = 0;
            }
            return;
          }
        }
        scrollAccY += (-dy * 0.05) / pointers.size;
        scrollAccX += (dx * 0.05) / pointers.size;
        if (Math.abs(scrollAccY) >= 0.25) {
          send({ t: "mouse", action: "scroll", dy: scrollAccY });
          scrollAccY = 0;
        }
        if (Math.abs(scrollAccX) >= 0.25) {
          send({ t: "mouse", action: "hscroll", dy: scrollAccX });
          scrollAccX = 0;
        }
      }
    });

    function endPointer(e) {
      if (!pointers.has(e.pointerId)) return;
      pointers.delete(e.pointerId);
      if (pointers.size < 2) {
        startPinchDist = null;
        prevPinchDist = null;
      }
      if (pointers.size === 0) {
        if (dragHold) {
          releaseDragHold();
          return;
        }
        if (pendingSecondTap) {
          clearTimeout(secondTapTimer);
          secondTapTimer = null;
          pendingSecondTap = false;
          // Quick double-tap -> true Windows double-click
          send({ t: "mouse", action: "left" });
          setTimeout(() => send({ t: "mouse", action: "left" }), 25);
          vibrate([10, 25, 10]);
          return;
        }
        const elapsed = performance.now() - gestureStartTime;
        if (elapsed < 240 && totalMove < 12) {
          if (maxFingers >= 2) {
            send({ t: "mouse", action: "right" });
            vibrate(10);
          } else {
            pendingFirstTap = true;
            clearTimeout(singleTapTimer);
            singleTapTimer = setTimeout(() => {
              if (!pendingFirstTap) return;
              pendingFirstTap = false;
              singleTapTimer = null;
              send({ t: "mouse", action: "left" });
              vibrate(10);
            }, 190);
          }
        }
      }
    }

    surface.addEventListener("pointerup", endPointer);
    surface.addEventListener("pointercancel", endPointer);
    surface.addEventListener("lostpointercapture", endPointer);
    resetCallbacks.push(() => {
      pointers.clear();
      startPinchDist = null;
      prevPinchDist = null;
      clearPendingFirstTap();
      releaseDragHold();
    });
  })();

  document.querySelectorAll("[data-mouse]").forEach((btn) => {
    const action = btn.dataset.mouse;
    let pointerId = null;
    const release = () => {
      if (pointerId === null) return;
      pointerId = null;
      btn.classList.remove("pressed");
      send({ t: "mouse", action, down: false });
    };
    btn.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      if (pointerId !== null) return;
      pointerId = e.pointerId;
      try {
        btn.setPointerCapture(e.pointerId);
      } catch {
        // ignore
      }
      btn.classList.add("pressed");
      vibrate(10);
      send({ t: "mouse", action, down: true });
    });
    btn.addEventListener("pointerup", (e) => {
      if (e.pointerId === pointerId) release();
    });
    btn.addEventListener("pointercancel", (e) => {
      if (e.pointerId === pointerId) release();
    });
    btn.addEventListener("lostpointercapture", (e) => {
      if (e.pointerId === pointerId) release();
    });
    resetCallbacks.push(release);
  });

  document.querySelectorAll("[data-scroll]").forEach((btn) => {
    const dy = Number(btn.dataset.scroll);
    btn.addEventListener("click", () => {
      vibrate(8);
      send({ t: "mouse", action: "scroll", dy });
    });
  });

  const COMBO_KEYS = new Set(["ALTTAB", "ALTF4", "WINR", "WIND", "CTRLA", "CTRLC", "CTRLV", "CTRLZ"]);
  const REPEAT_KEYS = new Set(["BACKSPACE", "DELETE", "UP", "DOWN", "LEFT", "RIGHT", "SPACE"]);

  document.querySelectorAll("[data-key]").forEach((btn) => {
    const code = btn.dataset.key;
    let pointerId = null;
    let repeatDelay = null;
    let repeatInterval = null;

    const clearRepeat = () => {
      clearTimeout(repeatDelay);
      clearInterval(repeatInterval);
      repeatDelay = null;
      repeatInterval = null;
    };

    const up = () => {
      clearRepeat();
      if (pointerId === null) return;
      pointerId = null;
      btn.classList.remove("pressed");
      if (!COMBO_KEYS.has(code)) {
        send({ t: "key", code, down: false });
      }
      if (code === "PRTSC") {
        showToast("PrtSc pressed — double-tap & hold trackpad to drag snip", 2400);
      }
    };
    btn.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      if (pointerId !== null) return;
      pointerId = e.pointerId;
      try {
        btn.setPointerCapture(e.pointerId);
      } catch {
        // ignore
      }
      btn.classList.add("pressed");
      vibrate(10);
      if (COMBO_KEYS.has(code)) {
        send({ t: "key", code });
      } else {
        send({ t: "key", code, down: true });
        if (REPEAT_KEYS.has(code)) {
          clearRepeat();
          repeatDelay = setTimeout(() => {
            repeatInterval = setInterval(() => {
              send({ t: "key", code, down: false });
              send({ t: "key", code, down: true });
            }, 65);
          }, 320);
        }
      }
    });
    btn.addEventListener("pointerup", (e) => {
      if (e.pointerId === pointerId) up();
    });
    btn.addEventListener("pointercancel", (e) => {
      if (e.pointerId === pointerId) up();
    });
    btn.addEventListener("lostpointercapture", (e) => {
      if (e.pointerId === pointerId) up();
    });
    resetCallbacks.push(up);
  });

  const typeForm = document.getElementById("typeForm");
  const typeInput = document.getElementById("typeInput");
  const typeSendBtn = document.getElementById("typeSendBtn");

  // Full PC Keyboard toggle + sticky/multi-touch modifier handling
  const fullKbFnBtn = document.getElementById("fullKbFnBtn");
  const armedMods = new Map(); // code -> button element
  const heldMods = new Set();
  let usedModCombo = false;
  let fnActive = false;

  function setFnActive(next) {
    fnActive = Boolean(next);
    fullKbPanel.classList.toggle("fn-active", fnActive);
    if (fullKbFnBtn) fullKbFnBtn.classList.toggle("armed", fnActive);
    updateModStatusBanner();
  }

  function updateModStatusBanner() {
    const shiftActive =
      armedMods.has("LSHIFT") ||
      armedMods.has("RSHIFT") ||
      heldMods.has("LSHIFT") ||
      heldMods.has("RSHIFT");
    fullKbPanel.classList.toggle("shifted", shiftActive);

    if (armedMods.size === 0 && !fnActive) {
      fullKbModStatus.textContent = "Tap Ctrl / Shift / Alt / Win to latch, or Fn for Volume & Brightness";
      fullKbModStatus.classList.remove("armed");
    } else {
      const names = [];
      if (fnActive) names.push("Fn (Vol / Media / Bright)");
      for (const k of armedMods.keys()) {
        names.push(
          k.replace("LCTRL", "Ctrl").replace("RCTRL", "Ctrl").replace("LSHIFT", "Shift")
            .replace("RSHIFT", "Shift").replace("LALT", "Alt").replace("RALT", "Alt").replace("LWIN", "Win")
        );
      }
      fullKbModStatus.textContent = `Armed: ${names.join(" + ")}`;
      fullKbModStatus.classList.add("armed");
    }
  }

  function clearArmedMods() {
    for (const [code, el] of armedMods.entries()) {
      el.classList.remove("armed");
      if (!heldMods.has(code)) {
        send({ t: "key", code, down: false });
      }
    }
    armedMods.clear();
    if (fnActive) {
      fnActive = false;
      fullKbPanel.classList.remove("fn-active");
      if (fullKbFnBtn) fullKbFnBtn.classList.remove("armed");
    }
    updateModStatusBanner();
  }

  if (fullKbFnBtn) {
    fullKbFnBtn.addEventListener("click", () => {
      vibrate(8);
      setFnActive(!fnActive);
    });
  }

  function setFullKbOpen(open) {
    trackpadView.classList.toggle("full-kb-active", open);
    trackpadCol.classList.toggle("hidden", open);
    quickKeyboardCol.classList.toggle("hidden", open);
    fullKbPanel.classList.toggle("hidden", !open);
    if (!open) {
      clearArmedMods();
      send({ t: "release" });
    }
  }

  openFullKbBtn.addEventListener("click", () => {
    vibrate(10);
    setFullKbOpen(true);
  });
  closeFullKbBtn.addEventListener("click", () => {
    vibrate(10);
    setFullKbOpen(false);
  });
  fullKbClearModsBtn.addEventListener("click", () => {
    vibrate(10);
    clearArmedMods();
  });

  document.querySelectorAll("[data-fullkey]").forEach((btn) => {
    const code = btn.dataset.fullkey;
    const fnCode = btn.dataset.fnkey || "";
    const isMod = Boolean(btn.dataset.mod);
    let pointerId = null;
    let activeCode = code;
    let repeatDelay = null;
    let repeatInterval = null;

    const clearRepeat = () => {
      clearTimeout(repeatDelay);
      clearInterval(repeatInterval);
      repeatDelay = null;
      repeatInterval = null;
    };

    const up = (fromPointerUp = false) => {
      clearRepeat();
      if (pointerId === null) return;
      pointerId = null;
      btn.classList.remove("pressed");

      if (isMod) {
        heldMods.delete(code);
        if (fromPointerUp && !usedModCombo) {
          if (armedMods.has(code)) {
            armedMods.delete(code);
            btn.classList.remove("armed");
            send({ t: "key", code, down: false });
          } else {
            armedMods.set(code, btn);
            btn.classList.add("armed");
          }
        } else if (!armedMods.has(code)) {
          send({ t: "key", code, down: false });
        }
        updateModStatusBanner();
        return;
      }

      send({ t: "key", code: activeCode, down: false });
      if (armedMods.size > 0) {
        clearArmedMods();
      }
      if (fromPointerUp && activeCode === "PRTSC") {
        setTimeout(() => {
          setFullKbOpen(false);
          showToast("Trackpad opened — double-tap & hold to drag snip", 2600);
        }, 100);
      }
    };

    btn.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      if (pointerId !== null) return;
      pointerId = e.pointerId;
      try {
        btn.setPointerCapture(e.pointerId);
      } catch {
        // ignore
      }
      btn.classList.add("pressed");
      vibrate(8);

      if (isMod) {
        usedModCombo = false;
        heldMods.add(code);
        updateModStatusBanner();
        if (!armedMods.has(code)) {
          send({ t: "key", code, down: true });
        }
        return;
      }

      activeCode = fnActive && fnCode ? fnCode : code;
      if (heldMods.size > 0) usedModCombo = true;
      send({ t: "key", code: activeCode, down: true });
      if (REPEAT_KEYS.has(activeCode)) {
        clearRepeat();
        repeatDelay = setTimeout(() => {
          repeatInterval = setInterval(() => {
            send({ t: "key", code: activeCode, down: false });
            send({ t: "key", code: activeCode, down: true });
          }, 65);
        }, 320);
      }
    });

    btn.addEventListener("pointerup", (e) => {
      if (e.pointerId === pointerId) up(true);
    });
    btn.addEventListener("pointercancel", (e) => {
      if (e.pointerId === pointerId) up(false);
    });
    btn.addEventListener("lostpointercapture", (e) => {
      if (e.pointerId === pointerId) up(false);
    });
    resetCallbacks.push(() => up(false));
  });
  resetCallbacks.push(clearArmedMods);

  function submitTypedText(pressEnter) {
    const text = typeInput.value;
    if (text) {
      send({ t: "key", text });
      typeInput.value = "";
    }
    if (pressEnter) {
      send({ t: "key", code: "ENTER" });
    }
  }

  typeForm.addEventListener("submit", (e) => {
    e.preventDefault();
    vibrate(10);
    submitTypedText(true);
  });
  typeSendBtn.addEventListener("click", () => {
    vibrate(10);
    submitTypedText(false);
  });
  typeInput.addEventListener("keydown", (e) => {
    if (e.key === "Backspace" && typeInput.value === "") {
      e.preventDefault();
      send({ t: "key", code: "BACKSPACE" });
    }
  });

  function resetAllLocalControls() {
    for (const fn of resetCallbacks) {
      fn();
    }
    l2Held = false;
    carGasHeld = false;
    carBrakeHeld = false;
    carStickReversing = false;
    carPauseHeld = false;
    sentGasState = false;
    carGasBtn.classList.remove("auto-on");
    smoothGx = null;
    smoothGy = null;
    lastSteerSent = 0;
    carWheelVisual.style.transform = "rotate(0deg)";
    touchWheelSvg.style.transform = "rotate(0deg)";
    carSteerText.textContent = "0° LEVEL";
  }

  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      resetAllLocalControls();
      send({ t: "release" });
    } else if (!ws || ws.readyState !== WebSocket.OPEN) {
      autoScanAndConnect();
    }
  });
  window.addEventListener("online", () => {
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      autoScanAndConnect();
    }
  });
  window.addEventListener("blur", () => {
    resetAllLocalControls();
    send({ t: "release" });
  });
  window.addEventListener("pagehide", () => {
    resetAllLocalControls();
    send({ t: "release" });
  });

  syncSettingsToUI();
  applyCarSteerUI();
  updateModeUI();
  if (isNativeApp || !location.hostname) {
    autoScanAndConnect();
  } else {
    connectWS();
  }
})();
