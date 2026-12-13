// Mobil (Apps Script) dosyalarını üretir: node mobil/build.mjs
// Çıktı mobil/dist/: Index.html (arayüz tek dosyada), Code.js, Parser.js, appsscript.json.
// dist/ klasörü clasp ile gönderilebilir ya da script.google.com'a elle kopyalanabilir.
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const here = (path) => fileURLToPath(new URL(path, import.meta.url));
const read = (path) => readFileSync(here(path), "utf-8").replace(/\r\n/g, "\n");

function inlineScript(source, name) {
  if (/<\/script/i.test(source)) throw new Error(`${name} içinde </script geçiyor; satır içine alınamaz.`);
  return `<script>\n${source}\n</script>`;
}

function replaceOnce(html, needle, replacement) {
  const parts = html.split(needle);
  if (parts.length !== 2) throw new Error(`Şablonda tam bir kez bulunamadı: ${needle}`);
  return parts[0] + replacement + parts[1];
}

export function build() {
  let html = read("../templates/index.html");
  const sample = JSON.stringify(read("../ornek_test.txt"));

  html = replaceOnce(
    html,
    `<link rel="stylesheet" href="{{ url_for('static', filename='style.css') }}">`,
    `<style>\n${read("../static/style.css")}\n</style>`
  );
  html = replaceOnce(
    html,
    `<script src="{{ url_for('static', filename='app.js') }}"></script>`,
    [
      inlineScript(`window.FORMER_SAMPLE = ${sample};`, "örnek"),
      inlineScript(read("parser.js"), "parser.js"),
      inlineScript(read("shim.js"), "shim.js"),
      inlineScript(read("../static/app.js"), "app.js"),
    ].join("\n")
  );
  if (html.includes("{{") || html.includes("{%")) throw new Error("Şablonda işlenmemiş Jinja ifadesi kaldı.");

  return {
    "Index.html": html,
    "Code.js": read("Code.js"),
    "Parser.js": read("parser.js"),
    "appsscript.json": read("appsscript.json"),
  };
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  mkdirSync(here("dist"), { recursive: true });
  for (const [name, content] of Object.entries(build())) {
    writeFileSync(here(`dist/${name}`), content, "utf-8");
  }
  console.log("mobil/dist hazır.");
}
