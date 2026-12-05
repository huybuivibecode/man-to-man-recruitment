const byId = id => document.getElementById(id);
const detail = byId('cvDetail');
const detailPlaceholder = detail.innerHTML;
const labels = { new: 'Mới', reviewed: 'Đã xem', check: 'Cần kiểm tra' };
const classes = { new: 'neutral', reviewed: 'success', check: 'warning' };
const state = { items: null, selected: null, reviews: {}, syncItems: null };
let listRequest = 0;
let detailRequest = 0;
let listError = '';
let listLoading = false;
let reviewKey;
let syncing = false;
let retrying = null;

const relativeCv = id => '/api/v1/email/applications/' + encodeURIComponent(id);
const candidateEmail = item => item.candidate?.email || 'Chưa xác định email';
const personKey = item => item.candidate_id || item.candidate?.email || item.id_cv;
const reviewState = id => labels[state.reviews[id]] ? state.reviews[id] : 'new';

function getLatest(items) {
  const versions = new Map();
  for (const item of items) {
    const key = personKey(item);
    if (!versions.has(key) || Number(versions.get(key).version) < Number(item.version)) versions.set(key, item);
  }
  return [...versions.values()].sort((a, b) => (Date.parse(b.uploaded_at) || 0) - (Date.parse(a.uploaded_at) || 0));
}

function showView(view) {
  byId('filesPanel').hidden = view !== 'files';
  byId('syncPanel').hidden = view !== 'sync';
  byId('emailViews').querySelectorAll('button').forEach(button =>
    button.setAttribute('aria-pressed', String(button.dataset.emailView === view)));
}

function notice(text, error = false) {
  const node = byId('notice');
  node.className = 'email-notice ' + (error ? 'error' : 'success');
  node.textContent = text;
  node.hidden = !text;
}

function setReview(id, value) {
  if (!reviewKey) return;
  state.reviews[id] = value;
  try {
    localStorage.setItem(reviewKey, JSON.stringify(state.reviews));
  } catch {
    notice('Đã đổi dấu trong phiên này. Trình duyệt không lưu được thay đổi.', true);
  }
  renderList();
  updateReview(id);
}

function updateReview(id) {
  const status = byId('detailReview');
  const current = reviewState(id);
  if (status) {
    status.className = 'status ' + classes[current];
    status.textContent = labels[current];
  }
  detail.querySelectorAll('[data-review]').forEach(button => {
    button.setAttribute('aria-pressed', String(button.dataset.review === current));
    button.disabled = !reviewKey;
  });
}

async function loadReviews() {
  try {
    const { employee_id: employeeId } = await getWorkspaceUser();
    if (!employeeId) return;
    reviewKey = 'recruitment-cv-review:' + employeeId;
    const stored = JSON.parse(localStorage.getItem(reviewKey) || '{}');
    state.reviews = stored && typeof stored === 'object' && !Array.isArray(stored) ? stored : {};
  } catch {
    // The list remains usable if the account or browser storage is unavailable.
  }
  renderList();
  if (state.selected) updateReview(state.selected);
}

function renderList() {
  const all = state.items || [];
  const query = byId('cvSearch').value;
  const review = byId('cvReviewFilter').value;
  const list = byId('cvVersionFilter').value === 'latest' ? getLatest(all) : all;
  const items = list.filter(item =>
    (!review || reviewState(item.id_cv) === review) &&
    matchesSearch(query, candidateEmail(item), item.file_name, ...(item.candidate_skill || []).map(skill => skill.skill_name)));
  byId('totalCv').textContent = state.items ? all.length : '—';
  byId('totalCandidates').textContent = state.items ? new Set(all.map(personKey)).size : '—';
  byId('reviewCount').textContent = state.items ? all.filter(item => reviewState(item.id_cv) === 'check').length : '—';
  byId('countLabel').textContent = state.items ? items.length + ' / ' + all.length + ' CV' : '—';
  const feedback = byId('cvListFeedback');
  feedback.hidden = !listError && !listLoading && items.length > 0;
  byId('cvListMessage').textContent = listError || (listLoading ? 'Đang tải danh sách CV…' : all.length
    ? 'Không tìm thấy CV phù hợp.' : 'Chưa có CV. Bấm Đồng bộ Gmail để kiểm tra email mới.');
  byId('cvListRetry').hidden = !listError;
  const rows = byId('cvRows');
  const focused = document.activeElement?.closest('#cvRows [data-id]')?.dataset.id;
  rows.innerHTML = items.map(item => {
    const selected = item.id_cv === state.selected;
    const status = reviewState(item.id_cv);
    return `<button type="button" class="email-row${selected ? ' active' : ''}" data-id="${esc(item.id_cv)}" aria-pressed="${selected}">
      <span class="email-avatar" aria-hidden="true">CV</span>
      <span class="email-row-copy"><b>${esc(candidateEmail(item))}</b><strong>${esc(item.file_name)}</strong>
        <small>Phiên bản ${esc(item.version)} · ${esc(fmtDate(item.uploaded_at) || '—')}</small>
      </span><em class="status ${classes[status]}">${labels[status]}</em>
    </button>`;
  }).join('');
  if (focused) [...rows.children].find(row => row.dataset.id === focused)?.focus({ preventScroll: true });
}

