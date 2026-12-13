"use strict";

// Aynı arayüz iki yerde çalışır: yerel Flask uygulaması (tarayıcı ya da Windows
// penceresi) ve Google Apps Script mobil web uygulaması. Apps Script'te
// window.formerApi, /api/... isteklerini sunucu fonksiyonlarına yönlendirir.
const IS_APPS_SCRIPT = window.FORMER_PLATFORM === "appsscript";
const DRAFT_KEY = "former-taslak-v1";

const state = {
  title: "",
  description: "",
  questions: [],
  defaultPoints: 10,
  hasCredentials: false,
  authorized: false,
  authPending: false,
  aiAvailable: false,
  canReadResponses: false,
  warnings: [],
};

/* ---------------- yardımcılar ---------------- */

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[char]));
}

class ApiError extends Error {
  constructor(message, status, data) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.data = data || {};
  }
}

async function api(path, options = {}) {
  if (window.formerApi) return window.formerApi(path, options);

  const response = await fetch(path, {
    headers: options.body ? { "Content-Type": "application/json" } : {},
    ...options,
  });

  let data = {};
  try {
    data = await response.json();
  } catch (error) {
    data = {};
  }

  if (!response.ok) {
    throw new ApiError(
      data.error || `İstek başarısız (${response.status}).`,
      response.status,
      data
    );
  }
  return data;
}

function setBusy(button, busy, label = "İşleniyor…") {
  if (!button) return;
  if (busy) {
    if (!button.dataset.originalHtml) {
      button.dataset.originalHtml = button.innerHTML;
    }
    button.disabled = true;
    button.innerHTML = `<span class="spinner"></span>${escapeHtml(label)}`;
  } else {
    button.disabled = false;
    if (button.dataset.originalHtml) {
      button.innerHTML = button.dataset.originalHtml;
      delete button.dataset.originalHtml;
    }
  }
}

function toast(message, type = "info", duration = 4200, action = null) {
  const container = $("#toasts");
  if (!container) return;

  const element = document.createElement("div");
  element.className = `toast ${type}`;
  element.textContent = message;

  const dismiss = () => {
    element.classList.add("leaving");
    setTimeout(() => element.remove(), 220);
  };

  if (action) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "toast-action";
    button.textContent = action.label;
    button.addEventListener("click", () => {
      action.onClick();
      dismiss();
    });
    element.appendChild(button);
  }

  container.appendChild(element);
  setTimeout(dismiss, duration);
}

function openModal(id) {
  const modal = document.getElementById(id);
  if (!modal) return;
  modal.classList.remove("hidden");
  document.body.style.overflow = "hidden";

  if (id === "setupModal") {
    $("#setupConnect").disabled = !state.hasCredentials;
    const status = $("#setupStatus");
    if (state.hasCredentials && !status.textContent) {
      setSetupStatus("credentials.json hazır. Google hesabını bağlayabilirsin.", "ok");
    }
  } else if (id === "historyModal") {
    loadHistory();
  } else if (id === "settingsModal") {
    renderSettings();
  }
}

function closeModal(id) {
  const modal = document.getElementById(id);
  if (!modal) return;
  modal.classList.add("hidden");
  if ($$(".modal:not(.hidden)").length === 0) {
    document.body.style.overflow = "";
  }
}

function formatNumber(value) {
  const number = Number(value) || 0;
  return Number.isInteger(number) ? String(number) : number.toFixed(1);
}

function autoSize(textarea) {
  textarea.style.height = "auto";
  textarea.style.height = `${Math.min(textarea.scrollHeight + 2, 200)}px`;
}

/* ---------------- Google bağlantısı ---------------- */

async function refreshStatus() {
  try {
    const status = await api("/api/status");
    state.hasCredentials = Boolean(status.has_credentials);
    state.authorized = Boolean(status.authorized);
    state.authPending = Boolean(status.auth_pending);
    state.aiAvailable = Boolean(status.ai_available);
    state.canReadResponses = Boolean(status.can_read_responses);
    renderAuth();
    renderAiButton();
    return status;
  } catch (error) {
    toast("Sunucuya ulaşılamadı. Uygulama çalışıyor mu?", "error", 8000);
    renderAuth();
    return null;
  }
}

function renderAuth() {
  const chip = $("#authBtn");
  const label = $("#authLabel");
  if (!chip || !label) return;

  chip.classList.toggle("ok", state.authorized);

  if (state.authPending) {
    label.textContent = "Onay bekleniyor…";
    chip.title = "Tarayıcıda açılan Google sekmesinde işlemi tamamla.";
  } else if (state.authorized) {
    label.textContent = "Google bağlı";
    chip.title = "Google hesabı bağlı. Yeniden yetkilendirmek için tıkla.";
  } else if (state.hasCredentials) {
    label.textContent = "Google'a bağlan";
    chip.title = "Google onay akışını başlat";
  } else {
    label.textContent = "Kurulumu başlat";
    chip.title = "Google Cloud kurulum adımlarını aç";
  }
}

function onAuthClick() {
  if (state.authPending) {
    toast("Google onayı bekleniyor. Tarayıcıda açılan sekmeyi tamamla.", "info");
    return;
  }
  if (state.authorized) {
    const confirmed = window.confirm(
      "Google bağlantısını yeniden kurmak ister misin? Tarayıcıda onay sekmesi açılacak."
    );
    if (confirmed) startAuth();
    return;
  }

  if (!state.hasCredentials) {
    openModal("setupModal");
    return;
  }
  startAuth();
}

