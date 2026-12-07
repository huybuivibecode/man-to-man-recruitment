class ApiError extends Error {
  constructor(message, status = 0) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

function apiErrorDetail(detail, fallback) {
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const messages = detail.map(item => item?.msg).filter(message => typeof message === 'string' && message.trim());
    if (messages.length) return messages.join('. ');
  }
  return fallback;
}

async function api(url, options = {}) {
  const { redirectOnUnauthorized = true, ...request } = options;
  const method = (request.method || 'GET').toUpperCase();
  const canRetry = method === 'GET' || method === 'HEAD';
  for (let attempt = 0; ; attempt++) {
    let response, body;
    try {
      response = await fetch(url, { credentials: 'same-origin', ...request });
      if (response.status === 401 && redirectOnUnauthorized && location.pathname !== '/ui/login.html') {
        const next = location.pathname + location.search + location.hash;
        location.replace('/ui/login.html?' + new URLSearchParams({ next }));
        throw new ApiError('Phiên đăng nhập đã hết hạn', 401);
      }
      body = await response.text();
    } catch (error) {
      if (error instanceof ApiError || request.signal?.aborted || error.name === 'AbortError') throw error;
      if (canRetry && attempt === 0) {
        await new Promise(resolve => setTimeout(resolve, 350));
        continue;
      }
      throw new ApiError('Không thể kết nối với máy chủ');
    }

    let data = {};
    let malformed = false;
    if (body) {
      try {
        data = JSON.parse(body);
      } catch {
        malformed = true;
      }
    }
    if (canRetry && attempt === 0 && (response.status >= 500 || (response.ok && malformed))) {
      await new Promise(resolve => setTimeout(resolve, 350));
      continue;
    }
    if (!response.ok) {
      throw new ApiError(apiErrorDetail(data?.detail, 'Yêu cầu chưa hoàn thành (HTTP ' + response.status + ')'), response.status);
    }
    if (malformed) throw new ApiError('Máy chủ trả về dữ liệu không hợp lệ', response.status);
    return data;
  }
}

function esc(value) {
  return String(value ?? '').replace(/[&<>'"]/g, character => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;'
  })[character]);
}

function normalizeSearch(value) {
  return String(value ?? '').normalize('NFD').replace(/\p{Diacritic}/gu, '')
    .toLocaleLowerCase('vi').replaceAll('đ', 'd');
}

function matchesSearch(query, ...fields) {
  const text = normalizeSearch(fields.join(' '));
  return normalizeSearch(query).trim().split(/\s+/).every(term => text.includes(term));
}

function updateFilterOptions(select, values, label = value => value) {
  const previous = select.value;
  const first = select.options[0];
  const choices = [...new Set(values.filter(Boolean))].sort((a, b) => label(a).localeCompare(label(b), 'vi'));
  if (choices.length === select.options.length - 1 && choices.every((value, index) =>
    select.options[index + 1].value === value && select.options[index + 1].text === label(value))) return;
  select.replaceChildren(first, ...choices.map(value => new Option(label(value), value)));
  if (choices.includes(previous)) select.value = previous;
}

const companyChoices = new Map([
  ['all', 'Dùng chung'], ['needs_advice', 'Cần tư vấn'], ['other', 'Công ty khác'],
  ['man-to-man', 'Man To Man Việt Nam'],
]);
let catalogCompanies = [];
let companyCatalogRequest;
const companiesByAlias = new Map();
const companyAlias = value => normalizeSearch(value).replace(/[^a-z0-9]+/g, '');

function companyKey(value) {
  if (companyChoices.has(value)) return value;
  return companiesByAlias.get(companyAlias(value)) || value || '';
}

function companyLabel(value) {
  return companyChoices.get(companyKey(value)) || value || '';
}

function loadCompanyCatalog() {
  companyCatalogRequest ??= api('/api/v1/recruitment/companies').then(({items}) => {
    catalogCompanies = items;
    for (const {company_code, company_name, short_name} of items) {
      companyChoices.set(company_code, short_name || company_name);
      for (const name of [company_code, company_name, short_name].filter(Boolean)) {
        companiesByAlias.set(companyAlias(name), company_code);
      }
    }
  }).catch(error => {
    companyCatalogRequest = undefined;
    throw error;
  });
  return companyCatalogRequest;
}

