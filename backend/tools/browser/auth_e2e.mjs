// End-to-end test of the Phase 2 auth flows through the REAL frontend pages in headless Chromium.
// Usage: node auth_e2e.mjs <baseUrl> <runserverLogFile>
// The server must use the console email backend; reset codes are read from its log.
import { readFileSync } from 'node:fs';
import { launch } from './cdp.mjs';

const [base, serverLog] = process.argv.slice(2);
const stamp = Date.now().toString(36);
const STUDENT = { first: 'Fartun', last: 'Mohamud', email: `e2e.student.${stamp}@example.com`, pw: 'E2e-Str0ng-Pass!' };
const TEACHER = { first: 'Hodan', last: 'Ali', email: `e2e.teacher.${stamp}@example.com`, pw: 'E2e-Str0ng-Pass!' };
const NEW_PW = 'E2e-N3w-Secret-Pass!';
const results = [];
const check = (name, ok, info = '') => { results.push({ name, ok: !!ok, info }); };

const browser = await launch({ port: 9334 });
const page = await browser.newPage();
await page.viewport(1366, 900);

const fill = (sel, value) => page.eval(`(() => { const el = document.querySelector(${JSON.stringify(sel)});
  el.value = ${JSON.stringify(value)}; el.dispatchEvent(new Event('input', {bubbles: true}));
  el.dispatchEvent(new Event('change', {bubbles: true})); return true; })()`);
const click = (sel) => page.eval(`(document.querySelector(${JSON.stringify(sel)}).click(), true)`);
const toast = () => page.eval(`document.getElementById('toastWrap')?.innerText || ''`);
const path = () => page.eval('location.pathname');
const session = () => page.eval(`fetch('/api/v1/auth/session/', {credentials: 'same-origin'}).then(r => r.json())`);
const waitPath = (p, t = 15000) => page.waitFor(`location.pathname === ${JSON.stringify(p)}`, t);
const lastCode = () => [...readFileSync(serverLog, 'utf8').matchAll(/code is: (\d{6})/g)].pop()?.[1];
// U127: confirmation links from the console email backend (the token stays URL-encoded, as in the email).
const lastLink = () => [...readFileSync(serverLog, 'utf8').matchAll(/verify-email\.html\?token=(\S+)/g)].pop()?.[1];

async function loginViaForm(email, pw, query = '') {
  await page.goto(`${base}/login.html${query}`);
  await fill('#email', email);
  await fill('#password', pw);
  await click('#loginForm [type=submit]');
}

async function logoutViaSidebar() {
  await page.waitFor(`document.querySelector('#sidebar [data-logout]')`);
  // Bootstrap ignores hide() while the dialog is still fading in, so wait until it is fully
  // shown (shown.bs.modal), exactly as a person would before clicking.
  await page.eval(`(window.__modalShown = false, document.addEventListener('shown.bs.modal', () => { window.__modalShown = true; }, { once: true }), true)`);
  await click('#sidebar [data-logout]');
  await page.waitFor(`window.__modalShown === true`);
  await click('.modal.show [data-confirm]');
  await waitPath('/login.html');
}