/**
 * Google onayını başlatır; sunucu onay sekmesini sistem tarayıcısında açar.
 * Onay arka planda beklenir, sonuç /api/status ile izlenir.
 * Bağlantı kurulursa true döner.
 */
async function startAuth({ scopes = [] } = {}) {
  try {
    await api("/api/auth/start", { method: "POST", body: JSON.stringify({ scopes }) });
  } catch (error) {
    if (error.status !== 409) {
      toast(error.message, "error", 8000);
      return false;
    }
  }

  state.authPending = true;
  renderAuth();
  toast("Google onay ekranı tarayıcıda açıldı. İşlemi orada tamamla.", "info", 7000);

  const deadline = Date.now() + 200_000;
  while (Date.now() < deadline) {
    await new Promise((resolve) => setTimeout(resolve, 1500));
    const status = await refreshStatus();
    if (!status || status.auth_pending) continue;

    if (status.auth_error) {
      toast(status.auth_error, "error", 10000);
      return false;
    }
    if (status.authorized) {
      closeModal("setupModal");
      toast("Google hesabı bağlandı ✓", "ok");
      return true;
    }
    break;
  }

  state.authPending = false;
  renderAuth();
  toast("Bağlantı tamamlanmadı. Tekrar deneyebilirsin.", "warn");
  return false;
}

/* ---------------- ayrıştırma ---------------- */

function readDefaultPoints() {
  const value = Number($("#defaultPoints").value);
  return Number.isFinite(value) && value > 0 ? Math.round(value) : 10;
}

function normalizeQuestion(question) {
  const options = (question.options || []).map((option, index) => ({
    key: option.key || String.fromCharCode(65 + index),
    text: option.text || "",
  }));
  const correct = Array.from(new Set(question.correct || []));
  const kind = question.kind === "text" ? "text" : "choice";
  return {
    kind,
    text: question.text || "",
    options: kind === "text" ? [] : options,
    correct,
    points: Number(question.points) || state.defaultPoints,
    explanation: question.explanation || "",
    required: question.required !== false,
    multi: kind === "choice" && correct.length > 1,
  };
}

