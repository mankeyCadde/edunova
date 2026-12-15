// Phase 5 browser test: home, catalog and course details connected to the API, in headless Chromium.
// Usage: node public_pages_e2e.mjs <baseUrl> <studentEmail> <studentPassword> <xssCourseId> <draftCourseId>
// Run against a THROWAWAY copy of the demo database (see BACKEND_PROGRESS.md §10).
import { launch } from './cdp.mjs';

const [base, studentEmail, studentPassword, xssId, draftId] = process.argv.slice(2);
const results = [];
const check = (name, ok, info = '') => results.push({ name, ok: !!ok, info: String(info).slice(0, 300) });
const api = async (path) => (await fetch(`${base}/api/v1${path}`)).json();
const sleep = (ms) => new Promise(r => setTimeout(r, ms));
const plural = (n, w) => `${n.toLocaleString('en-US')} ${w}${n === 1 ? '' : 's'}`;

// Secrets that must never reach a public page (seeded on course 1's "Flexbox Layouts in Practice" lesson)
const PRIVATE_MARKERS = ['example.com/videos', 'justify-content aligns items', 'Flexbox Cheat Sheet', 'Starter Files', 'Completed Solution',
  'developer.mozilla.org', 'Flexbox lays items out along one axis'];
// Invented prototype numbers that must no longer appear
const PROTOTYPE_NUMBERS = ['25,000', '220+', '94%', '3,240', '15,820', '44% off'];

const browser = await launch({ port: 9337 });
const page = await browser.newPage();
await page.viewport(1366, 900);
const text = (sel) => page.eval(`(document.querySelector(${JSON.stringify(sel)})?.innerText || '')`);
const count = (sel) => page.eval(`document.querySelectorAll(${JSON.stringify(sel)}).length`);
const html = () => page.eval('document.documentElement.outerHTML');
const waitText = (sel, needle, t = 8000) => page.waitFor(`(document.querySelector(${JSON.stringify(sel)})?.innerText || '').includes(${JSON.stringify(needle)})`, t);
const noLeaks = async (where) => {
  const h = await html();
  const leaked = PRIVATE_MARKERS.filter(m => h.includes(m));
  check(`${where}: no private lesson content in the page`, leaked.length === 0, leaked.join(', '));
};
const errorsBefore = () => page.consoleErrors.length;
const unexpectedErrors = (from, allow = []) => page.consoleErrors.slice(from)
  .filter(e => !e.includes('favicon.ico') && !allow.some(a => e.includes(a)));

