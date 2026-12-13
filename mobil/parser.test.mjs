// node --test mobil/  — mobil/parser.js, parser.py ile aynı sonuçları vermeli.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const P = require("./parser.js");
const fixture = JSON.parse(
  readFileSync(new URL("../tests/fixtures/parser_cases.json", import.meta.url), "utf-8")
);

const functions = {
  parse_test: P.parseTest,
  format_test_text: P.formatTestText,
  questions_from_payload: P.questionsFromPayload,
};

function run(name, args) {
  try {
    return { result: functions[name](...args) };
  } catch (error) {
    if (error instanceof P.ParseError) return { errors: error.errors };
    throw error;
  }
}

fixture.cases.forEach((item, index) => {
  test(`${index}: ${item.function} ${JSON.stringify(item.args).slice(0, 70)}`, () => {
    const { function: name, args, ...expected } = item;
    assert.deepEqual(run(name, args), expected);
  });
});

test("cevap satırındaki şık harfleri", () => {
  for (const { value, keys } of fixture.answer_keys) {
    assert.deepEqual(P.answerKeys(value), keys, value);
  }
});