function showParseErrors(errors, { offerAi = false } = {}) {
  const box = $("#parseErrors");
  const aiHint = offerAi && state.aiAvailable
    ? `<p class="ai-hint">Metin çok dağınıksa <button class="link-btn" type="button" data-ai-format>yapay zekâ ile düzenlemeyi dene</button>.</p>`
    : "";
  box.innerHTML = `<strong>Test ayrıştırılamadı</strong><ul>${errors
    .map((error) => `<li>${escapeHtml(error)}</li>`)
    .join("")}</ul>${aiHint}`;
  box.classList.remove("hidden");
  box.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

async function parseText() {
  const raw = $("#raw").value;
  $("#parseErrors").classList.add("hidden");

  if (!raw.trim()) {
    toast("Önce test metnini yapıştır.", "warn");
    $("#raw").focus();
    return;
  }

  const button = $("#parseBtn");
  const defaultPoints = readDefaultPoints();
  setBusy(button, true, "Ayrıştırılıyor…");

  try {
    const data = await api("/api/parse", {
      method: "POST",
      body: JSON.stringify({ text: raw, default_points: defaultPoints }),
    });

    state.defaultPoints = defaultPoints;
    state.title = data.title || "Google Form Testi";
    state.description = data.description || "";
    state.questions = (data.questions || []).map(normalizeQuestion);
    state.warnings = data.warnings || [];

    if (data.normalized_text) {
      $("#raw").value = data.normalized_text;
    }

    renderPreview();
    toast(
      data.normalized_text
        ? `Metin otomatik düzeltildi. ${state.questions.length} soru ayrıştırıldı.`
        : `${state.questions.length} soru ayrıştırıldı.`,
      "ok"
    );

    if (window.matchMedia("(max-width: 1040px)").matches) {
      $(".preview-panel")?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  } catch (error) {
    const errors = error.data?.errors?.length ? error.data.errors : [error.message];
    showParseErrors(errors, { offerAi: true });
    toast("Ayrıştırma başarısız. Hataları kontrol et.", "error");
  } finally {
    setBusy(button, false);
  }
}

async function formatText() {
  const raw = $("#raw").value;
  $("#parseErrors").classList.add("hidden");

  if (!raw.trim()) {
    toast("Önce test metnini yapıştır.", "warn");
    $("#raw").focus();
    return;
  }

  const button = $("#formatTextBtn");
  setBusy(button, true, "Formatlanıyor…");

  try {
    const data = await api("/api/format", {
      method: "POST",
      body: JSON.stringify({ text: raw, default_points: readDefaultPoints() }),
    });
    $("#raw").value = data.text;
    toast("Metin standart biçime getirildi.", "ok");
    await parseText();
  } catch (error) {
    const errors = error.data?.errors?.length ? error.data.errors : [error.message];
    showParseErrors(errors, { offerAi: true });
    toast("Metin otomatik biçimlendirilemedi. Hataları kontrol et.", "error");
  } finally {
    setBusy(button, false);
  }
}

async function aiFormatText() {
  const raw = $("#raw").value;
  if (!raw.trim()) {
    toast("Önce test metnini yapıştır.", "warn");
    return;
  }
  if (!state.aiAvailable) {
    openModal("settingsModal");
    return;
  }

  const button = $("#aiFormatBtn");
  setBusy(button, true, "Yapay zekâ düzenliyor…");
  $("#parseErrors").classList.add("hidden");

  try {
    const data = await api("/api/ai-format", {
      method: "POST",
      body: JSON.stringify({ text: raw, default_points: readDefaultPoints() }),
    });
    $("#raw").value = data.text;
    toast("Metin yapay zekâ ile düzenlendi. Cevapları kontrol etmeyi unutma.", "ok", 6000);
    await parseText();
  } catch (error) {
    if (error.data?.text) {
      // Çıktı geldi ama ayrıştırıcıdan geçmedi: metni göster, hataları listele.
      $("#raw").value = error.data.text;
    }
    const errors = error.data?.errors?.length ? error.data.errors : [error.message];
    showParseErrors(errors);
    toast(error.message || "Yapay zekâ ile düzenlenemedi.", "error", 8000);
  } finally {
    setBusy(button, false);
  }
}

function renderAiButton() {
  $("#aiFormatBtn")?.classList.toggle("hidden", !state.aiAvailable);
}

async function importFile(file) {
  if (!file) return;
  const name = file.name.toLowerCase();
  if (!name.endsWith(".docx") && !name.endsWith(".txt")) {
    toast("Yalnızca Word (.docx) ve metin (.txt) dosyaları açılabilir.", "warn", 7000);
    return;
  }

  const button = $("#importBtn");
  setBusy(button, true, "Açılıyor…");

  try {
    let data;
    if (IS_APPS_SCRIPT) {
      // Mobil sürümde dosya sunucuya gitmez; .txt tarayıcıda okunur.
      if (!name.endsWith(".txt")) throw new Error("Mobil sürüm yalnızca .txt açar. Word metnini kopyalayıp yapıştırabilirsin.");
      const bytes = await file.arrayBuffer();
      let text;
      try {
        text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
      } catch {
        text = new TextDecoder("windows-1254").decode(bytes);
      }
      data = { text: text.replace(/^﻿/, ""), warnings: [] };
    } else {
      const formData = new FormData();
      formData.append("file", file);
      const response = await fetch("/api/import", { method: "POST", body: formData });
      data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.error || "Dosya açılamadı.");
    }

    $("#raw").value = data.text;
    (data.warnings || []).forEach((warning) => toast(warning, "warn", 9000));
    toast(`${file.name} içe aktarıldı.`, "ok");
    await parseText();
  } catch (error) {
    toast(error.message, "error", 8000);
  } finally {
    setBusy(button, false);
    $("#importFile").value = "";
  }
}

/* ---------------- önizleme ---------------- */

function renderPreview() {
  $("#formTitle").value = state.title;
  $("#formDesc").value = state.description;
  $("#emptyState").classList.add("hidden");
  $("#preview").classList.remove("hidden");
  $("#previewErrors").classList.add("hidden");
  renderWarnings();
  renderQuestions();
  updateTotals();
}

function renderWarnings() {
  const box = $("#warnings");
  if (!state.warnings.length) {
    box.classList.add("hidden");
    box.innerHTML = "";
    return;
  }
  box.innerHTML = `<strong>Notlar</strong><ul>${state.warnings
    .map((warning) => `<li>${escapeHtml(warning)}</li>`)
    .join("")}</ul>`;
  box.classList.remove("hidden");
}

function questionCard(question, index) {
  const multi = Boolean(question.multi);
  const isLast = index === state.questions.length - 1;

  const options = question.options
    .map(
      (option, optionIndex) => `
      <div class="opt ${question.correct.includes(option.key) ? "is-correct" : ""}" data-j="${optionIndex}">
        <input class="opt-mark" type="${multi ? "checkbox" : "radio"}" name="correct-${index}"
          ${question.correct.includes(option.key) ? "checked" : ""}
          aria-label="${escapeHtml(option.key)} seçeneğini doğru olarak işaretle">
        <span class="opt-key">${escapeHtml(option.key)}</span>
        <input class="opt-text" type="text" value="${escapeHtml(option.text)}"
          placeholder="Seçenek metni" aria-label="${escapeHtml(option.key)} seçeneği">
        <button class="icon-btn opt-del" type="button" data-act="del-option"
          title="Seçeneği sil" aria-label="Seçeneği sil"
          ${question.options.length <= 2 ? "disabled" : ""}>✕</button>
      </div>`
    )
    .join("");

  const isText = question.kind === "text";
  const kindLabel = isText ? "Kısa cevap" : multi ? "Birden fazla doğru" : "Tek doğru";
  const body = isText
    ? `<label class="answers">
        <span>Kabul edilen cevaplar <small>(birden fazlaysa | ile ayır)</small></span>
        <input class="q-answers" type="text" value="${escapeHtml(question.correct.join(" | "))}"
          placeholder="ör. Ankara | ankara" aria-label="${index + 1}. soru kabul edilen cevaplar">
      </label>`
    : `<div class="opt-list">${options}</div>`;
  const choiceTools = isText
    ? ""
    : `<button class="link-btn" type="button" data-act="add-option">+ Seçenek</button>
        <button class="link-btn" type="button" data-act="toggle-multi">
          ${multi ? "Tek doğruya çevir" : "Birden fazla doğru"}
        </button>`;

  return `
    <article class="q-card" data-i="${index}">
      <div class="q-top">
        <span class="q-num">${index + 1}</span>
        <span class="q-kind">${kindLabel}</span>
        <div class="q-tools">
          <button class="icon-btn" type="button" data-act="up" title="Yukarı taşı"
            aria-label="Soruyu yukarı taşı" ${index === 0 ? "disabled" : ""}>↑</button>
          <button class="icon-btn" type="button" data-act="down" title="Aşağı taşı"
            aria-label="Soruyu aşağı taşı" ${isLast ? "disabled" : ""}>↓</button>
          <button class="icon-btn danger" type="button" data-act="delete"
            title="Soruyu sil" aria-label="Soruyu sil">Sil</button>
        </div>
      </div>

      <textarea class="q-text" rows="2" placeholder="Soru metni"
        aria-label="${index + 1}. soru metni">${escapeHtml(question.text)}</textarea>

      ${body}

      <div class="q-foot">
        ${choiceTools}
        <button class="link-btn" type="button" data-act="toggle-kind">
          ${isText ? "Çoktan seçmeliye çevir" : "Kısa cevaba çevir"}
        </button>
        <label class="pts">Puan
          <input class="q-points" type="number" min="1" step="1" value="${escapeHtml(question.points)}">
        </label>
        <label class="req">
          <input class="q-req" type="checkbox" ${question.required ? "checked" : ""}>
          Zorunlu
        </label>
      </div>

      <input class="q-expl" type="text" value="${escapeHtml(question.explanation)}"
        placeholder="Açıklama (opsiyonel) — doğru/yanlış geri bildirimi">
    </article>`;
}

function renderQuestions() {
  const container = $("#questions");
  const cards = state.questions.map(questionCard).join("");
  const empty = state.questions.length
    ? ""
    : `<p class="q-empty">Soru kalmadı. Aşağıdan yeni soru ekleyebilirsin.</p>`;

  container.innerHTML = `${cards}${empty}
    <button class="add-question" type="button" data-act="add-question">+ Soru ekle</button>`;

  $$(".q-text", container).forEach(autoSize);
  saveDraftSoon();
}

function updateTotals() {
  const totals = $("#totals");
  if (!totals) return;
  if (!state.questions.length) {
    totals.textContent = "";
    return;
  }
  const total = state.questions.reduce((sum, question) => sum + (Number(question.points) || 0), 0);
  totals.innerHTML = `<strong>${state.questions.length}</strong> soru · <strong>${formatNumber(total)}</strong> puan`;
}

function findContext(target) {
  const card = target.closest(".q-card");
  if (!card) return null;
  const index = Number(card.dataset.i);
  const question = state.questions[index];
  if (!question) return null;
  return { card, index, question };
}

function optionIndex(target) {
  const row = target.closest(".opt");
  return row ? Number(row.dataset.j) : -1;
}

/* ---------------- soru düzenleme ---------------- */

function onQuestionInput(event) {
  const context = findContext(event.target);
  if (!context) return;
  const { question } = context;
  const target = event.target;

  if (target.classList.contains("q-text")) {
    question.text = target.value;
    autoSize(target);
  } else if (target.classList.contains("opt-text")) {
    const index = optionIndex(target);
    if (question.options[index]) question.options[index].text = target.value;
  } else if (target.classList.contains("q-points")) {
    question.points = Number(target.value);
    updateTotals();
  } else if (target.classList.contains("q-expl")) {
    question.explanation = target.value;
  } else if (target.classList.contains("q-answers")) {
    question.correct = target.value
      .split("|")
      .map((answer) => answer.trim())
      .filter(Boolean);
  }
  saveDraftSoon();
}

function onQuestionChange(event) {
  const context = findContext(event.target);
  if (!context) return;
  const { card, question } = context;
  const target = event.target;

  if (target.classList.contains("opt-mark")) {
    const index = optionIndex(target);
    const key = question.options[index]?.key;
    if (!key) return;

    if (question.multi) {
      if (target.checked) {
        if (!question.correct.includes(key)) question.correct.push(key);
      } else {
        question.correct = question.correct.filter((item) => item !== key);
      }
    } else {
      question.correct = [key];
    }

    $$(".opt", card).forEach((row) => {
      const rowKey = question.options[Number(row.dataset.j)]?.key;
      row.classList.toggle("is-correct", question.correct.includes(rowKey));
    });
  } else if (target.classList.contains("q-req")) {
    question.required = target.checked;
  }
  saveDraftSoon();
}

function onQuestionClick(event) {
  const actionButton = event.target.closest("[data-act]");
  if (!actionButton) return;

  const action = actionButton.dataset.act;
  if (action === "add-question") {
    addQuestion();
    return;
  }

  const context = findContext(actionButton);
  if (!context) return;
  const { index } = context;

  if (action === "add-option") {
    addOption(index);
  } else if (action === "del-option") {
    deleteOption(index, optionIndex(actionButton));
  } else if (action === "toggle-multi") {
    toggleMulti(index);
  } else if (action === "toggle-kind") {
    toggleKind(index);
  } else if (action === "delete") {
    deleteQuestion(index);
  } else if (action === "up") {
    moveQuestion(index, -1);
  } else if (action === "down") {
    moveQuestion(index, 1);
  }
}

function addQuestion() {
  state.questions.push({
    kind: "choice",
    text: "",
    options: [
      { key: "A", text: "" },
      { key: "B", text: "" },
      { key: "C", text: "" },
      { key: "D", text: "" },
    ],
    correct: [],
    points: readDefaultPoints(),
    explanation: "",
    required: true,
    multi: false,
  });
  renderQuestions();
  updateTotals();

  const cards = $$(".q-card");
  const last = cards[cards.length - 1];
  if (last) {
    last.scrollIntoView({ behavior: "smooth", block: "center" });
    $(".q-text", last)?.focus();
  }
}

function addOption(index) {
  const question = state.questions[index];
  if (!question) return;
  if (question.options.length >= 26) {
    toast("Bir soruya en fazla 26 seçenek eklenebilir.", "warn");
    return;
  }
  question.options.push({
    key: String.fromCharCode(65 + question.options.length),
    text: "",
  });
  renderQuestions();

  const card = $(`.q-card[data-i="${index}"]`);
  const inputs = $$(".opt-text", card);
  inputs[inputs.length - 1]?.focus();
}

function deleteOption(index, optionIdx) {
  const question = state.questions[index];
  if (!question || optionIdx < 0) return;
  if (question.options.length <= 2) {
    toast("En az 2 seçenek kalmalı.", "warn");
    return;
  }

  const oldKeys = question.options.map((option) => option.key);
  const correctOldIndexes = new Set(question.correct.map((key) => oldKeys.indexOf(key)));

  question.options.splice(optionIdx, 1);

  const nextCorrect = [];
  question.options.forEach((option, newIndex) => {
    const oldIndex = newIndex >= optionIdx ? newIndex + 1 : newIndex;
    if (correctOldIndexes.has(oldIndex)) {
      nextCorrect.push(String.fromCharCode(65 + newIndex));
    }
  });
  question.options.forEach((option, newIndex) => {
    option.key = String.fromCharCode(65 + newIndex);
  });
  question.correct = nextCorrect;

  renderQuestions();
}

function toggleMulti(index) {
  const question = state.questions[index];
  if (!question) return;
  question.multi = !question.multi;
  if (!question.multi && question.correct.length > 1) {
    question.correct = [question.correct[0]];
  }
  renderQuestions();
}

function toggleKind(index) {
  const question = state.questions[index];
  if (!question) return;

  if (question.kind === "text") {
    question.kind = "choice";
    question.options = ["A", "B", "C", "D"].map((key) => ({ key, text: "" }));
    question.correct = [];
  } else {
    // Doğru seçeneklerin metni kısa cevapta kabul edilen cevap olur.
    question.correct = question.options
      .filter((option) => question.correct.includes(option.key) && option.text.trim())
      .map((option) => option.text.trim());
    question.kind = "text";
    question.options = [];
  }
  question.multi = false;
  renderQuestions();
  saveDraftSoon();
}

// window.confirm Apps Script'in iç çerçevesinde çalışmadığı için silme geri alınabilir.
function deleteQuestion(index) {
  const [removed] = state.questions.splice(index, 1);
  if (!removed) return;
  renderQuestions();
  updateTotals();
  saveDraftSoon();

  toast(`${index + 1}. soru silindi.`, "info", 7000, {
    label: "Geri al",
    onClick: () => {
      state.questions.splice(Math.min(index, state.questions.length), 0, removed);
      renderQuestions();
      updateTotals();
      saveDraftSoon();
    },
  });
}

function moveQuestion(index, delta) {
  const target = index + delta;
  if (target < 0 || target >= state.questions.length) return;
  const list = state.questions;
  [list[index], list[target]] = [list[target], list[index]];
  renderQuestions();
  saveDraftSoon();
}

/* ---------------- form oluşturma ---------------- */

function validateForm() {
  const errors = [];
  if (!state.questions.length) {
    errors.push("En az bir soru gerekiyor.");
  }

  state.questions.forEach((question, index) => {
    const label = `${index + 1}. soru`;
    if (!question.text.trim()) errors.push(`${label}: soru metni boş.`);

    const points = Number(question.points);
    if (!Number.isInteger(points) || points <= 0) {
      errors.push(`${label}: puan pozitif tam sayı olmalı.`);
    }

    if (question.kind === "text") {
      if (!question.correct.length) errors.push(`${label}: kabul edilen en az bir cevap yazılmalı.`);
      return;
    }

    if (question.options.length < 2) errors.push(`${label}: en az 2 seçenek gerekiyor.`);

    const seenOptions = new Map();
    question.options.forEach((option) => {
      const text = option.text.trim();
      if (!text) {
        errors.push(`${label}: ${option.key} seçeneğinin metni boş.`);
        return;
      }
      const normalized = text.toLocaleLowerCase("tr");
      if (seenOptions.has(normalized)) {
        errors.push(
          `${label}: ${option.key} ve ${seenOptions.get(normalized)} seçeneklerinin metni aynı.`
        );
      } else {
        seenOptions.set(normalized, option.key);
      }
    });

    if (!question.correct.length) errors.push(`${label}: doğru cevap seçilmedi.`);
  });

  return errors;
}

function showPreviewErrors(errors) {
  const box = $("#previewErrors");
  box.innerHTML = `<strong>Düzeltilmesi gerekenler</strong><ul>${errors
    .map((error) => `<li>${escapeHtml(error)}</li>`)
    .join("")}</ul>`;
  box.classList.remove("hidden");
  box.scrollIntoView({ behavior: "smooth", block: "center" });
}

async function createForm() {
  const errors = validateForm();
  if (errors.length) {
    showPreviewErrors(errors);
    toast("Form oluşturmadan önce hataları düzelt.", "error");
    return;
  }
  $("#previewErrors").classList.add("hidden");

  const button = $("#createBtn");
  setBusy(button, true, "Form oluşturuluyor…");

  try {
    const result = await api("/api/create", {
      method: "POST",
      body: JSON.stringify({
        title: $("#formTitle").value.trim() || "Google Form Testi",
        description: $("#formDesc").value.trim(),
        default_points: readDefaultPoints(),
        public_link: $("#publicLink").checked,
        shuffle_options: $("#shuffleOptions").checked,
        questions: state.questions.map((question) => ({
          kind: question.kind,
          text: question.text.trim(),
          options: question.options.map((option) => ({
            key: option.key,
            text: option.text.trim(),
          })),
          correct: question.correct,
          points: Number(question.points),
          explanation: question.explanation.trim(),
          required: question.required,
        })),
      }),
    });
    showResult(result);
  } catch (error) {
    if (error.status === 401) {
      state.authorized = false;
      renderAuth();
      toast(error.message, "error", 9000);
      if (state.hasCredentials) {
        if (await startAuth()) createForm();
      } else {
        openModal("setupModal");
      }
    } else if (error.data?.errors?.length) {
      showPreviewErrors(error.data.errors);
      toast(error.message || "Sorular geçersiz.", "error");
    } else if (error.data?.edit_uri) {
      toast(`${error.message} Formu elle düzenleyebilirsin: ${error.data.edit_uri}`, "error", 18000);
    } else {
      toast(error.message || "Form oluşturulamadı.", "error", 9000);
    }
  } finally {
    setBusy(button, false);
  }
}

function showResult(result) {
  $("#responderLink").value = result.responder_uri || "";
  $("#editLink").value = result.edit_uri || "";
  $("#openForm").href = result.responder_uri || "#";
  $("#openEdit").href = result.edit_uri || "#";

  const warning = $("#resultWarning");
  if (result.warning) {
    warning.textContent = result.warning;
    warning.classList.remove("hidden");
  } else {
    warning.textContent = "";
    warning.classList.add("hidden");
  }

  openModal("resultModal");
}

/* ---------------- geçmiş ve sonuçlar ---------------- */

function formatDate(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString("tr-TR", { dateStyle: "medium", timeStyle: "short" });
}

async function loadHistory() {
  const list = $("#historyList");
  list.innerHTML = `<p class="hint">Yükleniyor…</p>`;
  try {
    const data = await api("/api/history");
    renderHistory(data.items || []);
  } catch (error) {
    list.innerHTML = `<p class="alert error">${escapeHtml(error.message)}</p>`;
  }
}

function renderHistory(items) {
  const list = $("#historyList");
  if (!items.length) {
    list.innerHTML = `<p class="hint">Henüz bu uygulamayla oluşturulmuş form yok.</p>`;
    return;
  }

  list.innerHTML = items
    .map((item) => {
      const meta = [
        formatDate(item.created_at),
        `${item.question_count || 0} soru`,
        `${formatNumber(item.total_points)} puan`,
      ].filter(Boolean).join(" · ");
      const resultsLabel = IS_APPS_SCRIPT ? "Sonuçlar (Sheets)" : "Sonuçlar (Excel)";
      return `
        <article class="history-item" data-form-id="${escapeHtml(item.form_id)}">
          <div class="history-main">
            <strong>${escapeHtml(item.title || "Adsız form")}</strong>
            <span class="hint">${escapeHtml(meta)}</span>
          </div>
          <div class="history-actions">
            <a class="ghost-btn small" href="${escapeHtml(item.responder_uri || "#")}" target="_blank" rel="noopener">Aç</a>
            <a class="ghost-btn small" href="${escapeHtml(item.edit_uri || "#")}" target="_blank" rel="noopener">Düzenle</a>
            <button class="ghost-btn small" type="button" data-history="results">${resultsLabel}</button>
            <button class="icon-btn danger" type="button" data-history="remove"
              title="Listeden kaldır (form silinmez)" aria-label="Listeden kaldır">✕</button>
          </div>
        </article>`;
    })
    .join("");
}

async function onHistoryClick(event) {
  const button = event.target.closest("[data-history]");
  if (!button) return;
  const item = button.closest(".history-item");
  const formId = item?.dataset.formId;
  if (!formId) return;

  if (button.dataset.history === "remove") {
    try {
      await api("/api/history/remove", { method: "POST", body: JSON.stringify({ form_id: formId }) });
      item.remove();
      if (!$(".history-item")) renderHistory([]);
      toast("Listeden kaldırıldı. Form Google Drive'da duruyor.", "info");
    } catch (error) {
      toast(error.message, "error");
    }
  } else if (button.dataset.history === "results") {
    downloadResults(formId, button);
  }
}

async function downloadResults(formId, button) {
  setBusy(button, true, "Hazırlanıyor…");
  try {
    if (IS_APPS_SCRIPT) {
      // Apps Script: yanıtlar formun bağlı olduğu Google E-Tablosu'nda toplanır.
      // Bekleme sonrası window.open açılır pencere engelleyicisine takılır; bağlantı gösterilir.
      const data = await api(`/api/responses/${formId}`);
      const link = document.createElement("a");
      link.className = "ghost-btn small";
      link.href = data.url;
      link.target = "_blank";
      link.rel = "noopener";
      link.textContent = "E-Tabloyu aç";
      button.replaceWith(link);
      toast("Sonuç tablosu hazır. Açmak için “E-Tabloyu aç”a dokun.", "ok", 7000);
      return;
    }

    const response = await fetch(`/api/responses/${encodeURIComponent(formId)}`);
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      if (data.needs_scope) {
        toast("Sonuçları okumak için Google'dan ek izin gerekiyor.", "info", 6000);
        if (await startAuth({ scopes: [data.needs_scope] })) downloadResults(formId, button);
        return;
      }
      if (data.needs_auth) {
        if (await startAuth()) downloadResults(formId, button);
        return;
      }
      throw new Error(data.error || "Sonuçlar indirilemedi.");
    }

    const blob = await response.blob();
    const disposition = response.headers.get("Content-Disposition") || "";
    const match = disposition.match(/filename\*=UTF-8''([^;]+)/);
    const filename = match ? decodeURIComponent(match[1]) : "sonuclar.csv";

    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
    toast(`${filename} indirildi. Excel ile açabilirsin.`, "ok");
  } catch (error) {
    toast(error.message, "error", 8000);
  } finally {
    setBusy(button, false);
  }
}

