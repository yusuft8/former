/*
 * parser.py'nin JavaScript karşılığı (mobil / Google Apps Script sürümü).
 * Hem tarayıcıda hem Apps Script sunucusunda çalışır; Apps Script'e özgü API kullanmaz.
 * Davranış parser.py ile aynı olmalı: tests/fixtures/parser_cases.json ikisini birden sınar.
 */

var FormerParser = (function () {
  "use strict";

  var MAX_QUESTIONS = 200;
  var DEFAULT_POINTS = 10;

  // Python'un IGNORECASE'i i/ı/İ/I harflerini birbirine eşit sayar; JS saymaz.
  function ci(source) {
    return new RegExp(source.replace(/[iı]/g, "[iIıİ]"), "iu");
  }
  function ciGlobal(source) {
    return new RegExp(source.replace(/[iı]/g, "[iIıİ]"), "giu");
  }

  var ANSWER_WORDS = "(?:doğru\\s*)?(?:cevap|yanıt|cevab)\\s*[:\\-]";
  var POINT_WORDS = "(?:puan|puanı|puan\\s*değeri)\\s*[:\\-]";
  var EXPLANATION_WORDS = "(?:açıklama|çözüm|geri\\s*bildirim)\\s*[:\\-]";

  var QUESTION_RE = ci("^\\s*(?:soru\\s*)?(\\d{1,3})\\s*(?:[.):]|-\\s)\\s*(.*)$");
  var OPTION_RE = /^\s*[(\[]?([A-Za-z])\s*(?:[)\].:]\s*|[-–]\s+)(.+)$/u;
  var ANSWER_RE = ci("^\\s*(?:doğru\\s*)?(?:cevap|yanıt|cevab)\\s*[:\\-]\\s*(.+)$");
  var POINTS_RE = ci("^\\s*(?:puan|puanı|puan\\s*değeri)\\s*[:\\-]\\s*(\\d+(?:[.,]\\d+)?)\\s*$");
  var EXPLANATION_RE = ci("^\\s*(?:açıklama|çözüm|geri\\s*bildirim)\\s*[:\\-]\\s*(.*)$");
  var TITLE_RE = ci("^\\s*(?:başlık|test|sınav|konu)\\s*[:\\-]\\s*(.+)$");
  var INLINE_FIELD_SPLIT_RE = ci(
    "\\s+(?=" + ANSWER_WORDS + "|" + POINT_WORDS + "|" + EXPLANATION_WORDS + ")"
  );
  var INLINE_OPTION_RE = /(?:^|\s)([A-Ha-h])\s*[)\].:]\s*/gu;
  var ESCAPED_PUNCT_RE = /\\([.)\-:])/g;
  var FIELD_BOUNDARY_RE = ciGlobal("\\s+(?=(?:başlık|açıklama|cevap|yanıt|puan|çözüm)\\s*[:\\-])");
  var QUESTION_BOUNDARY_RE = /\s+(?=\d{1,3}\s*[.)]\s+)/gu;
  var OPTION_BOUNDARY_RE = /\s+(?=[A-Ha-h]\s*[)\].:]\s+)/gu;
  var ANSWER_MARKER_RE = ciGlobal(ANSWER_WORDS);

  // Cevap satırı: parser.py'deki _ANSWER_* regex'lerinin birebir karşılığı.
  var LETTER = "[\\p{L}\\p{Nl}\\p{No}]"; // Python: [^\W\d_]
  var WORD = "[\\p{L}\\p{N}_]"; // Python: \w
  var SEP_WORDS = "(?:[vV][eE](?:[yY][aA])?|[iİI][lL][eE]|[aA][nN][dD]|[oO][rR])";
  var ANSWER_KEY_RE = new RegExp(
    "(?:[(\\[]([A-Za-z])[)\\]]|([A-Za-z])(?!" + LETTER + ")([).\\]]?))(?:\\s+[şŞ][ıI][kK]" + WORD + "*)?",
    "yu"
  );
  var ANSWER_SEP_RE = new RegExp("\\s*[,;/&+|]\\s*|\\s+" + SEP_WORDS + "\\s+", "yu");
  var ANSWER_LOOSE_SEP_RE = /\s*[-–]\s*|\s+/uy;
  var ANSWER_LABEL_SEP_RE = new RegExp(
    "(?:[^,;]*?(?:[,;]|\\s" + SEP_WORDS + "\\s)\\s*|\\s+)(?=[(\\[]?[A-Za-z][)\\].](?:\\s|$))",
    "yu"
  );
  var ANSWER_PREFIX_RE = ci("^(?:şıkkı|seçenek|option)\\s*[:\\-]?\\s*");
  var TRUE_WORDS = ["dogru", "true"];
  var FALSE_WORDS = ["yanlis", "false"];

  function ParseError(errors) {
    this.name = "ParseError";
    this.errors = errors.slice();
    this.message = this.errors.join(" ");
  }
  ParseError.prototype = Object.create(Error.prototype);
  ParseError.prototype.constructor = ParseError;

  function strip(value) {
    return String(value).trim();
  }

  function splitLines(text) {
    return String(text).replace(/\r\n/g, "\n").replace(/\r/g, "\n").split("\n");
  }

  function charLength(value) {
    return Array.from(value).length;
  }

  function fold(value) {
    return String(value).toLowerCase();
  }

  function cleanLine(raw) {
    var line = String(raw).replace(/\ufeff/g, "").replace(/\u00a0/g, " ").replace(/\u200b/g, "");
    line = line.split("**").join("").split("__").join("").split("`").join("");
    line = line.replace(ESCAPED_PUNCT_RE, "$1");
    line = line.replace(/[ \t]+/g, " ").trim();
    line = line.replace(/\s+([,.;:!?])/gu, "$1");
    line = line.replace(/^(?:[>•\-–]\s*)+/u, "");
    return line.trim();
  }

  function stickyMatch(regex, value, pos) {
    regex.lastIndex = pos;
    return regex.exec(value);
  }

  function scanAnswerKeys(value) {
    value = strip(value).replace(ANSWER_PREFIX_RE, "");
    var keys = [];
    var pos = 0;
    var end = 0;
    var match;
    while ((match = stickyMatch(ANSWER_KEY_RE, value, pos))) {
      var key = (match[1] || match[2]).toUpperCase();
      if (keys.indexOf(key) === -1) keys.push(key);
      pos = end = match.index + match[0].length;
      var separator = stickyMatch(ANSWER_SEP_RE, value, pos);
      if (!separator && match[2] && !match[3]) {
        separator = stickyMatch(ANSWER_LOOSE_SEP_RE, value, pos);
      } else if (!separator) {
        separator = stickyMatch(ANSWER_LABEL_SEP_RE, value, pos);
      }
      if (!separator) break;
      pos = separator.index + separator[0].length;
    }
    return { keys: keys, whole: keys.length > 0 && end === value.length };
  }

  function answerKeys(value) {
    return scanAnswerKeys(value).keys;
  }

  function trueFalse(answer) {
    var word = fold(strip(answer).replace(/[.!]+$/, ""));
    word = word.split("i̇").join("i").split("ı").join("i").split("ğ").join("g").split("ş").join("s");
    if (TRUE_WORDS.indexOf(word) !== -1) return true;
    if (FALSE_WORDS.indexOf(word) !== -1) return false;
    return null;
  }

  function pointsProblem(points) {
    if (typeof points !== "number" || !isFinite(points)) return "puan geçerli bir sayı olmalı.";
    if (points <= 0) return "puan 0'dan büyük olmalı.";
    if (Math.abs(points - Math.round(points)) > 1e-9) {
      return "puan tam sayı olmalı (Google Forms ondalık puan desteklemez).";
    }
    return "";
  }

  function looksLikeQuestionBlock(lines, startIndex) {
    var stop = Math.min(lines.length, startIndex + 41);
    for (var i = startIndex + 1; i < stop; i++) {
      var line = cleanLine(lines[i]);
      if (!line) continue;
      if (QUESTION_RE.test(line)) return false;
      if (ANSWER_RE.test(line) || OPTION_RE.test(line)) return true;
    }
    return false;
  }

  function explodeBlobLines(text) {
    var exploded = [];
    splitLines(text).forEach(function (raw) {
      var line = strip(raw);
      var markers = line.match(ANSWER_MARKER_RE) || [];
      if (charLength(line) < 120 || markers.length < 2) {
        exploded.push(raw);
        return;
      }
      line = line.replace(ESCAPED_PUNCT_RE, "$1");
      line = line.replace(FIELD_BOUNDARY_RE, "\n");
      line = line.replace(QUESTION_BOUNDARY_RE, "\n");
      line = line.replace(OPTION_BOUNDARY_RE, "\n");
      line.split("\n").forEach(function (part) {
        if (strip(part)) exploded.push(part);
      });
    });
    return exploded.join("\n");
  }

  function splitInlineFields(line) {
    return line
      .split(INLINE_FIELD_SPLIT_RE)
      .map(strip)
      .filter(Boolean);
  }

  function splitInlineOptions(line) {
    var markers = Array.from(line.matchAll(INLINE_OPTION_RE));
    if (markers.length < 2) return null;

    var keys = markers.map(function (marker) {
      return marker[1].toUpperCase();
    });
    var sorted = keys.slice().sort();
    var unique = keys.filter(function (key, index) {
      return keys.indexOf(key) === index;
    });
    if (unique.length !== keys.length || sorted.join() !== keys.join()) return null;

    var parts = [];
    var prefix = strip(line.slice(0, markers[0].index));
    if (prefix) parts.push(prefix);

    for (var i = 0; i < markers.length; i++) {
      var start = markers[i].index + markers[i][0].length;
      var end = i + 1 < markers.length ? markers[i + 1].index : line.length;
      var text = strip(line.slice(start, end));
      if (!text) return null;
      parts.push(keys[i] + ") " + text);
    }
    return parts;
  }

  function repairLines(text) {
    var repaired = [];
    explodeBlobLines(text)
      .split("\n")
      .forEach(function (raw) {
        var line = cleanLine(raw);
        if (!line) {
          repaired.push("");
          return;
        }
        splitInlineFields(line).forEach(function (piece) {
          if ([TITLE_RE, ANSWER_RE, POINTS_RE, EXPLANATION_RE].some(function (re) { return re.test(piece); })) {
            repaired.push(piece);
            return;
          }
          var options = splitInlineOptions(piece);
          if (options) repaired.push.apply(repaired, options);
          else repaired.push(piece);
        });
      });
    return repaired.join("\n");
  }

  function autoNumberUnnumbered(lines) {
    var blocks = [];
    var block = [];
    lines.forEach(function (raw) {
      if (cleanLine(raw)) {
        block.push(raw);
      } else if (block.length) {
        blocks.push(block);
        block = [];
      }
    });
    if (block.length) blocks.push(block);

    var numbered = [];
    var counter = 0;
    blocks.forEach(function (current) {
      var cleaned = current.map(cleanLine);
      var optionCount = cleaned.filter(function (line) { return OPTION_RE.test(line); }).length;
      if (optionCount >= 2) {
        counter += 1;
        numbered.push(counter + ". " + cleaned[0]);
        numbered.push.apply(numbered, current.slice(1));
      } else {
        numbered.push.apply(numbered, current);
      }
      numbered.push("");
    });
    return numbered;
  }

  function serialize(parsed) {
    var blocks = [];
    var header = [];
    if (parsed.title && parsed.title !== "Google Form Testi") header.push("Başlık: " + parsed.title);
    if (parsed.description) header.push("Açıklama: " + parsed.description);
    if (header.length) blocks.push(header.join("\n"));

    parsed.questions.forEach(function (question, index) {
      var lines = [index + 1 + ". " + question.text];
      question.options.forEach(function (option) {
        lines.push(option.key + ") " + option.text);
      });
      var separator = question.kind === "text" ? " | " : ", ";
      lines.push("Cevap: " + question.correct.join(separator));
      lines.push("Puan: " + Math.trunc(question.points));
      if (question.explanation) lines.push("Açıklama: " + question.explanation);
      blocks.push(lines.join("\n"));
    });
    return strip(blocks.join("\n\n")) + "\n";
  }

  function makeQuestion(fields) {
    var kind = fields.kind || "choice";
    return {
      text: fields.text,
      kind: kind,
      options: fields.options,
      correct: fields.correct,
      points: fields.points,
      explanation: fields.explanation || "",
      required: fields.required !== false,
      multi: kind === "choice" && fields.correct.length > 1,
      line: fields.line || 0,
    };
  }

  function checkOptions(label, options, correct, errors) {
    if (options.length < 2) {
      errors.push(label + ": en az 2 seçenek gerekiyor (bulunan: " + options.length + ").");
    }
    var keys = options.map(function (option) { return option.key; });
    var duplicates = keys
      .filter(function (key, index) { return keys.indexOf(key) !== index; })
      .filter(function (key, index, list) { return list.indexOf(key) === index; })
      .sort();
    if (duplicates.length) {
      errors.push(label + ": " + duplicates.join(", ") + " seçeneği birden fazla kez yazılmış.");
    }
    var empty = options.filter(function (option) { return !strip(option.text); }).map(function (option) { return option.key; });
    if (empty.length) errors.push(label + ": " + empty.join(", ") + " seçeneğinin metni boş.");

    var seen = {};
    options.forEach(function (option) {
      var normalized = fold(strip(option.text));
      if (!normalized) return;
      if (Object.prototype.hasOwnProperty.call(seen, normalized)) {
        errors.push(label + ": " + option.key + " ve " + seen[normalized] + " seçeneklerinin metni aynı.");
      } else {
        seen[normalized] = option.key;
      }
    });

    var unknown = correct.filter(function (key) { return keys.indexOf(key) === -1; });
    if (unknown.length) {
      errors.push(
        label + ": cevap '" + unknown.join(", ") + "' olarak verilmiş ama böyle bir seçenek yok " +
          "(seçenekler: " + (keys.join(", ") || "yok") + ")."
      );
    }
  }

  function finalize(raw, defaultPoints, errors) {
    var label = raw.number + ". soru (satır " + raw.line + ")";
    var text = strip(raw.textLines.join(" ").replace(/\s+/gu, " "));
    if (!text) errors.push(label + ": soru metni bulunamadı.");

    var kind = "choice";
    var options = raw.options;
    var correct = [];
    var answer = strip(raw.answerText);
    var tf = !options.length && answer ? trueFalse(answer) : null;

    if (tf !== null) {
      options = [{ key: "A", text: "Doğru" }, { key: "B", text: "Yanlış" }];
      correct = [tf ? "A" : "B"];
    } else if (!options.length && answer && !scanAnswerKeys(answer).whole) {
      kind = "text";
      correct = answer.split("|").map(strip).filter(Boolean);
    } else if (answer) {
      correct = answerKeys(answer);
      if (!correct.length) {
        errors.push(
          raw.number + ". soru (satır " + raw.answerLine + "): cevap satırından şık harfi " +
            "okunamadı ('" + answer + "')."
        );
      }
    } else {
      errors.push(label + ": 'Cevap:' satırı yok. Doğru şık belirtilmeli.");
    }

    if (kind === "choice") checkOptions(label, options, correct, errors);

    var points = raw.points === null ? defaultPoints : raw.points;
    var problem = pointsProblem(points);
    if (problem) errors.push(label + ": " + problem);

    return makeQuestion({
      text: text,
      kind: kind,
      options: options,
      correct: correct,
      points: points,
      explanation: strip(raw.explanation),
      required: raw.required,
      line: raw.line,
    });
  }

  function parseTest(text, defaultPoints) {
    if (!text || !strip(text)) throw new ParseError(["Metin boş. Önce test içeriğini yapıştır."]);

    defaultPoints = defaultPoints === undefined ? DEFAULT_POINTS : Number(defaultPoints);
    if (pointsProblem(defaultPoints)) throw new ParseError(["Varsayılan puan pozitif tam sayı olmalı."]);

    var errors = [];
    var warnings = [];
    var rawQuestions = [];
    var current = null;
    var title = "";
    var descriptionParts = [];

    var lines = splitLines(text);
    var hasNumbered = lines.some(function (raw, index) {
      return QUESTION_RE.test(cleanLine(raw)) && looksLikeQuestionBlock(lines, index);
    });
    if (!hasNumbered) lines = autoNumberUnnumbered(lines);

    function closeCurrent() {
      if (current) {
        rawQuestions.push(current);
        current = null;
      }
    }

    lines.forEach(function (original, index) {
      var lineno = index + 1;
      var line = cleanLine(original);
      if (!line) return;

      var questionMatch = line.match(QUESTION_RE);
      if (questionMatch && (current || looksLikeQuestionBlock(lines, index))) {
        closeCurrent();
        current = {
          number: parseInt(questionMatch[1], 10),
          line: lineno,
          textLines: [strip(questionMatch[2])],
          options: [],
          answerText: "",
          answerLine: 0,
          points: null,
          explanation: "",
          required: true,
          seenAnswer: false,
        };
        return;
      }

      if (!current) {
        var titleMatch = line.match(TITLE_RE);
        if (titleMatch && !title) {
          title = strip(titleMatch[1]);
          return;
        }
        var descriptionMatch = line.match(EXPLANATION_RE);
        if (descriptionMatch) {
          var value = strip(descriptionMatch[1]);
          if (value) descriptionParts.push(value);
          return;
        }
        if (!title) {
          title = line;
          return;
        }
        descriptionParts.push(line);
        return;
      }

      var answerMatch = line.match(ANSWER_RE);
      if (answerMatch) {
        current.answerText = strip(answerMatch[1]);
        current.answerLine = lineno;
        current.seenAnswer = true;
        return;
      }

      var pointsMatch = line.match(POINTS_RE);
      if (pointsMatch) {
        current.points = Number(pointsMatch[1].replace(",", "."));
        return;
      }

      var explanationMatch = line.match(EXPLANATION_RE);
      if (explanationMatch) {
        current.explanation = strip(explanationMatch[1]);
        return;
      }

      var optionMatch = line.match(OPTION_RE);
      if (optionMatch) {
        if (current.seenAnswer) {
          warnings.push("Satır " + lineno + ": cevap satırından sonra gelen '" + line + "' seçeneği yok sayıldı.");
          return;
        }
        current.options.push({ key: optionMatch[1].toUpperCase(), text: strip(optionMatch[2]) });
        return;
      }

      if (!current.options.length && !current.seenAnswer) {
        current.textLines.push(line);
      } else if (current.options.length && !current.seenAnswer) {
        var last = current.options[current.options.length - 1];
        last.text = strip(last.text + " " + line);
        warnings.push("Satır " + lineno + ": seçenek metninin devamı olarak eklendi.");
      } else {
        current.textLines.push(line);
        warnings.push("Satır " + lineno + ": tanınmayan satır soru metnine eklendi.");
      }
    });
    closeCurrent();

    if (!rawQuestions.length) {
      throw new ParseError([
        "Hiç soru bulunamadı. Sorular '1.' veya '1)' ile başlamalı ya da " +
          "aralarında boş satır bırakılmış numarasız bloklar halinde verilmeli; " +
          "seçenekler 'A)', cevap ise 'Cevap: B' satırıyla belirtilmeli.",
      ]);
    }
    if (rawQuestions.length > MAX_QUESTIONS) {
      throw new ParseError(["En fazla " + MAX_QUESTIONS + " soru destekleniyor (bulunan: " + rawQuestions.length + ")."]);
    }

    var questions = rawQuestions.map(function (raw) {
      return finalize(raw, defaultPoints, errors);
    });
    if (errors.length) throw new ParseError(errors);

    return {
      title: strip(title) || "Google Form Testi",
      description: strip(descriptionParts.join("\n")),
      questions: questions,
      warnings: warnings,
    };
  }

  function formatTestText(text, defaultPoints) {
    var parsed;
    try {
      parsed = parseTest(text, defaultPoints);
    } catch (firstError) {
      if (!(firstError instanceof ParseError)) throw firstError;
      var repaired = repairLines(text);
      if (repaired === text) throw firstError;
      parsed = parseTest(repaired, defaultPoints);
    }
    return serialize(parsed);
  }

  /** /api/parse ile aynı yanıt: gerekirse metni toparlayıp normalized_text ekler. */
  function parseForPreview(text, defaultPoints) {
    try {
      return parseTest(text, defaultPoints);
    } catch (firstError) {
      if (!(firstError instanceof ParseError)) throw firstError;
      var normalized;
      var parsed;
      try {
        normalized = formatTestText(text, defaultPoints);
        parsed = parseTest(normalized, defaultPoints);
      } catch (error) {
        if (error instanceof ParseError) throw firstError;
        throw error;
      }
      if (strip(normalized) !== strip(text)) parsed.normalized_text = normalized;
      return parsed;
    }
  }

  function questionsFromPayload(items, defaultPoints) {
    defaultPoints = defaultPoints === undefined ? DEFAULT_POINTS : defaultPoints;
    if (!Array.isArray(items) || !items.length) throw new ParseError(["En az bir soru gerekiyor."]);
    if (items.length > MAX_QUESTIONS) throw new ParseError(["En fazla " + MAX_QUESTIONS + " soru destekleniyor."]);

    var errors = [];
    var questions = [];

    items.forEach(function (item, position) {
      var index = position + 1;
      if (!item || typeof item !== "object" || Array.isArray(item)) {
        errors.push(index + ". soru: geçersiz veri.");
        return;
      }
      var text = strip(item.text == null ? "" : item.text);
      if (!text) errors.push(index + ". soru: soru metni boş.");

      var kind = item.kind === "text" ? "text" : "choice";
      var rawCorrect = Array.isArray(item.correct) ? item.correct : [];
      var options = [];
      var correct = [];
      var rawOptions = [];

      if (kind === "text") {
        rawCorrect.forEach(function (answer) {
          var value = strip(answer);
          if (value && correct.indexOf(value) === -1) correct.push(value);
        });
        correct = correct.slice(0, 20);
        if (!correct.length) errors.push(index + ". soru: kabul edilen en az bir cevap yazılmalı.");
      } else {
        rawOptions = Array.isArray(item.options) ? item.options : [];
      }

      rawOptions.forEach(function (option, optionIndex) {
        if (!option || typeof option !== "object" || Array.isArray(option)) {
          errors.push(index + ". soru: " + (optionIndex + 1) + ". seçenek geçersiz.");
          return;
        }
        var key = strip(option.key || String.fromCharCode(65 + optionIndex)).toUpperCase().slice(0, 1);
        var optionText = strip(option.text == null ? "" : option.text);
        if (!optionText) errors.push(index + ". soru: " + key + " seçeneğinin metni boş.");
        options.push({ key: key, text: optionText });
      });

      if (kind === "choice") {
        if (options.length < 2) errors.push(index + ". soru: en az 2 seçenek gerekiyor.");
        var keys = options.map(function (option) { return option.key; });
        var duplicates = keys
          .filter(function (key, i) { return keys.indexOf(key) !== i; })
          .filter(function (key, i, list) { return list.indexOf(key) === i; })
          .sort();
        if (duplicates.length) errors.push(index + ". soru: " + duplicates.join(", ") + " seçeneği birden fazla kez var.");

        var seen = {};
        options.forEach(function (option) {
          var normalized = fold(strip(option.text));
          if (!normalized) return;
          if (Object.prototype.hasOwnProperty.call(seen, normalized)) {
            errors.push(index + ". soru: " + option.key + " ve " + seen[normalized] + " seçeneklerinin metni aynı.");
          } else {
            seen[normalized] = option.key;
          }
        });

        rawCorrect.forEach(function (key) {
          var value = strip(key).toUpperCase().slice(0, 1);
          if (value && keys.indexOf(value) !== -1 && correct.indexOf(value) === -1) correct.push(value);
        });
        if (!correct.length) errors.push(index + ". soru: doğru cevap seçilmedi.");
      }

      // Python'daki float(...) gibi: sayı, mantıksal değer ya da sayı metni kabul edilir.
      var rawPoints = item.points === undefined ? defaultPoints : item.points;
      var points = NaN;
      if (typeof rawPoints === "number" || typeof rawPoints === "boolean") {
        points = Number(rawPoints);
      } else if (typeof rawPoints === "string" && strip(rawPoints)) {
        points = Number(strip(rawPoints));
      }
      var problem = Number.isNaN(points) ? "puan sayı olmalı." : pointsProblem(points);
      if (problem) errors.push(index + ". soru: " + problem);

      questions.push(
        makeQuestion({
          text: text,
          kind: kind,
          options: options,
          correct: correct,
          points: points,
          explanation: strip(item.explanation || ""),
          required: Boolean(item.required === undefined ? true : item.required),
        })
      );
    });

    if (errors.length) throw new ParseError(errors);
    return questions;
  }

  return {
    ParseError: ParseError,
    parseTest: parseTest,
    parseForPreview: parseForPreview,
    formatTestText: formatTestText,
    questionsFromPayload: questionsFromPayload,
    answerKeys: answerKeys,
    MAX_QUESTIONS: MAX_QUESTIONS,
  };
})();

if (typeof module !== "undefined" && module.exports) {
  module.exports = FormerParser;
}
