"use strict";
/* Pure render tests. Fake data only, no network. */
const test = require("node:test");
const assert = require("node:assert/strict");
const app = require("../app.js");

const EVIL = '<script>alert("x")</script>';
const EVIL_ATTR = '"><img src=x onerror=alert(1)>';

test("esc escapes scripts and quotes", () => {
  const out = app.esc(EVIL + '"\'&');
  assert.ok(!out.includes("<script>"), "raw script must not survive");
  assert.ok(out.includes("&lt;script&gt;"), "script must be escaped");
  assert.ok(out.includes("&quot;") && out.includes("&#39;") && out.includes("&amp;"));
});

test("every render escapes evil in every field", () => {
  const project = { id: EVIL, name: EVIL_ATTR, state: EVIL };
  assert.ok(!app.renderProjects({ projects: [project] }).includes("<script>"));
  assert.ok(!app.renderProject({ project: project, goal: { text: EVIL, version: 3 } }).includes("<img"));
  assert.ok(!app.renderStories([{ goal: EVIL, task: EVIL, title: EVIL, first_line: EVIL, video: true }]).includes("<script>"));
  assert.ok(!app.renderBible({ bible: EVIL }).includes("<script>"));
  assert.ok(!app.renderTools([{ tool: EVIL, label: EVIL_ATTR, state: EVIL, account: EVIL }]).includes("<img"));
  assert.ok(!app.renderReports([{ n: 1, kind: EVIL, text: EVIL, state: EVIL }]).includes("<script>"));
  assert.ok(!app.renderAdminUsers([{ display_name: EVIL, role: EVIL, projects: EVIL }]).includes("<script>"));
  assert.ok(!app.renderAdminProjects([{ pid: EVIL, name: EVIL, state: EVIL }]).includes("<script>"));
  assert.ok(!app.renderAdminReports([{ n: 1, kind: EVIL, text: EVIL, state: EVIL }]).includes("<script>"));
});

test("empty states read plainly", () => {
  for (const html of [
    app.renderProjects({ projects: [] }),
    app.renderChat([]),
    app.renderBoard({ steps: [], tasks: [] }),
    app.renderMindmap({ modules: [] }),
    app.renderStories([]),
    app.renderBible(""),
    app.renderTools([]),
    app.renderReports([]),
    app.renderAdminUsers([]),
    app.renderAdminProjects([]),
    app.renderAdminReports([])
  ]) {
    assert.match(html, /<p>.*<\/p>/);
    assert.ok(!html.includes("undefined"));
  }
});

test("board shows five tasks in step columns with counts and flags", () => {
  const board = {
    steps: ["queued", "planned", "built"],
    tasks: [
      { goal: "G-0001", task: "T-01", title: "One", state: "queued", step: 0, story: false, video: false, pr: null },
      { goal: "G-0001", task: "T-02", title: "Two", state: "queued", step: 0, story: true, video: false, pr: 12 },
      { goal: "G-0002", task: "T-01", title: "Three", state: "planned", step: 1, story: true, video: true, pr: 13 },
      { goal: "G-0002", task: "T-02", title: "Four", state: "built", step: 2, story: false, video: true, pr: 14 },
      { goal: "G-0003", task: "T-01", title: "Five", state: "built", step: 2, story: true, video: true, pr: 15 }
    ]
  };
  const html = app.renderBoard(board);
  assert.ok(html.includes("queued (2)"), "queued column counts two");
  assert.ok(html.includes("planned (1)"), "planned column counts one");
  assert.ok(html.includes("built (2)"), "built column counts two");
  assert.ok(html.includes("PR 12") && html.includes("PR 15"));
  assert.ok(html.includes("story") && html.includes("video"));
});

test("map nests modules and nodes with state badges", () => {
  const map = {
    modules: [
      { id: "m1", title: "Roots", state: "building", nodes: [
        { id: "n1", label: "Spring", state: "done", checks: 3, done: 3, children: [
          { id: "n2", label: "Pool", state: "open", checks: 1, done: 0, children: [] }
        ] }
      ] }
    ]
  };
  const html = app.renderMindmap(map);
  assert.ok(html.indexOf("Roots") < html.indexOf("Spring"), "module wraps its nodes");
  assert.ok(html.indexOf("Spring") < html.indexOf("Pool"), "nodes nest");
  assert.ok(html.includes("done") && html.includes("open"), "state badges show");
  assert.ok(html.includes("<details"), "nodes expand without a library");
});

test("chat keeps four messages in order", () => {
  const messages = [
    { n: 1, role: "user", text: "Hello" },
    { n: 2, role: "panel", text: "Hi there" },
    { n: 3, role: "user", text: "Grow the goal" },
    { n: 4, role: "panel", text: "Done" }
  ];
  const html = app.renderChat(messages);
  assert.ok(html.indexOf("Hello") < html.indexOf("Hi there"));
  assert.ok(html.indexOf("Grow the goal") < html.indexOf("Done"));
});

test("admin refusal is fixed text", () => {
  assert.equal(app.renderAdminRefused(), '<p class="error">' + app.esc(app.ADMIN_REFUSED) + "</p>");
});

test("client id comes from the meta tag", () => {
  const doc = {
    querySelector: (sel) => sel === 'meta[name="client-id"]'
      ? { getAttribute: () => "abc123" }
      : null
  };
  assert.equal(app.clientIdOf(doc), "abc123");
  assert.equal(app.clientIdOf({ querySelector: () => null }), "");
});

test("renderSwitches escapes every field and offers only the two fixed answers", () => {
  const evil = [{ n: EVIL, seat: EVIL, from: EVIL, to: EVIL_ATTR, kind: EVIL, when: 1 }];
  const out = app.renderSwitches(evil);
  assert.ok(!out.includes("<script>") && !out.includes("<img"), "evil must be escaped");
  const answers = (out.match(/data-answer="[^"]*"/g) || []).sort();
  assert.deepEqual(answers, ['data-answer="agree"', 'data-answer="disagree"']);
  assert.ok(app.renderSwitches([]).includes("No route switch is waiting"));
  assert.ok(app.renderSwitches([{ n: 2, seat: 1, from: "a", to: null, kind: "known", when: 1 }]).includes("no helper"));
});

test("the Agree button shows only while the panel's last message holds a proposal (G-0682c)", () => {
  const say = (role, text) => ({ role: role, text: text });
  assert.equal(app.agreePending([]), null);
  assert.equal(app.agreePending([say("panel", "The panel's verdict: yes. Type agree to save this goal. Nothing is saved until you do.")]), true);
  assert.equal(app.agreePending([say("panel", "Type agree to save this goal."), say("user", "no")]), false);
  assert.equal(app.agreePending([say("user", "Type agree to save this goal.")]), false);
});