function updateCompanyOptions(select, values = []) {
  const current = companyKey(select.value);
  updateFilterOptions(select, [...catalogCompanies.map(company => company.company_code), ...values.map(companyKey)], companyLabel);
  if ([...select.options].some(option => option.value === current)) select.value = current;
}

function watchCompanyCatalog(onLoad, status) {
  loadCompanyCatalog().then(onLoad, error => {
    if (error.status === 401 || !status) return;
    status.hidden = false;
    status.textContent = 'Chưa tải được danh mục công ty. ';
    const retry = document.createElement('button');
    retry.type = 'button';
    retry.className = 'company-retry';
    retry.textContent = 'Thử lại';
    retry.onclick = () => {
      status.hidden = true;
      watchCompanyCatalog(onLoad, status);
    };
    status.append(retry);
  });
}

const recruitmentStages = {
  contacting: 'Đang liên hệ', interview_scheduled: 'Đã hẹn phỏng vấn',
  interviewed: 'Đã đi phỏng vấn', closed: 'Đã đóng',
};

function conversationChannel(sessionId, platform) {
  if (sessionId?.startsWith('web-')) return 'Chat web';
  if (sessionId?.startsWith('sim-') || sessionId === 'tester') return 'Giả lập';
  return { messenger: 'Facebook Messenger', facebook: 'Facebook Messenger', zalo: 'Zalo', web: 'Chat web' }[platform] || '—';
}

function renderCaseStage(panel, conversationId, stage, editable, refresh) {
  const title = document.createElement('label');
  title.className = 'case-stage-field';
  title.textContent = 'Trạng thái tuyển dụng';
  const select = document.createElement('select');
  select.disabled = !editable;
  select.append(...Object.entries(recruitmentStages).map(([value, label]) => new Option(label, value)));
  select.value = stage;
  const feedback = document.createElement('p');
  feedback.className = 'chat-feedback';
  feedback.setAttribute('role', 'status');
  title.append(select);
  panel.append(title, feedback);
  select.addEventListener('change', async () => {
    select.disabled = true;
    feedback.textContent = '';
    try {
      const data = await api('/api/v1/consultant/conversations/' + encodeURIComponent(conversationId) + '/case-status', {
        method: 'PATCH',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({case_status: select.value}),
      });
      stage = data.case_status;
      await refresh();
    } catch (error) {
      feedback.textContent = error.message;
    } finally {
      select.value = stage;
      select.disabled = !editable;
    }
  });
}

function setupQuickReplies(container, input) {
  const templates = [
    ['Xin thông tin', 'Bạn cho mình xin họ tên và số điện thoại để bộ phận tuyển dụng liên hệ nhé.'],
    ['Hẹn phỏng vấn', 'Bạn sắp xếp đi phỏng vấn vào ngày và giờ nào để mình kiểm tra lịch phù hợp nhé?'],
    ['Gửi mô tả công việc', 'Bạn đang quan tâm vị trí nào để mình gửi mô tả công việc phù hợp nhé?'],
  ];
  for (const [label, message] of templates) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'secondary';
    button.textContent = label;
    button.title = 'Chèn vào ô soạn tin nhắn';
    button.onclick = () => {
      if (input.disabled) return;
      const text = input.value.trim() ? '\n' + message : message;
      if (input.value.length + text.length > input.maxLength) return;
      input.setRangeText(text, input.value.length, input.value.length, 'end');
      input.dispatchEvent(new Event('input', {bubbles: true}));
      input.focus();
    };
    container.append(button);
  }
}

function fmtDate(value) {
  if (!value) return '';
  try {
    return new Intl.DateTimeFormat('vi-VN', { dateStyle: 'short', timeStyle: 'short' }).format(new Date(value));
  } catch {
    return value;
  }
}

function attachmentOf(message) {
  return message?.metadata?.attachment || null;
}

