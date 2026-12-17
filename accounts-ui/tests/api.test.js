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