/* ---------------- ayarlar ---------------- */

async function renderSettings() {
  const status = $("#aiKeyStatus");
  try {
    const data = await api("/api/settings");
    status.textContent = data.ai_configured
      ? `Yapay zekâ açık (model: ${data.ai_model}).`
      : "Yapay zekâ kapalı. Anahtar girilmedi.";
    status.className = `setup-status ${data.ai_configured ? "ok" : ""}`.trim();
  } catch (error) {
    status.textContent = error.message;
    status.className = "setup-status error";
  }
}

async function saveSettings(clear = false) {
  const input = $("#aiKeyInput");
  const key = clear ? "" : input.value.trim();
  if (!clear && !key) {
    toast("API anahtarını yapıştır.", "warn");
    input.focus();
    return;
  }
  try {
    const data = await api("/api/settings", {
      method: "POST",
      body: JSON.stringify({ anthropic_api_key: key }),
    });
    input.value = "";
    state.aiAvailable = Boolean(data.ai_configured);
    renderAiButton();
    renderSettings();
    toast(clear ? "API anahtarı silindi." : "API anahtarı kaydedildi.", "ok");
  } catch (error) {
    toast(error.message, "error");
  }
}

/* ---------------- taslak ---------------- */

let draftTimer = 0;

function saveDraftSoon() {
  clearTimeout(draftTimer);
  draftTimer = setTimeout(saveDraft, 600);
}

