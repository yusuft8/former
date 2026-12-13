/*
 * Apps Script (mobil) köprüsü: arayüzün /api/... isteklerini karşılar.
 * Ayrıştırma tarayıcıda FormerParser ile yapılır; Google işlemleri
 * google.script.run ile Code.js'teki sunucu fonksiyonlarına gider.
 * app.js'ten önce yüklenir; ApiError app.js'te tanımlıdır ve çağrı anında hazırdır.
 */
window.FORMER_PLATFORM = "appsscript";

(function () {
  "use strict";

  function readPoints(value) {
    var number = Number(value === undefined ? 10 : value);
    return isFinite(number) ? number : 10;
  }

  function parseBody(options) {
    try {
      return JSON.parse((options && options.body) || "{}") || {};
    } catch (error) {
      return {};
    }
  }

  function callServer(name, argument) {
    return new Promise(function (resolve, reject) {
      google.script.run
        .withSuccessHandler(function (result) {
          if (result && result.ok === false) {
            reject(new ApiError(result.error || "İşlem başarısız.", result.status || 400, result));
          } else {
            resolve(result);
          }
        })
        .withFailureHandler(function (error) {
          reject(new ApiError((error && error.message) || String(error), 500, {}));
        })[name](argument);
    });
  }

  function parseFailure(message, error) {
    if (error instanceof FormerParser.ParseError) {
      return new ApiError(message, 400, { error: message, errors: error.errors, ai_available: false });
    }
    return error;
  }

  window.formerApi = async function (path, options) {
    var method = ((options && options.method) || "GET").toUpperCase();
    var body = parseBody(options);

    if (method === "GET" && path === "/api/status") {
      return {
        has_credentials: true,
        authorized: true,
        auth_pending: false,
        auth_error: "",
        can_read_responses: true,
        ai_available: false,
      };
    }
    if (method === "GET" && path === "/api/sample") {
      return { text: window.FORMER_SAMPLE || "" };
    }
    if (method === "POST" && path === "/api/parse") {
      try {
        return FormerParser.parseForPreview(String(body.text || ""), readPoints(body.default_points));
      } catch (error) {
        throw parseFailure("Test ayrıştırılamadı.", error);
      }
    }
    if (method === "POST" && path === "/api/format") {
      try {
        return { text: FormerParser.formatTestText(String(body.text || ""), readPoints(body.default_points)) };
      } catch (error) {
        throw parseFailure("Metin biçimlendirilemedi.", error);
      }
    }
    if (method === "POST" && path === "/api/create") return callServer("createQuiz", body);
    if (method === "GET" && path === "/api/history") return callServer("getHistory");
    if (method === "POST" && path === "/api/history/remove") return callServer("removeHistory", body.form_id);

    var responses = /^\/api\/responses\/([A-Za-z0-9_-]+)$/.exec(path);
    if (method === "GET" && responses) return callServer("getResultsSheet", responses[1]);

    throw new ApiError("Bu özellik mobil sürümde yok.", 404, {});
  };
})();
