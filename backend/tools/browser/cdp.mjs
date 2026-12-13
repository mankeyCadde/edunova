// Minimal headless-Chromium driver over the DevTools protocol (no npm dependencies).
// Used for end-to-end checks and screenshot comparisons of the existing frontend.
import { spawn } from 'node:child_process';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export async function launch({ port = 9333, binary = process.env.CHROME_BIN || '/usr/bin/chromium' } = {}) {
  const profile = mkdtempSync(join(tmpdir(), 'edunova-chrome-'));
  const proc = spawn(binary, [
    '--headless=new', `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`,
    '--no-first-run', '--no-default-browser-check', '--disable-gpu', '--hide-scrollbars',
    '--force-device-scale-factor=1', '--disable-background-networking',
    // Optional extra flags, e.g. CHROME_EXTRA_FLAGS=--ignore-certificate-errors for a local test certificate.
    ...(process.env.CHROME_EXTRA_FLAGS || '').split(' ').filter(Boolean), 'about:blank',
  ], { stdio: 'ignore' });
  let version;
  for (let i = 0; i < 100 && !version; i++) {
    try { version = await (await fetch(`http://127.0.0.1:${port}/json/version`)).json(); } catch { await sleep(100); }
  }
  if (!version) throw new Error('Chromium did not start');
  const close = () => { proc.kill(); try { rmSync(profile, { recursive: true, force: true }); } catch {} };
  return { port, close, newPage: () => newPage(port) };
}

async function newPage(port) {
  const target = await (await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: 'PUT' })).json();
  const ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
  let id = 0;
  const pending = new Map();
  const listeners = [];
  const consoleErrors = [];
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.id && pending.has(msg.id)) {
      const { resolve, reject } = pending.get(msg.id);
      pending.delete(msg.id);
      msg.error ? reject(new Error(msg.error.message)) : resolve(msg.result);
    } else if (msg.method) {
      if (msg.method === 'Runtime.exceptionThrown') consoleErrors.push(msg.params.exceptionDetails.exception?.description || msg.params.exceptionDetails.text);
      if (msg.method === 'Runtime.consoleAPICalled' && msg.params.type === 'error') consoleErrors.push(msg.params.args.map((a) => a.value ?? a.description).join(' '));
      if (msg.method === 'Log.entryAdded' && msg.params.entry.level === 'error') consoleErrors.push(`${msg.params.entry.text} ${msg.params.entry.url || ''}`);
      listeners.forEach((fn) => fn(msg));
    }
  };
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    const mid = ++id; pending.set(mid, { resolve, reject }); ws.send(JSON.stringify({ id: mid, method, params }));
  });
  await send('Page.enable'); await send('Runtime.enable'); await send('Log.enable'); await send('Network.enable');

  const page = {
    send,
    consoleErrors,
    async viewport(width, height, mobile = false) {
      await send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile });
    },
    async eval(expression) {
      const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
      if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
      return r.result.value;
    },
    async waitFor(expression, timeout = 10000) {
      const end = Date.now() + timeout;
      while (Date.now() < end) {
        try { if (await page.eval(expression)) return true; } catch {}
        await sleep(100);
      }
      throw new Error(`Timed out waiting for: ${expression}`);
    },
    async goto(url, { settle = 700 } = {}) {
      const loaded = new Promise((res) => {
        const fn = (m) => { if (m.method === 'Page.loadEventFired') { listeners.splice(listeners.indexOf(fn), 1); res(); } };
        listeners.push(fn);
      });
      await send('Page.navigate', { url });
      await loaded;
      await page.settle(settle);
    },
    async settle(ms = 700) {
      // fonts loaded + JS-rendered content + reveal animations finished
      await page.eval('document.fonts ? document.fonts.ready.then(() => true) : true');
      await sleep(ms);
    },
    async url() { return page.eval('location.pathname + location.search'); },
    async screenshot(path) {
      // Freeze animations/transitions/caret so captures are deterministic.
      await page.eval(`(() => { const s = document.createElement('style'); s.id='__freeze';
        s.textContent='*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important}';
        document.head.appendChild(s); document.querySelectorAll('.reveal').forEach(e => e.classList.add('visible')); return true; })()`);
      await sleep(150);
      const { data } = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
      writeFileSync(path, Buffer.from(data, 'base64'));
    },
    async setFiles(selector, paths) {
      // Attach local files to an <input type="file"> exactly as a user's file picker would.
      const { root } = await send('DOM.getDocument', { depth: -1 });
      const { nodeId } = await send('DOM.querySelector', { nodeId: root.nodeId, selector });
      if (!nodeId) throw new Error(`No element for ${selector}`);
      await send('DOM.setFileInputFiles', { nodeId, files: paths });
    },
    async clearCookies() { await send('Network.clearBrowserCookies'); },
    async cookies() { return (await send('Network.getAllCookies')).cookies; },
    close() { ws.close(); },
  };
  return page;
}