try {
  // 1. Guard: anonymous visitor -> login with next
  await page.goto(`${base}/student/dashboard.html`);
  check('anonymous dashboard visit redirects to login with next',
    (await page.url()) === '/login.html?next=/student/dashboard.html', await page.url());

  // 1b. Login page (U129): Student / Teacher only, no Admin choice; the choice only steers "Sign up"
  await page.goto(`${base}/login.html`, { settle: 800 });
  const roles = await page.eval(`[...document.querySelectorAll('#loginForm input[name=role]')].map(i => i.value).join(',')`);
  check('login page offers Student and Teacher only (no Admin)', roles === 'student,instructor'
    && !(await page.eval(`!!document.getElementById('r-admin')`)) && (await page.eval(`document.querySelector('label[for=r-instructor]').innerText.trim()`)) === 'Teacher', roles);
  await click('#r-instructor');
  check('no unconnected Google/Microsoft buttons; password needs 8 characters (U135)',
    !(await page.eval(`!!document.querySelector('[data-social]')`)) && (await page.eval(`document.getElementById('password').minLength`)) === 8);
  check('choosing Teacher points "Sign up" at the instructor form', (await page.eval(`document.getElementById('signupLink').getAttribute('href')`)) === 'register.html?role=instructor');
  const dj = await fetch(`${base}/django-admin/login/`, { redirect: 'manual' });
  check('Django admin login sends visitors to the LMS sign-in (U130)', dj.status === 302 && (dj.headers.get('location') || '') === '/login.html?next=/django-admin/', `${dj.status} ${dj.headers.get('location')}`);

  // 2. Register a student through register.html: confirm the email first (U127), then sign in
  await page.goto(`${base}/register.html`);
  await fill('#firstName', STUDENT.first); await fill('#lastName', STUDENT.last);
  await fill('#regEmail', STUDENT.email.toUpperCase()); await fill('#phone', '+252 61 234 5678');
  await fill('#regPassword', STUDENT.pw); await fill('#regConfirm', STUDENT.pw);
  await page.eval(`document.getElementById('terms').checked = true`);
  await click('#registerForm [type=submit]');
  await page.waitFor(`(document.getElementById('toastWrap')?.innerText || '').includes('confirmation link')`);
  await waitPath('/login.html');
  check('student registration asks to confirm the email and goes to login', true);
  const firstLink = lastLink();
  check('a confirmation link was emailed', !!firstLink);
  await loginViaForm(STUDENT.email, STUDENT.pw);
  await page.waitFor(`(document.getElementById('toastWrap')?.innerText || '').includes('confirm your email')`);
  check('unconfirmed student cannot sign in', (await path()) === '/login.html' && !(await session()).authenticated);
  // "Didn't receive your confirmation email?" -> the resend form (same answer for any address)
  await page.goto(`${base}/login.html`, { settle: 600 });
  await click('a[href="verify-email.html"]');
  await page.waitFor(`location.pathname === '/verify-email.html' && !document.getElementById('confirmResend').classList.contains('d-none')`);
  await fill('#resendEmail', 'nobody.at.all@example.com');
  await click('#resendForm [type=submit]');
  await page.waitFor(`!document.getElementById('resendDone').classList.contains('d-none')`);
  check('resend form answers without revealing whether the account exists', (await page.eval(`document.getElementById('resendDone').innerText`)).includes('If an account with this address'));
  // A tampered link: "can't be used" + the resend form
  await page.goto(`${base}/verify-email.html?token=${firstLink.slice(0, -3)}abc`);
  await page.waitFor(`!document.getElementById('confirmFailed').classList.contains('d-none')`);
  check('tampered link is refused and offers a new link', (await page.eval(`document.getElementById('confirmFailedText').innerText`)).includes('not valid')
    && !(await page.eval(`document.getElementById('confirmResend').classList.contains('d-none')`)));
  // The real link confirms; opening it again says it was already used
  await page.goto(`${base}/verify-email.html?token=${firstLink}`);
  await page.waitFor(`!document.getElementById('confirmDone').classList.contains('d-none')`);
  check('confirmation link confirms the email', (await page.eval(`document.getElementById('confirmDoneText').innerText`)).includes('confirmed'));
  check('the token leaves the address bar', (await page.url()) === '/verify-email.html', await page.url());
  await page.goto(`${base}/verify-email.html?token=${firstLink}`);
  await page.waitFor(`!document.getElementById('confirmDone').classList.contains('d-none')`);
  check('a used link says it was already used', (await page.eval(`document.querySelector('#confirmDone h1').innerText`)) === 'Link already used');
  await loginViaForm(STUDENT.email, STUDENT.pw);
  await waitPath('/student/dashboard.html');
  await page.settle(1200);
  const sidebarName = await page.eval(`document.querySelector('#sidebar .sidebar-footer .fw-semibold')?.innerText`);
  check('confirmed student signs in and lands on the student dashboard', true);
  check('sidebar shows the real signed-in user', sidebarName === 'Fartun Mohamud', sidebarName);
  check('"Switch demo role" hidden for real sessions', !(await page.eval(`document.body.innerHTML.includes('Switch demo role')`)));
  let s = await session();
  check('session API reports the new student', s.authenticated && s.user.email === STUDENT.email && s.user.role === 'student', JSON.stringify(s.user?.email));

  // 3. Cross-role guard: student opening an admin page goes back to own dashboard
  await page.goto(`${base}/admin/users.html`);
  check('student opening admin page is sent to own dashboard', (await path()) === '/student/dashboard.html', await path());

  // 4. Public navbar reflects the session
  await page.goto(`${base}/index.html`, { settle: 1200 });
  const nav = await page.eval(`document.querySelector('.site-nav').innerText`);
  check('public navbar shows Dashboard + Log out when signed in', nav.includes('Dashboard') && nav.includes('Log out') && !nav.includes('Get started'), nav.replace(/\s+/g, ' ').slice(-80));

  // 5. Logout through the sidebar confirm dialog
  await page.goto(`${base}/student/dashboard.html`, { settle: 1000 });
  await logoutViaSidebar();
  s = await session();
  check('logout ends the session', s.authenticated === false);
  await page.goto(`${base}/student/dashboard.html`);
  check('dashboard is guarded again after logout', (await path()) === '/login.html');

  // 6. Duplicate email (U127): the same answer as a new sign-up (no account discovery); the owner gets a notice
  await page.goto(`${base}/register.html`);
  await fill('#firstName', 'Dup'); await fill('#lastName', 'User'); await fill('#regEmail', STUDENT.email);
  await fill('#regPassword', 'Other-Str0ng-Pass!'); await fill('#regConfirm', 'Other-Str0ng-Pass!');
  await page.eval(`document.getElementById('terms').checked = true`);
  await click('#registerForm [type=submit]');
  await page.waitFor(`(document.getElementById('toastWrap')?.innerText || '').includes('confirmation link')`);
  await waitPath('/login.html');
  check('duplicate email gets the normal "confirm your email" answer', true);
  check('the existing owner is told by email', readFileSync(serverLog, 'utf8').includes('Someone tried to create an EduNova account'));

  // 7. Wrong password -> generic toast, stays on login page
  await loginViaForm(STUDENT.email, 'Wrong-Passw0rd!!');
  await page.waitFor(`(document.getElementById('toastWrap')?.innerText || '').includes('Invalid email or password')`);
  check('wrong password shows generic error and stays on login', (await path()) === '/login.html');

  // 8. Login with ?next= goes to the requested page of the same role
  await loginViaForm(STUDENT.email, STUDENT.pw, '?next=/student/profile.html');
  await waitPath('/student/profile.html');
  check('login honours a safe next page', true);
  await logoutViaSidebar();

  // 9. Login with a malicious next falls back to the dashboard
  await loginViaForm(STUDENT.email, STUDENT.pw, '?next=https://evil.example/');
  await waitPath('/student/dashboard.html');
  check('login ignores an external next URL', true);
  await logoutViaSidebar();

  // 10. Instructor registration -> pending, sent to login; login refused with explanation
  await page.goto(`${base}/register.html?role=instructor`);
  await fill('#firstName', TEACHER.first); await fill('#lastName', TEACHER.last); await fill('#regEmail', TEACHER.email);
  await fill('#regPassword', TEACHER.pw); await fill('#regConfirm', TEACHER.pw);
  await page.eval(`document.getElementById('terms').checked = true`);
  await click('#registerForm [type=submit]');
  await page.waitFor(`(document.getElementById('toastWrap')?.innerText || '').includes('application has been submitted')`);
  await waitPath('/login.html');
  check('instructor registration shows "application submitted" and goes to login', true);
  await loginViaForm(TEACHER.email, TEACHER.pw);
  await page.waitFor(`(document.getElementById('toastWrap')?.innerText || '').includes('awaiting approval')`);
  check('pending instructor login is refused with an approval message', (await path()) === '/login.html');

  // 11. Forgot -> email code -> reset -> login with the new password
  await page.goto(`${base}/forgot-password.html`);
  await fill('#fpEmail', STUDENT.email);
  await click('#forgotForm [type=submit]');
  await page.waitFor(`!document.getElementById('sentStep').classList.contains('d-none')`);
  check('forgot password shows the "code sent" step', (await page.eval(`document.getElementById('sentTo').innerText`)) === STUDENT.email);
  let code;
  for (let i = 0; i < 50 && !code; i++) { code = lastCode(); if (!code) await new Promise(r => setTimeout(r, 100)); }
  check('reset code email was sent (console backend)', /^\d{6}$/.test(code || ''), code);
  await click('#sentStep a.btn-primary');            // "Enter reset code" link on the page
  await waitPath('/reset-password.html');
  await page.settle(400);
  await page.eval(`(() => { const ins = [...document.querySelectorAll('#otp input')];
    ${JSON.stringify(code)}.split('').forEach((d, i) => { ins[i].value = d; }); return true; })()`);
  await fill('#newPassword', NEW_PW); await fill('#confirmPassword', NEW_PW);
  await click('#resetForm [type=submit]');
  await waitPath('/login.html');
  check('reset with the emailed code returns to login', true);
  await loginViaForm(STUDENT.email, STUDENT.pw);
  await page.waitFor(`(document.getElementById('toastWrap')?.innerText || '').includes('Invalid email or password')`);
  check('old password no longer works', (await path()) === '/login.html');
  await loginViaForm(STUDENT.email, NEW_PW);
  await waitPath('/student/dashboard.html');
  check('new password works', true);
  await logoutViaSidebar();

  // 12. Reusing the same code fails (single use)
  await page.goto(`${base}/reset-password.html?email=${encodeURIComponent(STUDENT.email)}`);
  await page.eval(`(() => { const ins = [...document.querySelectorAll('#otp input')];
    ${JSON.stringify(code)}.split('').forEach((d, i) => { ins[i].value = d; }); return true; })()`);
  await fill('#newPassword', 'Another-Str0ng-Pass!'); await fill('#confirmPassword', 'Another-Str0ng-Pass!');
  await click('#resetForm [type=submit]');
  await page.waitFor(`(document.getElementById('toastWrap')?.innerText || '').includes('invalid or has expired')`);
  check('a used reset code cannot be used again', (await path()) === '/reset-password.html');

  // 13. Lockout after 5 failures, even with the right password.
  // First wait out the per-IP login rate limit (10/min): this scenario already logged in many
  // times, and the test must prove the *account lockout*, not the IP rate limit.
  await new Promise(r => setTimeout(r, 61000));
  for (let i = 0; i < 5; i++) {
    await loginViaForm(STUDENT.email, `Wrong-Passw0rd-${i}!`);
    await page.waitFor(`(document.getElementById('toastWrap')?.innerText || '').length > 0`);
  }
  await loginViaForm(STUDENT.email, NEW_PW);
  await page.waitFor(`(document.getElementById('toastWrap')?.innerText || '').includes('Too many failed sign-in attempts')`);
  check('account locks after 5 failed logins (correct password refused)', (await path()) === '/login.html');

  const unexpected = page.consoleErrors.filter(e => !e.includes('favicon.ico') && !/status of (400|401|403|429)/.test(e));
  check('no unexpected console errors', unexpected.length === 0, unexpected.join(' | '));
} catch (err) {
  check('scenario completed without exceptions', false, err.message);
} finally {
  page.close();
  browser.close();
}
const failed = results.filter(r => !r.ok);
console.log(JSON.stringify({ passed: results.length - failed.length, failed: failed.length, results, users: [STUDENT.email, TEACHER.email] }, null, 1));
process.exit(failed.length ? 1 : 0);
