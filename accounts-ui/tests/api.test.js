"use strict";
/* api() tests with a fake fetch. No network. */
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const app = require("../app.js");

function fakeFetch(handler) {
  const seen = [];
  global.fetch = async (url, options) => {
    seen.push({ url, options });
    return handler(url, options);
  };
  return seen;
}

function okJson(data) {
  return { ok: true, status: 200, json: async () => data };
}

test("api sends JSON with same-origin credentials and returns data", async () => {
  const seen = fakeFetch(async () => okJson({ projects: [] }));
  try {
    const data = await app.api("GET", "/api/projects");
    assert.deepEqual(data, { projects: [] });
    assert.equal(seen.length, 1);
    assert.equal(seen[0].options.method, "GET");
    assert.equal(seen[0].options.credentials, "same-origin");
    assert.equal(seen[0].options.headers["Content-Type"], "application/json");
  } finally {
    delete global.fetch;
  }
});

test("api throws the route error line with its status", async () => {
  fakeFetch(async () => ({ ok: false, status: 401, json: async () => ({ error: "No session." }) }));
  try {
    await assert.rejects(app.api("GET", "/api/me"), /No session\./);
    try {
      await app.api("GET", "/api/me");
      assert.fail("must throw");
    } catch (err) {
      assert.equal(err.status, 401);
      assert.equal(app.isUnauthorized(err), true);
    }
  } finally {
    delete global.fetch;
  }
});

test("api is the only caller of fetch and polls every five seconds", () => {
  const src = fs.readFileSync(path.join(__dirname, "..", "app.js"), "utf8");
  assert.equal(src.split("fetch(").length - 1, 1, "one fetch call only");
  assert.equal(app.POLL_MS, 5000);
  assert.ok(app.GOOGLE_SCRIPT_URL.startsWith("https://"), "google script over https");
});

test("unauthorized is only 401", () => {
  assert.equal(app.isUnauthorized({ status: 403 }), false);
  assert.equal(app.isUnauthorized(null), false);
});

test("a reply that is not JSON is one fixed error line, never an empty success", async () => {
  global.fetch = async () => ({ ok: true, status: 200, json: async () => { throw new SyntaxError("bad"); } });
  try {
    await assert.rejects(app.api("GET", "/api/me"), (err) => err.message === app.BAD_REPLY && err.status === 200);
  } finally {
    delete global.fetch;
  }
  global.fetch = async () => ({ ok: false, status: 502, json: async () => { throw new SyntaxError("<html>"); } });
  try {
    await assert.rejects(app.api("GET", "/api/me"), (err) => err.message === app.BAD_REPLY && err.status === 502);
  } finally {
    delete global.fetch;
  }
  global.fetch = async () => ({ ok: true, status: 200, json: async () => null });
  try {
    await assert.rejects(app.api("GET", "/api/me"), (err) => err.message === app.BAD_REPLY);
  } finally {
    delete global.fetch;
  }
});

test("path ids are encoded", () => {
  assert.equal(app.enc("a/b?c#d e"), "a%2Fb%3Fc%23d%20e");
  const src = fs.readFileSync(path.join(__dirname, "..", "app.js"), "utf8");
  assert.equal(/\/api\/[^"`]*\$\{(pid|n)\}/.test(src), false, "an id in a path goes through enc()");
});

test("the visibility listener is added once however often the poll restarts", () => {
  const added = [];
  global.document = {
    hidden: false,
    addEventListener: (name, fn) => added.push([name, fn]),
    getElementById: () => null
  };
  global.fetch = async () => ({ ok: true, status: 200, json: async () => ({ messages: [], last_n: 0 }) });
  try {
    app.startChatPoll("p1", "list", "err");
    app.startChatPoll("p1", "list", "err");
    app.startChatPoll("p2", "list", "err");
    assert.equal(added.filter((a) => a[0] === "visibilitychange").length, 1);
    app.stopChatPoll();
  } finally {
    delete global.document;
    delete global.fetch;
  }
});

test("a failed handoff shows in the handoff area", () => {
  const src = fs.readFileSync(path.join(__dirname, "..", "app.js"), "utf8");
  const part = src.slice(src.indexOf('getElementById("handoff-report")'));
  assert.ok(part.includes('showError("handoff-error", err)'));
  assert.equal(part.slice(0, part.indexOf("document.addEventListener")).includes('refused("admin-users"'), false);
});