function saveDraft() {
  try {
    const draft = {
      raw: $("#raw").value,
      title: $("#formTitle").value,
      description: $("#formDesc").value,
      defaultPoints: readDefaultPoints(),
      questions: state.questions,
      savedAt: Date.now(),
    };
    if (!draft.raw.trim() && !draft.questions.length) {
      localStorage.removeItem(DRAFT_KEY);
    } else {
      localStorage.setItem(DRAFT_KEY, JSON.stringify(draft));
    }
  } catch {
    // Depolama kapalı ya da dolu olabilir; taslak kaydı isteğe bağlı.
  }
}

function restoreDraft() {
  let draft;
  try {
    draft = JSON.parse(localStorage.getItem(DRAFT_KEY) || "null");
  } catch {
    return;
  }
  if (!draft || typeof draft !== "object") return;

  $("#raw").value = typeof draft.raw === "string" ? draft.raw : "";
  if (Array.isArray(draft.questions) && draft.questions.length) {
    state.defaultPoints = Number(draft.defaultPoints) || 10;
    $("#defaultPoints").value = state.defaultPoints;
    state.title = String(draft.title || "");
    state.description = String(draft.description || "");
    state.questions = draft.questions.map(normalizeQuestion);
    state.warnings = [];
    renderPreview();
  }
  if (draft.raw || state.questions.length) {
    toast("Son taslağın geri yüklendi.", "info", 6000, { label: "Temizle", onClick: clearDraft });
  }
}