function formatLegacyJobList(message) {
  const match = /^(Tại [^\n]+? hiện có:) (.+?)\.(?: (Ngoài ra còn \d+ công việc khác trong khu vực\.))? (Bạn muốn tìm hiểu công việc nào ạ\?)$/.exec(message);
  if (!match) return message;
  const [, heading, text, remainder, question] = match;
  const jobs = text.split('; ');
  if (!jobs.every(job => /^.+ \(.+\)$/.test(job))) return message;
  const list = jobs.map(job => `• ${job}`).join('\n');
  return [heading, list, remainder, question].filter(Boolean).join('\n\n');
}

function renderMessages(node, items) {
  const content = document.createDocumentFragment();
  if (!items?.length) {
    const empty = document.createElement('div');
    empty.className = 'empty';
    empty.textContent = 'Chưa có tin nhắn.';
    content.append(empty);
  } else {
    for (const item of items) {
      const box = document.createElement('div');
      const body = document.createElement('div');
      box.className = 'bubble ' + item.sender_type;
      const message = item.message || '';
      body.textContent = item.sender_type === 'ai' ? formatLegacyJobList(message) : message;
      box.append(body);
      const attachment = attachmentOf(item);
      if (attachment?.data_url) {
        const image = document.createElement('img');
        image.src = attachment.data_url;
        image.alt = attachment.name || 'Hình ảnh';
        box.append(image);
      }
      const stamp = document.createElement('div');
      const sender = item.sender_type === 'customer' ? 'Ứng viên'
        : item.sender_type === 'employee' ? 'Tư vấn viên' : 'Agent';
      stamp.className = 'stamp';
      stamp.textContent = sender + ' · ' + fmtDate(item.created_at);
      box.append(stamp);
      content.append(box);
    }
  }
  node.replaceChildren(content);
  node.scrollTop = node.scrollHeight;
}

function field(parent, label, value) {
  const row = document.createElement('div');
  const title = document.createElement('label');
  const body = document.createElement('div');
  row.className = 'field';
  title.textContent = label;
  body.textContent = value == null || value === '' ? '—' : value;
  row.append(title, body);
  parent.append(row);
}

const workspacePages = [
  { label: 'Tin nhắn', hint: 'Mở hộp thư ứng viên', href: '/ui/messenger.html', key: 'm', roles: ['recruiter', 'admin'] },
  { label: 'Tư vấn viên', hint: 'Mở danh sách case', href: '/ui/consultant-v2.html', key: 't', roles: ['recruiter', 'admin'] },
  { label: 'Ứng viên', hint: 'Tìm và quản lý hồ sơ', href: '/ui/candidate.html', key: 'u', roles: ['recruiter', 'admin'] },
  { label: 'Email & CV', hint: 'Xem hồ sơ nhận từ Gmail', href: '/ui/email.html', key: 'e', roles: ['recruiter', 'admin'] },
  { label: 'Knowledge Base', hint: 'Cập nhật dữ liệu RAG', href: '/ui/knowledge.html', key: 'k', roles: ['tester', 'admin'] },
  { label: 'Chat ứng viên', hint: 'Mở trang chat dành cho ứng viên', href: '/ui/trace.html', key: 'c', roles: ['recruiter', 'tester', 'admin'] },
  { label: 'Trace nội bộ', hint: 'Quan sát các bước Agent', href: '/ui/agent-trace.html', key: 'r', roles: ['tester', 'admin'] },
];

function workspacePage(path) {
  if (path === '/ui/consultant.html') path = '/ui/consultant-v2.html';
  return workspacePages.find(page => page.href === path);
}

let workspaceUserRequest;
function getWorkspaceUser() {
  workspaceUserRequest ??= api('/api/v1/auth/me').catch(error => {
    workspaceUserRequest = undefined;
    throw error;
  });
  return workspaceUserRequest;
}

function workspaceDestination(role, next) {
  if (next) {
    try {
      const target = new URL(next, location.origin);
      if (target.origin === location.origin && workspacePage(target.pathname)?.roles.includes(role)) {
        return target.pathname + target.search + target.hash;
      }
    } catch {
      // Use the role's home page when the return URL is invalid.
    }
  }
  return role === 'tester' ? '/ui/agent-trace.html' : '/ui/messenger.html';
}

