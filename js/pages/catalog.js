/* Course catalog: server-side search, filters, sorting and pagination (Phase 5), skeleton, empty & error states */
document.addEventListener('DOMContentLoaded', () => {
  const PAGE_SIZE = 6;
  const grid = document.getElementById('courseGrid');
  const countEl = document.getElementById('resultCount');
  const pager = document.getElementById('pagination');
  const search = document.getElementById('searchInput');
  const sort = document.getElementById('sortSelect');
  const chips = document.getElementById('activeFilters');
  let page = 1;
  let requestSeq = 0;  // only the newest request may render (slow older responses are ignored)

  const checked = (name) => [...document.querySelectorAll(`input[name="${name}"]:checked`)].map(i => i.value);
  const categoryName = (id) => LMS.catalogCategory(id)?.name || id;

  // Category checkboxes with real published-course counts
  function renderCategoryFilters() {
    const selected = new Set(checked('category'));
    document.getElementById('categoryFilters').innerHTML = LMS.catalog.categories.map(c => `
      <div class="form-check"><input class="form-check-input" type="checkbox" name="category" value="${LMS.esc(c.id)}" id="cat-${LMS.esc(c.id)}" ${selected.has(c.id) ? 'checked' : ''}>
      <label class="form-check-label" for="cat-${LMS.esc(c.id)}"><span>${LMS.esc(c.name)}</span><span class="count">${LMS.fmt(c.courses)}</span></label></div>`).join('');
  }

  function params() {
    const rating = checked('rating')[0];
    return {
      search: search.value.trim(),
      category: checked('category'),
      level: checked('level'),
      price: checked('price')[0],
      minRating: rating && rating !== '0' ? rating : '',
      sort: sort.value,
      page,
      pageSize: PAGE_SIZE
    };
  }

  function renderChips() {
    const items = [];
    if (search.value.trim()) items.push({ label: `“${LMS.esc(search.value.trim())}”`, clear: () => { search.value = ''; } });
    checked('category').forEach(id => items.push({ label: LMS.esc(categoryName(id)), clear: () => { document.getElementById('cat-' + id).checked = false; } }));
    checked('level').forEach(l => items.push({ label: LMS.esc(l), clear: () => { document.querySelector(`input[name="level"][value="${l}"]`).checked = false; } }));
    const p = checked('price')[0]; if (p !== 'all') items.push({ label: p === 'free' ? 'Free' : 'Paid', clear: () => { document.getElementById('pr-all').checked = true; } });
    const r = checked('rating')[0]; if (r !== '0') items.push({ label: `${LMS.esc(r)}+ stars`, clear: () => { document.getElementById('rt-0').checked = true; } });
    chips.innerHTML = items.map((it, i) => `<span class="active-filter">${it.label}<button data-chip="${i}" aria-label="Remove filter"><i class="bi bi-x"></i></button></span>`).join('');
    chips.onclick = (e) => { const b = e.target.closest('[data-chip]'); if (!b) return; items[+b.dataset.chip].clear(); page = 1; load(); };
  }

  function renderPager(total) {
    const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
    pager.innerHTML = pages <= 1 ? '' :
      `<li class="page-item ${page === 1 ? 'disabled' : ''}"><a class="page-link" href="#" data-p="${page - 1}" aria-label="Previous"><i class="bi bi-chevron-left"></i></a></li>` +
      Array.from({ length: pages }, (_, i) => `<li class="page-item ${page === i + 1 ? 'active' : ''}"><a class="page-link" href="#" data-p="${i + 1}">${i + 1}</a></li>`).join('') +
      `<li class="page-item ${page === pages ? 'disabled' : ''}"><a class="page-link" href="#" data-p="${page + 1}" aria-label="Next"><i class="bi bi-chevron-right"></i></a></li>`;
  }

  function render(data) {
    const total = data.count;
    countEl.innerHTML = `Showing <strong class="text-body">${LMS.fmt(total)}</strong> course${total === 1 ? '' : 's'}`;
    grid.innerHTML = data.results.length
      ? data.results.map(c => `<div class="col-md-6 col-xl-4">${LMS.ui.courseCard(c)}</div>`).join('')
      : `<div class="col-12"><div class="el-card">${LMS.ui.empty({ icon: 'bi-search', title: 'No courses found', text: 'We couldn’t find courses matching your filters. Try removing some filters or searching for something else.', action: '<button class="btn btn-primary" id="emptyClear">Clear all filters</button>' })}</div></div>`;
    document.getElementById('emptyClear')?.addEventListener('click', clearAll);
    renderPager(total);
  }

  // Load with skeleton; error state with retry; a page beyond the end falls back to page 1.
  function load() {
    const seq = ++requestSeq;
    renderChips();
    grid.innerHTML = LMS.ui.skeletonCards(PAGE_SIZE);
    LMS.api.getCourses(params())
      .then(data => { if (seq === requestSeq) render(data); })
      .catch(err => {
        if (seq !== requestSeq) return;
        if (err.status === 404 && page > 1) { page = 1; load(); return; }
        countEl.textContent = '';
        pager.innerHTML = '';
        grid.innerHTML = `<div class="col-12"><div class="el-card">${LMS.ui.error(load)}</div></div>`;
      });
  }

  function clearAll() {
    search.value = '';
    document.querySelectorAll('input[name="category"], input[name="level"]').forEach(i => { i.checked = false; });
    document.getElementById('pr-all').checked = true;
    document.getElementById('rt-0').checked = true;
    page = 1; load();
  }

  pager.addEventListener('click', (e) => {
    const a = e.target.closest('[data-p]'); if (!a) return;
    e.preventDefault();
    if (a.closest('.disabled')) return;
    page = +a.dataset.p; load();
    window.scrollTo({ top: document.querySelector('main').offsetTop - 80, behavior: 'smooth' });
  });
  document.getElementById('clearFilters').addEventListener('click', clearAll);
  document.getElementById('filterPanel').addEventListener('change', () => { page = 1; load(); });
  sort.addEventListener('change', () => { page = 1; load(); });
  let t; search.addEventListener('input', () => { clearTimeout(t); t = setTimeout(() => { page = 1; load(); }, 300); });

  // Pre-fill from URL (?q=...&category=...) once the real categories are known, then load.
  grid.innerHTML = LMS.ui.skeletonCards(PAGE_SIZE);
  LMS.ready.then(() => {
    renderCategoryFilters();
    if (LMS.qs('q')) search.value = LMS.qs('q');
    const cb = LMS.qs('category') && document.getElementById('cat-' + LMS.qs('category'));
    if (cb) cb.checked = true;
    load();
  });
});