function clearDraft() {
  try {
    localStorage.removeItem(DRAFT_KEY);
  } catch {
    // Depolama kapalı olabilir (ör. Apps Script iç çerçevesi); ekran yine temizlenir.
  }
  $("#raw").value = "";
  state.questions = [];
  state.title = "";
  state.description = "";
  state.warnings = [];
  $("#formTitle").value = "";
  $("#formDesc").value = "";
  $("#preview").classList.add("hidden");
  $("#emptyState").classList.remove("hidden");
  $("#parseErrors").classList.add("hidden");
  updateTotals();
  toast("Taslak temizlendi.", "info");
}

/* ---------------- kurulum / yükleme ---------------- */

function setSetupStatus(message, type = "") {
  const element = $("#setupStatus");
  if (!element) return;
  element.textContent = message;
  element.className = `setup-status ${type}`.trim();
  element.classList.toggle("hidden", !message);
}

async function uploadCredentials(file) {
  if (!file) return;
  if (!file.name.toLowerCase().endsWith(".json")) {
    setSetupStatus("Lütfen indirdiğin JSON dosyasını seç.", "error");
    return;
  }

  setSetupStatus("Yükleniyor…");

  const formData = new FormData();
  formData.append("file", file);

  try {
    const response = await fetch("/api/credentials", { method: "POST", body: formData });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(data.error || "Dosya yüklenemedi.");
    }

    state.hasCredentials = true;
    renderAuth();
    setSetupStatus("credentials.json kaydedildi. Şimdi Google hesabını bağlayabilirsin.", "ok");
    $("#setupConnect").disabled = false;
  } catch (error) {
    setSetupStatus(error.message, "error");
    $("#setupConnect").disabled = true;
  }
}