async function loadCvs() {
  const request = ++listRequest;
  listLoading = true;
  listError = '';
  renderList();
  try {
    const { items } = await api('/api/v1/email/applications?limit=500');
    if (request !== listRequest) return;
    if (!Array.isArray(items)) throw new Error('Danh sách CV không hợp lệ.');
    state.items = items;
    if (state.selected && !items.some(item => item.id_cv === state.selected)) {
      state.selected = null;
      detailRequest++;
      detail.innerHTML = detailPlaceholder;
    }
  } catch (error) {
    if (request === listRequest) listError = 'Không tải được danh sách CV. ' + error.message;
  } finally {
    if (request === listRequest) {
      listLoading = false;
      renderList();
    }
  }
}

function cards(items, fields) {
  if (!items?.length) return '<p class="subtle">Chưa có dữ liệu trích xuất.</p>';
  return `<div class="cv-card-list">${items.map(item => {
    const title = item[fields[0]] || 'Chưa rõ';
    const subtitle = fields[1].map(key => item[key]).filter(Boolean).join(' · ');
    const description = item[fields[2]];
    return `<article><b>${esc(title)}</b>${subtitle ? `<span>${esc(subtitle)}</span>` : ''}${description ? `<p>${esc(description)}</p>` : ''}</article>`;
  }).join('')}</div>`;
}

