// mobil/dist, kaynaklardan (templates, static, mobil/*.js) üretilmiş güncel hâlde olmalı.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { build } from "./build.mjs";

test("mobil/dist güncel (değiştiyse: node mobil/build.mjs)", () => {
  for (const [name, content] of Object.entries(build())) {
    const stored = readFileSync(new URL(`dist/${name}`, import.meta.url), "utf-8").replace(/\r\n/g, "\n");
    assert.equal(stored, content, name);
  }
});
