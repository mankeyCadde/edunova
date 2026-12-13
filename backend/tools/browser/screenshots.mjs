// Capture screenshots of frontend pages (desktop + phone) for design-preservation diffs.
// Usage: node screenshots.mjs <baseUrl> <outDir> [loginEmail loginPassword]
//   With credentials, it logs in through the real login page first (dashboard pages need a session).
import { mkdirSync } from 'node:fs';
import { launch } from './cdp.mjs';

const [base, outDir, email, password] = process.argv.slice(2);
mkdirSync(outDir, { recursive: true });

const PUBLIC = ['index.html', 'login.html', 'register.html', 'forgot-password.html', 'reset-password.html', 'courses.html', '404.html'];
const STUDENT = ['student/dashboard.html', 'student/profile.html'];
const VIEWPORTS = { desktop: [1366, 900, false], phone: [390, 844, true] };

const browser = await launch();
const page = await browser.newPage();
try {
  // Public pages are captured logged out.
  for (const [vp, [w, h, mobile]] of Object.entries(VIEWPORTS)) {
    await page.viewport(w, h, mobile);
    for (const p of PUBLIC) {
      await page.goto(`${base}/${p}`);
      await page.screenshot(`${outDir}/${vp}__${p.replace('/', '_')}.png`);
    }
  }
  if (email) {
    await page.goto(`${base}/login.html`);
    await page.eval(`document.getElementById('email').value=${JSON.stringify(email)};
      document.getElementById('password').value=${JSON.stringify(password)};
      document.querySelector('#loginForm [type=submit]').click(); true`);
    await page.waitFor(`location.pathname.startsWith('/student/')`, 15000);
  }
  for (const [vp, [w, h, mobile]] of Object.entries(VIEWPORTS)) {
    await page.viewport(w, h, mobile);
    for (const p of STUDENT) {
      await page.goto(`${base}/${p}`, { settle: 1200 });
      await page.screenshot(`${outDir}/${vp}__${p.replace('/', '_')}.png`);
    }
  }
  console.log(JSON.stringify({ ok: true, consoleErrors: page.consoleErrors }));
} finally {
  page.close();
  browser.close();
}
