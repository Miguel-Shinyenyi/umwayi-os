// G-0311: a browser that is slow to start, exits at once or opens no DevTools port must not outlive launch(). On main the start
// timeout rejected and left Chrome running with its stderr pipe open, so `node --test` waited for it until the CI job hit its
// 15 minute limit. Fake browsers here are tiny shell scripts that write their own pid to a file, so the test can see whether the
// process is gone. The last test runs launch() in a separate node process and asserts that process exits by itself.
import test from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { chmodSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { launch } from '../tools/browser.mjs';

const WINDOWS = process.platform === 'win32';
const BROWSER_MJS = pathToFileURL(join(dirname(fileURLToPath(import.meta.url)), '..', 'tools', 'browser.mjs')).href;
const dirs = [];
test.after(() => { for (const d of dirs) rmSync(d, { recursive: true, force: true }); });

// A fake browser: `body` is shell; $PIDFILE gets the process id first. `exec` keeps the pid the same.
function fake(body) {
  const dir = mkdtempSync(join(tmpdir(), 'umwayi-fakebrowser-'));
  dirs.push(dir);
  const pidfile = join(dir, 'pid');
  const exe = join(dir, 'browser.sh');
  writeFileSync(exe, `#!/bin/sh\necho $$ > '${pidfile}'\n${body}\n`);
  chmodSync(exe, 0o755);
  return { exe, pid: () => Number(readFileSync(pidfile, 'utf8').trim()) };
}

const alive = (pid) => { try { process.kill(pid, 0); return true; } catch (e) { return e.code === 'EPERM'; } };
async function dead(pid, ms = 3000) {
  const end = Date.now() + ms;
  while (Date.now() < end) { if (!alive(pid)) return true; await new Promise((r) => setTimeout(r, 25)); }
  return !alive(pid);
}

test('a browser that never says it is listening: launch rejects in time and the browser is killed', { skip: WINDOWS }, async () => {
  const f = fake('exec sleep 600');
  const t0 = Date.now();
  await assert.rejects(() => launch(f.exe, { timeoutMs: 1500 }), /did not start in time/);
  assert.ok(Date.now() - t0 < 5000, 'launch rejected late');
  assert.equal(await dead(f.pid()), true, 'the browser is still running after launch rejected');
});

test('a browser that exits at once: launch rejects with its exit code', { skip: WINDOWS }, async () => {
  const f = fake('exit 3');
  await assert.rejects(() => launch(f.exe, { timeoutMs: 5000 }), /exited with 3/);
  assert.equal(await dead(f.pid()), true);
});

test('a browser that prints an endpoint nobody listens on: launch rejects and the browser is killed', { skip: WINDOWS }, async () => {
  const f = fake('echo "DevTools listening on ws://127.0.0.1:1/devtools/browser/x" >&2\nexec sleep 600');
  await assert.rejects(() => launch(f.exe, { timeoutMs: 5000 }), /DevTools connection/);
  assert.equal(await dead(f.pid()), true, 'the browser is still running after the connection failed');
});

test('a process that launches a stuck browser exits by itself (this is the hang that held the CI node job for 15 minutes)', { skip: WINDOWS }, async () => {
  const f = fake('exec sleep 600');
  const code = `import { launch } from ${JSON.stringify(BROWSER_MJS)};
    try { await launch(${JSON.stringify(f.exe)}, { timeoutMs: 1500 }); } catch (e) { console.log('rejected: ' + e.message); }`;
  const child = spawn(process.execPath, ['--input-type=module', '-e', code], { stdio: ['ignore', 'pipe', 'inherit'] });
  let out = '';
  child.stdout.on('data', (d) => { out += d; });
  const result = await new Promise((resolve) => {
    const timer = setTimeout(() => { child.kill('SIGKILL'); resolve('hung'); }, 15000);
    child.on('exit', (c) => { clearTimeout(timer); resolve(c); });
  });
  assert.equal(result, 0, `the launching process did not exit by itself (${result}); output: ${out}`);
  assert.match(out, /rejected: the browser did not start in time/);
  assert.equal(await dead(f.pid()), true);
});
