// umwayi gate for OpenCode 2.x (task 10.45, requirement 10.R13.7). Plain JavaScript, Node built-ins only, no package.
// It is the first gate: every tool call is sent to the layer 9 generic adapter (the hook) before it runs, and any
// doubt throws, which stops the call. It prints nothing: stdout of `opencode acp` is the ACP channel.
import { spawnSync } from "node:child_process"
import { closeSync, constants, openSync, writeSync } from "node:fs"
import { isAbsolute } from "node:path"

const TIMEOUT_MS = 10000
const MAX_OUTPUT = 64 * 1024
// The tools seen asking permission on OpenCode 2.2.7 (10.42). For any other tool, Ask me first throws: nothing would
// ask the owner afterwards. Code Mode (`execute` and the `opencode_*` tools inside it) is not on the list.
const ASKED = new Set(["read", "glob", "grep", "write", "edit", "shell", "webfetch", "question", "subagent"])
const TOKEN = /^[A-Za-z0-9_-]{16,128}$/
const DENIED = "umwayi: this tool call was not allowed by the rules. Allowed next: do not do this; ask the owner to do it, or to change the rule."
const MAX_REASON = 600
const BAD_OPTIONS = "umwayi: the gate options are missing or wrong"

const text = (v) => typeof v === "string" && v.length > 0 && !v.includes("\0")

// Only umwayi writes the options: the hook argument list, the canary file and the canary token.
function readOptions(o) {
  const ok = o !== null && typeof o === "object" && Array.isArray(o.hook) && o.hook.length > 0 && o.hook.every(text) &&
    isAbsolute(o.hook[0]) && text(o.canary) && isAbsolute(o.canary) && typeof o.token === "string" && TOKEN.test(o.token)
  if (!ok) throw new Error(BAD_OPTIONS)
  return { hook: [...o.hook], canary: o.canary, token: o.token }
}

// G-0714b (Q-1623, Q-1492): the hook's own reason line goes to the model, so it sees the rule's `Allowed next` (E37-06). Only when the hook's
// exit code and its decision agree (2 and deny, 3 and ask) and the reason is one printable line of at most MAX_REASON characters; any other
// doubt (a timeout, a signal, garbage, a mismatch) keeps the fixed DENIED. The hook writes a reason that never holds the tool input.
function reasonOf(r, decision) {
  try {
    const reason = JSON.parse(r.stdout).reason
    const agreed = (r.status === 2 && decision === "deny") || (r.status === 3 && decision === "ask")
    const ok = typeof reason === "string" && reason.length > 0 && reason.length <= MAX_REASON && /^[\x20-\x7e]+$/.test(reason)
    return agreed && ok ? reason : undefined
  } catch {
    return undefined
  }
}

function deniedText(reason) {
  return typeof reason === "string" ? reason : DENIED
}

// {answer, reason}: "allow", "ask" or "deny". The hook's exit code (0 allow, 3 ask) and the decision in its one JSON line must agree;
// anything else is a deny: another code, a signal, a timeout, a start error, output that is not that line.
function ask(hook, tool, input, dir) {
  try {
    if (input !== undefined && input !== null && (typeof input !== "object" || Array.isArray(input))) return { answer: "deny" }
    const r = spawnSync(hook[0], hook.slice(1), {
      input: JSON.stringify(dir === undefined ? { tool_name: tool, tool_input: input ?? {} } : { tool_name: tool, tool_input: input ?? {}, cwd: dir }),
      ...(dir === undefined ? {} : { cwd: dir }), encoding: "utf8", shell: false,
      timeout: TIMEOUT_MS, killSignal: "SIGKILL", maxBuffer: MAX_OUTPUT, stdio: ["pipe", "pipe", "ignore"],
    })
    if (r.error || r.signal || typeof r.stdout !== "string") return { answer: "deny" }
    const decision = JSON.parse(r.stdout).decision
    if (r.status === 0 && decision === "allow") return { answer: "allow" }
    const reason = reasonOf(r, decision)
    return r.status === 3 && decision === "ask" ? { answer: "ask", reason } : { answer: "deny", reason }
  } catch {
    return { answer: "deny" }
  }
}

// G-0627: the folder the session runs in. On OpenCode 2.3.0 it is ctx.location.directory (seen: the same as process.cwd()
// of `opencode run` in that folder; the 1.x field names directory and worktree are not there; worktree is a service).
// A relative path of a tool call ("hello.txt") is made absolute against it by the hook. Not an absolute string: no cwd.
function sessionDir(ctx) {
  try {
    const d = ctx.location?.directory
    return text(d) && isAbsolute(d) ? d : undefined
  } catch {
    return undefined
  }
}

// The canary: the token, in a new file that only the owner can read. An existing file or link is never overwritten
// or followed, and a failure is not reported: no canary means umwayi refuses the chat.
function writeCanary(path, token) {
  let fd
  try {
    fd = openSync(path, constants.O_WRONLY | constants.O_CREAT | constants.O_EXCL, 0o600)
    writeSync(fd, token)
  } finally {
    if (fd !== undefined) closeSync(fd)
  }
}

export default {
  id: "umwayi.gate",
  async setup(ctx) {
    const { hook, canary, token } = readOptions(ctx.options)
    const dir = sessionDir(ctx)
    await ctx.tool.hook("execute.before", (event) => {
      const tool = event?.tool
      if (typeof tool !== "string" || tool.length === 0) throw new Error(DENIED)
      const got = ask(hook, tool, event.input, dir)
      if (got.answer === "allow" || (got.answer === "ask" && ASKED.has(tool))) return
      throw new Error(deniedText(got.reason))
    })
    // A permission request must reach umwayi even if the ask rule of the inline config is lost: allow becomes ask.
    await ctx.permission.hook("evaluate", (event) => {
      if (event && event.effect !== "ask" && event.effect !== "deny") event.effect = "ask"
    })
    const stop = new AbortController()
    void (async () => {
      try {
        for await (const _ of ctx.event.subscribe({ types: ["session.created"], signal: stop.signal })) {
          writeCanary(canary, token)
          break
        }
      } catch {
        // no canary: umwayi refuses the chat
      }
    })()
    return () => stop.abort()
  },
}