function renderDetail(item) {
  const href = relativeCv(item.id_cv) + '/file';
  const original = item.file_url?.startsWith('r2://');
  const pdf = /\.pdf$/i.test(item.file_name || '');
  const versions = (state.items || []).filter(cv => personKey(cv) === personKey(item)).sort((a, b) => b.version - a.version);
  detail.innerHTML = `
    <header class="detail-head">
      <div><h2>${esc(item.file_name)}</h2><p>${esc(candidateEmail(item))} · ${esc(fmtDate(item.uploaded_at) || '—')}</p></div>
      <span id="detailReview" class="status"></span>
    </header>
    <div class="cv-detail-controls">
      ${versions.length > 1 ? `<label>Phiên bản<select id="cvVersions">${versions.map(cv =>
        `<option value="${esc(cv.id_cv)}"${cv.id_cv === item.id_cv ? ' selected' : ''}>Phiên bản ${esc(cv.version)} · ${esc(fmtDate(cv.uploaded_at) || cv.file_name)}</option>`).join('')}</select></label>`
        : `<span class="subtle">Phiên bản ${esc(item.version)}</span>`}
      <div class="cv-review-controls" aria-label="Đánh dấu CV">
        <button class="secondary" type="button" data-review="reviewed">Đã xem</button>
        <button class="secondary" type="button" data-review="check">Cần kiểm tra</button>
        <button class="secondary" type="button" data-review="new">Đánh dấu mới</button>
      </div>
    </div>
    <nav class="page-view-buttons cv-detail-tabs" aria-label="Nội dung CV">
      <button type="button" class="secondary" data-cv-tab="extract" aria-controls="cvExtract" aria-pressed="true">Thông tin trích xuất</button>
      <button type="button" class="secondary" data-cv-tab="original" aria-controls="cvOriginal" aria-pressed="false">CV gốc</button>
    </nav>
    <div id="cvExtract" class="cv-sections">
      <section><h3>Kỹ năng</h3>${cards(item.skills, ['skill_name', ['category'], 'description_sk'])}</section>
      <section><h3>Học vấn</h3>${cards(item.education, ['school_name', ['degree', 'major', 'period'], 'description_ed'])}</section>
      <section><h3>Kinh nghiệm</h3>${cards(item.experience, ['position', ['company_name', 'period'], 'description_ex'])}</section>
      <section><h3>Nội dung nguồn</h3><details><summary>Xem văn bản</summary><pre class="cv-raw">${esc(item.content_raw || 'Không có nội dung')}</pre></details></section>
    </div>
    <section id="cvOriginal" class="cv-original" hidden>
      ${original ? `<div class="cv-file-actions"><a class="button secondary" href="${esc(href)}?download=true">Tải CV gốc</a>${pdf
        ? `<a class="button secondary" href="${esc(href)}" target="_blank" rel="noopener">Mở PDF ở tab mới</a>` : ''}</div>
        ${pdf ? '<iframe id="cvPreview" title="Nội dung PDF của CV"></iframe>' : '<p class="subtle">Tải tệp gốc để mở định dạng này.</p>'}`
        : '<p class="subtle">Hồ sơ này chưa có tệp gốc trong kho lưu trữ.</p>'}
    </section>
    <details class="cv-technical"><summary>Thông tin kỹ thuật</summary>
      <div class="cv-meta"><div><span>Mã CV</span><b>${esc(item.id_cv)}</b></div>
      <div><span>SHA-256</span><b>${esc(item.file_hash || '—')}</b></div>
      <div><span>Vị trí tệp</span><b>${esc(item.file_url || '—')}</b></div></div>
    </details>`;
  updateReview(item.id_cv);
  const versionsSelect = byId('cvVersions');
  if (versionsSelect) versionsSelect.onchange = () => selectCv(versionsSelect.value);
  detail.querySelectorAll('[data-review]').forEach(button => {
    button.onclick = () => setReview(item.id_cv, button.dataset.review);
  });
  detail.querySelectorAll('[data-cv-tab]').forEach(button => {
    button.onclick = () => {
      const selected = button.dataset.cvTab;
      detail.querySelectorAll('[data-cv-tab]').forEach(tab => tab.setAttribute('aria-pressed', String(tab === button)));
      byId('cvExtract').hidden = selected !== 'extract';
      byId('cvOriginal').hidden = selected !== 'original';
      const preview = byId('cvPreview');
      if (selected === 'original' && preview && !preview.hasAttribute('src')) preview.src = href;
    };
  });
}

async function selectCv(id, reveal = false) {
  const request = ++detailRequest;
  state.selected = id;
  renderList();
  detail.scrollTop = 0;
  detail.innerHTML = '<p class="empty" role="status">Đang tải chi tiết CV…</p>';
  if (reveal && matchMedia('(max-width: 900px)').matches) detail.scrollIntoView({ block: 'start' });
  try {
    const item = await api(relativeCv(id));
    if (request === detailRequest) renderDetail(item);
  } catch (error) {
    if (request !== detailRequest) return;
    detail.innerHTML = `<div class="error-card"><p>${esc(error.message)}</p><button class="secondary" type="button">Thử lại</button></div>`;
    detail.querySelector('button').onclick = () => selectCv(id);
  }
}

const syncStatuses = {
  stored: ['Đã lưu CV', 'success'],
  duplicate: ['CV trùng', 'neutral'],
  missing_cv: ['Thiếu CV', 'warning'],
  not_application: ['Email khác', 'neutral'],
  failed: ['Lỗi xử lý', 'danger'],
};

