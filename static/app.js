"use strict";

const state = {
  title: "",
  description: "",
  questions: [],
  defaultPoints: 10,
  hasCredentials: false,
  authorized: false,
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

function toast(message, type = "info", duration = 4200) {
  const container = $("#toasts");
  if (!container) return;

  const element = document.createElement("div");
  element.className = `toast ${type}`;
  element.textContent = message;
  container.appendChild(element);

  setTimeout(() => {
    element.classList.add("leaving");
    setTimeout(() => element.remove(), 220);
  }, duration);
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
  } catch (error) {
    toast("Sunucuya ulaşılamadı. Uygulama çalışıyor mu?", "error", 8000);
  }
  renderAuth();
}

function renderAuth() {
  const chip = $("#authBtn");
  const label = $("#authLabel");
  if (!chip || !label) return;

  chip.classList.toggle("ok", state.authorized);

  if (state.authorized) {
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
  if (state.authorized) {
    const confirmed = window.confirm(
      "Google bağlantısını yeniden kurmak ister misin? Onay penceresi açılacak."
    );
    if (!confirmed) return;
    openAuthPopup({ reauth: true });
    return;
  }

  if (!state.hasCredentials) {
    openModal("setupModal");
    return;
  }
  openAuthPopup();
}

function openAuthPopup({ reauth = false } = {}) {
  const popup = window.open("/auth/start", "gformAuth", "width=560,height=720");
  if (!popup || popup.closed) {
    toast("Açılır pencere engellendi. Tarayıcı iznini verip tekrar dene.", "error", 8000);
    return;
  }

  toast("Google onay ekranı açıldı. İşlemi tarayıcıda tamamla.", "info", 6000);

  if (reauth) {
    // Eski token hâlâ geçerli olduğu için durum sorgusu yanıltıcı olur.
    // Yeni bağlantı, auth_result sayfasından postMessage ile bildirilir.
    const reauthTimer = setInterval(() => {
      if (popup.closed) clearInterval(reauthTimer);
    }, 1000);
    return;
  }

  let checks = 0;
  const timer = setInterval(async () => {
    checks += 1;
    try {
      const status = await api("/api/status");
      if (status.authorized) {
        clearInterval(timer);
        state.hasCredentials = Boolean(status.has_credentials);
        state.authorized = true;
        renderAuth();
        closeModal("setupModal");
        toast("Google hesabı bağlandı ✓", "ok");
        return;
      }
    } catch (error) {
      /* durum sorgusu başarısızsa bir sonraki turda tekrar dene */
    }

    if (checks >= 100 || (popup.closed && checks > 2)) {
      clearInterval(timer);
      await refreshStatus();
      if (!state.authorized) {
        toast("Bağlantı tamamlanmadı. Tekrar deneyebilirsin.", "warn");
      }
    }
  }, 1500);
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
  return {
    text: question.text || "",
    options,
    correct,
    points: Number(question.points) || state.defaultPoints,
    explanation: question.explanation || "",
    required: question.required !== false,
    multi: correct.length > 1,
  };
}

function showParseErrors(errors) {
  const box = $("#parseErrors");
  box.innerHTML = `<strong>Test ayrıştırılamadı</strong><ul>${errors
    .map((error) => `<li>${escapeHtml(error)}</li>`)
    .join("")}</ul>`;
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
    showParseErrors(errors);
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
    showParseErrors(errors);
    toast("Metin otomatik biçimlendirilemedi. Hataları kontrol et.", "error");
  } finally {
    setBusy(button, false);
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

  return `
    <article class="q-card" data-i="${index}">
      <div class="q-top">
        <span class="q-num">${index + 1}</span>
        <span class="q-kind">${multi ? "Birden fazla doğru" : "Tek doğru"}</span>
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

      <div class="opt-list">${options}</div>

      <div class="q-foot">
        <button class="link-btn" type="button" data-act="add-option">+ Seçenek</button>
        <button class="link-btn" type="button" data-act="toggle-multi">
          ${multi ? "Tek doğruya çevir" : "Birden fazla doğru"}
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
  }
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

function deleteQuestion(index) {
  const question = state.questions[index];
  if (!question) return;
  if (!window.confirm(`${index + 1}. soruyu silmek istiyor musun?`)) return;
  state.questions.splice(index, 1);
  renderQuestions();
  updateTotals();
}

function moveQuestion(index, delta) {
  const target = index + delta;
  if (target < 0 || target >= state.questions.length) return;
  const list = state.questions;
  [list[index], list[target]] = [list[target], list[index]];
  renderQuestions();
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

    const points = Number(question.points);
    if (!Number.isInteger(points) || points <= 0) {
      errors.push(`${label}: puan pozitif tam sayı olmalı.`);
    }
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
        questions: state.questions.map((question) => ({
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
        openAuthPopup();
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

  $("#formTitle").addEventListener("input", (event) => {
    state.title = event.target.value;
  });
  $("#formDesc").addEventListener("input", (event) => {
    state.description = event.target.value;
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
    closeModal("setupModal");
    openAuthPopup();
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

  window.addEventListener("message", (event) => {
    if (event.data?.type === "gform-auth") {
      refreshStatus().then(() => {
        if (state.authorized) {
          closeModal("setupModal");
          toast("Google hesabı bağlandı ✓", "ok");
        }
      });
    }
  });
}

async function init() {
  bindEvents();
  await refreshStatus();

  if (new URLSearchParams(window.location.search).get("setup") === "1") {
    openModal("setupModal");
  }
}

document.addEventListener("DOMContentLoaded", init);