(function recruitmentWorkspace() {
  const icons = {
    search: 'm21 21-4.3-4.3M19 11a8 8 0 1 1-16 0 8 8 0 0 1 16 0Z',
    arrow: 'M5 12h14m-6-6 6 6-6 6',
    sun: 'M12 3v2m0 14v2M3 12h2m14 0h2M5.6 5.6 7 7m10 10 1.4 1.4M18.4 5.6 17 7M7 17l-1.4 1.4M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z',
    moon: 'M20 15.2A8.5 8.5 0 0 1 8.8 4a8.5 8.5 0 1 0 11.2 11.2Z',
    logout: 'M10 17l5-5-5-5M15 12H3m13-8h4a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1h-4',
    m: 'M4 4h16v13H9l-5 4V4Zm4 5h8m-8 4h6',
    t: 'M3 13v-1a9 9 0 0 1 18 0v4a3 3 0 0 1-3 3h-4M3 13v4h4v-6H5a2 2 0 0 0-2 2Zm18 0v4h-4v-6h2a2 2 0 0 1 2 2Z',
    u: 'M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM4 21v-2a5 5 0 0 1 5-5h6a5 5 0 0 1 5 5v2',
    e: 'M3 6h18v12H3zM3 7l9 6 9-6',
    k: 'M12 5v15M3 4h4c2 0 4 1 5 2 1-1 3-2 5-2h4v15h-4c-2 0-4 0-5 1-1-1-3-1-5-1H3z',
    c: 'M4 5h16v12H9l-5 4V5Zm4 6h.01m4 0h.01m4 0h.01',
    r: 'M3 12h4l3-7 4 14 3-7h4',
    settings: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8ZM5 12l-2-2 2-3 3 1 2-1 1-3h2l1 3 2 1 3-1 2 3-2 2v1l2 2-2 3-3-1-2 1-1 3h-2l-1-3-2-1-3 1-2-3 2-2v-1Z'
  };
  const svg = icon => '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + icons[icon] + '"/></svg>';
  let currentUser;
  let chordTimer;
  let dialog;
  let search;
  let results;
  let themeButton;
  let logoutButton;
  let notice;
  let healthPending = false;

  function setTheme(value) {
    const dark = value === 'dark';
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    themeButton.setAttribute('aria-label', dark ? 'Chuyển sang giao diện sáng' : 'Chuyển sang giao diện tối');
    themeButton.innerHTML = svg(dark ? 'sun' : 'moon');
  }

  function preferredTheme() {
    try {
      const saved = localStorage.getItem('mtm-theme');
      if (saved === 'dark' || saved === 'light') return saved;
    } catch {
      // System preference is available even when storage is blocked.
    }
    return matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }

  function toggleTheme() {
    const value = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
    setTheme(value);
    try {
      localStorage.setItem('mtm-theme', value);
    } catch {
      // The preference still applies to this page.
    }
  }

  async function logout() {
    if (logoutButton.disabled) return;
    logoutButton.disabled = true;
    notice.hidden = true;
    try {
      await api('/api/v1/auth/logout', { method: 'POST' });
      location.replace('/ui/login.html');
    } catch (error) {
      notice.textContent = error.message;
      notice.hidden = false;
      logoutButton.disabled = false;
    }
  }

  function allowedPages() {
    return workspacePages.filter(page => page.roles.includes(currentUser?.role));
  }

  function renderCommands() {
    const query = search.value.trim().toLocaleLowerCase('vi');
    const actions = [
      ...allowedPages(),
      { label: themeButton.getAttribute('aria-label'), icon: 'moon', action: toggleTheme },
      { label: 'Làm mới dữ liệu trang', icon: 'arrow', action: () => location.reload() },
      { label: 'Đăng xuất', icon: 'logout', action: logout },
    ].filter(item => (item.label + ' ' + (item.hint || '')).toLocaleLowerCase('vi').includes(query));
    results.replaceChildren();
    if (!actions.length) {
      const empty = document.createElement('div');
      empty.className = 'command-empty';
      empty.textContent = 'Không tìm thấy thao tác phù hợp.';
      results.append(empty);
    }
    for (const [index, item] of actions.entries()) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = index === 0 ? 'command-item active' : 'command-item';
      const hint = item.hint ? '<small>' + esc(item.hint) + '</small>' : '';
      const key = item.key ? '<kbd>G ' + item.key.toUpperCase() + '</kbd>' : '';
      button.innerHTML = '<span class="command-icon">' + svg(item.icon || 'arrow') +
        '</span><span><b>' + esc(item.label) + '</b>' + hint + '</span>' + key;
      button.addEventListener('click', () => {
        dialog.close();
        if (item.href) location.href = item.href;
        else item.action();
      });
      results.append(button);
    }
  }

  function openPalette() {
    if (dialog.open) return;
    search.value = '';
    renderCommands();
    dialog.showModal();
    search.focus();
  }

  function buildPalette() {
    dialog = document.createElement('dialog');
    dialog.className = 'command-palette';
    dialog.setAttribute('aria-label', 'Điều hướng nhanh');
    dialog.innerHTML = '<section><header>' + svg('search') +
      '<input id="commandSearch" type="search" aria-label="Tìm trang hoặc thao tác" autocomplete="off" placeholder="Tìm trang hoặc thao tác…">' +
      '<button type="button" class="command-close" aria-label="Đóng bảng lệnh">×</button></header>' +
      '<div id="commandResults"></div><footer><span>↑ ↓ Di chuyển</span><span>↵ Mở</span><span>Esc Đóng</span></footer></section>';
    document.body.append(dialog);
    search = dialog.querySelector('input');
    results = dialog.querySelector('#commandResults');
    search.addEventListener('input', renderCommands);
    dialog.querySelector('.command-close').addEventListener('click', () => dialog.close());
    dialog.addEventListener('click', event => {
      if (event.target === dialog) dialog.close();
    });
    dialog.addEventListener('cancel', event => {
      event.preventDefault();
      dialog.close();
    });
  }

  function moveSelection(direction) {
    const items = [...results.querySelectorAll('.command-item')];
    if (!items.length) return;
    const current = items.findIndex(item => item.classList.contains('active'));
    items[current]?.classList.remove('active');
    const next = items[(current + direction + items.length) % items.length];
    next.classList.add('active');
    next.scrollIntoView({ block: 'nearest' });
    if (document.activeElement !== search) next.focus();
  }

  function onKeyDown(event) {
    if (event.defaultPrevented || event.isComposing) return;
    const key = event.key.toLowerCase();
    if ((event.ctrlKey || event.metaKey) && key === 'k') {
      event.preventDefault();
      if (dialog.open) dialog.close();
      else openPalette();
      return;
    }
    if (dialog.open) {
      if (key === 'escape') {
        event.preventDefault();
        dialog.close();
      } else if (key === 'arrowdown' || key === 'arrowup') {
        event.preventDefault();
        moveSelection(key === 'arrowdown' ? 1 : -1);
      } else if (key === 'enter' && document.activeElement === search) {
        event.preventDefault();
        results.querySelector('.command-item.active')?.click();
      }
      return;
    }

    if (event.altKey || event.ctrlKey || event.metaKey || event.repeat ||
        document.activeElement?.closest('input, textarea, select, [contenteditable]')) {
      clearTimeout(chordTimer);
      chordTimer = null;
      return;
    }
    if (chordTimer) {
      clearTimeout(chordTimer);
      chordTimer = null;
      const page = allowedPages().find(page => page.key === key);
      if (page) {
        event.preventDefault();
        location.href = page.href;
        return;
      }
    }
    if (key === 'g') chordTimer = setTimeout(() => { chordTimer = null; }, 900);
  }

  function addTopbarTools(account) {
    const tools = document.createElement('div');
    tools.className = 'workspace-tools';
    tools.innerHTML = '<button type="button" id="commandTrigger" title="Lệnh nhanh (Ctrl K)" aria-label="Mở bảng lệnh">' + svg('search') +
      '</button><button type="button" id="themeToggle"></button><button type="button" id="logoutButton" title="Đăng xuất" aria-label="Đăng xuất">' +
      svg('logout') + '</button>';
    account.append(tools);
    themeButton = tools.querySelector('#themeToggle');
    logoutButton = tools.querySelector('#logoutButton');
    tools.querySelector('#commandTrigger').addEventListener('click', openPalette);
    themeButton.addEventListener('click', toggleTheme);
    logoutButton.addEventListener('click', logout);
    notice = document.createElement('div');
    notice.className = 'workspace-notice error';
    notice.setAttribute('role', 'alert');
    notice.hidden = true;
    document.body.append(notice);
  }

  function renderNavigation(rail) {
    const nav = rail.querySelector('.workspace-nav');
    nav.replaceChildren(...allowedPages().map(page => {
      const link = document.createElement('a');
      link.href = page.href;
      link.title = page.label;
      link.setAttribute('aria-label', page.label);
      link.innerHTML = svg(page.key);
      if (location.pathname === page.href) link.setAttribute('aria-current', 'page');
      return link;
    }));
    rail.querySelector('.rail-brand').href = workspaceDestination(currentUser.role);
    const active = nav.querySelector('[aria-current]');
    if (active) nav.scrollLeft += Math.max(0, active.offsetLeft + active.offsetWidth - nav.clientWidth - nav.offsetLeft);
  }

  async function loadIdentity(rail, account) {
    try {
      currentUser = await getWorkspaceUser();
      renderNavigation(rail);
      const name = currentUser.full_name || 'Tài khoản';
      const role = { admin: 'Quản trị viên', tester: 'Tester Agent', recruiter: 'Tư vấn viên' };
      account.querySelector('b').textContent = name;
      account.querySelector('small').textContent = role[currentUser.role] || currentUser.role || '';
      account.querySelector('.account-avatar').textContent = name.trim().split(/\s+/).slice(-2).map(part => part[0]).join('').toUpperCase();
      rail.querySelector('.rail-settings').hidden = false;
    } catch (error) {
      if (error.status === 401) return;
      notice.textContent = error.message;
      notice.hidden = false;
    }
  }

  async function checkHealth(dot) {
    if (!dot || document.hidden || healthPending) return;
    healthPending = true;
    const started = performance.now();
    const abort = new AbortController();
    const timeout = setTimeout(() => abort.abort(), 5000);
    try {
      const response = await fetch('/health', { cache: 'no-store', signal: abort.signal });
      if (!response.ok) throw new Error('Health check failed');
      dot.classList.remove('offline');
      dot.classList.add('online');
      dot.title = 'Backend hoạt động · ' + Math.round(performance.now() - started) + ' ms';
    } catch {
      dot.classList.remove('online');
      dot.classList.add('offline');
      dot.title = 'Mất kết nối backend';
    } finally {
      clearTimeout(timeout);
      healthPending = false;
    }
  }

  function init() {
    const rail = document.querySelector('.workspace-rail');
    if (!rail) return;
    rail.innerHTML = '<a class="rail-brand" href="/ui/" aria-label="Man To Man Việt Nam">' +
      '<img class="brand-mark" src="/ui/mtm-brand-mark.jpg" alt=""></a>' +
      '<nav class="workspace-nav" aria-label="Điều hướng chính"></nav>' +
      '<details class="rail-settings" hidden><summary aria-label="Tài khoản và cài đặt" title="Tài khoản và cài đặt">' + svg('settings') +
      '</summary><div class="workspace-account"><span class="account-avatar"></span><div><b></b><small></small></div>' +
      '<span class="account-status"></span></div></details>';
    const account = rail.querySelector('.workspace-account');
    buildPalette();
    addTopbarTools(account);
    setTheme(preferredTheme());
    loadIdentity(rail, account);
    const settings = rail.querySelector('.rail-settings');
    document.addEventListener('click', event => {
      if (settings.open && !settings.contains(event.target)) settings.open = false;
    });
    const dot = account.querySelector('.account-status');
    checkHealth(dot);
    setInterval(() => checkHealth(dot), 45000);
    document.addEventListener('keydown', onKeyDown);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, { once: true });
  else init();
})();
