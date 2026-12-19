"use strict";
/* Q-0806: the self page renders. Fake data only, no network. */
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const app = require("../app.js");

const EVIL = '<script>alert("x")</script>';

test("the strip escapes every field", () => {
  const out = app.renderSelfStrip({
    driver: EVIL, running: false, message: EVIL, age_s: 99, calls_today: 3, calls_limit: 60,
    prs: [{ n: 1, state: EVIL, title: EVIL }], budget_lines: [EVIL], goal: EVIL
  });
  assert.ok(!out.includes("<script>"));
  assert.ok(out.includes("&lt;script&gt;"));
});

test("a stopped self build shows its message and the age of the state", () => {
  const out = app.renderSelfStrip({ driver: "unknown", running: false, message: "The self build is not running.", age_s: 125 });
  assert.ok(out.includes("The self build is not running."));
  assert.ok(out.includes("state 125 s old"));
});

test("the pull request field can be the fixed line", () => {
  const out = app.renderSelfStrip({ driver: "running", running: true, prs: "gh not available" });
  assert.ok(out.includes("Pull requests: gh not available"));
});

test("the queue shows private notes and escapes them", () => {
  const out = app.renderSelfQueue([{ id: "Q-0001", kind: "task", status: "open", title: EVIL, recommendation: EVIL, answer: "yes" }]);
  assert.ok(!out.includes("<script>"));
  assert.ok(out.includes("Answer: yes"));
  assert.ok(app.renderSelfQueue([]).includes("The queue is empty."));
});

test("the self page has every element app.js looks for, and only admin.html links to it", () => {
  const dir = path.join(__dirname, "..");
  const page = fs.readFileSync(path.join(dir, "self.html"), "utf8");
  for (const id of ["self-error", "self-strip", "self-board", "self-tree", "self-queue", "self-queue-form",
    "self-queue-title", "self-queue-error", "self-queue-done", "self-chat", "self-chat-form", "self-chat-text", "self-chat-error"]) {
    assert.ok(page.includes('id="' + id + '"'), id);
  }
  assert.ok(page.includes('data-page="self"'));
  for (const name of fs.readdirSync(dir).filter((f) => f.endsWith(".html"))) {
    const text = fs.readFileSync(path.join(dir, name), "utf8");
    assert.equal(text.includes('href="self.html"'), name === "admin.html", name);
  }
});

test("app.js names no owner command", () => {
  const text = fs.readFileSync(path.join(__dirname, "..", "app.js"), "utf8");
  for (const word of ["goal approve", "goal merged", "goal stop", "goal run", "queue answer", "logbook seal", "/merge"]) {
    assert.ok(!text.includes(word), word);
  }
});
