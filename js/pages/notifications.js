/* =========================================================================
   Notifications page (Phase 10, decision D8) — student/, instructor/ and admin/notifications.html.
   Everything comes from the API and every server text is escaped. Links are pages of this area only
   (LMS.notify.href). "?announcement=<id>" opens an announcement, "?with=<user id>" a conversation.
   ========================================================================= */
document.addEventListener('DOMContentLoaded', async () => {
  await LMS.ready;
  const role = document.body.dataset.role;
  const $ = (id) => document.getElementById(id);
  const list = $('notifPageList'), filter = $('notifFilter'), pager = $('tablePager'), info = $('tableInfo');
  const PAGE_SIZE = 15;
  let page = 1;

  // ---- Notifications ------------------------------------------------------------------------------
  const row = (n) => `
    <a class="list-row text-reset" href="${LMS.notify.href(n)}" data-notif="${n.id}" data-read="${n.isRead ? 1 : 0}">
      <span class="icon-box sm tone-${LMS.notify.tone(n)}"><i class="bi ${LMS.notify.icon(n)}"></i></span>
      <div class="flex-grow-1 min-w-0"><div class="small">${LMS.notify.text(n)}</div><div class="sub">${LMS.timeAgo(n.createdAt)} · ${LMS.esc(LMS.fmtDate(n.createdAt, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }))}</div></div>
      ${n.isRead ? '' : '<span class="badge rounded-pill text-bg-primary" style="width:8px;height:8px;padding:0"><span class="visually-hidden">Unread</span></span>'}</a>`;

  async function load(p = page) {
    page = p;
    list.innerHTML = '<div class="small text-muted pb-3">Loading notifications…</div>';
    try {
      const data = await LMS.api.getNotifications({ page, pageSize: PAGE_SIZE, ...(filter.value ? { unread: 1 } : {}) });
      const pages = Math.max(1, Math.ceil(data.count / PAGE_SIZE));
      list.innerHTML = data.results.length ? data.results.map(row).join('')
        : LMS.ui.empty({ icon: 'bi-bell', title: filter.value ? 'No unread notifications' : 'No notifications yet', text: 'You are all caught up.' });
      info.textContent = data.count ? `Showing ${(page - 1) * PAGE_SIZE + 1}–${Math.min(page * PAGE_SIZE, data.count)} of ${data.count}` : '';
      pager.innerHTML = `<li class="page-item ${page === 1 ? 'disabled' : ''}"><a class="page-link" href="#" data-p="${page - 1}" aria-label="Previous"><i class="bi bi-chevron-left"></i></a></li>` +
        Array.from({ length: pages }, (_, i) => `<li class="page-item ${page === i + 1 ? 'active' : ''}"><a class="page-link" href="#" data-p="${i + 1}">${i + 1}</a></li>`).join('') +
        `<li class="page-item ${page === pages ? 'disabled' : ''}"><a class="page-link" href="#" data-p="${page + 1}" aria-label="Next"><i class="bi bi-chevron-right"></i></a></li>`;
      LMS.shell.setDot?.(data.unread);
    } catch { list.innerHTML = LMS.ui.error(() => load()); }
  }
  filter.addEventListener('change', () => load(1));
  pager.addEventListener('click', (e) => {
    const a = e.target.closest('[data-p]');
    if (!a) return;
    e.preventDefault();
    if (!a.parentElement.classList.contains('disabled') && !a.parentElement.classList.contains('active')) load(+a.dataset.p);
  });
  list.addEventListener('click', (e) => {
    const item = e.target.closest('[data-notif]');
    if (!item) return;
    if (item.dataset.read === '0') {
      LMS.api.readNotification(item.dataset.notif).catch(() => {});
      item.dataset.read = '1';
      item.querySelector('.badge')?.remove();
    }
    const target = new URL(item.getAttribute('href'), location.href);
    if (target.pathname === location.pathname) { e.preventDefault(); openFromQuery(target.searchParams); }
  });
  $('pageMarkAll').addEventListener('click', async () => {
    try { await LMS.api.readAllNotifications(); }
    catch (err) { LMS.ui.toast(LMS.esc(err.message), 'error', 'Notifications'); return; }
    document.getElementById('notifDot')?.remove();
    document.querySelectorAll('.notif-item.unread').forEach(n => n.classList.remove('unread'));
    LMS.ui.toast('All notifications marked as read.', 'info', 'Notifications');
    load();
  });

  // ---- Announcement / conversation modal -----------------------------------------------------------
  const modal = new bootstrap.Modal('#detailModal');
  const replyForm = $('replyForm');
  let talkingTo = null, lastSubject = '';
  const paragraphs = (text) => LMS.esc(text).split(/\n{2,}/).map(p => `<p class="mb-2">${p.replace(/\n/g, '<br>')}</p>`).join('');

  async function openAnnouncement(id) {
    try {
      const a = await LMS.api.getAnnouncement(id);
      replyForm.classList.add('d-none');
      $('detailTitle').textContent = a.title;
      $('detailBody').innerHTML = `
        <div class="d-flex flex-wrap gap-2 align-items-center mb-2">${a.priority === 'important' ? LMS.ui.status('Important', 'warning') : ''}
          <span class="small text-muted">${LMS.esc(a.authorName)} · ${a.courses.map(c => LMS.esc(c.title)).join(', ')} · ${LMS.esc(LMS.fmtDate(a.publishAt))}</span></div>
        <div class="small">${paragraphs(a.body)}</div>`;
      modal.show();
      load();
    } catch (err) { LMS.ui.toast(LMS.esc(err.message), 'error', 'Announcement not available'); }
  }

  const bubble = (m, other) => {
    const who = m.mine ? LMS.session.user : { name: other.name, color: other.avatarColor };
    return `<div class="d-flex gap-2 mb-3 p-3 rounded-3 ${m.mine ? 'border' : 'bg-soft'}">${LMS.ui.avatar(who.name, 'sm', who.color)}
      <div class="min-w-0"><div class="small"><strong>${LMS.esc(m.mine ? 'You' : other.name)}</strong> <span class="text-muted">· ${LMS.esc(LMS.fmtDate(m.createdAt, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }))}</span></div>
        <div class="small fw-semibold">${LMS.esc(m.subject)}</div><div class="small">${LMS.esc(m.body).replace(/\n/g, '<br>')}</div></div></div>`;
  };

  async function openConversation(userId) {
    try {
      const c = await LMS.api.getConversation(userId);
      talkingTo = c.with;
      lastSubject = c.messages.length ? c.messages[c.messages.length - 1].subject : 'Message';
      $('detailTitle').textContent = 'Conversation with ' + c.with.name;  // textContent: no HTML
      $('detailBody').innerHTML = c.messages.length ? c.messages.map(m => bubble(m, c.with)).join('')
        : LMS.ui.empty({ icon: 'bi-envelope', title: 'No messages yet', text: '' });
      replyForm.classList.toggle('d-none', !c.canReply);
      replyForm.classList.remove('was-validated');
      $('replyBody').value = '';
      modal.show();
      setTimeout(() => { $('detailBody').scrollTop = $('detailBody').scrollHeight; }, 200);
      loadConversations();
      load();
    } catch (err) { LMS.ui.toast(LMS.esc(err.message), 'error', 'Conversation not available'); }
  }

  replyForm.onValid = async () => {
    const btn = replyForm.querySelector('[type=submit]');
    LMS.ui.loading(btn, true, 'Sending...');
    try {
      const subject = /^re:/i.test(lastSubject) ? lastSubject : `Re: ${lastSubject}`;
      await LMS.api.sendMessage({ recipient: talkingTo.id, subject: subject.slice(0, 150), body: $('replyBody').value.trim() });
      LMS.ui.toast('Your message has been sent.', 'success', 'Sent');
      await openConversation(talkingTo.id);
    } catch (err) { LMS.ui.toast(LMS.esc(err.message), 'error', 'Message not sent'); }
    finally { LMS.ui.loading(btn, false); }
  };

  function openFromQuery(params) {
    const ann = params.get('announcement'), other = params.get('with');
    if (ann && /^\d+$/.test(ann) && role === 'student') openAnnouncement(ann);
    else if (other && /^\d+$/.test(other) && role !== 'admin') openConversation(other);
  }

  // ---- Conversations -----------------------------------------------------------------------------------
  const convList = $('conversationList');
  async function loadConversations() {
    if (!convList) return;
    try {
      const rows = await LMS.api.getConversations();
      const unread = rows.reduce((n, r) => n + r.unread, 0);
      $('msgUnread').textContent = `${unread} new`;
      $('msgUnread').classList.toggle('d-none', !unread);
      convList.innerHTML = rows.length ? rows.map(r => `
        <a class="list-row text-reset" href="notifications.html?with=${r.with.id}" data-with="${r.with.id}">${LMS.ui.avatar(r.with.name, 'sm', r.with.avatarColor)}
          <div class="flex-grow-1 min-w-0"><div class="title text-truncate">${LMS.esc(r.with.name)}</div>
            <div class="sub text-truncate">${r.latest.mine ? 'You: ' : ''}${LMS.esc(r.latest.subject)} · ${LMS.timeAgo(r.latest.createdAt)}</div></div>
          ${r.unread ? `<span class="badge rounded-pill text-bg-primary">${r.unread}</span>` : ''}</a>`).join('')
        : LMS.ui.empty({ icon: 'bi-envelope', title: 'No messages yet',
          text: role === 'instructor' ? 'Message a student from the Students page.' : 'Messages from your instructors will appear here.' });
    } catch { convList.innerHTML = LMS.ui.error(loadConversations); }
  }
  convList?.addEventListener('click', (e) => {
    const a = e.target.closest('[data-with]');
    if (!a) return;
    e.preventDefault();
    openConversation(a.dataset.with);
  });

  await Promise.all([load(1), loadConversations()]);
  openFromQuery(new URLSearchParams(location.search));
});
