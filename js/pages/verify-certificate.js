/* Public certificate verification (Phase 12, D8). Shows only what the API exposes:
   name, course, hours, issue date and validity. */
document.addEventListener('DOMContentLoaded', () => {
  const $ = (id) => document.getElementById(id);
  const form = $('verifyForm');
  const input = $('certCode');
  const result = $('verifyResult');
  const btn = $('verifyBtn');
  const esc = LMS.esc;
  document.querySelectorAll('[data-brand]').forEach(el => { el.innerHTML = LMS.ui.brand(); });  // as on the auth pages

  const show = (c) => {
    result.innerHTML = `
      <div class="certificate">
        <span class="seal mb-3"><i class="bi ${c.valid ? 'bi-award-fill' : 'bi-x-octagon'}"></i></span>
        <div class="mb-2">${c.valid ? LMS.ui.status('Valid certificate', 'success') : LMS.ui.status('Revoked — no longer valid', 'danger')}</div>
        <div class="small text-uppercase text-muted fw-semibold" style="letter-spacing:.12em">Certificate of Completion</div>
        <div class="h5 my-2">${esc(c.courseTitle)}</div>
        <div class="small text-muted mb-1">Awarded to <strong class="text-body">${esc(c.studentName)}</strong></div>
        <div class="small-xs text-muted">${esc(LMS.config.brand)} · ${esc(c.hours)} hours · Issued ${esc(LMS.fmtDate(c.issuedAt))}</div>
        <div class="small-xs text-muted mt-1">ID ${esc(c.code)}</div>
      </div>`;
  };
  const notFound = () => {
    result.innerHTML = LMS.ui.empty({ icon: 'bi-search', title: 'No certificate found', text: 'Check the ID and try again. IDs look like EDN-XXXX-XXXX.' });
  };

  const verify = async (code) => {
    result.innerHTML = '';
    LMS.ui.loading(btn, true, 'Checking...');
    try {
      const c = await LMS.api.verifyCertificate(code);
      show(c);
      input.value = c.code;
      history.replaceState(null, '', `?code=${encodeURIComponent(c.code)}`);
    } catch (err) {
      if (err.status === 404) notFound();
      else if (err.status === 429) result.innerHTML = LMS.ui.empty({ icon: 'bi-hourglass-split', title: 'Too many checks', text: 'Please wait a minute and try again.' });
      else result.innerHTML = LMS.ui.error(() => verify(code));
    } finally {
      LMS.ui.loading(btn, false);
    }
  };

  form.addEventListener('submit', (e) => {
    e.preventDefault();
    const code = input.value.trim();
    input.classList.toggle('is-invalid', !code);
    if (code) verify(code);
  });

  const initial = LMS.qs('code');
  if (initial) { input.value = initial.slice(0, 20); verify(initial.slice(0, 20)); }
});
