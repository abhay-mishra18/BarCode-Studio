(() => {
  "use strict";

  const bootstrapEl = document.getElementById("studio-bootstrap");
  const BOOTSTRAP = JSON.parse(bootstrapEl.textContent);
  const STANDARDS = BOOTSTRAP.standards;
  const DEFAULTS = BOOTSTRAP.defaults;

  const HISTORY_KEY = "barcode_studio_history_v1";
  const MAX_HISTORY = 15;

  const state = {
    standard: "code128",
    lastValidResult: null,
    debounceTimer: null,
  };

  // DOM References
  const dom = {
    tabs: Array.from(document.querySelectorAll(".standard-tab")),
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
    liveStatusPill: document.getElementById("liveStatusPill"),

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
    copyValueBtn: document.getElementById("copyValueBtn"),
    checkDigitChip: document.getElementById("checkDigitChip"),
    checkDigitValue: document.getElementById("checkDigitValue"),
    previewCanvas: document.getElementById("previewCanvas"),
    previewEmpty: document.getElementById("previewEmpty"),
    exportBtns: Array.from(document.querySelectorAll(".export-btn")),

    historyList: document.getElementById("historyList"),
    clearHistoryBtn: document.getElementById("clearHistoryBtn"),
  };

  function setStatus(text, isBusy = false) {
    dom.liveStatusPill.innerHTML = `<span class="status-dot" style="background:${
      isBusy ? "#f59e0b" : "#10b981"
    }"></span>${text}`;
  }

  function updateStandardMeta() {
    const meta = STANDARDS[state.standard];
    dom.tabs.forEach((tab) => {
      const active = tab.dataset.standard === state.standard;
      tab.classList.toggle("active", active);
      tab.setAttribute("aria-selected", active ? "true" : "false");
    });

    dom.classificationBadge.textContent = meta.classification_label;
    dom.classificationBadge.className =
      meta.classification === "gs1" ? "badge badge-gs1" : "badge badge-neutral";

    dom.standardSummary.textContent = meta.summary;
    dom.gs1Notice.textContent = meta.gs1_notice;
    dom.inputHint.textContent = meta.input_hint;
    dom.checksumToggleRow.hidden = !meta.supports_checksum_toggle;
  }

  function updateCharCounter() {
    const len = dom.dataInput.value.length;
    dom.charCounter.textContent = `${len} char${len === 1 ? "" : "s"}`;
  }

  function updateSliderLabels() {
    dom.moduleWidthVal.textContent = `${Number(dom.moduleWidthInput.value).toFixed(2)} mm`;
    dom.moduleHeightVal.textContent = `${Number(dom.moduleHeightInput.value).toFixed(1)} mm`;
    dom.quietZoneVal.textContent = `${Number(dom.quietZoneInput.value).toFixed(1)} mm`;
    dom.fontSizeVal.textContent = `${dom.fontSizeInput.value} pt`;
    dom.textDistanceVal.textContent = `${Number(dom.textDistanceInput.value).toFixed(1)} mm`;
  }

  function getPayload() {
    return {
      standard: state.standard,
      data: dom.dataInput.value,
      foreground: dom.fgHexInput.value.trim(),
      background: dom.bgHexInput.value.trim(),
      module_width: parseFloat(dom.moduleWidthInput.value),
      module_height: parseFloat(dom.moduleHeightInput.value),
      quiet_zone: parseFloat(dom.quietZoneInput.value),
      font_size: parseInt(dom.fontSizeInput.value, 10),
      text_distance: parseFloat(dom.textDistanceInput.value),
      show_text: dom.showTextInput.checked,
      add_checksum: dom.addChecksumInput.checked,
      dpi: parseInt(dom.dpiSelect.value, 10),
    };
  }

  function showError(message) {
    dom.dataError.textContent = message;
    dom.dataError.hidden = false;
    dom.dataInput.classList.add("invalid");
    dom.previewCanvas.innerHTML = "";
    dom.previewCanvas.hidden = true;
    dom.previewEmpty.hidden = false;
    dom.exportBtns.forEach((btn) => (btn.disabled = true));
    setStatus("Validation Error", false);
  }

  function clearError() {
    dom.dataError.hidden = true;
    dom.dataError.textContent = "";
    dom.dataInput.classList.remove("invalid");
  }

  async function generateBarcode({ recordHistory = false } = {}) {
    const payload = getPayload();
    setStatus("Generating...", true);

    try {
      const response = await fetch("/api/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      const result = await response.json();
      if (!response.ok) {
        showError(result.error || "Invalid barcode input.");
        return;
      }

      clearError();
      state.lastValidResult = { payload, result };

      dom.previewStandardName.textContent = result.standard_name;
      dom.previewNormalizedValue.textContent = result.normalized_data;

      if (result.check_digit !== null && result.check_digit !== undefined) {
        dom.checkDigitValue.textContent = result.check_digit;
        dom.checkDigitChip.hidden = false;
      } else {
        dom.checkDigitChip.hidden = true;
      }

      dom.contrastBadge.textContent = `Contrast: ${result.contrast_ratio}:1`;
      dom.contrastBadge.classList.toggle("low", result.low_contrast_warning);
      dom.contrastWarning.hidden = !result.low_contrast_warning;

      dom.previewCanvas.innerHTML = result.svg;
      dom.previewCanvas.hidden = false;
      dom.previewEmpty.hidden = true;
      dom.exportBtns.forEach((btn) => (btn.disabled = false));
      setStatus("Ready", false);

      if (recordHistory) {
        saveToHistory(payload, result);
      }
    } catch (_err) {
      showError("Network error while generating barcode.");
    }
  }

  function scheduleLiveUpdate(delay = 220) {
    clearTimeout(state.debounceTimer);
    state.debounceTimer = setTimeout(() => {
      generateBarcode({ recordHistory: false });
    }, delay);
  }

  async function downloadBarcode(format, buttonEl) {
    if (!state.lastValidResult) return;

    const originalText = buttonEl.innerHTML;
    buttonEl.disabled = true;
    buttonEl.textContent = `Exporting ${format.toUpperCase()}...`;
    setStatus(`Exporting ${format.toUpperCase()}...`, true);

    try {
      const payload = { ...getPayload(), format };
      const response = await fetch("/api/download", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      if (!response.ok) {
        const err = await response.json().catch(() => ({}));
        showError(err.error || `Failed to export ${format.toUpperCase()}.`);
        return;
      }

      const blob = await response.blob();
      const disposition = response.headers.get("Content-Disposition") || "";
      const match = disposition.match(/filename="?([^"]+)"?/i);
      const filename = match ? match[1] : `barcode.${format}`;

      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);

      saveToHistory(payload, state.lastValidResult.result);
      setStatus("Exported", false);
    } catch (_err) {
      showError(`Network error while exporting ${format.toUpperCase()}.`);
    } finally {
      buttonEl.innerHTML = originalText;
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
    } catch (_err) {
      // Ignore storage quota errors
    }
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
      dom.historyList.innerHTML =
        '<div class="history-empty">No barcodes generated in this session yet.</div>';
      return;
    }

    dom.historyList.innerHTML = "";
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
      dom.historyList.appendChild(btn);
    });
  }

  function restoreHistoryItem(payload) {
    state.standard = payload.standard || "code128";
    updateStandardMeta();

    dom.dataInput.value = payload.data || "";
    updateCharCounter();

    setColorPair(dom.fgColorPicker, dom.fgHexInput, payload.foreground || DEFAULTS.foreground);
    setColorPair(dom.bgColorPicker, dom.bgHexInput, payload.background || DEFAULTS.background);

    dom.moduleWidthInput.value = payload.module_width ?? DEFAULTS.module_width;
    dom.moduleHeightInput.value = payload.module_height ?? DEFAULTS.module_height;
    dom.quietZoneInput.value = payload.quiet_zone ?? DEFAULTS.quiet_zone;
    dom.fontSizeInput.value = payload.font_size ?? DEFAULTS.font_size;
    dom.textDistanceInput.value = payload.text_distance ?? DEFAULTS.text_distance;
    dom.showTextInput.checked = payload.show_text ?? DEFAULTS.show_text;
    dom.addChecksumInput.checked = payload.add_checksum ?? DEFAULTS.add_checksum;
    dom.dpiSelect.value = String(payload.dpi ?? DEFAULTS.dpi);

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

  function resetDefaults() {
    setColorPair(dom.fgColorPicker, dom.fgHexInput, DEFAULTS.foreground);
    setColorPair(dom.bgColorPicker, dom.bgHexInput, DEFAULTS.background);

    dom.moduleWidthInput.value = DEFAULTS.module_width;
    dom.moduleHeightInput.value = DEFAULTS.module_height;
    dom.quietZoneInput.value = DEFAULTS.quiet_zone;
    dom.fontSizeInput.value = DEFAULTS.font_size;
    dom.textDistanceInput.value = DEFAULTS.text_distance;
    dom.showTextInput.checked = DEFAULTS.show_text;
    dom.addChecksumInput.checked = DEFAULTS.add_checksum;
    dom.dpiSelect.value = String(DEFAULTS.dpi);

    updateSliderLabels();
    generateBarcode({ recordHistory: false });
  }

  // Event Bindings
  dom.tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      const nextStd = tab.dataset.standard;
      if (nextStd === state.standard) return;
      state.standard = nextStd;
      updateStandardMeta();
      dom.dataInput.value = STANDARDS[nextStd].example;
      updateCharCounter();
      generateBarcode({ recordHistory: false });
    });
  });

  dom.useExampleBtn.addEventListener("click", () => {
    dom.dataInput.value = STANDARDS[state.standard].example;
    updateCharCounter();
    generateBarcode({ recordHistory: true });
  });

  dom.dataInput.addEventListener("input", () => {
    updateCharCounter();
    scheduleLiveUpdate(240);
  });

  dom.dataInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      generateBarcode({ recordHistory: true });
    }
  });

  dom.generateBtn.addEventListener("click", () => {
    generateBarcode({ recordHistory: true });
  });

  dom.addChecksumInput.addEventListener("change", () => generateBarcode({ recordHistory: false }));
  dom.showTextInput.addEventListener("change", () => generateBarcode({ recordHistory: false }));
  dom.dpiSelect.addEventListener("change", () => generateBarcode({ recordHistory: false }));

  // Color Pickers & Hex Inputs
  dom.fgColorPicker.addEventListener("input", () => {
    dom.fgHexInput.value = dom.fgColorPicker.value.toUpperCase();
    scheduleLiveUpdate(140);
  });

  dom.bgColorPicker.addEventListener("input", () => {
    dom.bgHexInput.value = dom.bgColorPicker.value.toUpperCase();
    scheduleLiveUpdate(140);
  });

  dom.fgHexInput.addEventListener("input", () => {
    if (/^#[0-9A-Fa-f]{6}$/.test(dom.fgHexInput.value.trim())) {
      dom.fgColorPicker.value = dom.fgHexInput.value.trim();
      scheduleLiveUpdate(180);
    }
  });

  dom.bgHexInput.addEventListener("input", () => {
    if (/^#[0-9A-Fa-f]{6}$/.test(dom.bgHexInput.value.trim())) {
      dom.bgColorPicker.value = dom.bgHexInput.value.trim();
      scheduleLiveUpdate(180);
    }
  });

  dom.presetChips.forEach((chip) => {
    chip.addEventListener("click", () => {
      setColorPair(dom.fgColorPicker, dom.fgHexInput, chip.dataset.fg);
      setColorPair(dom.bgColorPicker, dom.bgHexInput, chip.dataset.bg);
      generateBarcode({ recordHistory: false });
    });
  });

  // Sliders
  [
    dom.moduleWidthInput,
    dom.moduleHeightInput,
    dom.quietZoneInput,
    dom.fontSizeInput,
    dom.textDistanceInput,
  ].forEach((slider) => {
    slider.addEventListener("input", () => {
      updateSliderLabels();
      scheduleLiveUpdate(160);
    });
  });

  dom.resetDefaultsBtn.addEventListener("click", resetDefaults);

  dom.copyValueBtn.addEventListener("click", async () => {
    const val = dom.previewNormalizedValue.textContent;
    if (!val) return;
    try {
      await navigator.clipboard.writeText(val);
      const prev = dom.copyValueBtn.textContent;
      dom.copyValueBtn.textContent = "Copied";
      setTimeout(() => (dom.copyValueBtn.textContent = prev), 1400);
    } catch (_err) {
      // Clipboard API unavailable
    }
  });

  dom.exportBtns.forEach((btn) => {
    btn.addEventListener("click", () => downloadBarcode(btn.dataset.format, btn));
  });

  dom.clearHistoryBtn.addEventListener("click", () => {
    localStorage.removeItem(HISTORY_KEY);
    renderHistory();
  });

  // Initialize Studio
  updateStandardMeta();
  updateCharCounter();
  updateSliderLabels();
  renderHistory();
  generateBarcode({ recordHistory: false });
})();