function renderSync() {
  const summary = byId('syncSummary');
  const all = state.syncItems;
  const busy = syncing || retrying !== null;
  byId('syncButton').disabled = busy;
  byId('syncButton').textContent = syncing ? 'Đang đồng bộ…' : 'Đồng bộ Gmail';
  if (syncing) summary.textContent = 'Đang kiểm tra email và trích xuất CV…';
  else if (!all) summary.textContent = 'Bấm Đồng bộ Gmail để kiểm tra email mới.';
  else if (!all.length) summary.textContent = 'Không có email chưa đọc để đồng bộ.';
  else {
    const count = all.filter(item => item.status === 'stored').length;
    const failures = all.filter(item => item.status === 'failed').length;
    summary.textContent = `${all.length} email · ${count} đã lưu CV · ${all.length - count - failures} bỏ qua · ${failures} lỗi`;
  }
  const filter = byId('syncFilter').value;
  const query = byId('syncSearch').value;
  const items = (all || []).filter(item => {
    const group = item.status === 'stored' || item.status === 'failed' ? item.status : 'skipped';
    return (!filter || group === filter) && matchesSearch(query, item.subject, item.sender_email, item.gmail_message_id);
  });
  byId('syncRows').innerHTML = items.map(item => {
    const [label, style] = syncStatuses[item.status] || ['Đã xử lý', 'neutral'];
    const display = item.subject || item.sender_email || ('Email ' + (item.gmail_message_id || ''));
    return `<article class="sync-email-row">
      <div><strong>${esc(display)}</strong><small>${esc([item.sender_email, fmtDate(item.received_at)].filter(Boolean).join(' · '))}</small>
        ${item.error ? `<p class="sync-email-error">${esc(String(item.error).slice(0, 400))}</p>` : ''}
      </div><span class="status ${style}">${label}</span>
      ${item.status === 'failed' && item.gmail_message_id
        ? `<button class="secondary" type="button" data-retry-email="${esc(item.gmail_message_id)}"${busy ? ' disabled' : ''}>${retrying === item.gmail_message_id ? 'Đang thử lại…' : 'Thử lại'}</button>`
        : item.id_cv ? `<button class="secondary" type="button" data-open-cv="${esc(item.id_cv)}">Xem CV</button>` : ''}
    </article>`;
  }).join('') || (all?.length ? '<p class="empty">Không tìm thấy email phù hợp.</p>' : '');
}

async function syncMail() {
  if (syncing || retrying) return;
  syncing = true;
  showView('sync');
  notice('');
  renderSync();
  try {
    const result = await api('/api/v1/email/sync', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ max_results: 10 }),
    });
    if (!Array.isArray(result.items)) throw new Error('Kết quả đồng bộ không hợp lệ.');
    byId('syncTime').textContent = fmtDate(new Date());
    state.syncItems = result.items;
    await loadCvs();
  } catch (error) {
    notice('Không đồng bộ được Gmail. ' + error.message, true);
  } finally {
    syncing = false;
    renderSync();
  }
}

async function retryMail(id) {
  if (syncing || retrying || !state.syncItems?.some(item => item.gmail_message_id === id && item.status === 'failed')) return;
  retrying = id;
  notice('');
  renderSync();
  try {
    const result = await api('/api/v1/email/sync/' + encodeURIComponent(id), { method: 'POST' });
    state.syncItems = state.syncItems.map(item => item.gmail_message_id === id ? { ...result, gmail_message_id: id } : item);
    if (result.id_cv) await loadCvs();
  } catch (error) {
    state.syncItems = state.syncItems.map(item => item.gmail_message_id === id ? { ...item, error: error.message } : item);
  } finally {
    retrying = null;
    renderSync();
  }
}

byId('emailViews').onclick = event => {
  const button = event.target.closest('[data-email-view]');
  if (button) showView(button.dataset.emailView);
};
byId('cvRows').onclick = event => {
  const button = event.target.closest('[data-id]');
  if (button) void selectCv(button.dataset.id, true);
};
byId('syncRows').onclick = event => {
  const retry = event.target.closest('[data-retry-email]');
  if (retry) void retryMail(retry.dataset.retryEmail);
  const cv = event.target.closest('[data-open-cv]');
  if (cv) {
    showView('files');
    void selectCv(cv.dataset.openCv, true);
  }
};

byId('cvListRetry').onclick = loadCvs;
byId('cvSearch').oninput = byId('cvReviewFilter').onchange = byId('cvVersionFilter').onchange = renderList;
byId('syncSearch').oninput = byId('syncFilter').onchange = renderSync;
byId('syncButton').onclick = syncMail;
void loadReviews();
void loadCvs();
