const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const TABLE_PAGE_SIZE = 10;
const state = {
  view: 'dashboard',
  loaded: new Set(),
  scanPage: 1,
  scanPages: 0,
  plansPage: 1,
  plansPages: 0,
  learningActivePage: 1,
  learningCompletedPage: 1,
  learningEventsPage: 1,
  learningPages: { active: 0, completed: 0, events: 0 },
  paperOrdersPage: 1,
  paperOrdersPages: 0,
  watchlistPage: 1,
  watchlistPages: 0,
  scanFiltersReady: false,
  dashboard: null,
};

const safe = (value) => String(value ?? '--').replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;' }[char]));
const num = (value) => Number(value || 0);
const money = (value) => `${Math.round(num(value)).toLocaleString('vi-VN')} đ`;
const pct = (value) => `${num(value) >= 0 ? '+' : ''}${num(value).toFixed(2)}%`;
const pnlCell = (value, percentage) => {
  const amount = num(value);
  const className = amount > 0 ? 'positive' : amount < 0 ? 'negative' : 'muted';
  const amountText = amount > 0 ? `+${money(amount)}` : money(amount);
  return `<span class="${className}">${amountText} (${pct(percentage)})</span>`;
};
const dateText = (value) => value ? String(value).replace('T', ' ').slice(0, 19) : '--';
const jsonList = (value) => Array.isArray(value) ? value : [];

function setPagination(prefix, info) {
  const page = info?.page || 1;
  const pages = info?.pages || 0;
  const pageSize = info?.page_size || TABLE_PAGE_SIZE;
  $(`#${prefix}-page`).textContent = pages ? `Trang ${page} / ${pages} · ${pageSize} dòng/trang` : 'Không có trang';
  $(`#${prefix}-prev`).disabled = page <= 1;
  $(`#${prefix}-next`).disabled = !pages || page >= pages;
}

async function api(path, options = {}) {
  const response = await fetch(path, { headers: { Accept: 'application/json', ...(options.body ? { 'Content-Type': 'application/json' } : {}) }, ...options });
  let payload = null;
  try { payload = await response.json(); } catch { payload = {}; }
  if (!response.ok) throw new Error(payload.detail || `API ${response.status}`);
  return payload;
}

function showToast(message, isError = false) {
  const toast = $('#toast');
  toast.textContent = message;
  toast.style.borderColor = isError ? 'rgba(255,123,131,.65)' : 'rgba(85,214,194,.55)';
  toast.classList.add('show');
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => toast.classList.remove('show'), 3200);
}

function setApiState(label, mode = 'ok') {
  $('#api-label').textContent = label;
  const dot = $('#api-status');
  dot.className = `status-dot ${mode === 'ok' ? '' : mode}`;
}

function renderMetricGrid(target, items) {
  $(target).classList.remove('skeleton-grid');
  $(target).innerHTML = items.map((item) => `<div class="metric"><span class="metric-label">${safe(item.label)}</span><strong class="${item.accent ? 'metric-accent' : ''}">${safe(item.value)}</strong><small>${safe(item.note)}</small></div>`).join('');
}