async function loadSample() {
  try {
    const data = await api("/api/sample");
    if (!data.text) {
      toast("Örnek metin bulunamadı.", "error");
      return;
    }
    $("#raw").value = data.text;
    $("#raw").focus();
    closeModal("formatModal");
    toast("Örnek test yüklendi. Ayrıştır'a bas.", "ok");
  } catch (error) {
    toast(error.message, "error");
  }
}

async function copyFrom(inputId) {
  const input = document.getElementById(inputId);
  if (!input) return;

  try {
    await navigator.clipboard.writeText(input.value);
    toast("Link kopyalandı.", "ok");
  } catch (error) {
    input.select();
    document.execCommand("copy");
    toast("Link kopyalandı.", "ok");
  }
}

async function copyNotebookPrompt() {
  const block = $("#notebookPrompt");
  if (!block) return;

  const text = block.textContent.trim();
  try {
    await navigator.clipboard.writeText(text);
    toast("NotebookLM promptu kopyalandı.", "ok");
  } catch (error) {
    const area = document.createElement("textarea");
    area.value = text;
    area.style.position = "fixed";
    area.style.top = "-1000px";
    document.body.appendChild(area);
    area.select();
    try {
      document.execCommand("copy");
      toast("NotebookLM promptu kopyalandı.", "ok");
    } catch (fallbackError) {
      toast("Prompt kopyalanamadı. Metni seçip elle kopyalayabilirsin.", "error");
    } finally {
      area.remove();
    }
  }
}

