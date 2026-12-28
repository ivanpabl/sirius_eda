const API_URL = '/lab7/api/status';
const SOURCE_ROOT = 'https://github.com/ivanpabl/sirius_eda/blob/main/';
const tokenKey = 'lab7-dashboard-access-token';
const $ = (selector) => document.querySelector(selector);
const fmtTime = (value) => value ? new Date(value).toLocaleTimeString('ru-RU', {hour: '2-digit', minute: '2-digit', second: '2-digit'}) : '—';

function accessToken() {
  return sessionStorage.getItem(tokenKey);
}

function setPill(selector, state, text) {
  const pill = document.querySelector(`[data-status="${selector}"]`);
  if (!pill) return;
  pill.className = `status-pill ${state}`;
  pill.textContent = text;
}

function setCheck(selector, state, text) {
  const dot = document.querySelector(`[data-check="${selector}"]`);
  const label = document.querySelector(`[data-evidence="${selector}"]`);
  if (dot) dot.className = `status-dot ${state}`;
  if (label && text) label.textContent = text;
}

function renderQueues(broker) {
  const queues = Object.fromEntries((broker.queues || []).map((queue) => [queue.name, queue]));
  const kitchen = queues['kitchen.order_paid'];
  const delivery = queues['delivery.order_paid'];
  const dlqCount = (broker.queues || []).filter((queue) => queue.name.endsWith('.dlq')).reduce((sum, queue) => sum + queue.messages_ready, 0);
  const areReady = broker.available && broker.required_queues_ready && broker.required_bindings_ready;
  setPill('broker', areReady ? 'status-ok' : broker.available ? 'status-wait' : 'status-bad', areReady ? 'ONLINE' : broker.available ? 'TOPOLOGY' : 'OFFLINE');
  $('#broker-version').textContent = broker.available ? `RabbitMQ ${broker.version || ''}` : 'Брокер недоступен';
  $('#queue-summary').textContent = broker.available ? `${Object.keys(queues).filter((name) => queues[name].exists).length} очередей · ${dlqCount} сообщений в DLQ` : 'Нет связи с Management API';
  $('#broker-card').dataset.ready = areReady ? 'true' : 'false';
  $('#broker-card').dataset.kitchenConsumers = kitchen?.consumers ?? 0;
  $('#broker-card').dataset.deliveryConsumers = delivery?.consumers ?? 0;
  const hasMainQueues = Boolean(kitchen?.exists && delivery?.exists);
  const consumersActive = Boolean(kitchen?.consumers > 0 && delivery?.consumers > 0);
  setCheck('broker', areReady ? 'good' : broker.available ? 'warn' : 'bad', broker.available ? `RabbitMQ ${broker.version || ''} · ${areReady ? 'очереди готовы' : 'нет части очередей'}` : 'Management API недоступен');
  const routingReady = hasMainQueues && broker.required_bindings_ready;
  setCheck('routing', routingReady ? 'good' : broker.available ? 'warn' : 'bad', broker.available ? `Kitchen ${kitchen?.exists ? '✓' : '—'} / Delivery ${delivery?.exists ? '✓' : '—'} · bindings ${broker.required_bindings_ready ? '✓' : '—'}` : 'Нет связи с брокером');
  setCheck('independent', consumersActive ? 'good' : hasMainQueues ? 'warn' : 'bad', `Kitchen ${kitchen?.consumers ?? 0} consumers · Delivery ${delivery?.consumers ?? 0} consumers`);
  setCheck('reliability', dlqCount > 0 ? 'warn' : broker.available ? 'good' : 'bad', broker.available ? `${dlqCount} сообщений в RabbitMQ DLQ · Inbox проверяется по БД` : 'Состояние DLQ недоступно');
  return {queues, dlqCount, consumersActive};
}

function renderEvents(events) {
  const tbody = $('#events-table');
  if (!events?.length) {
    tbody.innerHTML = '<tr><td colspan="4" class="empty">Событий в Outbox пока нет</td></tr>';
    return;
  }
  tbody.innerHTML = events.map((event) => `
    <tr>
      <td>${escapeHtml(event.event_type)}</td>
      <td>${escapeHtml(event.routing_key)}</td>
      <td><span class="table-state ${escapeHtml(event.state)}">${event.state === 'published' ? 'PUBLISHED' : event.state === 'retrying' ? 'RETRYING' : 'PENDING'}</span></td>
      <td>${Number(event.attempts) || 0}</td>
    </tr>`).join('');
}

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, (char) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[char]));
}