function renderTable(target, columns, rows, empty = 'Chưa có dữ liệu.') {
  const node = typeof target === 'string' ? $(target) : target;
  if (!rows || !rows.length) { node.innerHTML = `<div class="empty-table">${safe(empty)}</div>`; return; }
  node.innerHTML = `<table><thead><tr>${columns.map((column) => `<th>${safe(column.label)}</th>`).join('')}</tr></thead><tbody>${rows.map((row) => `<tr>${columns.map((column) => `<td>${column.render ? column.render(row) : safe(row[column.key])}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
}

function renderDashboardSummary(data) {
  state.dashboard = { ...(state.dashboard || {}), ...data };
  const balance = data.paper_balance || {};
  const scan = data.scan || {};
  const counts = data.counts || {};
  const paperCount = counts.paper_positions ?? (data.paper_positions || []).length;
  const trackedCount = counts.tracked ?? (data.tracked || []).length;
  renderMetricGrid('#metrics', [
    { label: 'Tổng tài sản paper', value: money(balance.total_equity), note: `${money(balance.cash)} tiền mặt`, accent: true },
    { label: 'Giá trị vị thế', value: money(balance.portfolio_value), note: `${paperCount} mã đang nắm giữ` },
    { label: 'Đang theo dõi', value: `${trackedCount} mã`, note: 'Chu kỳ tối đa 14 ngày' },
    { label: 'Kết quả scan', value: (scan.symbols_count || 0).toLocaleString('vi-VN'), note: scan.date ? `Run ${safe(scan.date)}${scan.is_current_date ? ' · hôm nay' : ' · dữ liệu gần nhất'}` : 'Chưa có scan' },
  ]);
  $('#dashboard-source').textContent = scan.provider_type ? `${scan.provider_type} · ${scan.is_synthetic ? 'synthetic' : 'real data'}` : 'Chưa có nguồn scan';
  $('#dashboard-time').textContent = `Cập nhật ${dateText(data.generated_at)}`;
  $('#top3-note').textContent = scan.is_current_date ? 'Đang cập nhật trong ngày' : (scan.date ? `Theo scan ${scan.date}` : 'Không có scan');
  const top3 = data.top3 || [];
  $('#top3').innerHTML = top3.length ? top3.map((item, index) => `<article class="top-card"><div class="top-row"><div><div class="symbol">${safe(item.symbol)}</div><small>${safe(item.exchange || '')} · #${index + 1}</small></div><span class="score">${num(item.rule_score).toFixed(1)} điểm</span></div><div class="price-line">Giá lưu gần nhất: <strong>${money(item.close_price)}</strong> <span class="${num(item.price_change) >= 0 ? 'positive' : 'negative'}">${pct(item.price_change)}</span></div><div class="signal">${safe(item.breakout_status || 'Đang đánh giá')} · RSI ${num(item.rsi).toFixed(1)} · Vol ${num(item.volume_ratio).toFixed(2)}x</div></article>`).join('') : '<div class="panel empty-table">Chưa có mã đạt tiêu chí Top 3 ở scan gần nhất.</div>';
  $('#paper-count').textContent = `${paperCount} mã`;
  $('#tracked-count').textContent = `${trackedCount} mã`;
}

function renderDashboardDetails(data) {
  state.dashboard = { ...(state.dashboard || {}), ...data };
  renderTable('#paper-table', [
    { label: 'Mã', render: (row) => `<strong class="table-symbol">${safe(row.symbol)}</strong>` },
    { label: 'SL', render: (row) => num(row.quantity).toLocaleString('vi-VN') },
    { label: 'Giá vốn', render: (row) => money(row.avg_buy_price) },
    { label: 'Giá thị trường', render: (row) => money(row.current_price) },
    { label: 'Lãi / Lỗ', render: (row) => pnlCell(row.unrealized_pnl, row.unrealized_pnl_pct) },
  ], data.paper_positions, 'Chưa có vị thế Paper Trading.');
  renderTable('#tracked-table', [
    { label: 'Mã', render: (row) => `<strong class="table-symbol">${safe(row.symbol)}</strong>` },
    { label: 'Ngày đề xuất', render: (row) => safe(row.recommendation_date) },
    { label: 'Giá vào', render: (row) => money(row.entry_price) },
    { label: 'Hiện tại', render: (row) => money(row.current_price) },
    { label: 'Lãi / Lỗ', render: (row) => `<span class="${num(row.return_pct) >= 0 ? 'positive' : 'negative'}">${pct(row.return_pct)}</span>` },
    { label: 'Tiến độ', render: (row) => `${safe(row.days_tracked)} / 14` },
  ], data.tracked, 'Chưa có mã đang theo dõi.');
  renderTable('#user-table', [
    { label: 'Mã', render: (row) => `<strong class="table-symbol">${safe(row.symbol)}</strong>` },
    { label: 'Số lượng', render: (row) => num(row.quantity).toLocaleString('vi-VN') },
    { label: 'Giá vốn TB', render: (row) => money(row.avg_buy_price) },
    { label: 'Giá thị trường', render: (row) => money(row.current_price) },
    { label: 'Lãi / Lỗ', render: (row) => pnlCell(row.unrealized_pnl, row.unrealized_pnl_pct) },
    { label: 'Ghi chú', render: (row) => safe(row.note || '--') },
  ], data.user_positions, 'Chưa có vị thế cá nhân.');
}

async function loadDashboard(force = false) {
  try {
    const refresh = force ? '?refresh=true' : '';
    const summary = await api(`/api/dashboard/summary${refresh}`);
    renderDashboardSummary(summary);
    setApiState('Kết nối ổn định', 'ok');
    try {
      const details = await api(`/api/dashboard/details${refresh}`);
      renderDashboardDetails(details);
      return { ...summary, ...details };
    } catch (error) {
      showToast(`Không tải được các bảng Dashboard: ${error.message}`, true);
      return summary;
    }
  } catch (error) {
    setApiState(`Lỗi: ${error.message}`, 'offline');
    showToast(`Không tải được Dashboard: ${error.message}`, true);
    throw error;
  }
}

function renderSession(data) {
  const session = data.session || {};
  $('#session-label').textContent = session.session_name || 'Chưa xác định phiên';
  const dot = $('#session-dot');
  dot.className = `status-dot ${session.is_trading_hour ? '' : 'loading'}`;
}

async function loadStatus() {
  try { renderSession(await api('/api/status')); } catch { $('#session-label').textContent = 'Không đọc được trạng thái phiên'; $('#session-dot').className = 'status-dot offline'; }
}

function updateDcaPreview() {
  const currentQuantity = Math.max(0, num($('#dca-current-qty').value));
  const currentPrice = Math.max(0, num($('#dca-current-price').value));
  const buyQuantity = Math.max(0, num($('#dca-buy-qty').value));
  const buyPrice = Math.max(0, num($('#dca-buy-price').value));
  const quantity = currentQuantity + buyQuantity;
  const total = currentQuantity * currentPrice + buyQuantity * buyPrice * 1.0015;
  const average = quantity ? Math.round(total / quantity / 10) * 10 : 0;
  $('#dca-result-price').textContent = money(average);
  $('#dca-result-qty').textContent = `${quantity.toLocaleString('vi-VN')} CP · phí 0,15% đã tính`;
}

function populateScanFilters(items, filters = {}) {
  if (state.scanFiltersReady) return;
  const exchanges = filters.exchanges?.length ? filters.exchanges : [...new Set(items.map((item) => item.exchange).filter(Boolean))].sort();
  const categories = filters.categories?.length ? filters.categories : [...new Set(items.map((item) => item.category).filter(Boolean))].sort();
  $('#scan-exchange').insertAdjacentHTML('beforeend', exchanges.map((value) => `<option value="${safe(value)}">${safe(value)}</option>`).join(''));
  $('#scan-category').insertAdjacentHTML('beforeend', categories.map((value) => `<option value="${safe(value)}">${safe(value)}</option>`).join(''));
  state.scanFiltersReady = true;
}

async function loadScan() {
  const params = new URLSearchParams({ page: state.scanPage, page_size: TABLE_PAGE_SIZE, exchange: $('#scan-exchange').value, category: $('#scan-category').value, min_score: $('#scan-min-score').value, sort_by: $('#scan-sort').value });
  try {
    const data = await api(`/api/scan?${params}`);
    populateScanFilters(data.items, data.filters);
    state.scanPages = data.pages || 0;
    $('#scan-count').textContent = `${(data.total || 0).toLocaleString('vi-VN')} mã`;
    $('#scan-page').textContent = data.pages ? `Trang ${data.page} / ${data.pages} · ${data.page_size} mã/trang` : 'Không có trang';
    $('#scan-prev').disabled = data.page <= 1;
    $('#scan-next').disabled = !data.pages || data.page >= data.pages;
    $('#scan-run-meta').innerHTML = `<span class="muted">Run ${safe(data.run?.run_id || '--')}</span><strong>${safe(dateText(data.run?.timestamp))}</strong>`;
    renderTable('#scan-table', [
      { label: 'Mã', render: (row) => `<strong class="table-symbol">${safe(row.symbol)}</strong>` },
      { label: 'Sàn', render: (row) => safe(row.exchange) },
      { label: 'Giá', render: (row) => money(row.close_price) },
      { label: 'Thay đổi', render: (row) => `<span class="${num(row.price_change) >= 0 ? 'positive' : 'negative'}">${pct(row.price_change)}</span>` },
      { label: 'Xu hướng', render: (row) => safe(row.trend) },
      { label: 'Điểm', render: (row) => `<strong>${num(row.rule_score).toFixed(1)}</strong>` },
      { label: 'RSI', render: (row) => num(row.rsi).toFixed(1) },
      { label: 'Vol', render: (row) => `${num(row.volume_ratio).toFixed(2)}x` },
      { label: 'Rủi ro', render: (row) => `<span class="${String(row.risk_level).toLowerCase().includes('high') ? 'negative' : ''}">${safe(row.risk_level)}</span>` },
    ], data.items, 'Không có mã phù hợp bộ lọc.');
  } catch (error) { $('#scan-table').innerHTML = `<div class="empty-table negative">${safe(error.message)}</div>`; }
}

async function loadPlans() {
  const data = await api(`/api/trade-plans?page=${state.plansPage}&page_size=${TABLE_PAGE_SIZE}`);
  state.plansPages = data.pages || 0;
  setPagination('plans', data);
  renderTable('#plans-table', [
    { label: 'Mã', render: (row) => `<strong class="table-symbol">${safe(row.symbol)}</strong>` },
    { label: 'Quyết định', render: (row) => safe(row.decision) },
    { label: 'Giá vào', render: (row) => money(row.entry_price) },
    { label: 'SL', render: (row) => money(row.stop_loss) },
    { label: 'TP1', render: (row) => money(row.take_profit_1) },
    { label: 'Khối lượng', render: (row) => num(row.quantity).toLocaleString('vi-VN') },
    { label: 'Cập nhật', render: (row) => dateText(row.created_at) },
  ], data.items, 'Chưa có trade plan.');
}

async function loadLearning() {
  const params = new URLSearchParams({
    active_page: state.learningActivePage,
    completed_page: state.learningCompletedPage,
    events_page: state.learningEventsPage,
    page_size: TABLE_PAGE_SIZE,
  });
  const data = await api(`/api/learning?${params}`);
  const pagination = data.pagination || {};
  state.learningPages = {
    active: pagination.active?.pages || 0,
    completed: pagination.completed?.pages || 0,
    events: pagination.events?.pages || 0,
  };
  setPagination('learning-active', pagination.active);
  setPagination('learning-completed', pagination.completed);
  setPagination('learning-events', pagination.events);
  const m = data.metrics || {};
  renderMetricGrid('#learning-metrics', [
    { label: 'Lệnh đã đóng', value: m.total_closed_trades || 0, note: `${m.wins || 0} thắng · ${m.losses || 0} thua` },
    { label: 'Win rate', value: `${num(m.win_rate_pct).toFixed(1)}%`, note: 'Tính từ lệnh đã ghi nhận', accent: true },
    { label: 'Lãi TB / lệnh thắng', value: pct(m.avg_win_pct), note: `Lỗ TB: ${pct(m.avg_loss_pct)}` },
    { label: 'Profit factor', value: num(m.profit_factor).toFixed(2), note: `Giữ trung bình ${num(m.avg_holding_days).toFixed(1)} ngày` },
  ]);
  renderTable('#learning-active', [{ label: 'Mã', render: (row) => `<strong class="table-symbol">${safe(row.symbol)}</strong>` }, { label: 'Ngày vào', key: 'recommendation_date' }, { label: 'Giá hiện tại', render: (row) => money(row.current_price) }, { label: 'P/L', render: (row) => `<span class="${num(row.return_pct) >= 0 ? 'positive' : 'negative'}">${pct(row.return_pct)}</span>` }, { label: 'SL / TP1', render: (row) => `${money(row.stop_loss)} / ${money(row.take_profit_1)}` }], data.active, 'Không có vị thế theo dõi đang mở.');
  $('#learning-insights').innerHTML = (data.insights || []).map((item) => `<div class="insight">${safe(item)}</div>`).join('') || '<div class="empty-table">Chưa có insight.</div>';
  renderTable('#learning-completed', [{ label: 'Mã', render: (row) => `<strong class="table-symbol">${safe(row.symbol)}</strong>` }, { label: 'Ngày đóng', key: 'closed_date' }, { label: 'Giá vào', render: (row) => money(row.entry_price) }, { label: 'Giá đóng', render: (row) => money(row.current_price) }, { label: 'Kết quả', render: (row) => `<span class="${num(row.return_pct) >= 0 ? 'positive' : 'negative'}">${safe(row.outcome)} · ${pct(row.return_pct)}</span>` }, { label: 'Bài học', render: (row) => safe(row.lesson_learned || row.post_mortem_reason || '--') }], data.completed, 'Chưa có lệnh đã đóng.');
  renderTable('#learning-events', [{ label: 'Thời gian', render: (row) => dateText(row.event_time) }, { label: 'Mã', render: (row) => `<strong class="table-symbol">${safe(row.symbol)}</strong>` }, { label: 'Sự kiện', key: 'event_type' }, { label: 'Giá', render: (row) => money(row.price) }, { label: 'Kết quả', render: (row) => `<span class="${num(row.return_pct) >= 0 ? 'positive' : 'negative'}">${safe(row.outcome)} · ${pct(row.return_pct)}</span>` }], data.events, 'Chưa có event bán paper được đối soát.');
}

function renderPaper(data, orders, users) {
  const b = data.balance || {};
  renderMetricGrid('#paper-metrics', [{ label: 'Tiền mặt', value: money(b.cash), note: 'Sau các lệnh filled' }, { label: 'Giá trị cổ phiếu', value: money(b.portfolio_value), note: `${data.items.length} mã` }, { label: 'NAV mô phỏng', value: money(b.total_equity), note: 'Vốn khởi tạo 100 triệu', accent: true }, { label: 'Lệnh đã ghi', value: orders.total || 0, note: 'Paper order ledger' }]);
  renderTable('#paper-page-table', [{ label: 'Mã', render: (row) => `<strong class="table-symbol">${safe(row.symbol)}</strong>` }, { label: 'SL', render: (row) => num(row.quantity).toLocaleString('vi-VN') }, { label: 'Giá mua TB', render: (row) => money(row.avg_buy_price) }, { label: 'Giá thị trường', render: (row) => money(row.current_price) }, { label: 'Lãi / Lỗ', render: (row) => pnlCell(row.unrealized_pnl, row.unrealized_pnl_pct) }], data.items, 'Chưa có vị thế paper.');
  renderTable('#paper-orders', [{ label: 'Thời gian', render: (row) => dateText(row.created_at) }, { label: 'Mã', render: (row) => `<strong class="table-symbol">${safe(row.symbol)}</strong>` }, { label: 'Chiều', render: (row) => `<span class="${row.side === 'BUY' ? 'positive' : 'negative'}">${safe(row.side)}</span>` }, { label: 'SL', render: (row) => num(row.quantity).toLocaleString('vi-VN') }, { label: 'Giá', render: (row) => money(row.price) }, { label: 'Trạng thái', key: 'status' }], orders.items, 'Chưa có lệnh paper.');
  renderTable('#personal-page-table', [{ label: 'Mã', render: (row) => `<strong class="table-symbol">${safe(row.symbol)}</strong>` }, { label: 'SL', render: (row) => num(row.quantity).toLocaleString('vi-VN') }, { label: 'Giá vốn TB', render: (row) => money(row.avg_buy_price) }, { label: 'Giá thị trường', render: (row) => money(row.current_price) }, { label: 'Lãi / Lỗ', render: (row) => pnlCell(row.unrealized_pnl, row.unrealized_pnl_pct) }, { label: 'Ghi chú', render: (row) => safe(row.note || '--') }], users.items, 'Chưa có danh mục cá nhân.');
}

async function loadPaper() {
  const [positions, orders, users] = await Promise.all([
    api('/api/paper/positions'),
    api(`/api/paper/orders?page=${state.paperOrdersPage}&page_size=${TABLE_PAGE_SIZE}`),
    api('/api/user/positions'),
  ]);
  state.paperOrdersPages = orders.pages || 0;
  setPagination('paper-orders', orders);
  renderPaper(positions, orders, users);
}

function renderTechnical(data) {
  const item = data.item;
  const factors = jsonList(item.positive_factors);
  const risks = jsonList(item.risk_factors);
  $('#technical-result').className = 'panel technical-result';
  $('#technical-result').innerHTML = `<div class="panel-head"><div><p class="kicker">${safe(item.exchange || '')} · ${safe(item.data_timestamp || 'stored scan')}</p><h2>${safe(item.symbol)} · ${safe(item.category || 'Scan result')}</h2></div><span class="badge">${num(item.rule_score).toFixed(1)} điểm</span></div><div class="technical-card"><div class="technical-stat"><span>Giá lưu gần nhất</span><strong>${money(item.close_price)}</strong></div><div class="technical-stat"><span>Thay đổi</span><strong class="${num(item.price_change) >= 0 ? 'positive' : 'negative'}">${pct(item.price_change)}</strong></div><div class="technical-stat"><span>RSI (14)</span><strong>${num(item.rsi).toFixed(1)}</strong></div><div class="technical-stat"><span>Volume ratio</span><strong>${num(item.volume_ratio).toFixed(2)}x</strong></div></div><div class="factor-columns"><div class="factor-box"><h3 class="positive">Động lực tích cực</h3><ul>${(factors.length ? factors : ['Chưa ghi nhận yếu tố nổi bật']).map((x) => `<li>${safe(x)}</li>`).join('')}</ul></div><div class="factor-box"><h3 class="negative">Yếu tố cảnh báo</h3><ul>${(risks.length ? risks : ['Chưa ghi nhận cảnh báo trong scan lưu']).map((x) => `<li>${safe(x)}</li>`).join('')}</ul></div></div>`;
}

async function loadModels() {
  const data = await api('/api/models');
  renderTable('#models-table', [{ label: 'Horizon', render: (row) => `${safe(row.horizon)} ngày` }, { label: 'Model ID', key: 'model_id' }, { label: 'Huấn luyện', key: 'trained_at' }, { label: 'Mẫu test', key: 'metrics' }, { label: 'File', key: 'filepath' }], data.items.map((row) => ({ ...row, metrics: row.metrics?.total_test_samples || row.train_samples || '--' })), 'Chưa có model trong registry.');
}

async function loadWatchlist() {
  const data = await api(`/api/watchlist?page=${state.watchlistPage}&page_size=${TABLE_PAGE_SIZE}`);
  state.watchlistPages = data.pages || 0;
  setPagination('watchlist', data);
  $('#watchlist-count').textContent = `${data.total || 0} mã`;
  renderTable('#watchlist-table', [{ label: 'Mã', render: (row) => `<strong class="table-symbol">${safe(row.symbol)}</strong>` }, { label: 'Ngày thêm', render: (row) => dateText(row.added_at) }, { label: 'Ghi chú', render: (row) => safe(row.notes || '--') }, { label: '', render: (row) => `<button class="button button-quiet watch-delete" data-symbol="${safe(row.symbol)}" type="button">Bỏ theo dõi</button>` }], data.items, 'Watchlist đang trống.');
  $$('.watch-delete').forEach((button) => button.addEventListener('click', async () => { try { await api(`/api/watchlist/${encodeURIComponent(button.dataset.symbol)}`, { method: 'DELETE' }); await loadWatchlist(); showToast(`Đã bỏ ${button.dataset.symbol} khỏi watchlist`); } catch (error) { showToast(error.message, true); } }));
}

async function loadView(view) {
  if (view === 'dashboard') return loadDashboard();
  if (state.loaded.has(view) && view !== 'scan') return;
  if (view === 'scan') { await Promise.all([loadScan(), loadPlans()]); }
  if (view === 'learning') await loadLearning();
  if (view === 'paper') await loadPaper();
  if (view === 'backtest') await loadModels();
  if (view === 'watchlist') await loadWatchlist();
  state.loaded.add(view);
}

function navigate(view) {
  state.view = view;
  $$('.nav-item').forEach((button) => button.classList.toggle('active', button.dataset.view === view));
  $$('[data-view-panel]').forEach((panel) => panel.classList.toggle('active', panel.dataset.viewPanel === view));
  loadView(view).catch((error) => showToast(error.message, true));
  history.replaceState(null, '', `#${view}`);
}

function bindEvents() {
  $$('.nav-item').forEach((button) => button.addEventListener('click', () => navigate(button.dataset.view)));
  $$('[data-go]').forEach((button) => button.addEventListener('click', () => navigate(button.dataset.go)));
  $('#refresh-btn').addEventListener('click', async () => { state.loaded.delete(state.view); if (state.view === 'dashboard') await loadDashboard(true); else await loadView(state.view); showToast('Đã cập nhật dữ liệu'); });
  ['dca-current-qty', 'dca-current-price', 'dca-buy-qty', 'dca-buy-price'].forEach((id) => $(`#${id}`).addEventListener('input', updateDcaPreview));
  $('#scan-apply').addEventListener('click', () => { state.scanPage = 1; loadScan(); });
  $('#scan-prev').addEventListener('click', () => { if (state.scanPage > 1) { state.scanPage -= 1; loadScan(); } });
  $('#scan-next').addEventListener('click', () => { if (state.scanPage < state.scanPages) { state.scanPage += 1; loadScan(); } });
  $('#plans-prev').addEventListener('click', () => { if (state.plansPage > 1) { state.plansPage -= 1; loadPlans(); } });
  $('#plans-next').addEventListener('click', () => { if (state.plansPage < state.plansPages) { state.plansPage += 1; loadPlans(); } });
  $('#learning-active-prev').addEventListener('click', () => { if (state.learningActivePage > 1) { state.learningActivePage -= 1; loadLearning(); } });
  $('#learning-active-next').addEventListener('click', () => { if (state.learningActivePage < state.learningPages.active) { state.learningActivePage += 1; loadLearning(); } });
  $('#learning-completed-prev').addEventListener('click', () => { if (state.learningCompletedPage > 1) { state.learningCompletedPage -= 1; loadLearning(); } });
  $('#learning-completed-next').addEventListener('click', () => { if (state.learningCompletedPage < state.learningPages.completed) { state.learningCompletedPage += 1; loadLearning(); } });
  $('#learning-events-prev').addEventListener('click', () => { if (state.learningEventsPage > 1) { state.learningEventsPage -= 1; loadLearning(); } });
  $('#learning-events-next').addEventListener('click', () => { if (state.learningEventsPage < state.learningPages.events) { state.learningEventsPage += 1; loadLearning(); } });
  $('#paper-orders-prev').addEventListener('click', () => { if (state.paperOrdersPage > 1) { state.paperOrdersPage -= 1; loadPaper(); } });
  $('#paper-orders-next').addEventListener('click', () => { if (state.paperOrdersPage < state.paperOrdersPages) { state.paperOrdersPage += 1; loadPaper(); } });
  $('#watchlist-prev').addEventListener('click', () => { if (state.watchlistPage > 1) { state.watchlistPage -= 1; loadWatchlist(); } });
  $('#watchlist-next').addEventListener('click', () => { if (state.watchlistPage < state.watchlistPages) { state.watchlistPage += 1; loadWatchlist(); } });
  $('#technical-form').addEventListener('submit', async (event) => { event.preventDefault(); const symbol = $('#technical-symbol').value.trim().toUpperCase(); $('#technical-message').textContent = 'Đang đọc dữ liệu lưu...'; try { renderTechnical(await api(`/api/technical/${encodeURIComponent(symbol)}`)); $('#technical-message').textContent = 'Đã đọc từ PostgreSQL scan_results.'; } catch (error) { $('#technical-message').textContent = error.message; $('#technical-message').className = 'form-message error'; } });
  $('#paper-order-form').addEventListener('submit', async (event) => { event.preventDefault(); const message = $('#paper-order-message'); message.className = 'form-message'; message.textContent = 'Đang ghi lệnh...'; try { const payload = { symbol: $('#paper-symbol').value, side: $('#paper-side').value, quantity: Number($('#paper-qty').value), price: Number($('#paper-price').value) }; const result = await api('/api/paper/orders', { method: 'POST', body: JSON.stringify(payload) }); message.className = 'form-message success'; message.textContent = `${result.side} ${result.quantity} ${result.symbol} đã FILLED tại ${money(result.price)}.`; state.paperOrdersPage = 1; state.loaded.delete('paper'); await loadPaper(); await loadDashboard(true); } catch (error) { message.className = 'form-message error'; message.textContent = error.message; } });
  $('#backtest-form').addEventListener('submit', async (event) => { event.preventDefault(); const message = $('#backtest-message'); const resultNode = $('#backtest-result'); message.className = 'form-message'; message.textContent = 'Backtest đang chạy; đây là tác vụ nặng, không đóng tab...'; resultNode.innerHTML = ''; try { const result = await api('/api/backtest', { method: 'POST', body: JSON.stringify({ capital: Number($('#backtest-capital').value), holding_period: Number($('#backtest-hold').value), score_threshold: Number($('#backtest-threshold').value) }) }); message.className = 'form-message success'; message.textContent = `Hoàn tất ${result.trades.length} giao dịch trong ledger kết quả.`; const m = result.metrics || {}; resultNode.innerHTML = `<div class="metric-grid"><div class="metric"><span class="metric-label">Total return</span><strong>${safe(m.total_return_pct)}%</strong></div><div class="metric"><span class="metric-label">Win rate</span><strong>${safe(m.win_rate_pct)}%</strong></div><div class="metric"><span class="metric-label">Max drawdown</span><strong>${safe(m.max_drawdown_pct)}%</strong></div><div class="metric"><span class="metric-label">Sharpe</span><strong>${safe(m.sharpe_ratio)}</strong></div></div>`; } catch (error) { message.className = 'form-message error'; message.textContent = error.message; } });
  $('#watchlist-form').addEventListener('submit', async (event) => { event.preventDefault(); const message = $('#watchlist-message'); message.className = 'form-message'; try { await api('/api/watchlist', { method: 'POST', body: JSON.stringify({ symbol: $('#watchlist-symbol').value, notes: $('#watchlist-note').value }) }); $('#watchlist-symbol').value = ''; $('#watchlist-note').value = ''; state.watchlistPage = 1; message.className = 'form-message success'; message.textContent = 'Đã lưu vào watchlist.'; await loadWatchlist(); } catch (error) { message.className = 'form-message error'; message.textContent = error.message; } });
}

document.addEventListener('DOMContentLoaded', async () => {
  bindEvents();
  updateDcaPreview();
  const initialView = location.hash.replace('#', '') || 'dashboard';
  navigate(['dashboard', 'scan', 'learning', 'paper', 'technical', 'backtest', 'watchlist'].includes(initialView) ? initialView : 'dashboard');
  loadStatus();
  setInterval(loadStatus, 60_000);
  setInterval(() => { if (state.view === 'dashboard') loadDashboard(); }, 15_000);
});
