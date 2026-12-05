const byId = id => document.getElementById(id);
const input = byId('message');
const asking = byId('askConsultant');
const newChat = byId('newCandidateChat');
const messages = byId('messages');
const search = byId('chatSearch');
const chatLayout = document.querySelector('.candidate-web-layout');
const jobBanners = byId('jobBanners');
const jobBannerToggle = byId('jobBannerToggle');
const jobPrompts = [...chatLayout.querySelectorAll('button[data-prompt]')];
const endpoint = '/api/v1/web-chat';
const welcomeText = messages.firstElementChild.textContent;
let state;
let busy = false;
let revision = 0;
let polling = false;
let sentAttempt;
let shownMessages;

function showFeedback(text, failed = false) {
  const feedback = byId('chatFeedback');
  feedback.classList.toggle('error', failed);
  feedback.textContent = text;
  feedback.hidden = !text;
}

function updateControls() {
  input.disabled = !state || state.mode === 'closed';
  byId('send').disabled = input.disabled || busy || !input.value.trim();
  newChat.disabled = !state || busy;
  asking.disabled = busy || !state?.has_conversation || state.mode !== 'agent';
  asking.hidden = ['consultant', 'closed', 'handoff'].includes(state?.mode);
  for (const button of jobPrompts) button.disabled = input.disabled || busy;
}

function showJobBanners(show) {
  const atEnd = messages.scrollHeight - messages.clientHeight - messages.scrollTop < 40;
  jobBanners.hidden = !show;
  jobBannerToggle.setAttribute('aria-expanded', String(show));
  if (atEnd) messages.scrollTop = messages.scrollHeight;
}

jobBannerToggle.addEventListener('click', () => showJobBanners(jobBanners.hidden));
chatLayout.addEventListener('click', event => {
  const choice = event.target.closest('button[data-prompt]');
  if (!choice || choice.disabled) return;
  const prompt = choice.dataset.prompt;
  const draft = input.value.trim();
  const next = !draft || draft === prompt ? prompt : input.value + '\n' + prompt;
  if (next.length > input.maxLength) {
    showFeedback('Ô soạn tin đã gần giới hạn ký tự. Hãy rút gọn nội dung trước khi thêm câu hỏi.', true);
    return;
  }
  input.value = next;
  if (jobBanners.contains(choice)) showJobBanners(false);
  updateControls();
  input.focus();
  input.setSelectionRange(next.length, next.length);
});

function show(next) {
  state = next;
  byId('chatMode').textContent = {
    agent: 'Trợ lý tuyển dụng đang hỗ trợ',
    handoff: 'Đang chờ tư vấn viên tiếp nhận',
    consultant: next.consultant_name
      ? next.consultant_name + ' đang tư vấn'
      : 'Tư vấn viên đang hỗ trợ',
    closed: 'Cuộc trò chuyện đã kết thúc',
  }[next.mode];
  renderThread();
  updateControls();
}

function renderThread() {
  const rows = state?.messages || [];
  const query = search.value.trim();
  const visible = query ? rows.filter(item => matchesSearch(query, item.message)) : rows;
  const signature = JSON.stringify([query, visible]);
  if (shownMessages !== signature && (rows.length || query || shownMessages !== undefined)) {
    const scrolledToEnd = messages.scrollHeight - messages.clientHeight - messages.scrollTop < 40;
    const oldScrollTop = messages.scrollTop;
    renderMessages(messages, visible);
    if (!visible.length) messages.firstElementChild.textContent = query ? 'Không tìm thấy tin nhắn phù hợp.' : welcomeText;
    if (!scrolledToEnd && !busy) messages.scrollTop = oldScrollTop;
  }
  shownMessages = signature;
}

async function refresh() {
  if (busy || polling || document.hidden) return;
  const requestRevision = revision;
  polling = true;
  try {
    const next = await api(endpoint);
    if (requestRevision === revision) {
      if (!state) showFeedback('');
      show(next);
    }
  } catch (error) {
    if (requestRevision === revision && !state) {
      byId('chatMode').textContent = 'Chưa kết nối được';
      showFeedback('Đang thử kết nối lại…', true);
    }
  } finally {
    polling = false;
  }
}

async function post(path, body, pendingText, retryMessage = 'Chưa xác nhận được phản hồi. Bạn có thể gửi lại cùng tin nhắn.') {
  busy = true;
  revision++;
  updateControls();
  showFeedback(pendingText);
  try {
    show(await api(endpoint + path, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }));
    showFeedback('');
    return true;
  } catch (error) {
    showFeedback(error.status >= 500 || !error.status
      ? retryMessage
      : error.message, true);
    return false;
  } finally {
    busy = false;
    updateControls();
  }
}

byId('chatForm').addEventListener('submit', async event => {
  event.preventDefault();
  const message = input.value.trim();
  if (!message || input.disabled || busy) return;
  const raw = input.value;
  if (message !== sentAttempt?.message) sentAttempt = { message, message_id: crypto.randomUUID() };
  if (await post('/messages', sentAttempt, 'Đang gửi…')) {
    if (input.value === raw) input.value = '';
    sentAttempt = undefined;
  }
  updateControls();
  if (!input.disabled) input.focus();
});

input.addEventListener('input', updateControls);
input.addEventListener('keydown', event => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    byId('chatForm').requestSubmit();
  }
});

asking.addEventListener('click', () => {
  if (!asking.disabled) void post('/handoff', {}, 'Đang gửi yêu cầu tiếp nhận…');
});
newChat.addEventListener('click', async () => {
  if (newChat.disabled) return;
  const previousDraft = input.value;
  const opened = await post('/new', {}, 'Đang tạo cuộc trò chuyện mới…', 'Chưa mở được cuộc trò chuyện mới. Bạn có thể bấm Chat mới để thử lại.');
  if (!opened) return;
  sentAttempt = undefined;
  if (input.value === previousDraft) input.value = '';
  search.value = '';
  search.hidden = true;
  byId('chatSearchToggle').setAttribute('aria-expanded', 'false');
  showJobBanners(true);
  renderThread();
  updateControls();
  input.focus();
});
byId('chatSearchToggle').addEventListener('click', event => {
  search.hidden = !search.hidden;
  event.currentTarget.setAttribute('aria-expanded', String(!search.hidden));
  if (!search.hidden) search.focus();
  else {
    search.value = '';
    renderThread();
  }
});
search.addEventListener('input', renderThread);

void refresh();
setInterval(() => {
  if (!state || state.has_conversation) void refresh();
}, 3500);
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) void refresh();
});