function renderStatus(data) {
  const {queues, dlqCount, consumersActive} = renderQueues(data.broker || {});
  $('#outbox-pending').textContent = data.outbox.pending;
  $('#outbox-published').textContent = data.outbox.published;
  $('#outbox-failed').textContent = data.outbox.failed;
  $('#kitchen-processed').textContent = data.consumers.kitchen.processed;
  $('#delivery-processed').textContent = data.consumers.delivery.processed;
  $('#saga-processed').textContent = data.consumers.saga.processed;
  $('#orders-total').textContent = data.orders.total;
  $('#kitchen-total').textContent = data.kitchen.total;
  $('#delivery-total').textContent = data.deliveries.total;
  $('#updated-at').textContent = `Обновлено ${fmtTime(data.generated_at)}`;
  renderEvents(data.outbox.recent);
  setPill('outbox', data.outbox.failed > 0 ? 'status-wait' : 'status-ok', data.outbox.failed > 0 ? 'RETRYING' : 'HEALTHY');
  setCheck('outbox', data.outbox.failed > 0 ? 'warn' : 'good', `Outbox: ${data.outbox.pending} pending / ${data.outbox.published} published`);
  setPill('consumers', consumersActive ? 'status-ok' : 'status-wait', consumersActive ? 'ACTIVE' : 'QUEUES');
  setPill('flow', 'status-ok', 'ACTIVE');
  setCheck('saga', data.consumers.saga.processed > 0 ? 'good' : 'warn', `Saga consumer: ${data.consumers.saga.processed} обработок`);
  const reliabilityOk = data.consumers.kitchen.processed > 0 && data.consumers.delivery.processed > 0;
  setCheck('reliability', reliabilityOk && dlqCount === 0 ? 'good' : dlqCount > 0 ? 'warn' : reliabilityOk ? 'good' : 'warn', `Inbox: ${data.consumers.kitchen.processed} kitchen / ${data.consumers.delivery.processed} delivery · DLQ ${dlqCount}`);
  $('#refresh-button').disabled = false;
}

function openLogin() {
  $('#login-modal').classList.remove('hidden');
  $('#login-error').textContent = '';
  $('#login-form').elements.email.focus();
}

function closeLogin() {
  $('#login-modal').classList.add('hidden');
}

async function loadStatus() {
  if (!accessToken()) {
    openLogin();
    return;
  }
  $('#refresh-button').disabled = true;
  try {
    const response = await fetch(API_URL, {headers: {Authorization: `Bearer ${accessToken()}`}});
    if (response.status === 401 || response.status === 403) {
      sessionStorage.removeItem(tokenKey);
      openLogin();
      $('#login-error').textContent = response.status === 403 ? 'Нужна учётная запись администратора.' : 'Сессия истекла. Войди снова.';
      return;
    }
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    renderStatus(await response.json());
  } catch (error) {
    setPill('broker', 'status-bad', 'API ERROR');
    $('#updated-at').textContent = `Не удалось загрузить состояние: ${error.message}`;
  } finally {
    $('#refresh-button').disabled = false;
  }
}

$('#login-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  const submit = event.currentTarget.querySelector('button[type="submit"]');
  submit.disabled = true;
  $('#login-error').textContent = '';
  try {
    const response = await fetch('/auth/login', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({email: form.get('email'), password: form.get('password')}),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || 'Не удалось войти');
    sessionStorage.setItem(tokenKey, result.access_token);
    closeLogin();
    await loadStatus();
  } catch (error) {
    $('#login-error').textContent = error.message;
  } finally {
    submit.disabled = false;
  }
});

$('#refresh-button').addEventListener('click', loadStatus);
$('#close-login').addEventListener('click', closeLogin);
$('#login-modal').addEventListener('click', (event) => {
  if (event.target.id === 'login-modal') closeLogin();
});
document.querySelectorAll('.expand').forEach((button) => button.addEventListener('click', () => {
  button.closest('.rubric-row').classList.toggle('expanded');
}));

if (!accessToken()) openLogin(); else loadStatus();
window.setInterval(() => {
  if (accessToken() && document.visibilityState === 'visible') loadStatus();
}, 15000);