/* ---------------- olaylar ---------------- */

function bindEvents() {
  $("#parseBtn").addEventListener("click", parseText);
  $("#formatTextBtn").addEventListener("click", formatText);
  $("#sampleBtn").addEventListener("click", loadSample);
  $("#promptBtn").addEventListener("click", () => openModal("promptModal"));
  $("#promptBtnHint").addEventListener("click", () => openModal("promptModal"));
  $("#copyPromptBtn").addEventListener("click", copyNotebookPrompt);
  $("#formatBtn").addEventListener("click", () => openModal("formatModal"));
  $("#formatBtnHint").addEventListener("click", () => openModal("formatModal"));
  $("#formatSampleBtn").addEventListener("click", loadSample);
  $("#authBtn").addEventListener("click", onAuthClick);
  $("#createBtn").addEventListener("click", createForm);
  $("#aiFormatBtn").addEventListener("click", aiFormatText);
  $("#historyBtn").addEventListener("click", () => openModal("historyModal"));
  $("#historyList").addEventListener("click", onHistoryClick);
  $("#settingsBtn").addEventListener("click", () => openModal("settingsModal"));
  $("#aiKeySave").addEventListener("click", () => saveSettings(false));
  $("#aiKeyClear").addEventListener("click", () => saveSettings(true));
  $("#clearDraftBtn").addEventListener("click", clearDraft);
  $("#importBtn").addEventListener("click", () => $("#importFile").click());
  $("#importFile").addEventListener("change", (event) => importFile(event.target.files?.[0]));
  $("#parseErrors").addEventListener("click", (event) => {
    if (event.target.closest("[data-ai-format]")) aiFormatText();
  });

  $("#formTitle").addEventListener("input", (event) => {
    state.title = event.target.value;
    saveDraftSoon();
  });
  $("#formDesc").addEventListener("input", (event) => {
    state.description = event.target.value;
    saveDraftSoon();
  });
  $("#raw").addEventListener("input", saveDraftSoon);

  // Word/metin dosyası doğrudan metin alanına bırakılabilir.
  const raw = $("#raw");
  raw.addEventListener("dragover", (event) => {
    if (event.dataTransfer?.types?.includes("Files")) event.preventDefault();
  });
  raw.addEventListener("drop", (event) => {
    const file = event.dataTransfer?.files?.[0];
    if (!file) return;
    event.preventDefault();
    importFile(file);
  });

  $("#raw").addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
      event.preventDefault();
      parseText();
    }
  });

  $("#questions").addEventListener("input", onQuestionInput);
  $("#questions").addEventListener("change", onQuestionChange);
  $("#questions").addEventListener("click", onQuestionClick);

  $("#credFile").addEventListener("change", (event) => {
    uploadCredentials(event.target.files?.[0]);
  });

  const dropzone = $("#dropzone");
  ["dragenter", "dragover"].forEach((name) => {
    dropzone.addEventListener(name, (event) => {
      event.preventDefault();
      dropzone.classList.add("dragover");
    });
  });
  ["dragleave", "drop"].forEach((name) => {
    dropzone.addEventListener(name, (event) => {
      event.preventDefault();
      dropzone.classList.remove("dragover");
    });
  });
  dropzone.addEventListener("drop", (event) => {
    uploadCredentials(event.dataTransfer?.files?.[0]);
  });

  $("#setupConnect").addEventListener("click", () => {
    if (!state.hasCredentials) {
      toast("Önce credentials.json dosyasını yükle.", "warn");
      return;
    }
    startAuth();
  });

  $$(".modal").forEach((modal) => {
    modal.addEventListener("mousedown", (event) => {
      if (event.target === modal) closeModal(modal.id);
    });
  });

  document.addEventListener("click", (event) => {
    const closeTrigger = event.target.closest("[data-close]");
    if (closeTrigger) {
      const modal = closeTrigger.closest(".modal");
      if (modal) closeModal(modal.id);
    }

    const copyTrigger = event.target.closest("[data-copy]");
    if (copyTrigger) copyFrom(copyTrigger.dataset.copy);
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      const openModals = $$(".modal:not(.hidden)");
      const last = openModals[openModals.length - 1];
      if (last) closeModal(last.id);
    }
  });
}

async function init() {
  if (IS_APPS_SCRIPT) {
    document.body.classList.add("is-appsscript");
    // FormApp şık sırasını karıştıramaz; Apps Script sürümü soruların sırasını karıştırır.
    $("#shuffleLabel").textContent = "Soruları her öğrenciye karışık sırayla göster";
    $("#importFile").accept = ".txt";
    $("#importBtn").title = "Metin (.txt) dosyasından aktar";
  }
  bindEvents();
  restoreDraft();
  await refreshStatus();

  if (new URLSearchParams(window.location.search).get("setup") === "1") {
    openModal("setupModal");
  }
}

document.addEventListener("DOMContentLoaded", init);