try {
  const stats = await api('/stats/public/');
  const categories = await api('/categories/');
  const featured = (await api('/courses/?featured=true&pageSize=4')).results;
  const all = await api('/courses/?pageSize=50');

  // ---------------- Home ----------------
  let e0 = errorsBefore();
  await page.goto(`${base}/index.html`, { settle: 1500 });
  await page.waitFor(`document.querySelectorAll('#featuredGrid .course-card').length > 0 && !document.querySelector('#featuredGrid .skeleton')`);
  check('home: one card per real category', (await count('#categoryGrid .category-card')) === categories.length, await count('#categoryGrid .category-card'));
  const firstCat = await text('#categoryGrid .category-card');
  check('home: category card shows the real published count', firstCat.includes(categories[0].name) && firstCat.includes(`${categories[0].courses} course`), firstCat);
  const featuredTitles = await page.eval(`[...document.querySelectorAll('#featuredGrid .course-title')].map(e => e.innerText)`);
  check('home: "All" tab shows the API featured courses', JSON.stringify(featuredTitles) === JSON.stringify(featured.map(c => c.title)), featuredTitles.join(' | '));
  await page.eval(`document.querySelector('#featuredTabs [data-filter="data"]').click(), true`);
  await page.waitFor(`[...document.querySelectorAll('#featuredGrid .thumb-label')].length > 0 && [...document.querySelectorAll('#featuredGrid .thumb-label')].every(e => e.innerText === 'Data Science')`);
  check('home: category tab loads that category', true);
  await page.eval(`document.querySelector('#featuredTabs [data-filter="all"]').click(), true`);
  const ratingText = (r) => (r == null ? '—' : Number(r).toFixed(1));  // same rule as LMS.ui.ratingText: '—' while unrated (Phase 12 reviews)
  const topInstructors = await api('/instructors/?top=4');
  const instText = await text('#instructorGrid');
  check('home: 4 instructor cards with the real (review-based) rating or "—"', (await count('#instructorGrid .instructor-card')) === 4 && topInstructors.every(i => instText.includes(ratingText(i.rating))), instText.replace(/\s+/g, ' ').slice(0, 200));
  check('home: testimonials from the API', (await count('#testimonialGrid .testimonial-card')) === (await api('/testimonials/')).length);
  await page.eval(`document.querySelector('#stats, .stat-number').scrollIntoView(), true`);
  await sleep(1800);
  const counters = await page.eval(`[...document.querySelectorAll('[data-count]')].map(e => e.innerText)`);
  const expected = [stats.students, stats.courses, stats.instructors].map(n => n.toLocaleString('en-US')).concat(['—']);
  check('home: counters show real stats and "—" for satisfaction', JSON.stringify(counters) === JSON.stringify(expected), `${counters} vs ${expected}`);
  check('home: hero "active learners" is the real student count', (await text('.hero strong')) === stats.students.toLocaleString('en-US'), await text('.hero strong'));
  const footerCats = await page.eval(`[...document.querySelectorAll('.site-footer a[href*="category="]')].map(a => a.innerText)`);
  check('home: footer lists real categories', JSON.stringify(footerCats) === JSON.stringify(categories.slice(0, 5).map(c => c.name)), footerCats.join(', '));
  const homeText = await page.eval('document.body.innerText');
  check('home: no invented prototype numbers', !PROTOTYPE_NUMBERS.some(n => homeText.includes(n)), PROTOTYPE_NUMBERS.filter(n => homeText.includes(n)).join(', '));
  check('home: XSS course title rendered as text, not executed', (await page.eval('window.__xss === undefined')));
  // U37 (owner decision): misleading claims replaced by real statistics or removed
  const eyebrow = await page.eval(`document.getElementById('heroEyebrow').textContent`);  // CSS shows it in capitals
  const expectedEyebrow = stats.newCoursesThisMonth > 0 ? `New: ${plural(stats.newCoursesThisMonth, 'course')} added this month`
    : stats.courses > 0 ? `${plural(stats.courses, 'course')} to explore` : 'Explore our courses';
  check('U37: hero badge uses the real number of new courses', eyebrow === expectedEyebrow, `${eyebrow} vs ${expectedEyebrow}`);
  const cta = await text('#ctaText');
  check('U37: call-to-action uses the real number of free courses', stats.freeCourses > 0
    ? cta === `Create your free account today and get instant access to ${plural(stats.freeCourses, 'free course')}.`
    : cta === 'Create your free account today and start learning.', cta);
  // The partnership row is gone (a testimonial author's own description, e.g. "Student, SIMAD University", is not a claim).
  check('U37: no university partnership claims', !(await page.eval(`!!document.querySelector('.trusted-logos')`))
    && !homeText.toUpperCase().includes('TRUSTED BY') && !homeText.includes('Mogadishu University'));
  check('U37: no "thousands of students" / "40+" / "30+" claims', !/thousands|40\+|30\+/i.test(homeText));
  const heroCard = (await text('.hero-panel')).replace(/\s+/g, ' ');
  check('U37: hero illustration shows a real featured course and real counts', heroCard.includes(featured[0].title)
    && heroCard.includes(`${featured[0].hours}h`) && !/126|28h|9\/10/.test(heroCard), heroCard);
  await noLeaks('home');
  check('home: no console errors', unexpectedErrors(e0).length === 0, unexpectedErrors(e0).join(' | '));

  // Register page: real course count instead of "220+"
  await page.goto(`${base}/register.html`, { settle: 1200 });
  await page.waitFor(`document.getElementById('courseCountClaim').innerText !== 'Online courses'`, 5000).catch(() => {});
  check('U37: register page shows the real number of courses', (await text('#courseCountClaim')) === plural(stats.courses, 'course'), await text('#courseCountClaim'));

  // ---------------- Catalog ----------------
  e0 = errorsBefore();
  await page.goto(`${base}/courses.html`, { settle: 1200 });
  await waitText('#resultCount', 'Showing');
  check('catalog: result count = API count', (await text('#resultCount')) === `Showing ${all.count} course${all.count === 1 ? '' : 's'}`, await text('#resultCount'));
  check('catalog: 6 cards per page', (await count('#courseGrid .course-card')) === Math.min(6, all.count));
  check('catalog: pagination pages', (await count('#pagination .page-item')) === Math.ceil(all.count / 6) + 2, await count('#pagination .page-item'));
  check('catalog: category filters with real counts', (await count('#categoryFilters input')) === categories.length);
  const shownRatings = await page.eval(`[...document.querySelectorAll('#courseGrid .course-card')].map(c => [c.querySelector('.course-title').innerText, c.querySelector('.rating-value').innerText])`);
  const apiRatings = Object.fromEntries((await api('/courses/?pageSize=50')).results.map(c => [c.title, ratingText(c.rating)]));
  check('catalog: card ratings come from reviews ("—" when unrated)', shownRatings.length > 0 && shownRatings.every(([t, r]) => apiRatings[t] === r), JSON.stringify(shownRatings));
  const page1 = await page.eval(`[...document.querySelectorAll('#courseGrid .course-title')].map(e => e.innerText)`);
  await page.eval(`document.querySelector('#pagination [data-p="2"]').click(), true`);
  await page.waitFor(`document.querySelector('#pagination .active')?.innerText === '2' && !document.querySelector('#courseGrid .skeleton')`);
  const page2 = await page.eval(`[...document.querySelectorAll('#courseGrid .course-title')].map(e => e.innerText)`);
  check('catalog: page 2 shows different courses', page2.length > 0 && !page2.some(t => page1.includes(t)), page2.join(' | '));

  const setFilter = (js) => page.eval(`(() => { ${js}; document.getElementById('filterPanel').dispatchEvent(new Event('change', {bubbles: true})); return true; })()`);
  const settled = () => page.waitFor(`!document.querySelector('#courseGrid .skeleton')`);
  const titles = () => page.eval(`[...document.querySelectorAll('#courseGrid .course-title')].map(e => e.innerText)`);

  await setFilter(`document.getElementById('cat-web').checked = true`); await settled();
  const web = (await api('/courses/?category=web&pageSize=50')).results.map(c => c.title);
  check('catalog: category filter', JSON.stringify((await titles()).sort()) === JSON.stringify(web.slice(0, 6).sort()) && (await text('#activeFilters')).includes('Web Development'), (await titles()).join(' | '));
  await setFilter(`document.getElementById('cat-web').checked = false; document.getElementById('lvl-a').checked = true`); await settled();
  const adv = (await api('/courses/?level=Advanced&pageSize=50')).count;
  check('catalog: level filter', (await text('#resultCount')).includes(`${adv} course`), await text('#resultCount'));
  // U137: every course is free: no price filter or price sort, and every card says "Free" (no currency)
  check('catalog: no price filter or price sort; every card is "Free"', !(await page.eval(`!!document.querySelector('input[name="price"]')`))
    && !(await page.eval(`[...document.getElementById('sortSelect').options].some(o => o.value.startsWith('price'))`))
    && (await page.eval(`[...document.querySelectorAll('#courseGrid .price')].every(e => e.innerText === 'Free')`))
    && !(await page.eval(`/[$€£]|USD|KES|SOS/.test(document.getElementById('courseGrid').innerText)`)));
  await setFilter(`document.getElementById('lvl-a').checked = false; document.getElementById('rt-48').checked = true`); await settled();
  const top = (await api('/courses/?minRating=4.8&pageSize=50')).count;
  check('catalog: 4.8+ rating filter matches the API (review-based ratings)', top > 0 && (await text('#resultCount')).includes(`${top} course`), `${top} / ${await text('#resultCount')}`);
  await setFilter(`document.getElementById('rt-48').checked = false`); await settled();
  await page.eval(`(() => { const s = document.getElementById('searchInput'); s.value = 'zz-no-such-course'; s.dispatchEvent(new Event('input')); return true; })()`);
  await page.waitFor(`document.getElementById('courseGrid').innerText.includes('No courses found')`).catch(() => {});
  const none = (await api('/courses/?search=zz-no-such-course&pageSize=50')).count;
  check('catalog: filters with no match show the empty state', none === 0 && (await text('#courseGrid')).includes('No courses found'), none);
  await page.eval(`document.getElementById('emptyClear').click(), true`); await settled();
  check('catalog: "Clear all filters" in the empty state restores all courses', (await text('#resultCount')).includes(`${all.count} course`));

  await page.eval(`(() => { const s = document.getElementById('sortSelect'); s.value = 'newest'; s.dispatchEvent(new Event('change')); return true; })()`); await settled();
  const newest = (await api('/courses/?sort=newest&pageSize=6')).results.map(c => c.title);
  check('catalog: sort newest first', JSON.stringify(await titles()) === JSON.stringify(newest), (await titles()).join(' | '));

  await page.eval(`(() => { const s = document.getElementById('searchInput'); s.value = 'flutter'; s.dispatchEvent(new Event('input')); return true; })()`);
  await page.waitFor(`document.getElementById('resultCount').innerText.includes('1 course')`);
  check('catalog: search (server-side, debounced)', (await titles())[0]?.includes('Flutter'), (await titles()).join(' | '));

  await page.goto(`${base}/courses.html?category=data`, { settle: 1200 });
  await settled();
  const dataCount = (await api('/courses/?category=data')).count;
  check('catalog: ?category= URL prefill', (await page.eval(`document.getElementById('cat-data').checked`)) && (await text('#resultCount')).includes(`${dataCount} course`));

  // Simulated API failure -> error state -> "Try again" recovers
  await page.eval(`(() => { window.__realFetch = window.fetch; window.fetch = (u, o) => String(u).includes('/courses/') ? Promise.reject(new TypeError('offline')) : window.__realFetch(u, o); return true; })()`);
  await setFilter(`document.getElementById('lvl-b').checked = true`);
  await page.waitFor(`(document.getElementById('courseGrid').innerText || '').includes('Something went wrong')`);
  check('catalog: API failure shows the error state', true);
  await page.eval(`(window.fetch = window.__realFetch, document.querySelector('#courseGrid .btn-outline-primary').click(), true)`);
  await settled();
  check('catalog: "Try again" recovers', (await count('#courseGrid .course-card')) > 0);
  check('catalog: XSS course title rendered as text, not executed', await page.eval('window.__xss === undefined'));
  await noLeaks('catalog');
  check('catalog: no console errors', unexpectedErrors(e0).length === 0, unexpectedErrors(e0).join(' | '));

  // ---------------- Course details ----------------
  e0 = errorsBefore();
  const c1 = await api('/courses/1/');
  await page.goto(`${base}/course-details.html?id=1`, { settle: 1500 });
  await waitText('#courseTitle', c1.title);
  check('details: title, short description, breadcrumb', (await text('#courseDesc')) === c1.description && (await text('#bcCategory')) === c1.categoryName);
  check('details: curriculum modules', (await count('#curriculum .accordion-item')) === c1.curriculum.length);
  const lessonCount = c1.curriculum.reduce((n, m) => n + m.lessons.length, 0);
  check('details: summary from real lessons', (await text('#curriculumSummary')) === `${c1.curriculum.length} modules · ${lessonCount} lessons · ${c1.hours}h total length`, await text('#curriculumSummary'));
  check('details: preview links only on preview lessons', (await count('#curriculum [data-preview]')) === c1.previewLessons);
  check('details: objectives from the API', (await count('#objectives li')) === c1.objectives.length);
  check('details: requirements from the API', JSON.stringify(await page.eval(`[...document.querySelectorAll('#requirementsList li')].map(e => e.innerText)`)) === JSON.stringify(c1.requirements));
  await page.waitFor(`!!document.querySelector('#reviewList > *')`);
  check('details: rating and reviews from the API', (await text('#ratingBig')) === ratingText(c1.rating) && (await count('#reviewList [data-review]')) === Math.min(10, c1.reviews)
    && (await text('#heroMeta')).includes(`(${c1.reviews} review${c1.reviews === 1 ? '' : 's'})`), `${await text('#ratingBig')} ${c1.rating} ${c1.reviews}`);
  check('details: instructor box (real stats, bio, review-based rating)', (await text('#instructorBox')).includes(c1.instructorInfo.name) && (await text('#instructorBox')).includes(`${ratingText(c1.instructorInfo.rating)} rating`)
    && (await text('#instructorBox')).includes(c1.instructorInfo.bio.slice(0, 30)), (await text('#instructorBox')).replace(/\s+/g, ' '));
  const card = await text('#enrollCard');
  check('details: enroll card says "Free" (no price, no gift button), lessons, language, quizzes; no invented discount', card.includes('Free') && !/[$€£]/.test(card) && !card.includes('Gift') && !card.includes('% off')
    && card.includes(`${c1.hours} hours`) && card.includes(String(c1.lessons)) && card.includes(c1.language), card.replace(/\s+/g, ' '));
  await page.waitFor(`document.querySelectorAll('#relatedGrid .course-card').length > 0`);
  check('details: related courses (max 3)', (await count('#relatedGrid .course-card')) === (await api('/courses/1/related/')).length);
  check('details: page title', (await page.eval('document.title')).startsWith(c1.title));
  await noLeaks('details');
  check('details: no console errors', unexpectedErrors(e0).length === 0, unexpectedErrors(e0).join(' | '));

  await page.eval(`document.getElementById('enrollBtn').click(), true`);
  await page.waitFor(`location.pathname === '/login.html'`, 5000);
  check('details: "Enroll now" sends visitors to login and back', (await page.eval('location.search')) === `?next=${encodeURIComponent('/course-details.html?id=1')}`, await page.eval('location.search'));

  for (const [label, q] of [['non-numeric id', '?id=abc'], ['missing id', ''], ['unknown id', '?id=999999'], ['draft course (visitor)', `?id=${draftId}`]]) {
    await page.goto(`${base}/course-details.html${q}`, { settle: 900 });
    await page.waitFor(`location.pathname === '/404.html'`, 5000).catch(() => {});
    check(`details: ${label} -> 404 page`, (await page.eval('location.pathname')) === '/404.html', await page.eval('location.pathname'));
  }

  e0 = errorsBefore();
  await page.goto(`${base}/course-details.html?id=${xssId}`, { settle: 1500 });
  await page.waitFor(`document.getElementById('courseTitle').innerText.includes('XSS Test')`);
  check('details: XSS course title shown as text, nothing executed', (await page.eval('window.__xss === undefined'))
    && (await text('#courseTitle')).includes('<img'), await text('#courseTitle'));

  // Network failure on the details page -> error state (not the 404 page)
  await page.goto(`${base}/index.html`, { settle: 600 });
  await page.eval(`(() => { sessionStorage.setItem('x', 1); return true; })()`);
  await page.send('Network.setBlockedURLs', { urls: ['*/api/v1/courses/1/'] });
  await page.goto(`${base}/course-details.html?id=1`, { settle: 1500 });
  check('details: API failure shows an error with "Try again", not 404', (await page.eval('location.pathname')) === '/course-details.html'
    && (await text('#enrollCard')).includes('Try again'), await text('#courseTitle'));
  await page.send('Network.setBlockedURLs', { urls: [] });

  // ---------------- Global search on a dashboard ----------------
  await page.goto(`${base}/login.html?next=/student/dashboard.html`, { settle: 800 });
  await page.eval(`document.getElementById('email').value=${JSON.stringify(studentEmail)}; document.getElementById('password').value=${JSON.stringify(studentPassword)}; document.querySelector('#loginForm [type=submit]').click(); true`);
  await page.waitFor(`location.pathname === '/student/dashboard.html'`, 15000);
  await page.waitFor(`document.getElementById('globalSearch')`);
  await page.eval(`(() => { const i = document.getElementById('globalSearch'); i.value = 'python'; i.dispatchEvent(new Event('input')); return true; })()`);
  await page.waitFor(`(document.getElementById('searchResults').innerText || '').includes('Python for Data Analysis')`, 6000);
  check('dashboard: global search finds courses through the API', true);
} catch (err) {
  check('scenario completed without exceptions', false, err.message);
} finally {
  page.close();
  browser.close();
}
const failed = results.filter(r => !r.ok);
console.log(JSON.stringify({ passed: results.length - failed.length, failed: failed.length, results }, null, 1));
process.exit(failed.length ? 1 : 0);
