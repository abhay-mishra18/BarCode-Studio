(() => {
  "use strict";

  const bootstrapEl = document.getElementById("studio-bootstrap");
  const BOOTSTRAP = JSON.parse(bootstrapEl.textContent);
  const STANDARDS = BOOTSTRAP.standards;
  const DEFAULTS = BOOTSTRAP.defaults;
  const QR_DEFAULTS = BOOTSTRAP.qr_defaults;
  const LABEL_LAYOUTS = BOOTSTRAP.label_layouts;

  const HISTORY_KEY = "barcode_studio_history_v1";
  const STUDIO_SESSION_KEY = "barcode_studio_active_studio_v1";
  const VIEW_1D_SESSION_KEY = "barcode_studio_active_1d_view_v1";
  const VIEW_2D_SESSION_KEY = "barcode_studio_active_2d_view_v1";
  const MAX_HISTORY = 15;
  const CSRF_TOKEN =
    document.querySelector('meta[name="csrf-token"]')?.getAttribute("content") || "";

  function postJSON(url, bodyObj) {
    return fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": CSRF_TOKEN,
      },
      body: JSON.stringify(bodyObj),
    });
  }

  const state = {
    activeStudio: "1d",
    active1DView: "1d-single",
    active2DView: "2d-generator",
    standard: "code128",
    lastValidResult: null,
    debounceTimer: null,

    qrType: "text",
    qrLogoDataUrl: null,
    qrLastValid: null,
    qrDebounceTimer: null,

    bulkCsvText: "",
  };

  let stopAllScanners = () => {};

  // =========================================================
  // Shared Helpers & Primary 50/50 Glass Capsule Navigation
  // =========================================================
  const liveStatusPill = document.getElementById("liveStatusPill");
  const studioCapsule = document.getElementById("studioCapsule");
  const capsuleHalves = Array.from(document.querySelectorAll(".capsule-half"));
  const studio1DPanel = document.getElementById("studio1DPanel");
  const studio2DPanel = document.getElementById("studio2DPanel");
  const subnav1D = document.getElementById("subnav1D");
  const subnav2D = document.getElementById("subnav2D");
  const subnavPills = Array.from(document.querySelectorAll(".subnav-pill"));

  function setStatus(text, isBusy = false) {
    liveStatusPill.innerHTML = `<span class="status-dot${isBusy ? " busy" : ""}"></span>${text}`;
  }

  function triggerBlobDownload(blob, fallbackName, response) {
    const disposition = response.headers.get("Content-Disposition") || "";
    const match = disposition.match(/filename="?([^"]+)"?/i);
    const filename = match ? match[1] : fallbackName;
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function switchStudio(studio, { persist = true, engage = true } = {}) {
    const target = studio === "2d" ? "2d" : "1d";
    state.activeStudio = target;
    document.body.dataset.studio = target;
    studioCapsule.dataset.active = target;
    if (engage) {
      studioCapsule.dataset.engaged = "true";
      studioCapsule.classList.add("is-sliding");
      clearTimeout(state.capsuleSlideTimer);
      state.capsuleSlideTimer = setTimeout(() => {
        studioCapsule.classList.remove("is-sliding");
      }, 360);
    }

    capsuleHalves.forEach((btn) => {
      const isActive = btn.dataset.studio === target;
      btn.classList.toggle("active", isActive);
      btn.setAttribute("aria-selected", isActive ? "true" : "false");
    });

    studio1DPanel.hidden = target !== "1d";
    studio2DPanel.hidden = target !== "2d";
    subnav1D.hidden = target !== "1d";
    subnav2D.hidden = target !== "2d";

    if (target !== "2d") {
      stopAllScanners();
    } else {
      stopAllScanners();
      if (!state.qrLastValid) {
        generateQR({ immediate: true });
      }
    }

    if (persist) {
      try {
        sessionStorage.setItem(STUDIO_SESSION_KEY, target);
      } catch (_e) {}
    }
  }

  function switchSubView(viewId, { persist = true } = {}) {
    const is2D = viewId.startsWith("2d-");
    const container = is2D ? studio2DPanel : studio1DPanel;
    const subnav = is2D ? subnav2D : subnav1D;

    if (!container.querySelector(`#view-${viewId}`)) return;

    if (is2D) state.active2DView = viewId;
    else state.active1DView = viewId;

    Array.from(container.querySelectorAll(".studio-view")).forEach((viewEl) => {
      viewEl.hidden = viewEl.id !== `view-${viewId}`;
    });

    Array.from(subnav.querySelectorAll(".subnav-pill")).forEach((pill) => {
      const active = pill.dataset.view === viewId;
      pill.classList.toggle("active", active);
      pill.setAttribute("aria-selected", active ? "true" : "false");
    });

    stopAllScanners();
    if (viewId === "1d-labels") {
      updateLabelPreview();
    }

    if (persist) {
      try {
        sessionStorage.setItem(is2D ? VIEW_2D_SESSION_KEY : VIEW_1D_SESSION_KEY, viewId);
      } catch (_e) {}
    }
  }

  capsuleHalves.forEach((btn) => {
    btn.addEventListener("click", () => switchStudio(btn.dataset.studio));
    btn.addEventListener("keydown", (e) => {
      if (e.key === "ArrowLeft" || e.key === "Home") {
        e.preventDefault();
        switchStudio("1d");
        document.getElementById("tab1DStudio").focus();
      } else if (e.key === "ArrowRight" || e.key === "End") {
        e.preventDefault();
        switchStudio("2d");
        document.getElementById("tab2DStudio").focus();
      }
    });
  });

  subnavPills.forEach((pill) => {
    pill.addEventListener("click", () => switchSubView(pill.dataset.view));
  });

  // =========================================================
  // 1D STUDIO: Single Barcode Generator (Preserved)
  // =========================================================
  const dom1D = {
    tabs: Array.from(document.querySelectorAll(".standard-tab:not(.qr-type-tab)")),
    classificationBadge: document.getElementById("classificationBadge"),
    standardSummary: document.getElementById("standardSummary"),
    gs1Notice: document.getElementById("gs1Notice"),
    dataInput: document.getElementById("barcodeDataInput"),
    charCounter: document.getElementById("charCounter"),
    inputHint: document.getElementById("inputHint"),
    dataError: document.getElementById("dataError"),
    useExampleBtn: document.getElementById("useExampleBtn"),
    checksumToggleRow: document.getElementById("checksumToggleRow"),
    addChecksumInput: document.getElementById("addChecksumInput"),
    generateBtn: document.getElementById("generateBtn"),
    resetDefaultsBtn: document.getElementById("resetDefaultsBtn"),

    fgColorPicker: document.getElementById("fgColorPicker"),
    fgHexInput: document.getElementById("fgHexInput"),
    bgColorPicker: document.getElementById("bgColorPicker"),
    bgHexInput: document.getElementById("bgHexInput"),
    presetChips: Array.from(document.querySelectorAll(".preset-chip")),
    contrastBadge: document.getElementById("contrastBadge"),
    contrastWarning: document.getElementById("contrastWarning"),

    moduleWidthInput: document.getElementById("moduleWidthInput"),
    moduleWidthVal: document.getElementById("moduleWidthVal"),
    moduleHeightInput: document.getElementById("moduleHeightInput"),
    moduleHeightVal: document.getElementById("moduleHeightVal"),
    quietZoneInput: document.getElementById("quietZoneInput"),
    quietZoneVal: document.getElementById("quietZoneVal"),
    fontSizeInput: document.getElementById("fontSizeInput"),
    fontSizeVal: document.getElementById("fontSizeVal"),
    textDistanceInput: document.getElementById("textDistanceInput"),
    textDistanceVal: document.getElementById("textDistanceVal"),
    dpiSelect: document.getElementById("dpiSelect"),
    showTextInput: document.getElementById("showTextInput"),

    previewStandardName: document.getElementById("previewStandardName"),
    previewNormalizedValue: document.getElementById("previewNormalizedValue"),
    previewOriginalRow: document.getElementById("previewOriginalRow"),
    previewOriginalValue: document.getElementById("previewOriginalValue"),
    copyValueBtn: document.getElementById("copyValueBtn"),
    checkDigitChip: document.getElementById("checkDigitChip"),
    checkDigitValue: document.getElementById("checkDigitValue"),
    previewCanvas: document.getElementById("previewCanvas"),
    previewEmpty: document.getElementById("previewEmpty"),
    exportBtns: Array.from(document.querySelectorAll(".export-btn")),

    historyList: document.getElementById("historyList"),
    clearHistoryBtn: document.getElementById("clearHistoryBtn"),
  };

  function updateStandardMeta() {
    const meta = STANDARDS[state.standard];
    dom1D.tabs.forEach((tab) => {
      const active = tab.dataset.standard === state.standard;
      tab.classList.toggle("active", active);
      tab.setAttribute("aria-selected", active ? "true" : "false");
    });

    dom1D.classificationBadge.textContent = meta.classification_label;
    dom1D.classificationBadge.className =
      meta.classification === "gs1" ? "badge badge-gs1" : "badge badge-neutral";

    dom1D.standardSummary.textContent = meta.summary;
    dom1D.gs1Notice.textContent = meta.gs1_notice;
    dom1D.inputHint.textContent = meta.input_hint;
    dom1D.checksumToggleRow.hidden = !meta.supports_checksum_toggle;
  }

  function updateCharCounter() {
    const len = dom1D.dataInput.value.length;
    dom1D.charCounter.textContent = `${len} char${len === 1 ? "" : "s"}`;
  }

  function updateSliderLabels() {
    dom1D.moduleWidthVal.textContent = `${Number(dom1D.moduleWidthInput.value).toFixed(2)} mm`;
    dom1D.moduleHeightVal.textContent = `${Number(dom1D.moduleHeightInput.value).toFixed(1)} mm`;
    dom1D.quietZoneVal.textContent = `${Number(dom1D.quietZoneInput.value).toFixed(1)} mm`;
    dom1D.fontSizeVal.textContent = `${dom1D.fontSizeInput.value} pt`;
    dom1D.textDistanceVal.textContent = `${Number(dom1D.textDistanceInput.value).toFixed(1)} mm`;
  }

  function get1DPayload() {
    return {
      standard: state.standard,
      data: dom1D.dataInput.value,
      foreground: dom1D.fgHexInput.value.trim(),
      background: dom1D.bgHexInput.value.trim(),
      module_width: parseFloat(dom1D.moduleWidthInput.value),
      module_height: parseFloat(dom1D.moduleHeightInput.value),
      quiet_zone: parseFloat(dom1D.quietZoneInput.value),
      font_size: parseInt(dom1D.fontSizeInput.value, 10),
      text_distance: parseFloat(dom1D.textDistanceInput.value),
      show_text: dom1D.showTextInput.checked,
      add_checksum: dom1D.addChecksumInput.checked,
      dpi: parseInt(dom1D.dpiSelect.value, 10),
    };
  }

  function show1DError(message) {
    dom1D.dataError.textContent = message;
    dom1D.dataError.hidden = false;
    dom1D.dataInput.classList.add("invalid");
    dom1D.previewCanvas.innerHTML = "";
    dom1D.previewCanvas.hidden = true;
    dom1D.previewEmpty.hidden = false;
    dom1D.exportBtns.forEach((btn) => (btn.disabled = true));
    setStatus("Validation Error", false);
  }

  function clear1DError() {
    dom1D.dataError.hidden = true;
    dom1D.dataError.textContent = "";
    dom1D.dataInput.classList.remove("invalid");
  }

  async function generateBarcode({ recordHistory = false } = {}) {
    const payload = get1DPayload();
    setStatus("Generating...", true);

    try {
      const response = await postJSON("/api/generate", payload);

      const result = await response.json();
      if (!response.ok) {
        show1DError(result.error || "Invalid barcode input.");
        return;
      }

      clear1DError();
      state.lastValidResult = { payload, result };

      dom1D.previewStandardName.textContent = result.standard_name;
      dom1D.previewNormalizedValue.textContent = result.encoded_data || result.normalized_data;

      if (result.checksum_enabled && result.checksum_char) {
        dom1D.previewOriginalValue.textContent = result.normalized_data;
        dom1D.previewOriginalRow.hidden = false;
        dom1D.checkDigitChip.innerHTML = `Modulo-43: <strong>${result.checksum_char}</strong>`;
        dom1D.checkDigitChip.hidden = false;
      } else {
        dom1D.previewOriginalRow.hidden = true;
        if (result.check_digit !== null && result.check_digit !== undefined) {
          dom1D.checkDigitChip.innerHTML = `Check Digit: <strong>${result.check_digit}</strong>`;
          dom1D.checkDigitChip.hidden = false;
        } else {
          dom1D.checkDigitChip.hidden = true;
        }
      }

      dom1D.contrastBadge.textContent = `Contrast: ${result.contrast_ratio}:1`;
      dom1D.contrastBadge.classList.toggle("low", result.low_contrast_warning);
      dom1D.contrastWarning.hidden = !result.low_contrast_warning;

      dom1D.previewCanvas.innerHTML = result.svg;
      dom1D.previewCanvas.hidden = false;
      dom1D.previewCanvas.classList.remove("preview-reveal");
      void dom1D.previewCanvas.offsetWidth;
      dom1D.previewCanvas.classList.add("preview-reveal");
      dom1D.previewEmpty.hidden = true;
      dom1D.exportBtns.forEach((btn) => (btn.disabled = false));
      setStatus("Ready", false);

      if (recordHistory) {
        saveToHistory(payload, result);
      }
    } catch (_err) {
      show1DError("Network error while generating barcode.");
    }
  }

  function scheduleLiveUpdate(delay = 220) {
    clearTimeout(state.debounceTimer);
    state.debounceTimer = setTimeout(() => generateBarcode({ recordHistory: false }), delay);
  }

  async function download1DBarcode(format, buttonEl) {
    if (!state.lastValidResult) return;
    const originalText = buttonEl.textContent;
    buttonEl.disabled = true;
    buttonEl.textContent = `Exporting...`;
    setStatus(`Exporting ${format.toUpperCase()}...`, true);

    try {
      const payload = { ...get1DPayload(), format };
      const response = await postJSON("/api/download", payload);

      if (!response.ok) {
        const err = await response.json().catch(() => ({}));
        show1DError(err.error || `Failed to export ${format.toUpperCase()}.`);
        return;
      }

      const blob = await response.blob();
      triggerBlobDownload(blob, `barcode.${format}`, response);
      saveToHistory(payload, state.lastValidResult.result);
      setStatus("Exported", false);
    } catch (_err) {
      show1DError(`Network error while exporting ${format.toUpperCase()}.`);
    } finally {
      buttonEl.textContent = originalText;
      buttonEl.disabled = false;
    }
  }

  function loadHistory() {
    try {
      const raw = localStorage.getItem(HISTORY_KEY);
      return raw ? JSON.parse(raw) : [];
    } catch (_err) {
      return [];
    }
  }

  function saveHistory(items) {
    try {
      localStorage.setItem(HISTORY_KEY, JSON.stringify(items.slice(0, MAX_HISTORY)));
    } catch (_err) {}
  }

  function saveToHistory(payload, result) {
    const items = loadHistory();
    const deduped = items.filter(
      (item) =>
        !(
          item.payload.standard === payload.standard &&
          item.result.normalized_data === result.normalized_data &&
          item.payload.foreground === payload.foreground &&
          item.payload.background === payload.background
        )
    );

    deduped.unshift({
      id: Date.now(),
      timestamp: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
      payload,
      result: {
        standard_name: result.standard_name,
        normalized_data: result.normalized_data,
      },
    });

    saveHistory(deduped);
    renderHistory();
  }

  function renderHistory() {
    const items = loadHistory();
    if (!items.length) {
      dom1D.historyList.innerHTML =
        '<div class="history-empty">No barcodes generated in this session yet.</div>';
      return;
    }

    dom1D.historyList.innerHTML = "";
    items.forEach((item) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "history-item";
      btn.innerHTML = `
        <span class="history-item-main">
          <span class="history-swatch" style="background:${item.payload.foreground}; box-shadow: inset 0 0 0 4px ${item.payload.background};"></span>
          <span>
            <span class="history-value"></span>
            <span class="history-meta"></span>
          </span>
        </span>
        <span class="history-time"></span>
      `;
      btn.querySelector(".history-value").textContent = item.result.normalized_data;
      btn.querySelector(".history-meta").textContent = item.result.standard_name;
      btn.querySelector(".history-time").textContent = item.timestamp;

      btn.addEventListener("click", () => restoreHistoryItem(item.payload));
      dom1D.historyList.appendChild(btn);
    });
  }

  function restoreHistoryItem(payload) {
    state.standard = payload.standard || "code128";
    updateStandardMeta();

    dom1D.dataInput.value = payload.data || "";
    updateCharCounter();

    setColorPair(dom1D.fgColorPicker, dom1D.fgHexInput, payload.foreground || DEFAULTS.foreground);
    setColorPair(dom1D.bgColorPicker, dom1D.bgHexInput, payload.background || DEFAULTS.background);

    dom1D.moduleWidthInput.value = payload.module_width ?? DEFAULTS.module_width;
    dom1D.moduleHeightInput.value = payload.module_height ?? DEFAULTS.module_height;
    dom1D.quietZoneInput.value = payload.quiet_zone ?? DEFAULTS.quiet_zone;
    dom1D.fontSizeInput.value = payload.font_size ?? DEFAULTS.font_size;
    dom1D.textDistanceInput.value = payload.text_distance ?? DEFAULTS.text_distance;
    dom1D.showTextInput.checked = payload.show_text ?? DEFAULTS.show_text;
    dom1D.addChecksumInput.checked = payload.add_checksum ?? DEFAULTS.add_checksum;
    dom1D.dpiSelect.value = String(payload.dpi ?? DEFAULTS.dpi);

    updateSliderLabels();
    generateBarcode({ recordHistory: false });
  }

  function setColorPair(pickerEl, hexEl, value) {
    const normalized = value.toUpperCase();
    hexEl.value = normalized;
    if (/^#[0-9A-F]{6}$/.test(normalized)) {
      pickerEl.value = normalized;
    }
  }

  function resetAllDefaults() {
    if (state.activeStudio === "2d") {
      setColorPair(domQR.fgPicker, domQR.fgHex, QR_DEFAULTS.foreground);
      setColorPair(domQR.bgPicker, domQR.bgHex, QR_DEFAULTS.background);
      domQR.sizeInput.value = QR_DEFAULTS.size;
      domQR.borderInput.value = QR_DEFAULTS.border;
      domQR.errorSelect.value = QR_DEFAULTS.error;
      state.qrLogoDataUrl = null;
      domQR.logoInput.value = "";
      domQR.clearLogoBtn.hidden = true;
      domQR.logoNotice.hidden = true;
      updateQRSliderLabels();
      generateQR({ immediate: true });
      return;
    }

    setColorPair(dom1D.fgColorPicker, dom1D.fgHexInput, DEFAULTS.foreground);
    setColorPair(dom1D.bgColorPicker, dom1D.bgHexInput, DEFAULTS.background);
    dom1D.moduleWidthInput.value = DEFAULTS.module_width;
    dom1D.moduleHeightInput.value = DEFAULTS.module_height;
    dom1D.quietZoneInput.value = DEFAULTS.quiet_zone;
    dom1D.fontSizeInput.value = DEFAULTS.font_size;
    dom1D.textDistanceInput.value = DEFAULTS.text_distance;
    dom1D.showTextInput.checked = DEFAULTS.show_text;
    dom1D.addChecksumInput.checked = DEFAULTS.add_checksum;
    dom1D.dpiSelect.value = String(DEFAULTS.dpi);
    updateSliderLabels();
    generateBarcode({ recordHistory: false });
  }

  dom1D.tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      const nextStd = tab.dataset.standard;
      if (nextStd === state.standard) return;
      state.standard = nextStd;
      updateStandardMeta();
      dom1D.dataInput.value = STANDARDS[nextStd].example;
      updateCharCounter();
      generateBarcode({ recordHistory: false });
    });
  });

  dom1D.useExampleBtn.addEventListener("click", () => {
    dom1D.dataInput.value = STANDARDS[state.standard].example;
    updateCharCounter();
    generateBarcode({ recordHistory: true });
  });

  dom1D.dataInput.addEventListener("input", () => {
    updateCharCounter();
    scheduleLiveUpdate(240);
  });

  dom1D.dataInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      generateBarcode({ recordHistory: true });
    }
  });

  dom1D.generateBtn.addEventListener("click", () => generateBarcode({ recordHistory: true }));
  dom1D.addChecksumInput.addEventListener("change", () => generateBarcode({ recordHistory: false }));
  dom1D.showTextInput.addEventListener("change", () => generateBarcode({ recordHistory: false }));
  dom1D.dpiSelect.addEventListener("change", () => generateBarcode({ recordHistory: false }));

  dom1D.fgColorPicker.addEventListener("input", () => {
    dom1D.fgHexInput.value = dom1D.fgColorPicker.value.toUpperCase();
    scheduleLiveUpdate(140);
  });
  dom1D.bgColorPicker.addEventListener("input", () => {
    dom1D.bgHexInput.value = dom1D.bgColorPicker.value.toUpperCase();
    scheduleLiveUpdate(140);
  });
  dom1D.fgHexInput.addEventListener("input", () => {
    if (/^#[0-9A-Fa-f]{6}$/.test(dom1D.fgHexInput.value.trim())) {
      dom1D.fgColorPicker.value = dom1D.fgHexInput.value.trim();
      scheduleLiveUpdate(180);
    }
  });
  dom1D.bgHexInput.addEventListener("input", () => {
    if (/^#[0-9A-Fa-f]{6}$/.test(dom1D.bgHexInput.value.trim())) {
      dom1D.bgColorPicker.value = dom1D.bgHexInput.value.trim();
      scheduleLiveUpdate(180);
    }
  });

  dom1D.presetChips.forEach((chip) => {
    chip.addEventListener("click", () => {
      setColorPair(dom1D.fgColorPicker, dom1D.fgHexInput, chip.dataset.fg);
      setColorPair(dom1D.bgColorPicker, dom1D.bgHexInput, chip.dataset.bg);
      generateBarcode({ recordHistory: false });
    });
  });

  [
    dom1D.moduleWidthInput,
    dom1D.moduleHeightInput,
    dom1D.quietZoneInput,
    dom1D.fontSizeInput,
    dom1D.textDistanceInput,
  ].forEach((slider) => {
    slider.addEventListener("input", () => {
      updateSliderLabels();
      scheduleLiveUpdate(160);
    });
  });

  dom1D.resetDefaultsBtn.addEventListener("click", resetAllDefaults);
  dom1D.copyValueBtn.addEventListener("click", async () => {
    const val = dom1D.previewNormalizedValue.textContent;
    if (!val) return;
    try {
      await navigator.clipboard.writeText(val);
      dom1D.copyValueBtn.textContent = "Copied";
      setTimeout(() => (dom1D.copyValueBtn.textContent = "Copy"), 1400);
    } catch (_e) {}
  });
  dom1D.exportBtns.forEach((btn) =>
    btn.addEventListener("click", () => download1DBarcode(btn.dataset.format, btn))
  );
  dom1D.clearHistoryBtn.addEventListener("click", () => {
    localStorage.removeItem(HISTORY_KEY);
    renderHistory();
  });

  // =========================================================
  // 2D STUDIO: QR Code Generator
  // =========================================================
  const domQR = {
    typeTabs: Array.from(document.querySelectorAll(".qr-type-tab")),
    fieldGroups: {
      text: document.getElementById("qrFieldsText"),
      url: document.getElementById("qrFieldsUrl"),
      wifi: document.getElementById("qrFieldsWifi"),
      vcard: document.getElementById("qrFieldsVcard"),
      email: document.getElementById("qrFieldsEmail"),
      phone: document.getElementById("qrFieldsPhone"),
    },
    textInput: document.getElementById("qrTextInput"),
    urlInput: document.getElementById("qrUrlInput"),
    wifiSsid: document.getElementById("qrWifiSsid"),
    wifiEnc: document.getElementById("qrWifiEnc"),
    wifiPass: document.getElementById("qrWifiPass"),
    wifiHidden: document.getElementById("qrWifiHidden"),
    vcardName: document.getElementById("qrVcardName"),
    vcardOrg: document.getElementById("qrVcardOrg"),
    vcardPhone: document.getElementById("qrVcardPhone"),
    vcardEmail: document.getElementById("qrVcardEmail"),
    emailTo: document.getElementById("qrEmailTo"),
    emailSubject: document.getElementById("qrEmailSubject"),
    emailBody: document.getElementById("qrEmailBody"),
    phoneInput: document.getElementById("qrPhoneInput"),

    fgPicker: document.getElementById("qrFgPicker"),
    fgHex: document.getElementById("qrFgHex"),
    bgPicker: document.getElementById("qrBgPicker"),
    bgHex: document.getElementById("qrBgHex"),
    sizeInput: document.getElementById("qrSizeInput"),
    sizeVal: document.getElementById("qrSizeVal"),
    borderInput: document.getElementById("qrBorderInput"),
    borderVal: document.getElementById("qrBorderVal"),
    errorSelect: document.getElementById("qrErrorSelect"),
    logoInput: document.getElementById("qrLogoInput"),
    clearLogoBtn: document.getElementById("qrClearLogoBtn"),
    logoNotice: document.getElementById("qrLogoNotice"),

    errorBox: document.getElementById("qrError"),
    generateBtn: document.getElementById("qrGenerateBtn"),
    contrastBadge: document.getElementById("qrContrastBadge"),
    contrastWarning: document.getElementById("qrContrastWarning"),
    previewType: document.getElementById("qrPreviewType"),
    previewSummary: document.getElementById("qrPreviewSummary"),
    copyPayloadBtn: document.getElementById("qrCopyPayloadBtn"),
    eccBadge: document.getElementById("qrEccBadge"),
    previewCanvas: document.getElementById("qrPreviewCanvas"),
    previewEmpty: document.getElementById("qrPreviewEmpty"),
    exportBtns: Array.from(document.querySelectorAll(".qr-export-btn")),
  };

  function updateQRSliderLabels() {
    domQR.sizeVal.textContent = `${domQR.sizeInput.value} px`;
    domQR.borderVal.textContent = `${domQR.borderInput.value} mod`;
  }

  function getQRPayload() {
    const fields = {
      text: domQR.textInput.value,
      url: domQR.urlInput.value,
      ssid: domQR.wifiSsid.value,
      encryption: domQR.wifiEnc.value,
      password: domQR.wifiPass.value,
      hidden: domQR.wifiHidden.checked,
      name: domQR.vcardName.value,
      org: domQR.vcardOrg.value,
      phone: state.qrType === "vcard" ? domQR.vcardPhone.value : domQR.phoneInput.value,
      email: state.qrType === "vcard" ? domQR.vcardEmail.value : domQR.emailTo.value,
      subject: domQR.emailSubject.value,
      body: domQR.emailBody.value,
    };

    return {
      qr_type: state.qrType,
      fields,
      foreground: domQR.fgHex.value.trim(),
      background: domQR.bgHex.value.trim(),
      size: parseInt(domQR.sizeInput.value, 10),
      border: parseInt(domQR.borderInput.value, 10),
      error: domQR.errorSelect.value,
      logo_data_url: state.qrLogoDataUrl,
    };
  }

  function showQRError(msg) {
    domQR.errorBox.textContent = msg;
    domQR.errorBox.hidden = false;
    domQR.previewCanvas.innerHTML = "";
    domQR.previewCanvas.hidden = true;
    domQR.previewEmpty.hidden = false;
    domQR.exportBtns.forEach((b) => (b.disabled = true));
    setStatus("QR Validation Error", false);
  }

  async function generateQR({ immediate = false } = {}) {
    clearTimeout(state.qrDebounceTimer);
    const run = async () => {
      setStatus("Generating QR...", true);
      try {
        const res = await postJSON("/api/qr/generate", getQRPayload());
        const data = await res.json();
        if (!res.ok) {
          showQRError(data.error || "Invalid QR input.");
          return;
        }

        domQR.errorBox.hidden = true;
        state.qrLastValid = data;
        domQR.previewType.textContent = `QR CODE · ${data.qr_type.toUpperCase()}`;
        domQR.previewSummary.textContent = data.summary_label;
        domQR.eccBadge.textContent = `ECC: ${data.error_level}`;
        domQR.contrastBadge.textContent = `Contrast: ${data.contrast_ratio}:1`;
        domQR.contrastBadge.classList.toggle("low", data.low_contrast_warning);
        domQR.contrastWarning.hidden = !data.low_contrast_warning;

        domQR.previewCanvas.innerHTML = data.svg;
        domQR.previewCanvas.hidden = false;
        domQR.previewCanvas.classList.remove("preview-reveal");
        void domQR.previewCanvas.offsetWidth;
        domQR.previewCanvas.classList.add("preview-reveal");
        domQR.previewEmpty.hidden = true;
        domQR.exportBtns.forEach((b) => (b.disabled = false));
        setStatus("Ready", false);
      } catch (_err) {
        showQRError("Network error while generating QR code.");
      }
    };

    if (immediate) await run();
    else state.qrDebounceTimer = setTimeout(run, 220);
  }

  domQR.typeTabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      state.qrType = tab.dataset.qrType;
      domQR.typeTabs.forEach((t) => {
        const active = t.dataset.qrType === state.qrType;
        t.classList.toggle("active", active);
        t.setAttribute("aria-selected", active ? "true" : "false");
      });
      Object.entries(domQR.fieldGroups).forEach(([k, el]) => {
        el.hidden = k !== state.qrType;
      });
      generateQR({ immediate: true });
    });
  });

  [
    domQR.textInput,
    domQR.urlInput,
    domQR.wifiSsid,
    domQR.wifiPass,
    domQR.vcardName,
    domQR.vcardOrg,
    domQR.vcardPhone,
    domQR.vcardEmail,
    domQR.emailTo,
    domQR.emailSubject,
    domQR.emailBody,
    domQR.phoneInput,
  ].forEach((el) => el.addEventListener("input", () => generateQR()));

  [domQR.wifiEnc, domQR.wifiHidden, domQR.errorSelect].forEach((el) =>
    el.addEventListener("change", () => generateQR({ immediate: true }))
  );

  domQR.fgPicker.addEventListener("input", () => {
    domQR.fgHex.value = domQR.fgPicker.value.toUpperCase();
    generateQR();
  });
  domQR.bgPicker.addEventListener("input", () => {
    domQR.bgHex.value = domQR.bgPicker.value.toUpperCase();
    generateQR();
  });
  domQR.fgHex.addEventListener("input", () => {
    if (/^#[0-9A-Fa-f]{6}$/.test(domQR.fgHex.value.trim())) {
      domQR.fgPicker.value = domQR.fgHex.value.trim();
      generateQR();
    }
  });
  domQR.bgHex.addEventListener("input", () => {
    if (/^#[0-9A-Fa-f]{6}$/.test(domQR.bgHex.value.trim())) {
      domQR.bgPicker.value = domQR.bgHex.value.trim();
      generateQR();
    }
  });

  [domQR.sizeInput, domQR.borderInput].forEach((s) =>
    s.addEventListener("input", () => {
      updateQRSliderLabels();
      generateQR();
    })
  );

  domQR.logoInput.addEventListener("change", (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (file.size > 1024 * 1024) {
      showQRError("Logo image must be 1 MB or smaller.");
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      state.qrLogoDataUrl = reader.result;
      domQR.clearLogoBtn.hidden = false;
      domQR.logoNotice.hidden = false;
      domQR.errorSelect.value = "H";
      generateQR({ immediate: true });
    };
    reader.readAsDataURL(file);
  });

  domQR.clearLogoBtn.addEventListener("click", () => {
    state.qrLogoDataUrl = null;
    domQR.logoInput.value = "";
    domQR.clearLogoBtn.hidden = true;
    domQR.logoNotice.hidden = true;
    generateQR({ immediate: true });
  });

  domQR.generateBtn.addEventListener("click", () => generateQR({ immediate: true }));

  domQR.copyPayloadBtn.addEventListener("click", async () => {
    if (!state.qrLastValid?.payload_text) return;
    try {
      await navigator.clipboard.writeText(state.qrLastValid.payload_text);
      domQR.copyPayloadBtn.textContent = "Copied";
      setTimeout(() => (domQR.copyPayloadBtn.textContent = "Copy"), 1400);
    } catch (_e) {}
  });

  domQR.exportBtns.forEach((btn) => {
    btn.addEventListener("click", async () => {
      const fmt = btn.dataset.format;
      const orig = btn.textContent;
      btn.disabled = true;
      btn.textContent = "Exporting...";
      setStatus(`Exporting QR ${fmt.toUpperCase()}...`, true);
      try {
        const res = await postJSON("/api/qr/download", { ...getQRPayload(), format: fmt });
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          showQRError(err.error || "QR export failed.");
          return;
        }
        const blob = await res.blob();
        triggerBlobDownload(blob, `qr.${fmt}`, res);
        setStatus("Exported", false);
      } catch (_err) {
        showQRError("Network error during QR export.");
      } finally {
        btn.textContent = orig;
        btn.disabled = false;
      }
    });
  });

  // =========================================================
  // SHARED SCANNER ENGINE (Dedicated 1D & 2D QR Scanners)
  // =========================================================
  const ALLOWED_SCAN_IMAGE_TYPES = ["image/png", "image/jpeg", "image/webp"];
  const ALLOWED_SCAN_IMAGE_EXT_RE = /\.(png|jpe?g|webp)$/i;
  const MAX_SCAN_UPLOAD_BYTES = 10 * 1024 * 1024;
  const MAX_DECODE_WIDTH = 1600;
  const CAMERA_1D_INTERVAL_MS = 100;
  const FORMAT_LABELS_1D = {
    CODE_128: "Code 128",
    CODE_39: "Code 39",
    EAN_13: "EAN-13",
    UPC_A: "UPC-A",
    ITF: "ITF",
  };

  function classifyDecodedQR(text) {
    const t = text.trim();
    if (/^https?:\/\/\S+/i.test(t)) return { label: "Website URL", isUrl: true };
    if (/^WIFI:/i.test(t)) return { label: "Wi-Fi Config", isUrl: false };
    if (/^BEGIN:VCARD/i.test(t)) return { label: "Contact (vCard)", isUrl: false };
    if (/^mailto:/i.test(t)) return { label: "Email Address", isUrl: false };
    if (/^tel:/i.test(t)) return { label: "Phone Number", isUrl: false };
    return { label: "Plain Text", isUrl: false };
  }

  function rgbaToGrayscale(data, width, height) {
    const gray = new Uint8ClampedArray(width * height);
    for (let i = 0, j = 0; i < gray.length; i += 1, j += 4) {
      const alpha = data[j + 3] / 255;
      const lum = (data[j] * 299 + data[j + 1] * 587 + data[j + 2] * 114) / 1000;
      gray[i] = lum * alpha + 255 * (1 - alpha);
    }
    return gray;
  }

  function padWhiteImageData(imageData) {
    const { data, width, height } = imageData;
    const pad = Math.max(24, Math.round(Math.min(width, height) * 0.08));
    const pw = width + pad * 2;
    const ph = height + pad * 2;
    const out = new Uint8ClampedArray(pw * ph * 4);
    out.fill(255);
    for (let y = 0; y < height; y += 1) {
      const srcOff = y * width * 4;
      const dstOff = ((y + pad) * pw + pad) * 4;
      out.set(data.subarray(srcOff, srcOff + width * 4), dstOff);
    }
    return { data: out, width: pw, height: ph };
  }

  function getScanPixels(canvas, source, width, height, rotate = false) {
    const scale = Math.min(1, MAX_DECODE_WIDTH / Math.max(width, height));
    const w = Math.max(1, Math.round(width * scale));
    const h = Math.max(1, Math.round(height * scale));
    canvas.width = rotate ? h : w;
    canvas.height = rotate ? w : h;
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    if (rotate) {
      ctx.translate(h, 0);
      ctx.rotate(Math.PI / 2);
    }
    ctx.drawImage(source, 0, 0, w, h);
    return ctx.getImageData(0, 0, canvas.width, canvas.height);
  }

  function decodeQRImageData(imageData) {
    if (typeof window.jsQR === "function") {
      const direct = window.jsQR(imageData.data, imageData.width, imageData.height, {
        inversionAttempts: "attemptBoth",
      });
      if (direct && direct.data) return direct.data;
    }

    const padded = padWhiteImageData(imageData);
    if (typeof window.jsQR === "function") {
      const paddedHit = window.jsQR(padded.data, padded.width, padded.height, {
        inversionAttempts: "attemptBoth",
      });
      if (paddedHit && paddedHit.data) return paddedHit.data;
    }

    const ZX = window.ZXing;
    if (ZX && ZX.QRCodeReader) {
      const gray = rgbaToGrayscale(padded.data, padded.width, padded.height);
      const hints = new Map([[ZX.DecodeHintType.TRY_HARDER, true]]);
      const source = new ZX.RGBLuminanceSource(gray, padded.width, padded.height);
      for (const Binarizer of [ZX.HybridBinarizer, ZX.GlobalHistogramBinarizer]) {
        try {
          const result = new ZX.QRCodeReader().decode(
            new ZX.BinaryBitmap(new Binarizer(source)),
            hints
          );
          if (result && result.getText()) return result.getText();
        } catch (_err) {
          // Try next binarizer.
        }
      }
    }
    return null;
  }

  function decode1DImageData(imageData) {
    const ZX = window.ZXing;
    if (!ZX) return null;
    const gray = rgbaToGrayscale(imageData.data, imageData.width, imageData.height);
    const hints = new Map([
      [
        ZX.DecodeHintType.POSSIBLE_FORMATS,
        Object.keys(FORMAT_LABELS_1D).map((name) => ZX.BarcodeFormat[name]),
      ],
      [ZX.DecodeHintType.TRY_HARDER, true],
    ]);
    const source = new ZX.RGBLuminanceSource(gray, imageData.width, imageData.height);
    for (const Binarizer of [ZX.HybridBinarizer, ZX.GlobalHistogramBinarizer]) {
      try {
        const result = new ZX.MultiFormatOneDReader(hints).decode(
          new ZX.BinaryBitmap(new Binarizer(source)),
          hints
        );
        const format = FORMAT_LABELS_1D[ZX.BarcodeFormat[result.getBarcodeFormat()]];
        if (format) return { text: result.getText(), format };
      } catch (_err) {
        // No readable barcode with this binarizer.
      }
    }
    return null;
  }

  function isSupportedScanImage(file) {
    if (file.type && ALLOWED_SCAN_IMAGE_TYPES.includes(file.type.toLowerCase())) {
      return true;
    }
    return ALLOWED_SCAN_IMAGE_EXT_RE.test(file.name || "");
  }

  function detachTrackEndedListeners(stream) {
    if (!stream) return;
    stream.getTracks().forEach((track) => {
      if (track._bcsEndedHandler) {
        track.removeEventListener("ended", track._bcsEndedHandler);
        delete track._bcsEndedHandler;
      }
    });
  }

  function createScannerController(cfg) {
    const dom = cfg.dom;
    const is1D = cfg.mode === "1d";
    const noun = is1D ? "barcode" : "QR";
    const local = {
      stream: null,
      raf: null,
      starting: false,
      startupSeq: 0,
      uploadSeq: 0,
      last1DAttempt: 0,
      pending1D: new Map(),
    };

    function setScannerState(nextState, label) {
      if (dom.viewport) dom.viewport.dataset.scanState = nextState;
      if (dom.statePill) {
        dom.statePill.dataset.state = nextState;
        dom.statePill.textContent = label;
      }
    }

    function showScanError(message) {
      dom.errorBox.textContent = message;
      dom.errorBox.hidden = false;
    }

    function resetResult() {
      dom.typeBadge.textContent = "Waiting";
      dom.typeBadge.className = "badge badge-neutral";
      dom.resultText.textContent = is1D ? "No barcode decoded yet." : "No QR code decoded yet.";
      dom.safeNote.textContent = "Manual inspection mode";
      dom.copyBtn.disabled = true;
      if (dom.openUrlBtn) {
        dom.openUrlBtn.hidden = true;
        dom.openUrlBtn.removeAttribute("href");
      }
    }

    function displayResult(decoded) {
      if (is1D) {
        const time = new Date().toLocaleTimeString([], {
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
        });
        dom.typeBadge.textContent = decoded.format;
        dom.typeBadge.className = "badge badge-neutral";
        dom.resultText.textContent = decoded.text;
        dom.safeNote.textContent = `Decoded at ${time}`;
        dom.copyBtn.disabled = false;
        setScannerState("detected", "Detected");
        setStatus("Barcode Decoded", false);
        return;
      }

      const info = classifyDecodedQR(decoded);
      dom.typeBadge.textContent = info.label;
      dom.typeBadge.className = info.isUrl ? "badge badge-gs1" : "badge badge-neutral";
      dom.resultText.textContent = decoded;
      dom.copyBtn.disabled = false;
      if (dom.openUrlBtn) {
        if (info.isUrl) {
          dom.openUrlBtn.href = decoded.trim();
          dom.openUrlBtn.hidden = false;
        } else {
          dom.openUrlBtn.hidden = true;
          dom.openUrlBtn.removeAttribute("href");
        }
      }
      setScannerState("detected", "Detected");
      setStatus("QR Decoded", false);
    }

    function stopCamera({ preserveDetected = false, nextState = "idle", stateLabel = "Idle" } = {}) {
      local.startupSeq += 1;
      local.starting = false;
      if (local.raf) {
        cancelAnimationFrame(local.raf);
        local.raf = null;
      }
      const activeStream = local.stream;
      local.stream = null;
      if (activeStream) {
        detachTrackEndedListeners(activeStream);
        activeStream.getTracks().forEach((track) => track.stop());
      }
      dom.video.hidden = true;
      dom.video.srcObject = null;
      dom.placeholder.hidden = false;
      dom.startBtn.hidden = false;
      dom.startBtn.disabled = false;
      dom.stopBtn.hidden = true;
      if (!preserveDetected) {
        setScannerState(nextState, stateLabel);
      }
    }

    function scanVideoFrame(now = 0) {
      if (!local.stream) {
        local.raf = null;
        return;
      }
      if (dom.video.readyState !== dom.video.HAVE_ENOUGH_DATA) {
        local.raf = requestAnimationFrame(scanVideoFrame);
        return;
      }
      const w = dom.video.videoWidth;
      const h = dom.video.videoHeight;
      if (w && h) {
        if (is1D) {
          if (now - local.last1DAttempt >= CAMERA_1D_INTERVAL_MS) {
            local.last1DAttempt = now;
            const hit = decode1DImageData(getScanPixels(dom.canvas, dom.video, w, h));
            if (hit) {
              const key = `${hit.format}|${hit.text}`;
              local.pending1D.set(key, (local.pending1D.get(key) || 0) + 1);
              if (local.pending1D.get(key) >= 2) {
                displayResult(hit);
                stopCamera({ preserveDetected: true });
                return;
              }
            }
          }
        } else if (typeof window.jsQR === "function") {
          dom.canvas.width = w;
          dom.canvas.height = h;
          const ctx = dom.canvas.getContext("2d", { willReadFrequently: true });
          ctx.drawImage(dom.video, 0, 0, w, h);
          const imageData = ctx.getImageData(0, 0, w, h);
          const code = window.jsQR(imageData.data, w, h, { inversionAttempts: "dontInvert" });
          if (code && code.data) {
            displayResult(code.data);
            stopCamera({ preserveDetected: true });
            return;
          }
        }
      }
      if (local.stream) {
        local.raf = requestAnimationFrame(scanVideoFrame);
      }
    }

    dom.startBtn.addEventListener("click", async () => {
      if (local.starting) return;

      dom.errorBox.hidden = true;
      if (is1D && !window.ZXing) {
        showScanError("The barcode decoder failed to load. Reload the page and try again.");
        setScannerState("error", "Decoder Unavailable");
        return;
      }
      const isLocalhost = ["localhost", "127.0.0.1"].includes(window.location.hostname);
      if (!window.isSecureContext && !isLocalhost) {
        showScanError(
          `Camera access requires HTTPS or localhost. You can still upload a ${noun} image file below.`
        );
        setScannerState("error", "Camera Unavailable");
        return;
      }
      if (!navigator.mediaDevices?.getUserMedia) {
        showScanError(
          `Camera API is not supported in this browser. Please upload a ${noun} image file instead.`
        );
        setScannerState("error", "Camera Unavailable");
        return;
      }

      stopCamera();
      local.uploadSeq += 1;
      local.pending1D = new Map();
      local.last1DAttempt = 0;
      if (is1D) resetResult();
      local.starting = true;
      const startupToken = ++local.startupSeq;
      dom.startBtn.disabled = true;
      dom.stopBtn.hidden = false;
      setScannerState("starting", "Starting Camera");

      let acquiredStream = null;
      try {
        acquiredStream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: "environment" },
        });

        if (startupToken !== local.startupSeq) {
          acquiredStream.getTracks().forEach((track) => track.stop());
          return;
        }

        if (local.stream) {
          const prev = local.stream;
          local.stream = null;
          detachTrackEndedListeners(prev);
          prev.getTracks().forEach((track) => track.stop());
        }
        local.stream = acquiredStream;

        const handleExternalTrackEnd = () => {
          if (local.stream !== acquiredStream) return;
          stopCamera({ nextState: "error", stateLabel: "Camera Unavailable" });
          showScanError(
            `Camera feed ended unexpectedly. Restart the camera or upload a ${noun} image.`
          );
          setStatus("Camera Ended", false);
        };

        acquiredStream.getVideoTracks().forEach((track) => {
          track._bcsEndedHandler = handleExternalTrackEnd;
          track.addEventListener("ended", handleExternalTrackEnd, { once: true });
        });

        dom.video.srcObject = acquiredStream;
        await dom.video.play();

        if (startupToken !== local.startupSeq) {
          detachTrackEndedListeners(acquiredStream);
          acquiredStream.getTracks().forEach((track) => track.stop());
          if (local.stream === acquiredStream) local.stream = null;
          if (dom.video.srcObject === acquiredStream) dom.video.srcObject = null;
          return;
        }

        local.starting = false;
        dom.startBtn.disabled = false;
        dom.placeholder.hidden = true;
        dom.video.hidden = false;
        dom.startBtn.hidden = true;
        dom.stopBtn.hidden = false;
        setScannerState("scanning", "Scanning");
        setStatus("Camera Scanning...", true);
        scanVideoFrame();
      } catch (err) {
        if (acquiredStream && local.stream !== acquiredStream) {
          detachTrackEndedListeners(acquiredStream);
          acquiredStream.getTracks().forEach((track) => track.stop());
        }
        if (startupToken !== local.startupSeq) {
          return;
        }
        stopCamera({ nextState: "error", stateLabel: "Camera Unavailable" });
        showScanError(
          err?.name === "NotAllowedError"
            ? `Camera permission was denied. Allow camera access in browser settings or upload a ${noun} image.`
            : `Unable to access device camera. Try uploading a ${noun} image instead.`
        );
        setStatus("Camera Unavailable", false);
      }
    });

    dom.stopBtn.addEventListener("click", () => {
      stopCamera();
      setStatus("Ready", false);
    });

    dom.fileInput.addEventListener("change", (e) => {
      const file = e.target.files?.[0];
      if (!file) return;
      e.target.value = "";
      dom.errorBox.hidden = true;
      const uploadToken = ++local.uploadSeq;

      stopCamera();
      resetResult();
      if (!isSupportedScanImage(file)) {
        showScanError("Unsupported file type. Upload a PNG, JPG or WEBP image.");
        setScannerState("error", "Unsupported File");
        return;
      }
      if (file.size > MAX_SCAN_UPLOAD_BYTES) {
        showScanError("Image is too large. The limit is 10 MB.");
        setScannerState("error", "File Too Large");
        return;
      }
      setScannerState("starting", "Decoding Image");

      const img = new Image();
      const url = URL.createObjectURL(file);
      img.onload = () => {
        URL.revokeObjectURL(url);
        if (uploadToken !== local.uploadSeq) return;

        let decoded = null;
        try {
          if (is1D) {
            decoded =
              decode1DImageData(getScanPixels(dom.canvas, img, img.width, img.height)) ||
              decode1DImageData(getScanPixels(dom.canvas, img, img.width, img.height, true));
          } else {
            decoded =
              decodeQRImageData(getScanPixels(dom.canvas, img, img.width, img.height)) ||
              decodeQRImageData(getScanPixels(dom.canvas, img, img.width, img.height, true));
          }
        } catch (_err) {
          decoded = null;
        }

        if (decoded) {
          displayResult(decoded);
        } else {
          showScanError(
            is1D
              ? "No readable 1D barcode was found in that image."
              : "No readable QR code was found in that image."
          );
          setScannerState("error", "Not Readable");
        }
      };
      img.onerror = () => {
        URL.revokeObjectURL(url);
        if (uploadToken !== local.uploadSeq) return;
        showScanError("Could not load the selected image file.");
        setScannerState("error", "Not Readable");
      };
      img.src = url;
    });

    dom.copyBtn.addEventListener("click", async () => {
      const txt = dom.resultText.textContent;
      if (!txt) return;
      try {
        await navigator.clipboard.writeText(txt);
        dom.copyBtn.textContent = "Copied";
        setTimeout(() => (dom.copyBtn.textContent = "Copy Content"), 1400);
      } catch (_e) {}
    });

    return { stopCamera };
  }

  const qrScanner = createScannerController({
    mode: "qr",
    dom: {
      startBtn: document.getElementById("startCameraBtn"),
      stopBtn: document.getElementById("stopCameraBtn"),
      fileInput: document.getElementById("qrScanFileInput"),
      errorBox: document.getElementById("scannerError"),
      video: document.getElementById("scannerVideo"),
      canvas: document.getElementById("scannerCanvas"),
      viewport: document.getElementById("scannerViewport"),
      statePill: document.getElementById("scannerStatePill"),
      placeholder: document.getElementById("scannerPlaceholder"),
      typeBadge: document.getElementById("scanTypeBadge"),
      resultText: document.getElementById("scanResultText"),
      copyBtn: document.getElementById("copyScanResultBtn"),
      openUrlBtn: document.getElementById("openScannedUrlBtn"),
      safeNote: document.getElementById("scanSafeNote"),
    },
  });

  const barcode1DScanner = createScannerController({
    mode: "1d",
    dom: {
      startBtn: document.getElementById("start1DCameraBtn"),
      stopBtn: document.getElementById("stop1DCameraBtn"),
      fileInput: document.getElementById("scan1DFileInput"),
      errorBox: document.getElementById("scanner1DError"),
      video: document.getElementById("scanner1DVideo"),
      canvas: document.getElementById("scanner1DCanvas"),
      viewport: document.getElementById("scanner1DViewport"),
      statePill: document.getElementById("scanner1DStatePill"),
      placeholder: document.getElementById("scanner1DPlaceholder"),
      typeBadge: document.getElementById("scan1DTypeBadge"),
      resultText: document.getElementById("scan1DResultText"),
      copyBtn: document.getElementById("copy1DScanResultBtn"),
      openUrlBtn: null,
      safeNote: document.getElementById("scan1DSafeNote"),
    },
  });

  stopAllScanners = () => {
    qrScanner.stopCamera();
    barcode1DScanner.stopCamera();
  };

  // =========================================================
  // BULK CSV BARCODE GENERATOR
  // =========================================================
  const domBulk = {
    fileInput: document.getElementById("bulkCsvInput"),
    dropzone: document.getElementById("bulkDropzone"),
    fileName: document.getElementById("bulkFileName"),
    loadSampleBtn: document.getElementById("loadSampleCsvBtn"),
    colSelect: document.getElementById("bulkColumnSelect"),
    stdSelect: document.getElementById("bulkStandardSelect"),
    fmtSelect: document.getElementById("bulkFormatSelect"),
    errorBox: document.getElementById("bulkError"),
    validateBtn: document.getElementById("bulkValidateBtn"),
    downloadBtn: document.getElementById("bulkDownloadBtn"),
    statsBox: document.getElementById("bulkStats"),
    totalCount: document.getElementById("bulkTotalCount"),
    validCount: document.getElementById("bulkValidCount"),
    errorCount: document.getElementById("bulkErrorCount"),
    resultsWrap: document.getElementById("bulkResultsWrap"),
  };

  async function parseBulkCsv({ file = null, csvText = null, label = "Uploaded CSV" }) {
    domBulk.errorBox.hidden = true;
    try {
      let res;
      if (file) {
        const fd = new FormData();
        fd.append("file", file);
        res = await fetch("/api/bulk/parse", {
          method: "POST",
          headers: { "X-CSRF-Token": CSRF_TOKEN },
          body: fd,
        });
      } else {
        res = await postJSON("/api/bulk/parse", { csv_text: csvText });
      }
      const data = await res.json();
      if (!res.ok) {
        domBulk.errorBox.textContent = data.error || "Invalid CSV file.";
        domBulk.errorBox.hidden = false;
        return;
      }

      state.bulkCsvText = data.csv_text;
      domBulk.fileName.textContent = `${label} (${data.row_count} rows)`;
      domBulk.colSelect.innerHTML = "";
      data.headers.forEach((h) => {
        const opt = document.createElement("option");
        opt.value = h;
        opt.textContent = h;
        domBulk.colSelect.appendChild(opt);
      });
      domBulk.colSelect.disabled = false;
      domBulk.validateBtn.disabled = false;
      domBulk.downloadBtn.disabled = false;
      validateBulkCsv();
    } catch (_err) {
      domBulk.errorBox.textContent = "Network error while parsing CSV.";
      domBulk.errorBox.hidden = false;
    }
  }

  async function validateBulkCsv() {
    if (!state.bulkCsvText) return;
    domBulk.errorBox.hidden = true;
    try {
      const res = await postJSON("/api/bulk/validate", {
        csv_text: state.bulkCsvText,
        column: domBulk.colSelect.value,
        standard: domBulk.stdSelect.value,
      });
      const data = await res.json();
      if (!res.ok) {
        domBulk.errorBox.textContent = data.error || "Validation failed.";
        domBulk.errorBox.hidden = false;
        return;
      }

      domBulk.statsBox.hidden = false;
      domBulk.totalCount.textContent = data.total;
      domBulk.validCount.textContent = data.valid_count;
      domBulk.errorCount.textContent = data.error_count;
      domBulk.downloadBtn.disabled = data.valid_count === 0;

      const table = document.createElement("table");
      table.className = "bulk-table";
      table.innerHTML = `
        <thead>
          <tr><th>Row</th><th>Input</th><th>Status</th><th>Details</th></tr>
        </thead>
        <tbody></tbody>
      `;
      const tbody = table.querySelector("tbody");
      data.rows.forEach((r) => {
        const tr = document.createElement("tr");
        tr.innerHTML = `
          <td>${r.row}</td>
          <td class="mono-text"></td>
          <td class="${r.valid ? "row-status-ok" : "row-status-err"}">${r.valid ? "Valid" : "Error"}</td>
          <td></td>
        `;
        tr.children[1].textContent = r.raw_value || "(empty)";
        tr.children[3].textContent = r.valid ? r.normalized_value : r.error;
        tbody.appendChild(tr);
      });
      domBulk.resultsWrap.innerHTML = "";
      domBulk.resultsWrap.appendChild(table);
    } catch (_err) {
      domBulk.errorBox.textContent = "Network error while validating CSV.";
      domBulk.errorBox.hidden = false;
    }
  }

  domBulk.fileInput.addEventListener("change", (e) => {
    const file = e.target.files?.[0];
    if (file) parseBulkCsv({ file, label: file.name });
  });

  domBulk.dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    domBulk.dropzone.classList.add("dragover");
  });
  domBulk.dropzone.addEventListener("dragleave", () => domBulk.dropzone.classList.remove("dragover"));
  domBulk.dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    domBulk.dropzone.classList.remove("dragover");
    const file = e.dataTransfer.files?.[0];
    if (file) parseBulkCsv({ file, label: file.name });
  });

  domBulk.loadSampleBtn.addEventListener("click", () => {
    const sample = "sku,product_name\nBCS-2026-001,Warehouse Box A\nBCS-2026-002,Warehouse Box B\nBCS-2026-003,Pallet Tag C\n";
    parseBulkCsv({ csvText: sample, label: "sample-skus.csv" });
  });

  domBulk.validateBtn.addEventListener("click", validateBulkCsv);
  domBulk.colSelect.addEventListener("change", validateBulkCsv);
  domBulk.stdSelect.addEventListener("change", validateBulkCsv);

  domBulk.downloadBtn.addEventListener("click", async () => {
    if (!state.bulkCsvText) return;
    const orig = domBulk.downloadBtn.textContent;
    domBulk.downloadBtn.disabled = true;
    domBulk.downloadBtn.textContent = "Building ZIP...";
    setStatus("Building ZIP...", true);
    try {
      const res = await postJSON("/api/bulk/download", {
        csv_text: state.bulkCsvText,
        column: domBulk.colSelect.value,
        standard: domBulk.stdSelect.value,
        format: domBulk.fmtSelect.value,
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        domBulk.errorBox.textContent = err.error || "ZIP export failed.";
        domBulk.errorBox.hidden = false;
        return;
      }
      const blob = await res.blob();
      triggerBlobDownload(blob, "barcodes-bulk.zip", res);
      setStatus("ZIP Exported", false);
    } catch (_err) {
      domBulk.errorBox.textContent = "Network error during ZIP export.";
      domBulk.errorBox.hidden = false;
    } finally {
      domBulk.downloadBtn.textContent = orig;
      domBulk.downloadBtn.disabled = false;
    }
  });

  // =========================================================
  // PRINTABLE A4 LABEL SHEET DESIGNER
  // =========================================================
  const domLabels = {
    layoutSelect: document.getElementById("labelLayoutSelect"),
    layoutDesc: document.getElementById("labelLayoutDesc"),
    stdSelect: document.getElementById("labelStandardSelect"),
    itemsList: document.getElementById("labelItemsList"),
    addItemBtn: document.getElementById("addLabelItemBtn"),
    showTitle: document.getElementById("labelShowTitle"),
    showValue: document.getElementById("labelShowValue"),
    fillSheet: document.getElementById("labelFillSheet"),
    errorBox: document.getElementById("labelError"),
    previewBtn: document.getElementById("labelPreviewBtn"),
    downloadBtn: document.getElementById("labelDownloadBtn"),
    previewMeta: document.getElementById("labelPreviewMeta"),
    sheetGrid: document.getElementById("a4SheetGrid"),
  };

  function addLabelRow(value = "", title = "", copies = 1) {
    const row = document.createElement("div");
    row.className = "label-item-row";
    row.innerHTML = `
      <input type="text" class="text-input mono-input label-val-input" placeholder="Barcode value" value="${value}" />
      <input type="text" class="text-input label-title-input" placeholder="Product name (optional)" value="${title}" />
      <input type="number" class="text-input label-copies-input" min="1" max="50" value="${copies}" title="Copies" />
      <button type="button" class="btn btn-ghost btn-xs label-remove-btn" title="Remove row">✕</button>
    `;
    row.querySelector(".label-remove-btn").addEventListener("click", () => {
      if (domLabels.itemsList.children.length > 1) {
        row.remove();
      }
    });
    domLabels.itemsList.appendChild(row);
  }

  function collectLabelPayload() {
    const items = Array.from(domLabels.itemsList.querySelectorAll(".label-item-row")).map((row) => ({
      value: row.querySelector(".label-val-input").value,
      title: row.querySelector(".label-title-input").value,
      copies: parseInt(row.querySelector(".label-copies-input").value || "1", 10),
    }));
    return {
      layout: domLabels.layoutSelect.value,
      standard: domLabels.stdSelect.value,
      show_title: domLabels.showTitle.checked,
      show_value: domLabels.showValue.checked,
      fill_sheet: domLabels.fillSheet.checked,
      items,
    };
  }

  async function updateLabelPreview() {
    domLabels.errorBox.hidden = true;
    const payload = collectLabelPayload();
    try {
      const res = await postJSON("/api/labels/preview", payload);
      const data = await res.json();
      if (!res.ok) {
        domLabels.errorBox.textContent = data.error || "Invalid label sheet configuration.";
        domLabels.errorBox.hidden = false;
        return;
      }

      const cols = data.layout.cols;
      const perPage = data.layout.cols * data.layout.rows;
      domLabels.previewMeta.textContent = `${data.total_labels} label(s) · ${data.pages} A4 page(s) · Showing Page 1`;
      domLabels.sheetGrid.style.gridTemplateColumns = `repeat(${cols}, minmax(0, 1fr))`;
      domLabels.sheetGrid.innerHTML = "";

      data.slots.slice(0, perPage).forEach((slot) => {
        const cell = document.createElement("div");
        cell.className = "a4-cell";
        if (payload.show_title && slot.title) {
          const t = document.createElement("div");
          t.className = "a4-cell-title";
          t.textContent = slot.title;
          cell.appendChild(t);
        }
        const svgWrap = document.createElement("div");
        svgWrap.className = "a4-cell-svg";
        svgWrap.innerHTML = slot.svg;
        cell.appendChild(svgWrap);
        if (payload.show_value) {
          const v = document.createElement("div");
          v.className = "a4-cell-val";
          v.textContent = slot.normalized_value;
          cell.appendChild(v);
        }
        domLabels.sheetGrid.appendChild(cell);
      });
    } catch (_err) {
      domLabels.errorBox.textContent = "Network error while generating label preview.";
      domLabels.errorBox.hidden = false;
    }
  }

  domLabels.layoutSelect.addEventListener("change", () => {
    const meta = LABEL_LAYOUTS[domLabels.layoutSelect.value];
    if (meta) domLabels.layoutDesc.textContent = meta.description;
    updateLabelPreview();
  });
  domLabels.stdSelect.addEventListener("change", updateLabelPreview);
  domLabels.showTitle.addEventListener("change", updateLabelPreview);
  domLabels.showValue.addEventListener("change", updateLabelPreview);
  domLabels.fillSheet.addEventListener("change", updateLabelPreview);
  domLabels.addItemBtn.addEventListener("click", () => addLabelRow("BCS-2026-0099", "Sample Item", 1));
  domLabels.previewBtn.addEventListener("click", updateLabelPreview);

  domLabels.downloadBtn.addEventListener("click", async () => {
    domLabels.errorBox.hidden = true;
    const orig = domLabels.downloadBtn.textContent;
    domLabels.downloadBtn.disabled = true;
    domLabels.downloadBtn.textContent = "Building PDF...";
    setStatus("Building A4 PDF...", true);
    try {
      const res = await postJSON("/api/labels/download", collectLabelPayload());
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        domLabels.errorBox.textContent = err.error || "Failed to generate A4 PDF.";
        domLabels.errorBox.hidden = false;
        return;
      }
      const blob = await res.blob();
      triggerBlobDownload(blob, "barcode-labels-a4.pdf", res);
      setStatus("A4 PDF Exported", false);
    } catch (_err) {
      domLabels.errorBox.textContent = "Network error while generating A4 PDF.";
      domLabels.errorBox.hidden = false;
    } finally {
      domLabels.downloadBtn.textContent = orig;
      domLabels.downloadBtn.disabled = false;
    }
  });

  // =========================================================
  // Initialize Platform
  // =========================================================
  updateStandardMeta();
  updateCharCounter();
  updateSliderLabels();
  updateQRSliderLabels();
  renderHistory();
  generateBarcode({ recordHistory: false });

  addLabelRow("BCS-2026-0042", "Studio Kit Alpha", 3);
  addLabelRow("BCS-2026-0043", "Studio Kit Beta", 3);

  try {
    const saved1DView = sessionStorage.getItem(VIEW_1D_SESSION_KEY);
    if (saved1DView && saved1DView.startsWith("1d-")) {
      switchSubView(saved1DView, { persist: false });
    }
    const saved2DView = sessionStorage.getItem(VIEW_2D_SESSION_KEY);
    if (saved2DView && saved2DView.startsWith("2d-")) {
      switchSubView(saved2DView, { persist: false });
    }
    const savedStudio = sessionStorage.getItem(STUDIO_SESSION_KEY);
    if (savedStudio === "2d" || savedStudio === "1d") {
      switchStudio(savedStudio, { persist: false, engage: true });
    }
  } catch (_e) {}

  // Subtle cursor-responsive glass spotlight on cards & 3D ambient parallax
  if (window.matchMedia("(hover: hover) and (prefers-reduced-motion: no-preference)").matches) {
    document.querySelectorAll(".card").forEach((card) => {
      card.addEventListener("pointermove", (e) => {
        const rect = card.getBoundingClientRect();
        card.style.setProperty("--mouse-x", `${e.clientX - rect.left}px`);
        card.style.setProperty("--mouse-y", `${e.clientY - rect.top}px`);
      });
    });

    const ambientScene = document.querySelector(".ambient-3d-scene");
    if (ambientScene) {
      let parallaxRaf = null;
      let targetX = 0;
      let targetY = 0;

      const onPointerMove = (e) => {
        targetX = (e.clientX / window.innerWidth - 0.5) * 2;
        targetY = (e.clientY / window.innerHeight - 0.5) * 2;
        if (parallaxRaf === null) {
          parallaxRaf = requestAnimationFrame(() => {
            ambientScene.style.setProperty("--px", targetX.toFixed(3));
            ambientScene.style.setProperty("--py", targetY.toFixed(3));
            parallaxRaf = null;
          });
        }
      };

      window.addEventListener("pointermove", onPointerMove, { passive: true });
      window.addEventListener("pagehide", () => {
        window.removeEventListener("pointermove", onPointerMove);
        if (parallaxRaf !== null) {
          cancelAnimationFrame(parallaxRaf);
          parallaxRaf = null;
        }
      });
    }
  }
})();
