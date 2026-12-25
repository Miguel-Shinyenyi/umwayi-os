"use strict";
/* Accounts pages. Plain JS, no build step, no outside library.
   Every render function returns an HTML string with each value passed
   through esc(). api() is the only place that calls the network. */

const GOOGLE_SCRIPT_URL = "https://accounts.google.com/gsi/client";
const POLL_MS = 5000;
const ADMIN_REFUSED = "This area is for the admin. Sign in with an admin account.";
const LOGIN_PAGE = "index.html";

function esc(value) {
  return String(value === null || value === undefined ? "" : value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

const BAD_REPLY = "The server sent a reply this page cannot read. Try again in a moment.";

function enc(part) {
  return encodeURIComponent(String(part));
}

async function api(method, path, body) {
  const options = {
    method: method,
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" }
  };
  if (body !== undefined) {
    options.body = JSON.stringify(body);
  }
  const res = await fetch(path, options);
  let data;
  try {
    data = await res.json();
  } catch (err) {
    const bad = new Error(BAD_REPLY);
    bad.status = res.status;
    throw bad;
  }
  if (data === null || typeof data !== "object") {
    const bad = new Error(BAD_REPLY);
    bad.status = res.status;
    throw bad;
  }
  if (!res.ok) {
    const err = new Error(typeof data.error === "string" ? data.error : ("Request failed: " + res.status));
    err.status = res.status;
    throw err;
  }
  return data;
}

function isUnauthorized(err) {
  return Boolean(err) && err.status === 401;
}

function goLogin() {
  if (typeof window !== "undefined" && window.location) {
    window.location.assign(LOGIN_PAGE);
  }
}

function pidOf() {
  if (typeof window === "undefined") {
    return "";
  }
  return new URLSearchParams(window.location.search).get("pid") || "";
}

function renderProjects(data) {
  const projects = (data && data.projects) || [];
  if (projects.length === 0) {
    return "<p>" + esc("No projects yet. Start one below.") + "</p>";
  }
  let out = "<ul>";
  for (const p of projects) {
    out += '<li><a href="' + esc("project.html?pid=" + p.id) + '">' + esc(p.name) + "</a>"
      + ' <span class="badge">' + esc(p.state || "draft") + "</span></li>";
  }
  return out + "</ul>";
}

function renderProject(data) {
  const project = (data && data.project) || {};
  const goal = (data && data.goal) || {};
  const version = goal.version === undefined || goal.version === null ? "0" : String(goal.version);
  return "<h2>" + esc(project.name || "Project") + "</h2>"
    + '<p class="muted">' + esc("State: " + (project.state || "draft")) + "</p>"
    + '<label for="goal-text">' + esc("Main goal") + "</label>"
    + '<textarea id="goal-text" name="goal">' + esc(goal.text || "") + "</textarea>"
    + "<p>" + esc("Version " + version) + "</p>";
}

// G-0682c: the panel's last message says a proposal waits for the user's agree. The button only sends the word agree.
const AGREE_MARK = "Type agree to save this goal.";

function agreePending(messages) {
  const list = messages || [];
  if (list.length === 0) {
    return null;
  }
  const last = list[list.length - 1];
  return last.role === "panel" && typeof last.text === "string" && last.text.includes(AGREE_MARK);
}

function showAgree(messages) {
  const button = document.getElementById("chat-agree");
  const pending = agreePending(messages);
  if (button && pending !== null) {
    button.hidden = !pending;
  }
}

function renderChat(messages) {
  const list = messages || [];
  if (list.length === 0) {
    return "<p>" + esc("No messages yet. Say hello to the panel.") + "</p>";
  }
  let out = "<ol>";
  for (const m of list) {
    out += '<li class="message"><p class="role">' + esc(m.role || "user") + " #" + esc(m.n) + "</p>"
      + "<p>" + esc(m.text) + "</p></li>";
  }
  return out + "</ol>";
}

function renderBoard(board) {
  const steps = (board && board.steps) || [];
  const tasks = (board && board.tasks) || [];
  if (steps.length === 0) {
    return "<p>" + esc("No steps yet.") + "</p>";
  }
  const counts = {};
  for (const t of tasks) {
    const key = t.step === undefined || t.step === null ? "none" : String(t.step);
    counts[key] = (counts[key] || 0) + 1;
  }
  let out = '<div class="board">';
  steps.forEach(function (name, index) {
    const inStep = tasks.filter(function (t) { return t.step === index; });
    out += '<section class="column"><h3>' + esc(name) + " (" + esc(String(counts[String(index)] || 0)) + ")</h3>";
    if (inStep.length === 0) {
      out += "<p>" + esc("Nothing here.") + "</p>";
    }
    for (const t of inStep) {
      out += '<article class="card"><h4>' + esc(t.title || (t.goal + " " + t.task)) + "</h4>"
        + '<p class="muted">' + esc(t.goal + " " + t.task + " " + t.state) + "</p>"
        + '<p><span class="badge">' + esc("PR " + (t.pr === undefined || t.pr === null ? "none" : t.pr)) + "</span>"
        + '<span class="badge">' + esc(t.story ? "story" : "no story") + "</span>"
        + '<span class="badge">' + esc(t.video ? "video" : "no video") + "</span></p></article>";
    }
    out += "</section>";
  });
  return out + "</div>";
}

function renderMindmap(map) {
  const modules = (map && map.modules) || [];
  if (modules.length === 0) {
    return "<p>" + esc("No modules yet.") + "</p>";
  }
  function renderNodes(nodes) {
    let html = "<ul>";
    for (const n of nodes || []) {
      html += "<li><details><summary>" + esc(n.label || n.id || "node")
        + ' <span class="badge">' + esc(n.state || "open") + "</span></summary>";
      html += "<p>" + esc("Checks: " + n.checks + " done: " + n.done) + "</p>";
      html += renderNodes(n.children);
      html += "</details></li>";
    }
    return html + "</ul>";
  }
  let out = '<ul class="tree">';
  for (const m of modules) {
    out += "<li><details open><summary>" + esc(m.title || m.id || "module")
      + ' <span class="badge">' + esc(m.state || "open") + "</span></summary>";
    out += renderNodes(m.nodes);
    out += "</details></li>";
  }
  return out + "</ul>";
}

function renderStories(stories) {
  const list = stories || [];
  if (list.length === 0) {
    return "<p>" + esc("No stories yet.") + "</p>";
  }
  let out = "<ul>";
  for (const s of list) {
    out += '<li class="story"><h3>' + esc(s.title || (s.goal + " " + s.task)) + "</h3>"
      + "<p>" + esc(s.first_line || "") + "</p>"
      + '<p><span class="badge">' + esc(s.video ? "video" : "no video") + "</span></p></li>";
  }
  return out + "</ul>";
}

function renderBible(bible) {
  const text = typeof bible === "string" ? bible : (bible && bible.bible) || "";
  if (!text) {
    return "<p>" + esc("No bible yet. Stories grow it.") + "</p>";
  }
  return '<pre class="bible">' + esc(text) + "</pre>";
}

function renderSwitches(switches) {
  const list = switches || [];
  if (list.length === 0) {
    return "<p>" + esc("No route switch is waiting for your answer.") + "</p>";
  }
  return "<ul>" + list.map(function (s) {
    const text = "Switch " + s.n + ", seat " + s.seat + ": " + s.from + " was replaced by " + (s.to || "no helper") +
      " (" + s.kind + " stop)";
    return "<li>" + esc(text) +
      ' <button type="button" data-switch="' + esc(s.n) + '" data-answer="agree">Agree</button>' +
      ' <button type="button" data-switch="' + esc(s.n) + '" data-answer="disagree">Disagree</button></li>';
  }).join("") + "</ul>";
}

function wireSwitches(boxId, errorId, listPath, answerPath, onShown) {
  const box = document.getElementById(boxId);
  if (!box) {
    return;
  }
  function load() {
    api("GET", listPath).then(function (data) {
      box.innerHTML = renderSwitches(data.switches);
      if (onShown) {
        onShown((data.switches || []).length);
      }
    }).catch(function (err) {
      if (isUnauthorized(err)) {
        goLogin();
        return;
      }
      showError(errorId, err);
    });
  }
  box.addEventListener("click", function (ev) {
    const target = ev.target;
    const word = target && target.getAttribute ? target.getAttribute("data-answer") : null;
    if (word !== "agree" && word !== "disagree") {
      return;
    }
    api("POST", answerPath(target.getAttribute("data-switch")), { answer: word }).then(load).catch(function (err) {
      showError(errorId, err);
    });
  });
  load();
}

function renderTools(tools) {
  const list = tools || [];
  if (list.length === 0) {
    return "<p>" + esc("No tools linked yet.") + "</p>";
  }
  let out = '<table><thead><tr><th scope="col">' + esc("Tool") + "</th>"
    + '<th scope="col">' + esc("Label") + "</th>"
    + '<th scope="col">' + esc("State") + "</th>"
    + '<th scope="col">' + esc("Account") + "</th></tr></thead><tbody>";
  for (const t of list) {
    out += "<tr><td>" + esc(t.tool) + "</td><td>" + esc(t.label) + "</td>"
      + "<td>" + esc(t.state) + "</td><td>" + esc(t.account || "") + "</td></tr>";
  }
  return out + "</tbody></table>";
}

function renderReports(reports) {
  const list = reports || [];
  if (list.length === 0) {
    return "<p>" + esc("No reports yet.") + "</p>";
  }
  let out = "<ul>";
  for (const r of list) {
    out += '<li class="report"><h3>' + esc("#" + r.n + " " + r.kind + " " + r.state) + "</h3>"
      + "<p>" + esc(r.text) + "</p></li>";
  }
  return out + "</ul>";
}

function renderAdminRefused() {
  return '<p class="error">' + esc(ADMIN_REFUSED) + "</p>";
}

function renderAdminUsers(users) {
  const list = users || [];
  if (list.length === 0) {
    return "<p>" + esc("No users yet.") + "</p>";
  }
  let out = '<table><thead><tr><th scope="col">' + esc("Name") + "</th>"
    + '<th scope="col">' + esc("Role") + "</th>"
    + '<th scope="col">' + esc("Projects") + "</th></tr></thead><tbody>";
  for (const u of list) {
    out += "<tr><td>" + esc(u.display_name) + "</td><td>" + esc(u.role) + "</td>"
      + "<td>" + esc(u.projects) + "</td></tr>";
  }
  return out + "</tbody></table>";
}

function renderAdminProjects(projects) {
  const list = projects || [];
  if (list.length === 0) {
    return "<p>" + esc("No projects yet.") + "</p>";
  }
  let out = '<table><thead><tr><th scope="col">' + esc("Project") + "</th>"
    + '<th scope="col">' + esc("State") + "</th></tr></thead><tbody>";
  for (const p of list) {
    out += "<tr><td>" + esc(p.name || p.pid) + "</td><td>" + esc(p.state) + "</td></tr>";
  }
  return out + "</tbody></table>";
}

function renderAdminReports(reports) {
  const list = reports || [];
  if (list.length === 0) {
    return "<p>" + esc("No reports yet.") + "</p>";
  }
  let out = '<table><thead><tr><th scope="col">' + esc("Report") + "</th>"
    + '<th scope="col">' + esc("State") + "</th></tr></thead><tbody>";
  for (const r of list) {
    out += "<tr><td>" + esc("#" + r.n + " " + r.kind + " " + r.text) + "</td>"
      + "<td>" + esc(r.state) + "</td></tr>";
  }
  return out + "</tbody></table>";
}

function clientIdOf(doc) {
  const root = doc || (typeof document !== "undefined" ? document : null);
  if (!root || !root.querySelector) {
    return "";
  }
  const meta = root.querySelector('meta[name="client-id"]');
  return meta ? meta.getAttribute("content") || "" : "";
}

function onPage(name, fn) {
  if (typeof document === "undefined") {
    return;
  }
  if (document.body && document.body.dataset && document.body.dataset.page === name) {
    fn();
  }
}

function showError(id, err) {
  if (typeof document === "undefined") {
    return;
  }
  const el = document.getElementById(id);
  if (el) {
    el.textContent = err && err.message ? err.message : "Something went wrong.";
  }
}

let chatTimer = null;

function stopChatPoll() {
  if (chatTimer !== null) {
    clearInterval(chatTimer);
    chatTimer = null;
  }
}

function chatPollTick(pid, listId, errorId) {
  const list = document.getElementById(listId);
  const after = list ? list.dataset.after || "0" : "0";
  api("GET", `/api/projects/${enc(pid)}/chat?after=${after}`).then(function (data) {
    const box = document.getElementById(listId);
    if (box) {
      box.innerHTML = renderChat(data.messages);
      showAgree(data.messages);
      box.dataset.after = String(data.last_n || after);
    }
  }).catch(function (err) {
    if (isUnauthorized(err)) {
      goLogin();
      return;
    }
    showError(errorId, err);
  });
}

let pollArgs = null;
let visibilityBound = false;

function startChatPoll(pid, listId, errorId) {
  stopChatPoll();
  pollArgs = { pid: pid, listId: listId, errorId: errorId };
  chatTimer = setInterval(function () {
    chatPollTick(pid, listId, errorId);
  }, POLL_MS);
  if (!visibilityBound && typeof document !== "undefined" && document.addEventListener) {
    visibilityBound = true;  // one listener for the page, however often the poll restarts
    document.addEventListener("visibilitychange", function () {
      if (document.hidden) {
        stopChatPoll();
      } else if (pollArgs !== null) {
        startChatPoll(pollArgs.pid, pollArgs.listId, pollArgs.errorId);
      }
    });
  }
}

function initIndex() {
  onPage("index", function () {
    const script = document.createElement("script");
    script.src = GOOGLE_SCRIPT_URL;
    script.async = true;
    document.head.appendChild(script);
    const form = document.getElementById("signin-form");
    if (form) {
      form.addEventListener("submit", function (ev) {
        ev.preventDefault();
        const field = document.getElementById("id-token");
        const idToken = field ? field.value : "";
        api("POST", "/api/signin", { id_token: idToken }).then(function () {
          window.location.assign("projects.html");
        }).catch(function (err) {
          showError("signin-error", err);
        });
      });
    }
  });
}

function initProjects() {
  onPage("projects", function () {
    api("GET", "/api/projects").then(function (data) {
      document.getElementById("project-list").innerHTML = renderProjects(data);
    }).catch(function (err) {
      if (isUnauthorized(err)) {
        goLogin();
        return;
      }
      showError("projects-error", err);
    });
    const form = document.getElementById("new-project");
    if (form) {
      form.addEventListener("submit", function (ev) {
        ev.preventDefault();
        const name = document.getElementById("project-name").value;
        const modules = document.getElementById("project-modules").value.split("\n")
          .map(function (s) { return s.trim(); })
          .filter(function (s) { return s.length > 0; })
          .map(function (s, i) { return { id: "m" + (i + 1), title: s, goal: s }; });
        api("POST", "/api/projects", { name: name }).then(function (created) {
          const pid = created.project.id;
          if (modules.length > 0) {
            return api("PUT", `/api/projects/${enc(pid)}/modules`, { modules: modules });
          }
          return created;
        }).then(function () {
          window.location.assign("projects.html");
        }).catch(function (err) {
          if (isUnauthorized(err)) {
            goLogin();
            return;
          }
          showError("projects-error", err);
        });
      });
    }
  });
}

function initProject() {
  onPage("project", function () {
    const pid = pidOf();
    api("GET", `/api/projects/${enc(pid)}`).then(function (data) {
      return api("GET", `/api/projects/${enc(pid)}/goal`).then(function (goal) {
        return { project: data.project, goal: goal.goal };
      });
    }).then(function (both) {
      document.getElementById("project-head").innerHTML = renderProject(both);
      const save = document.getElementById("goal-save");
      if (save) {
        save.addEventListener("click", function () {
          const text = document.getElementById("goal-text").value;
          api("PUT", `/api/projects/${enc(pid)}/goal`, { text: text }).then(function (saved) {
            document.getElementById("goal-saved").textContent = "Saved version " + saved.version + ".";
          }).catch(function (err) {
            if (isUnauthorized(err)) {
              goLogin();
              return;
            }
            showError("project-error", err);
          });
        });
      }
    }).catch(function (err) {
      if (isUnauthorized(err)) {
        goLogin();
        return;
      }
      showError("project-error", err);
    });
    const send = document.getElementById("chat-send");
    if (send) {
      send.addEventListener("submit", function (ev) {
        ev.preventDefault();
        const text = document.getElementById("chat-text").value;
        api("POST", `/api/projects/${enc(pid)}/chat`, { text: text }).then(function (data) {
          document.getElementById("chat-list").innerHTML = renderChat(data.messages);
          showAgree(data.messages);
          document.getElementById("chat-text").value = "";
        }).catch(function (err) {
          if (isUnauthorized(err)) {
            goLogin();
            return;
          }
          showError("project-error", err);
        });
      });
    }
    const agree = document.getElementById("chat-agree");
    if (agree) {
      agree.addEventListener("click", function () {
        api("POST", `/api/projects/${enc(pid)}/chat`, { text: "agree" }).then(function (data) {
          document.getElementById("chat-list").innerHTML = renderChat(data.messages);
          showAgree(data.messages);
        }).catch(function (err) {
          if (isUnauthorized(err)) {
            goLogin();
            return;
          }
          showError("project-error", err);
        });
      });
    }
    startChatPoll(pid, "chat-list", "project-error");
    wireSwitches("switches-box", "project-error", `/api/projects/${enc(pid)}/switches`, function (n) {
      return `/api/projects/${enc(pid)}/switches/${enc(n)}/answer`;
    }, function (count) {
      document.getElementById("switches").hidden = count === 0;
    });
    const tabs = document.querySelectorAll("[data-tab]");
    tabs.forEach(function (tab) {
      tab.addEventListener("click", function () {
        const name = tab.getAttribute("data-tab");
        document.querySelectorAll("[data-panel]").forEach(function (panel) {
          panel.hidden = panel.getAttribute("data-panel") !== name;
        });
        if (name === "board") {
          api("GET", `/api/projects/${enc(pid)}/board`).then(function (data) {
            document.getElementById("board-box").innerHTML = renderBoard(data);
          }).catch(function (err) {
            showError("project-error", err);
          });
        }
        if (name === "map") {
          api("GET", `/api/projects/${enc(pid)}/mindmap`).then(function (data) {
            document.getElementById("map-box").innerHTML = renderMindmap(data);
          }).catch(function (err) {
            showError("project-error", err);
          });
        }
        if (name === "stories") {
          api("GET", `/api/projects/${enc(pid)}/stories`).then(function (data) {
            document.getElementById("stories-box").innerHTML = renderStories(data.stories);
          }).catch(function (err) {
            showError("project-error", err);
          });
        }
        if (name === "bible") {
          api("GET", `/api/projects/${enc(pid)}/bible`).then(function (data) {
            document.getElementById("bible-box").innerHTML = renderBible(data);
          }).catch(function (err) {
            showError("project-error", err);
          });
        }
      });
    });
  });
}

function initTools() {
  onPage("tools", function () {
    function reload() {
      api("GET", "/api/tools").then(function (data) {
        document.getElementById("tools-list").innerHTML = renderTools(data.tools);
      }).catch(function (err) {
        if (isUnauthorized(err)) {
          goLogin();
          return;
        }
        showError("tools-error", err);
      });
    }
    reload();
    const form = document.getElementById("link-tool");
    if (form) {
      form.addEventListener("submit", function (ev) {
        ev.preventDefault();
        const payload = {
          tool: document.getElementById("tool-name").value,
          label: document.getElementById("tool-label").value,
          secret_ref: document.getElementById("tool-secret").value,
          name: document.getElementById("tool-other").value
        };
        api("POST", "/api/tools", payload).then(reload).catch(function (err) {
          if (isUnauthorized(err)) {
            goLogin();
            return;
          }
          showError("tools-error", err);
        });
      });
    }
    const verify = document.getElementById("verify-tool");
    if (verify) {
      verify.addEventListener("submit", function (ev) {
        ev.preventDefault();
        const payload = {
          tool: document.getElementById("verify-name").value,
          label: document.getElementById("verify-label").value
        };
        api("POST", "/api/tools/verify", payload).then(reload).catch(function (err) {
          if (isUnauthorized(err)) {
            goLogin();
            return;
          }
          showError("tools-error", err);
        });
      });
    }
    const unlink = document.getElementById("unlink-tool");
    if (unlink) {
      unlink.addEventListener("submit", function (ev) {
        ev.preventDefault();
        const payload = {
          tool: document.getElementById("unlink-name").value,
          label: document.getElementById("unlink-label").value
        };
        api("DELETE", "/api/tools", payload).then(reload).catch(function (err) {
          if (isUnauthorized(err)) {
            goLogin();
            return;
          }
          showError("tools-error", err);
        });
      });
    }
  });
}

function initReport() {
  onPage("report", function () {
    const form = document.getElementById("new-report");
    if (form) {
      form.addEventListener("submit", function (ev) {
        ev.preventDefault();
        const payload = {
          kind: document.getElementById("report-kind").value,
          text: document.getElementById("report-text").value,
          project: document.getElementById("report-project").value || undefined
        };
        api("POST", "/api/reports", payload).then(function (data) {
          document.getElementById("report-done").textContent = "Saved report #" + data.report.n + ".";
        }).catch(function (err) {
          if (isUnauthorized(err)) {
            goLogin();
            return;
          }
          showError("report-error", err);
        });
      });
    }
    api("GET", "/api/reports").then(function (data) {
      document.getElementById("report-list").innerHTML = renderReports(data.reports);
    }).catch(function (err) {
      if (isUnauthorized(err)) {
        goLogin();
        return;
      }
      showError("report-error", err);
    });
  });
}

function initAdmin() {
  onPage("admin", function () {
    function refused(box, err) {
      if (err && err.status === 403) {
        document.getElementById(box).innerHTML = renderAdminRefused();
        return;
      }
      if (isUnauthorized(err)) {
        goLogin();
        return;
      }
      showError(box, err);
    }
    api("GET", "/api/admin/users").then(function (data) {
      document.getElementById("admin-users").innerHTML = renderAdminUsers(data.users);
    }).catch(function (err) {
      refused("admin-users", err);
    });
    api("GET", "/api/admin/projects").then(function (data) {
      document.getElementById("admin-projects").innerHTML = renderAdminProjects(data.projects);
    }).catch(function (err) {
      refused("admin-projects", err);
    });
    api("GET", "/api/admin/reports").then(function (data) {
      document.getElementById("admin-reports").innerHTML = renderAdminReports(data.reports);
    }).catch(function (err) {
      refused("admin-reports", err);
    });
    wireSwitches("admin-switches", "admin-switches-error", "/api/admin/switches", function (n) {
      return `/api/admin/switches/${enc(n)}/answer`;
    });
    const handoff = document.getElementById("handoff-report");
    if (handoff) {
      handoff.addEventListener("submit", function (ev) {
        ev.preventDefault();
        const n = document.getElementById("handoff-n").value;
        const uid = document.getElementById("handoff-uid").value;
        document.getElementById("handoff-error").textContent = "";
        api("POST", `/api/admin/reports/${enc(n)}/handoff`, { uid: uid }).then(function () {
          document.getElementById("admin-done").textContent = "Handed off report #" + n + ".";
        }).catch(function (err) {
          document.getElementById("admin-done").textContent = "";
          if (isUnauthorized(err)) {
            goLogin();
            return;
          }
          showError("handoff-error", err);  // the failure shows in the handoff area, not in the users box
        });
      });
    }
  });
}

function renderSelfStrip(self) {
  if (!self) {
    return "<p>" + esc("No state yet.") + "</p>";
  }
  const driver = self.driver || "unknown";
  let out = '<p><span class="badge">' + esc("driver " + driver) + "</span>";
  if (self.running === false) {
    out += '<span class="badge">' + esc(self.message || "The self build is not running.") + "</span>";
  }
  if (self.age_s !== null && self.age_s !== undefined) {
    out += '<span class="badge">' + esc("state " + self.age_s + " s old") + "</span>";
  }
  if (self.calls_today !== null && self.calls_today !== undefined) {
    out += '<span class="badge">' + esc("calls today " + self.calls_today + " of " + (self.calls_limit === null || self.calls_limit === undefined ? "?" : self.calls_limit)) + "</span>";
  }
  out += "</p>";
  const prs = self.prs;
  if (Array.isArray(prs)) {
    out += prs.length === 0 ? "<p>" + esc("No pull requests.") + "</p>" : "<ul>";
    for (const pr of prs) {
      out += "<li>" + esc("PR " + pr.n + " " + (pr.state || "") + ": " + (pr.title || "")) + "</li>";
    }
    out += prs.length === 0 ? "" : "</ul>";
  } else if (typeof prs === "string" && prs) {
    out += '<p class="muted">' + esc("Pull requests: " + prs) + "</p>";
  }
  for (const line of self.budget_lines || []) {
    out += '<p class="muted">' + esc(line) + "</p>";
  }
  if (self.goal) {
    out += '<details><summary>' + esc("Main goal") + "</summary><pre>" + esc(self.goal) + "</pre></details>";
  }
  return out;
}

function renderSelfQueue(queue) {
  const rows = queue || [];
  if (rows.length === 0) {
    return "<p>" + esc("The queue is empty.") + "</p>";
  }
  let out = "<ul>";
  for (const row of rows) {
    out += '<li><span class="badge">' + esc(row.id) + '</span><span class="badge">' + esc(row.kind) + '</span><span class="badge">'
      + esc(row.status) + "</span> " + esc(row.title);
    if (row.recommendation) {
      out += '<p class="muted">' + esc(row.recommendation) + "</p>";
    }
    if (row.answer) {
      out += '<p class="muted">' + esc("Answer: " + row.answer) + "</p>";
    }
    out += "</li>";
  }
  return out + "</ul>";
}

let selfTimer = null;
let selfVisibilityBound = false;

function selfRefused(err) {
  if (isUnauthorized(err)) {
    goLogin();
    return;
  }
  if (err && (err.status === 403)) {
    showError("self-error", { message: ADMIN_REFUSED });
    return;
  }
  showError("self-error", err);
}

function selfTick() {
  api("GET", "/api/self/state").then(function (data) {
    document.getElementById("self-error").textContent = "";
    document.getElementById("self-strip").innerHTML = renderSelfStrip(data.self);
    document.getElementById("self-queue").innerHTML = renderSelfQueue(data.self.queue);
    document.getElementById("self-chat").innerHTML = renderChat(data.self.chat);
  }).catch(selfRefused);
  api("GET", "/api/self/board").then(function (data) {
    document.getElementById("self-board").innerHTML = renderBoard(data);
  }).catch(function (err) { if (err && err.status !== 404 && err.status !== 503) { selfRefused(err); } });
  api("GET", "/api/self/mindmap").then(function (data) {
    document.getElementById("self-tree").innerHTML = renderMindmap(data);
  }).catch(function (err) { if (err && err.status !== 404 && err.status !== 503) { selfRefused(err); } });
}

function stopSelfPoll() {
  if (selfTimer !== null) {
    clearInterval(selfTimer);
    selfTimer = null;
  }
}

function startSelfPoll() {
  stopSelfPoll();
  selfTick();
  selfTimer = setInterval(selfTick, POLL_MS);
  if (!selfVisibilityBound && typeof document !== "undefined" && document.addEventListener) {
    selfVisibilityBound = true;  // one listener however often the poll restarts
    document.addEventListener("visibilitychange", function () {
      if (document.hidden) {
        stopSelfPoll();
      } else {
        startSelfPoll();
      }
    });
  }
}

function initSelf() {
  onPage("self", function () {
    startSelfPoll();
    const queueForm = document.getElementById("self-queue-form");
    if (queueForm) {
      queueForm.addEventListener("submit", function (ev) {
        ev.preventDefault();
        const input = document.getElementById("self-queue-title");
        document.getElementById("self-queue-error").textContent = "";
        document.getElementById("self-queue-done").textContent = "";
        api("POST", "/api/self/queue", { title: input.value }).then(function (data) {
          input.value = "";
          document.getElementById("self-queue-done").textContent = "Task sent: " + data.task.result + ".";
          selfTick();
        }).catch(function (err) {
          if (isUnauthorized(err)) {
            goLogin();
            return;
          }
          showError("self-queue-error", err);
        });
      });
    }
    const chatForm = document.getElementById("self-chat-form");
    if (chatForm) {
      chatForm.addEventListener("submit", function (ev) {
        ev.preventDefault();
        const box = document.getElementById("self-chat-text");
        document.getElementById("self-chat-error").textContent = "";
        api("POST", "/api/self/chat", { text: box.value }).then(function () {
          box.value = "";
          selfTick();
        }).catch(function (err) {
          if (isUnauthorized(err)) {
            goLogin();
            return;
          }
          showError("self-chat-error", err);
        });
      });
    }
  });
}

if (typeof document !== "undefined" && document.addEventListener) {
  document.addEventListener("DOMContentLoaded", function () {
    initIndex();
    initProjects();
    initProject();
    initTools();
    initReport();
    initAdmin();
    initSelf();
  });
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = {
    esc: esc,
    api: api,
    renderProjects: renderProjects,
    renderProject: renderProject,
    renderChat: renderChat,
    agreePending: agreePending,
    renderBoard: renderBoard,
    renderMindmap: renderMindmap,
    renderStories: renderStories,
    renderBible: renderBible,
    renderSwitches: renderSwitches,
    renderTools: renderTools,
    renderReports: renderReports,
    renderAdminRefused: renderAdminRefused,
    renderAdminUsers: renderAdminUsers,
    renderAdminProjects: renderAdminProjects,
    renderAdminReports: renderAdminReports,
    renderSelfStrip: renderSelfStrip,
    renderSelfQueue: renderSelfQueue,
    clientIdOf: clientIdOf,
    isUnauthorized: isUnauthorized,
    POLL_MS: POLL_MS,
    GOOGLE_SCRIPT_URL: GOOGLE_SCRIPT_URL,
    ADMIN_REFUSED: ADMIN_REFUSED,
    BAD_REPLY: BAD_REPLY,
    enc: enc,
    startChatPoll: startChatPoll,
    stopChatPoll: stopChatPoll
  };
}
