/*
 * Former mobil — Google Apps Script web uygulaması (sunucu tarafı).
 * Uygulama, açan kişinin kendi Google hesabıyla çalışır (executeAs: USER_ACCESSING);
 * formlar onun Drive'ında oluşur. Google Cloud kurulumu gerekmez.
 *
 * FormApp sınırları (masaüstü sürümünden farkları):
 *  - Kısa cevaplı sorulara otomatik doğru cevap tanımlanamaz; puanları formda elle verilir.
 *  - Şık sırası karıştırılamaz; bunun yerine soruların sırası karıştırılır.
 */

var HISTORY_KEY = "former_history";
var HISTORY_LIMIT = 30;
var FORM_ID_RE = /^[A-Za-z0-9_-]{10,200}$/;

function doGet() {
  return HtmlService.createHtmlOutputFromFile("Index")
    .setTitle("Former — Test → Google Form")
    .addMetaTag("viewport", "width=device-width, initial-scale=1");
}

function failure_(status, error, extra) {
  var result = { ok: false, status: status, error: error };
  for (var key in extra || {}) result[key] = extra[key];
  return result;
}

function feedback_(text) {
  return FormApp.createFeedback().setText(text).build();
}

function createQuiz(payload) {
  payload = payload || {};
  var defaultPoints = Number(payload.default_points);
  if (!isFinite(defaultPoints)) defaultPoints = 10;

  var questions;
  try {
    questions = FormerParser.questionsFromPayload(payload.questions, defaultPoints);
  } catch (error) {
    if (error instanceof FormerParser.ParseError) {
      return failure_(400, "Sorular geçersiz.", { errors: error.errors });
    }
    throw error;
  }

  var title = String(payload.title || "").trim().slice(0, 500) || "Google Form Testi";
  var description = String(payload.description || "").trim().slice(0, 4000);
  var warnings = [];

  var form = FormApp.create(title);
  try {
    form.setDescription(description);
    form.setIsQuiz(true);
    form.setShuffleQuestions(Boolean(payload.shuffle_options));

    var manual = [];
    questions.forEach(function (question, index) {
      var item;
      if (question.kind === "text") {
        item = form.addTextItem();
        manual.push(index + 1);
        var note = "Kabul edilen cevap: " + question.correct.join(" / ");
        if (question.explanation) note += "\n" + question.explanation;
        item.setGeneralFeedback(feedback_(note));
      } else {
        item = question.multi ? form.addCheckboxItem() : form.addMultipleChoiceItem();
        item.setChoices(
          question.options.map(function (option) {
            return item.createChoice(option.text, question.correct.indexOf(option.key) !== -1);
          })
        );
        if (question.explanation) {
          item.setFeedbackForCorrect(feedback_(question.explanation));
          item.setFeedbackForIncorrect(feedback_(question.explanation));
        }
      }
      item.setTitle(question.text).setRequired(question.required).setPoints(Math.round(question.points));
    });

    if (manual.length) {
      warnings.push(
        "Kısa cevaplı sorular (" + manual.join(", ") + ". soru) mobil sürümde otomatik puanlanamaz; " +
          "yanıtları formun Yanıtlar sekmesinden elle puanlayabilirsin."
      );
    }
  } catch (error) {
    // Drive izni istememek için yarım form silinmez; düzenleme linki gösterilir.
    return failure_(502, "Form oluşturulurken hata oluştu: " + error.message, { edit_uri: form.getEditUrl() });
  }

  try {
    if (typeof form.setPublished === "function") form.setPublished(true);
    form.setAcceptingResponses(true);
  } catch (error) {
    warnings.push("Form yayınlanamadı; formu açıp sağ üstteki 'Yayınla' düğmesine bas.");
  }

  var result = {
    form_id: form.getId(),
    responder_uri: form.getPublishedUrl(),
    edit_uri: form.getEditUrl(),
    warning: warnings.join(" "),
  };
  addHistory_({
    form_id: result.form_id,
    title: title,
    created_at: new Date().toISOString(),
    question_count: questions.length,
    total_points: questions.reduce(function (sum, question) { return sum + Math.round(question.points); }, 0),
    responder_uri: result.responder_uri,
    edit_uri: result.edit_uri,
  });
  return result;
}

function readHistory_() {
  try {
    var items = JSON.parse(PropertiesService.getUserProperties().getProperty(HISTORY_KEY) || "[]");
    return Array.isArray(items) ? items : [];
  } catch (error) {
    return [];
  }
}

function writeHistory_(items) {
  items = items.slice(0, HISTORY_LIMIT);
  var json = JSON.stringify(items);
  // Kullanıcı özelliği değeri en fazla 9 KB olabilir; sığana kadar en eskileri at.
  while (json.length > 8500 && items.length) {
    items.pop();
    json = JSON.stringify(items);
  }
  PropertiesService.getUserProperties().setProperty(HISTORY_KEY, json);
}

function addHistory_(entry) {
  var lock = LockService.getUserLock();
  lock.waitLock(10000);
  try {
    var items = readHistory_().filter(function (item) { return item.form_id !== entry.form_id; });
    items.unshift(entry);
    writeHistory_(items);
  } finally {
    lock.releaseLock();
  }
}

function getHistory() {
  return { items: readHistory_() };
}

function removeHistory(formId) {
  if (!FORM_ID_RE.test(String(formId || ""))) return failure_(400, "Geçersiz form kimliği.");
  var lock = LockService.getUserLock();
  lock.waitLock(10000);
  try {
    writeHistory_(readHistory_().filter(function (item) { return item.form_id !== formId; }));
  } finally {
    lock.releaseLock();
  }
  return { ok: true };
}

/** Formun yanıtlarını bir Google E-Tablosu'na bağlar (yoksa oluşturur) ve adresini döndürür. */
function getResultsSheet(formId) {
  if (!FORM_ID_RE.test(String(formId || ""))) return failure_(400, "Geçersiz form kimliği.");

  var form;
  try {
    form = FormApp.openById(formId);
  } catch (error) {
    return failure_(404, "Form bulunamadı. Silinmiş ya da erişimin kalkmış olabilir.");
  }

  var sheetId = null;
  try {
    if (form.getDestinationType() === FormApp.DestinationType.SPREADSHEET) sheetId = form.getDestinationId();
  } catch (error) {
    sheetId = null; // henüz bağlı tablo yok
  }

  if (sheetId) {
    try {
      return { url: SpreadsheetApp.openById(sheetId).getUrl() };
    } catch (error) {
      // Bağlı tablo silinmiş; yenisini oluştur.
    }
  }

  var sheet = SpreadsheetApp.create(form.getTitle() + " - sonuçlar");
  form.setDestination(FormApp.DestinationType.SPREADSHEET, sheet.getId());
  return { url: sheet.getUrl() };
}
