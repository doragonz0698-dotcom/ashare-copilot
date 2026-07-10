const stateUrl = "/api/state";
const watchlistUrl = "/api/watchlist";
const candidatesUrl = "/api/candidates";
const candidateReviewUrl = "/api/candidates/review";
const candidateReviewsUrl = "/api/candidate-reviews";
const researchStatusUrl = "/api/research-status";
const researchRunStatusUrl = "/api/research-run-status";
const premarketReadinessUrl = "/api/premarket-readiness";
const preopenControlUrl = "/api/preopen-control";
const preopenOfficialJobUrl = "/api/local-jobs/preopen-official";
const premarketJobUrl = "/api/local-jobs/premarket";
const researchExpandJobUrl = "/api/local-jobs/research-expand";
const postmarketReviewJobUrl = "/api/local-jobs/postmarket-review";
const reportLibraryUrl = "/api/report-library";
const reportDocumentUrl = "/api/report-document";
const postmarketAccountReportUrl = "/api/postmarket-account-report";
const goalProgressUrl = "/api/goal-progress";
const goalCompletionSummaryUrl = "/api/goal-completion-summary";
const decisionChainAuditUrl = "/api/decision-chain-audit";
const todayActionsUrl = "/api/today-actions";
const analysisContextUrl = "/api/analysis-context";
const scheduleStatusUrl = "/api/schedule-status";
const holdingsStatusUrl = "/api/holdings-status";
const holdingsImportUrl = "/api/holdings-import";
const holdingsImportPreviewUrl = "/api/holdings-import/preview";
const holdingsImportTemplateUrl = "/api/holdings-import/template";
const premarketBriefUrl = "/api/premarket-brief";
const externalNotesStatusUrl = "/api/external-notes-status";
const premarketNewsConfigUrl = "/api/premarket-news-config";
const premarketNewsQueryPreviewUrl = "/api/premarket-news-query-preview";
const riskProfileUrl = "/api/risk-profile";
const positionAdviceUrl = "/api/position-advice";
const portfolioRecommendationsUrl = "/api/portfolio-recommendations";
const portfolioWatchlistAddUrl = "/api/portfolio/watchlist-add";
const tradingMemoryStatusUrl = "/api/trading-memory-status";
const tradingMemoryArchiveHoldingsUrl = "/api/trading-memory/archive-holdings";
const tradingMemoryRecordPortfolioReviewUrl = "/api/trading-memory/record-portfolio-review";
const tradingMemoryRecordOutcomeReviewUrl = "/api/trading-memory/record-outcome-review";
const dailyPlanUrl = "/api/daily-plan";
const activityRefreshUrl = "/api/activity-refresh";
const clearEventsUrl = "/api/events/clear";
const holdingsExampleCsv = [
  "code,name,position,available_position,cost_price,market_value,frozen_position",
  "300059.SZ,东方财富,1000,1000,21.00,21450.00,0",
  "002384.SZ,东山精密,500,500,25.20,12950.00,0",
  "600338.SH,西藏珠峰,800,800,12.80,10000.00,0",
].join("\n");
let latestStocks = [];
let latestCandidates = [];
let latestVisibleCandidates = [];
let latestCandidateMetadata = {};
let latestPortfolioRecommendations = {};
let latestVisiblePortfolioItems = [];
let latestTradingMemoryStatus = {};
let latestPremarketBriefMarkdown = "";
let latestPremarketNewsQueryPreview = {};
let latestPreopenOfficialJob = {};
let latestPremarketJob = {};
let latestResearchExpandJob = {};
let latestPostmarketReviewJob = {};
let latestReportLibraryData = {};
let reportLibraryFilter = "all";
let reportLibrarySelectedPath = "";
let latestDailyPlanData = {};
let dailyPlanRefreshInFlight = false;
let latestHoldingsStatusData = {};
let latestHoldingsPreviewData = {};
let latestHoldingsTemplateData = {};
let latestRawEvents = [];
let latestEventScopeMeta = {};
const eventFilterDefaultVersion = "20260710-event-split-recommended-default";
const heldOnlySuppressedEventTypes = new Set(["planned_buy"]);
let eventFilter = "recommended";
let knownStockNames = {};
let candidateFilter = "pending";
let candidateScoreFilter = "all";
let candidateTagFilter = "all";
let portfolioFilter = "attention";
let dailyPlanFilter = "core";
let editorDirty = false;
let preopenOfficialJobPollTimer = null;
let premarketJobPollTimer = null;
let researchExpandJobPollTimer = null;
let postmarketReviewJobPollTimer = null;
let currentDashboardView = "overview";

const dashboardViewPanels = {
  overview: [".metrics", ".preopen-control-panel", ".holdings-panel", ".daily-plan-panel", ".market-grid", ".quotes-panel", ".events-panel"],
  preopen: [".preopen-control-panel"],
  goals: [".goal-progress-panel"],
  audit: [".decision-audit-panel"],
  actions: [".today-actions-panel"],
  postmarket: [".trading-memory-panel"],
  reports: [".report-library-panel"],
  holdings: [".holdings-panel"],
  plan: [".daily-plan-panel"],
  portfolio: [".portfolio-panel"],
  risk: [".advice-panel"],
  candidates: [".candidates-panel"],
  candidateHistory: [".candidate-history-panel"],
  readiness: [".readiness-panel"],
  researchRun: [".research-run-panel"],
  schedule: [".schedule-panel"],
  premarket: [".premarket-panel"],
  external: [".external-notes-panel"],
  quotes: [".market-grid", ".quotes-panel"],
  events: [".market-grid", ".events-panel"],
  memory: [".trading-memory-panel"],
  settings: [".editor-panel"],
};

try {
  candidateFilter = window.localStorage.getItem("candidateFilter") || candidateFilter;
  candidateScoreFilter = window.localStorage.getItem("candidateScoreFilter") || candidateScoreFilter;
  candidateTagFilter = window.localStorage.getItem("candidateTagFilter") || candidateTagFilter;
  portfolioFilter = window.localStorage.getItem("portfolioFilter") || portfolioFilter;
  const savedEventFilter = window.localStorage.getItem("eventFilter");
  const savedEventFilterDefaultVersion = window.localStorage.getItem("eventFilterDefaultVersion");
  if (savedEventFilterDefaultVersion !== eventFilterDefaultVersion) {
    eventFilter = "recommended";
    window.localStorage.setItem("eventFilter", eventFilter);
  } else {
    eventFilter = savedEventFilter || eventFilter;
  }
  window.localStorage.setItem("eventFilterDefaultVersion", eventFilterDefaultVersion);
} catch (error) {
  candidateFilter = "pending";
  candidateScoreFilter = "all";
  candidateTagFilter = "all";
  portfolioFilter = "attention";
  eventFilter = "recommended";
}
if (!["pending", "accepted", "rejected", "all"].includes(candidateFilter)) {
  candidateFilter = "pending";
}
if (!["all", "high", "medium", "watch"].includes(candidateScoreFilter)) {
  candidateScoreFilter = "all";
}
if (!["all", "trend", "strength", "liquidity", "volatility", "heat", "risk"].includes(candidateTagFilter)) {
  candidateTagFilter = "all";
}
if (!["attention", "holdings", "candidates", "all"].includes(portfolioFilter)) {
  portfolioFilter = "attention";
}
if (!["all", "recommended", "held"].includes(eventFilter)) {
  eventFilter = "recommended";
}

try {
  currentDashboardView = window.localStorage.getItem("dashboardView") || currentDashboardView;
} catch (error) {
  currentDashboardView = "overview";
}
if (!Object.prototype.hasOwnProperty.call(dashboardViewPanels, currentDashboardView) && currentDashboardView !== "all") {
  currentDashboardView = "overview";
}

function initDashboardNavigation() {
  applyDashboardView(currentDashboardView);
}

function applyDashboardView(view) {
  const nextView = Object.prototype.hasOwnProperty.call(dashboardViewPanels, view) || view === "all" ? view : "overview";
  currentDashboardView = nextView;
  try {
    window.localStorage.setItem("dashboardView", currentDashboardView);
  } catch (error) {
    // Menu selection still works for this session.
  }
  document.body.dataset.dashboardView = currentDashboardView;
  document.querySelectorAll("[data-dashboard-view]").forEach((button) => {
    button.classList.toggle("active", (button.dataset.dashboardView || "") === currentDashboardView);
  });
  const managed = new Set();
  Object.values(dashboardViewPanels).forEach((selectors) => {
    selectors.forEach((selector) => {
      document.querySelectorAll(selector).forEach((node) => managed.add(node));
    });
  });
  if (currentDashboardView === "all") {
    managed.forEach((node) => node.classList.remove("dashboard-hidden"));
    return;
  }
  const visible = new Set();
  (dashboardViewPanels[currentDashboardView] || []).forEach((selector) => {
    document.querySelectorAll(selector).forEach((node) => visible.add(node));
  });
  managed.forEach((node) => {
    node.classList.toggle("dashboard-hidden", !visible.has(node));
  });
}

function dashboardViewForElement(node) {
  if (!node) return "";
  const matches = [];
  Object.entries(dashboardViewPanels).forEach(([view, selectors]) => {
    if (view === "overview") return;
    for (const selector of selectors) {
      if (node.matches && node.matches(selector)) {
        matches.push(view);
        return;
      }
    }
  });
  return matches[0] || "overview";
}

function fmtNumber(value, digits = 3) {
  const num = Number(value);
  if (!Number.isFinite(num) || num <= 0) return "--";
  return num.toFixed(digits);
}

function fmtSignedNumber(value, digits = 2) {
  const num = Number(value);
  if (!Number.isFinite(num)) return "--";
  return num.toFixed(digits);
}

const chinaDateTimeFormatter = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hour12: false,
});
const chinaTimeLabel = "中国大陆时间/北京时间";

function fmtTime(value) {
  if (!value) return "--";
  const text = String(value).trim();
  const parsed = parseTimeValue(text);
  if (parsed) return formatChinaDateTime(parsed);
  return text.slice(0, 19).replace("T", " ");
}

function fmtChinaTimeWithZone(value) {
  const text = fmtTime(value);
  if (!text || text === "--") return text;
  return `${text} ${chinaTimeLabel}`;
}

function fmtChinaTimestamp(value, label = "更新") {
  if (!value) return "--";
  return `${label} ${fmtTime(value)} ${chinaTimeLabel}`;
}

function fmtTimeWithChinaLabel(value) {
  const text = fmtTime(value);
  if (!text || text === "--") return text;
  return `${text}（${chinaTimeLabel}）`;
}

function fmtTaskSchedulerTime(value) {
  if (!value) return "--";
  const text = String(value).trim();
  if (!text || text === "--" || text.toUpperCase() === "N/A") return text || "--";
  const parsedAsLocal = new Date(text);
  if (!Number.isNaN(parsedAsLocal.getTime())) {
    return formatChinaDateTime(parsedAsLocal);
  }
  return fmtTime(text);
}

function isTaskSchedulerNeverTime(value) {
  const text = String(value || "").trim();
  return !text || text === "--" || text.toUpperCase() === "N/A" || text.includes("11/30/1999") || text.includes("1899") || text.includes("1601");
}

function fmtScheduleChinaTime(chinaValue, rawValue) {
  if (chinaValue) return fmtTime(chinaValue);
  if (isTaskSchedulerNeverTime(rawValue)) return "--";
  return fmtTaskSchedulerTime(rawValue);
}

function scheduleRawNote(rawValue) {
  if (isTaskSchedulerNeverTime(rawValue)) return "";
  return rawValue ? `Windows ${rawValue}` : "";
}

function parseTimeValue(text) {
  if (!text) return null;
  const compactMatch = text.match(/^(\d{4})(\d{2})(\d{2})[ T]?(\d{2}):?(\d{2}):?(\d{2})/);
  if (compactMatch) {
    const [, year, month, day, hour, minute, second] = compactMatch;
    const compactDate = new Date(`${year}-${month}-${day}T${hour}:${minute}:${second}+08:00`);
    if (!Number.isNaN(compactDate.getTime())) return compactDate;
  }
  let normalized = text.replace(" ", "T");
  if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?$/.test(normalized)) {
    normalized = `${normalized}+08:00`;
  }
  const date = new Date(normalized);
  if (Number.isNaN(date.getTime())) return null;
  return date;
}

function formatChinaDateTime(date) {
  const parts = chinaDateTimeFormatter.formatToParts(date).reduce((memo, part) => {
    memo[part.type] = part.value;
    return memo;
  }, {});
  return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}:${parts.second}`;
}

function classForChange(value) {
  const num = Number(value);
  if (!Number.isFinite(num) || Math.abs(num) < 0.001) return "flat";
  return num > 0 ? "up" : "down";
}

function changeText(value) {
  const num = Number(value);
  if (!Number.isFinite(num)) return "--";
  const prefix = num > 0 ? "+" : "";
  return `${prefix}${num.toFixed(2)}%`;
}

function pctText(value) {
  const num = Number(value);
  if (!Number.isFinite(num)) return "--";
  return `${num.toFixed(1)}%`;
}

function intText(value) {
  const num = Number(value);
  if (!Number.isFinite(num)) return "0";
  return String(Math.trunc(num));
}

function setText(id, value) {
  const node = document.getElementById(id);
  if (node) node.textContent = value;
}

function marketAccessBoardsText(marketAccess) {
  const boards = Array.isArray((marketAccess || {}).restricted_boards)
    ? (marketAccess || {}).restricted_boards.filter(Boolean)
    : [];
  return boards.length ? boards.join("、") : "受限板块";
}

function marketAccessFilterText(marketAccess) {
  const count = Number((marketAccess || {}).filtered_count || 0);
  if (!Number.isFinite(count) || count <= 0) return "";
  return ` · 已屏蔽${intText(count)}只${marketAccessBoardsText(marketAccess)}`;
}

function rememberStockNames(items) {
  (items || []).forEach((item) => {
    const code = normalizeStockCode((item || {}).code);
    const name = String((item || {}).name || "").trim();
    if (code && isReadableStockName(name, code)) {
      knownStockNames[code] = name;
    }
  });
}

function isReadableStockName(name, code) {
  const text = String(name || "").trim();
  if (!text) return false;
  const normalizedCode = normalizeStockCode(code);
  if (normalizedCode && text.toUpperCase() === normalizedCode) return false;
  return !/^\d{6}\.(SZ|SH|BJ)$/i.test(text);
}

function displayStockName(item, fallback = "名称待补") {
  const data = item || {};
  const code = normalizeStockCode(data.code);
  const rawName = String(data.name || "").trim();
  if (isReadableStockName(rawName, code)) return rawName;
  if (code && knownStockNames[code]) return knownStockNames[code];
  return fallback;
}

function displayCodeName(item) {
  const code = normalizeStockCode((item || {}).code) || "--";
  return `${code} ${displayStockName(item)}`;
}

function renderPositionAdvice(data) {
  const body = document.getElementById("adviceBody");
  if (!body) return;
  const profile = data.profile || {};
  rememberStockNames(data.items || []);
  renderRiskProfileEditor(profile, data || {});
  setText(
    "adviceProfile",
    `风险测算 · 资金${fmtNumber(profile.capital, 0)} · 单票${pctText(profile.max_single_position_pct)} · 单笔风险${pctText(profile.risk_per_trade_pct)} · 持仓${holdingsSnapshotText(data.holdings_snapshot)} · 推荐股数只看持仓计划`,
  );

  if (document.activeElement && document.activeElement.closest("#dailyPlanBody")) {
    return;
  }

  const items = data.items || [];
  if (items.length === 0) {
    body.innerHTML = `<tr><td colspan="10" class="empty">暂无观察池风险测算</td></tr>`;
    return;
  }

  body.innerHTML = items.map((item) => {
    const rr = Number(item.reward_to_risk);
    const rrText = Number.isFinite(rr) ? rr.toFixed(2) : "--";
    const source = item.stop_source === "watchlist" ? "手填" : "默认";
    return `
      <tr>
        <td>${escapeHtml(item.code || "--")}</td>
        <td>${escapeHtml(displayStockName(item))}</td>
        <td class="price">${fmtNumber(item.price || (item.quote || {}).latest_price)}</td>
        <td>${escapeHtml(item.price_zone || "--")}</td>
        <td>${fmtNumber(item.stop_price, 2)} <span class="muted">(${source})</span></td>
        <td>${sharesText(item.total_share_cap)} / ${pctText(item.cap_pct)}</td>
        <td>${sharesText(item.current_shares)} / ${pctText(item.position_pct)}</td>
        <td>${renderObservationPoolBuyScope(item)}</td>
        <td>${rrText}</td>
        <td>${escapeHtml(observationPoolAdviceMessage(item))} <span class="muted">(${holdingSourceText(item.holding_source)})</span></td>
      </tr>
    `;
  }).join("");
}

function renderObservationPoolBuyScope(item) {
  const data = item || {};
  const boundary = data.recommendation_boundary || "观察池不生成推荐买入股数；股数只在精选持仓推荐行生成。";
  return `
    <div class="scope-note" title="${escapeAttr(boundary)}">
      <strong>持仓计划生成</strong>
      <small>观察池不出股数</small>
    </div>
  `;
}

function observationPoolAdviceMessage(item) {
  const data = item || {};
  return data.message
    || data.recommendation_boundary
    || "观察池只做风险测算；推荐买入股数只看精选持仓计划里的推荐持仓。";
}

function renderRiskProfileEditor(profile, payload = {}) {
  if (!profile || !document.getElementById("riskProfileEditor")) return;
  if (document.activeElement && document.activeElement.closest("#riskProfileEditor")) return;
  renderRiskCapitalSource(payload);
  setInputValue("riskMaxSingleInput", profile.max_single_position_pct);
  setInputValue("riskPerTradeInput", profile.risk_per_trade_pct);
  setInputValue("riskDefaultStopInput", profile.default_stop_loss_pct);
  setInputValue("riskRoundLotInput", profile.round_lot);
  setInputValue("riskNotesInput", profile.notes || "");
}

function renderRiskCapitalSource(payload) {
  const node = document.getElementById("riskCapitalSource");
  if (!node) return;
  const effective = (payload || {}).effective_profile || (payload || {}).profile || {};
  const holdings = (payload || {}).holdings_snapshot || {};
  const capital = Number(effective.capital);
  const cash = Number(effective.available_cash);
  if (holdings.available && Number.isFinite(capital) && capital > 0) {
    node.textContent = `资金来源：QMT 只读持仓扫描 · 总资产 ${fmtNumber(capital, 0)} · 可用资金 ${fmtNumber(cash, 0)} · ${fmtTime(holdings.timestamp)}`;
    node.classList.remove("warning");
    return;
  }
  const fallbackCapital = Number(((payload || {}).profile || {}).capital);
  node.textContent = `资金来源：等待今日持仓快照；暂用本地保底资金 ${fmtNumber(fallbackCapital, 0)} 计算。`;
  node.classList.add("warning");
}

function setInputValue(id, value) {
  const node = document.getElementById(id);
  if (!node) return;
  node.value = value === undefined || value === null ? "" : String(value);
}

const premarketNewsConfigInputs = {
  extra_market_queries: "newsExtraMarketQueriesInput",
  extra_risk_queries: "newsExtraRiskQueriesInput",
  extra_sector_terms: "newsExtraSectorTermsInput",
  extra_company_terms: "newsExtraCompanyTermsInput",
  source_allowlist: "newsSourceAllowlistInput",
  source_blocklist: "newsSourceBlocklistInput",
  title_allowlist: "newsTitleAllowlistInput",
  title_blocklist: "newsTitleBlocklistInput",
};

function renderPremarketNewsConfigEditor(config) {
  const editor = document.getElementById("premarketNewsConfigEditor");
  if (!editor) return;
  if (document.activeElement && document.activeElement.closest("#premarketNewsConfigEditor")) return;
  Object.entries(premarketNewsConfigInputs).forEach(([field, id]) => {
    setInputValue(id, listToTextarea((config || {})[field]));
  });
}

async function refreshPremarketNewsConfig() {
  try {
    const response = await fetch(premarketNewsConfigUrl, { cache: "no-store" });
    const data = await response.json();
    renderPremarketNewsConfigEditor((data || {}).config || {});
    const status = data.loaded ? "已加载本地配置" : "暂无配置，使用默认";
    setPremarketNewsConfigStatus(status, data.error ? "error" : "");
  } catch (error) {
    setPremarketNewsConfigStatus("盘前新闻配置暂不可用", "error");
  }
}

async function savePremarketNewsConfig() {
  const button = document.getElementById("savePremarketNewsConfigBtn");
  const config = {};
  Object.entries(premarketNewsConfigInputs).forEach(([field, id]) => {
    config[field] = textareaToList(inputValue(id));
  });
  if (button) button.disabled = true;
  setPremarketNewsConfigStatus("保存中...");
  try {
    const response = await fetch(premarketNewsConfigUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ config }),
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || "保存失败");
    }
    renderPremarketNewsConfigEditor(payload.config || {});
    setPremarketNewsConfigStatus("已保存，下次采集生效", "ok");
    await refreshPremarketNewsQueryPreview();
    await refreshExternalNotesStatus();
    await refreshPremarketReadiness();
    await refreshTodayActions();
  } catch (error) {
    setPremarketNewsConfigStatus(error.message || String(error), "error");
  } finally {
    if (button) button.disabled = false;
  }
}

function listToTextarea(values) {
  return Array.isArray(values) ? values.join("\n") : "";
}

function textareaToList(value) {
  return String(value || "")
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
}

function setPremarketNewsConfigStatus(text, kind = "") {
  const node = document.getElementById("premarketNewsConfigStatus");
  if (!node) return;
  node.textContent = text || "";
  node.className = kind;
}

async function refreshPremarketNewsQueryPreview() {
  try {
    const response = await fetch(premarketNewsQueryPreviewUrl, { cache: "no-store" });
    const data = await response.json();
    latestPremarketNewsQueryPreview = data || {};
    renderPremarketNewsQueryPreview(latestPremarketNewsQueryPreview);
  } catch (error) {
    latestPremarketNewsQueryPreview = {};
    renderPremarketNewsQueryPreview({ error: "搜索词预览暂不可用" });
  }
}

function renderPremarketNewsQueryPreview(data) {
  const node = document.getElementById("premarketNewsQueryPreviewBody");
  if (!node) return;
  if (data && data.error) {
    node.innerHTML = `<div class="empty-block">${escapeHtml(data.error)}</div>`;
    return;
  }

  const sections = (data || {}).sections || [];
  if (!sections.length) {
    node.innerHTML = `<div class="empty-block">暂无搜索词预览</div>`;
    return;
  }

  const config = (data || {}).config || {};
  const sourceCounts = (data || {}).source_counts || {};
  const totalCount = Number((data || {}).total_count || 0);
  const sourceText = `观察池 ${intText(sourceCounts.watchlist)} · 候选 ${intText(sourceCounts.latest_candidates)}`;
  const configText = externalConfigText(config) || "使用默认搜索规则";
  node.innerHTML = `
    <div class="news-query-summary">
      <strong>${intText(totalCount)} 条搜索词</strong>
      <span>${escapeHtml(sourceText)} · ${escapeHtml((data || {}).time_zone_label || "中国大陆时间/北京时间")}</span>
    </div>
    <div class="news-query-config">${escapeHtml(configText)}</div>
    <div class="news-query-sections">
      ${sections.map((section) => renderPremarketNewsQuerySection(section)).join("")}
    </div>
  `;
}

function renderPremarketNewsQuerySection(section) {
  const queries = (section || {}).queries || [];
  return `
    <details class="news-query-section" open>
      <summary>${escapeHtml((section || {}).label || (section || {}).key || "--")} · ${intText(queries.length)}</summary>
      <ul>
        ${queries.map((query) => `<li>${escapeHtml(query)}</li>`).join("")}
      </ul>
    </details>
  `;
}

async function copyPremarketNewsQueries(target) {
  if (!latestPremarketNewsQueryPreview || !latestPremarketNewsQueryPreview.sections) {
    await refreshPremarketNewsQueryPreview();
  }
  const data = latestPremarketNewsQueryPreview || {};
  if (!((data.sections || []).length)) {
    flashButtonText(target, "暂无预览");
    return;
  }
  const originalText = target.textContent || "复制搜索词";
  target.disabled = true;
  try {
    await copyTextToClipboard(formatPremarketNewsQueryCopy(data));
    target.textContent = "已复制";
  } catch (error) {
    target.textContent = "复制失败";
  }
  window.setTimeout(() => {
    target.textContent = originalText;
    target.disabled = false;
  }, 1200);
}

function formatPremarketNewsQueryCopy(data) {
  const sourceCounts = (data || {}).source_counts || {};
  const lines = [
    "AShare Copilot 盘前新闻搜索词预览",
    `生成时间: ${fmtTimeWithChinaLabel((data || {}).generated_at)}`,
    `时间口径: ${(data || {}).time_zone_label || chinaTimeLabel}`,
    `来源: 观察池 ${intText(sourceCounts.watchlist)} · 候选 ${intText(sourceCounts.latest_candidates)}`,
    `总数: ${intText((data || {}).total_count)}`,
    "",
  ];
  ((data || {}).sections || []).forEach((section) => {
    const queries = section.queries || [];
    lines.push(`[${section.label || section.key || "--"}] ${queries.length}`);
    queries.forEach((query) => lines.push(`- ${query}`));
    lines.push("");
  });
  lines.push("说明: 该预览只生成本地搜索词，不联网、不调用 AI、不读取账户、不生成交易指令。");
  return lines.join("\n").trim();
}

async function refreshRiskProfile() {
  try {
    const response = await fetch(riskProfileUrl, { cache: "no-store" });
    const data = await response.json();
    renderRiskProfileEditor((data || {}).profile || {}, data || {});
  } catch (error) {
    setRiskProfileStatus("风险参数暂不可用", "error");
  }
}

async function saveRiskProfile() {
  const button = document.getElementById("saveRiskProfileBtn");
  const profile = {
    max_single_position_pct: inputValue("riskMaxSingleInput"),
    risk_per_trade_pct: inputValue("riskPerTradeInput"),
    default_stop_loss_pct: inputValue("riskDefaultStopInput"),
    round_lot: inputValue("riskRoundLotInput"),
    notes: inputValue("riskNotesInput"),
  };
  if (button) button.disabled = true;
  setRiskProfileStatus("保存中...");
  try {
    const response = await fetch(riskProfileUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ profile }),
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || "保存失败");
    }
    renderRiskProfileEditor(payload.profile || {}, payload || {});
    setRiskProfileStatus("已保存；资金继续读取持仓快照", "ok");
    await refreshPositionAdvice();
    await refreshPortfolioRecommendations();
    await refreshDailyPlan();
  } catch (error) {
    setRiskProfileStatus(error.message || String(error), "error");
  } finally {
    if (button) button.disabled = false;
  }
}

function setRiskProfileStatus(text, kind = "") {
  const node = document.getElementById("riskProfileStatus");
  if (!node) return;
  node.textContent = text || "";
  node.className = kind;
}

function renderPortfolioRecommendations(data) {
  const body = document.getElementById("portfolioBody");
  if (!body) return;
  latestPortfolioRecommendations = data || {};
  const summary = data.summary || {};
  const items = data.items || [];
  rememberStockNames(items);
  const filteredItems = filterPortfolioItems(items);
  latestVisiblePortfolioItems = filteredItems;
  updatePortfolioFilterButtons(items);
  updateAcceptVisiblePortfolioCandidatesButton(filteredItems);
  const exposureText = summary.snapshot_available
    ? `持仓${fmtNumber(summary.market_value, 0)} / ${pctText(summary.invested_pct)} · 现金${pctText(summary.cash_pct)}`
    : "持仓快照无";
  const capText = Number(summary.over_cap_count || 0) > 0
    ? `超限${intText(summary.over_cap_count)}`
    : `接近上限${intText(summary.near_cap_count)}`;
  const memoryReviewText = Number(summary.memory_review_alert_count || 0) > 0
    ? ` · 复盘警示${intText(summary.memory_review_alert_count)}`
    : "";
  const marketAccessText = marketAccessFilterText(summary.market_access);
  const samplePolicyText = summary.sample_pool_buy_sizing_hidden ? " · 样本池不分配股数" : "";
  setText(
    "portfolioSummary",
    `显示${intText(filteredItems.length)}/${intText(summary.total || items.length)} · 高${intText(summary.high)} · 中${intText(summary.medium)} · ${exposureText} · ${capText} · 未匹配${intText(summary.unmatched_holdings)} · 候选${intText(summary.pending_candidates)}${memoryReviewText}${marketAccessText}${samplePolicyText} · ${fmtTime(data.generated_at)}`,
  );

  if (items.length === 0) {
    body.innerHTML = `<tr><td colspan="11" class="empty">暂无组合复核</td></tr>`;
    return;
  }
  if (filteredItems.length === 0) {
    body.innerHTML = `<tr><td colspan="11" class="empty">当前筛选下暂无组合复核</td></tr>`;
    return;
  }

  body.innerHTML = filteredItems.map((item) => `
    <tr class="${item.plan_core ? "plan-core-row" : "plan-extended-row"}">
      <td><span class="priority-badge ${escapeAttr(item.priority || "low")}">${priorityText(item.priority)}</span></td>
      <td>${categoryText(item.category)}</td>
      <td>${escapeHtml(item.code || "--")}</td>
      <td>${escapeHtml(displayStockName(item))}</td>
      <td>${escapeHtml(item.action || "--")}</td>
      <td>${fmtNumber(item.price)}</td>
      <td>${renderPortfolioPosition(item)}</td>
      <td>${fmtNumber(item.score, 1)}</td>
      <td>${renderPortfolioReason(item)}</td>
      <td>${escapeHtml(item.next_step || "--")}</td>
      <td>${renderPortfolioAction(item)}</td>
    </tr>
  `).join("");
}

function filterPortfolioItems(items) {
  return (items || []).filter((item) => portfolioItemMatchesFilter(item));
}

function portfolioItemMatchesFilter(item) {
  if (portfolioFilter === "all") return true;
  const category = item.category || "";
  if (portfolioFilter === "holdings") {
    return category === "watchlist" || category === "holding";
  }
  if (portfolioFilter === "candidates") {
    return category === "candidate";
  }
  if (portfolioFilter === "attention") {
    return item.priority === "high" || item.priority === "medium";
  }
  return true;
}

function portfolioFilterCounts(items) {
  const rows = items || [];
  return {
    attention: rows.filter((item) => item.priority === "high" || item.priority === "medium").length,
    holdings: rows.filter((item) => item.category === "watchlist" || item.category === "holding").length,
    candidates: rows.filter((item) => item.category === "candidate").length,
    all: rows.length,
  };
}

function updatePortfolioFilterButtons(items) {
  const counts = portfolioFilterCounts(items);
  const labels = {
    attention: "重点",
    holdings: "持仓/观察池样本",
    candidates: "候选样本",
    all: "全部",
  };
  document.querySelectorAll("[data-portfolio-filter]").forEach((button) => {
    const key = button.dataset.portfolioFilter || "attention";
    button.classList.toggle("active", key === portfolioFilter);
    button.textContent = `${labels[key] || key} ${intText(counts[key] || 0)}`;
  });
}

function portfolioCandidateCanBulkAccept(item) {
  return (item || {}).category === "candidate"
    && (item || {}).portfolio_action === "accept_candidate"
    && !candidateIsRestricted(item || {})
    && Boolean(normalizeStockCode((item || {}).code))
    && Number((item || {}).run_id || 0) > 0;
}

function bulkAcceptablePortfolioCandidates(items) {
  return (items || []).filter(portfolioCandidateCanBulkAccept);
}

function updateAcceptVisiblePortfolioCandidatesButton(visibleItems) {
  const button = document.getElementById("acceptVisiblePortfolioCandidatesBtn");
  if (!button) return;
  const count = bulkAcceptablePortfolioCandidates(visibleItems).length;
  button.disabled = count <= 0;
  button.textContent = count > 0 ? `跟踪样本 ${count}` : "跟踪样本";
}

function setPortfolioFilter(nextFilter) {
  if (!["attention", "holdings", "candidates", "all"].includes(nextFilter)) return;
  portfolioFilter = nextFilter;
  try {
    window.localStorage.setItem("portfolioFilter", portfolioFilter);
  } catch (error) {
    // Ignore storage failures; filtering still works for this page session.
  }
  renderPortfolioRecommendations(latestPortfolioRecommendations);
}

async function copyVisiblePortfolioRecommendations(target) {
  if (!latestVisiblePortfolioItems.length) {
    flashButtonText(target, "暂无清单");
    return;
  }
  const originalText = target.textContent || "复制可见";
  target.disabled = true;
  try {
    await copyTextToClipboard(formatVisiblePortfolioCopy(latestVisiblePortfolioItems, latestPortfolioRecommendations));
    target.textContent = "已复制";
  } catch (error) {
    target.textContent = "复制失败";
  }
  window.setTimeout(() => {
    target.textContent = originalText;
    target.disabled = false;
  }, 1400);
}

async function recordPortfolioReview(target) {
  if (!target || target.disabled) return;
  const ok = window.confirm("确认把当前组合复核保存到决策记忆？这只会写入本地 trading_memory.sqlite3，不会查询账户或交易。");
  if (!ok) return;
  const originalText = target.textContent || "保存复核";
  target.disabled = true;
  target.textContent = "保存中...";
  try {
    const response = await fetch(tradingMemoryRecordPortfolioReviewUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
    });
    const data = await response.json();
    if (!response.ok || !data.ok) {
      throw new Error((data && data.error) || "保存失败");
    }
    if (data.trading_memory) {
      renderTradingMemoryStatus(data.trading_memory);
    } else {
      await refreshTradingMemoryStatus();
    }
    if (data.portfolio) {
      renderPortfolioRecommendations(data.portfolio);
    } else {
      await refreshPortfolioRecommendations();
    }
    await refreshTodayActions();
    target.textContent = "已保存";
  } catch (error) {
    target.textContent = "保存失败";
    window.alert(error && error.message ? error.message : "保存失败");
  }
  window.setTimeout(() => {
    target.textContent = originalText;
    target.disabled = false;
  }, 1400);
}

async function recordMemoryOutcomeReview(target) {
  if (!target || target.disabled) return;
  const adviceId = target.dataset.adviceId || "";
  const adviceTitle = target.dataset.adviceTitle || "这条建议";
  if (!adviceId) {
    window.alert("缺少建议记录，无法复盘。");
    return;
  }

  const outcome = window.prompt(`复盘结论：${adviceTitle}\n例如：继续观察 / 已执行 / 暂不执行 / 已失效`, "");
  if (outcome === null) return;
  const cleanOutcome = String(outcome || "").trim();
  if (!cleanOutcome) {
    window.alert("请填写复盘结论。");
    return;
  }
  const lessons = window.prompt("补充原因或经验，可留空：", "") || "";
  const ok = window.confirm("确认把这条复盘写入本地决策记忆？这只会写入 trading_memory.sqlite3，不会查询账户、调用 AI 或交易。");
  if (!ok) return;

  const originalText = target.textContent || "记录复盘";
  target.disabled = true;
  target.textContent = "记录中...";
  try {
    const response = await fetch(tradingMemoryRecordOutcomeReviewUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        related_advice_id: adviceId,
        outcome: cleanOutcome,
        execution_quality: "手动复盘",
        lessons,
      }),
    });
    const data = await response.json();
    if (!response.ok || !data.ok) {
      throw new Error((data && data.error) || "复盘记录失败");
    }
    if (data.trading_memory) {
      renderTradingMemoryStatus(data.trading_memory);
    } else {
      await refreshTradingMemoryStatus();
    }
    if (data.portfolio) {
      renderPortfolioRecommendations(data.portfolio);
    } else {
      await refreshPortfolioRecommendations();
    }
    await refreshTodayActions();
    target.textContent = data.status === "already_reviewed" ? "已复盘" : "已记录";
  } catch (error) {
    target.textContent = "记录失败";
    window.alert(error && error.message ? error.message : "复盘记录失败");
  }
  window.setTimeout(() => {
    target.textContent = originalText;
    target.disabled = false;
  }, 1400);
}

function formatVisiblePortfolioCopy(items, data) {
  const summary = (data || {}).summary || {};
  const generatedAt = (data || {}).generated_at;
  const memoryLine = `记忆: 匹配 ${intText(summary.memory_matched_codes)} 只 / ${intText(summary.memory_signal_count)} 条，组合级 ${intText(summary.memory_general_count)} 条，今日计划 ${intText(summary.memory_today_plan_count)} 条，到期建议 ${intText(summary.memory_due_advice_count)} 条，复盘警示 ${intText(summary.memory_review_alert_count)} 条，继续观察 ${intText(summary.memory_review_watch_count)} 条`;
  const exposure = summary.snapshot_available
    ? `持仓市值 ${fmtNumber(summary.market_value, 0)}，仓位 ${pctText(summary.invested_pct)}，现金 ${pctText(summary.cash_pct)}`
    : "未导入真实持仓快照，组合暴露按观察池手填数据估算";
  const lines = [
    "AShare Copilot 组合复核清单",
    `生成时间: ${fmtTimeWithChinaLabel(generatedAt)}`,
    `筛选: ${portfolioFilterLabel(portfolioFilter)} · 数量: ${items.length}/${intText(summary.total || (data.items || []).length)}`,
    `摘要: 高优先级 ${intText(summary.high)}，中优先级 ${intText(summary.medium)}，未匹配持仓 ${intText(summary.unmatched_holdings)}，待复核候选 ${intText(summary.pending_candidates)}`,
    `暴露: ${exposure}`,
    `样本池规则: ${summary.sample_pool_policy || "本清单只用于本地组合复核和观察；样本池不分配新增买入股数或金额，真正股数只在精选持仓推荐行生成。"}`,
    "",
  ];
  lines.splice(4, 0, memoryLine);
  items.forEach((item, index) => {
    const memoryText = portfolioMemoryText(item);
    lines.push(
      `${index + 1}. ${displayCodeName(item)} | ${priorityText(item.priority)} | ${categoryText(item.category)} | ${item.action || "--"} | 价格 ${fmtNumber(item.price)} | 持仓/观察关系 ${portfolioPositionText(item)} | 评分 ${fmtNumber(item.score, 1)} | 依据 ${item.reason || item.source || "--"} | 下一步 ${item.next_step || "--"}`
    );
    if (memoryText) {
      lines.push(`   记忆: ${memoryText}`);
    }
  });
  return lines.join("\n");
}

function portfolioPositionText(item) {
  if (item.position_reference) return item.position_reference;
  return sharesText(item.position);
}

function portfolioFilterLabel(value) {
  const labels = {
    attention: "重点",
    holdings: "持仓/观察池",
    candidates: "候选",
    all: "全部",
  };
  return labels[value] || value || "--";
}

function renderPortfolioPosition(item) {
  return escapeHtml(portfolioPositionText(item));
}

function renderPortfolioReason(item) {
  const base = escapeHtml(item.reason || item.source || "--");
  const memoryText = portfolioMemoryText(item);
  if (!memoryText) return base;
  return `${base}<div class="portfolio-memory-line">记忆：${escapeHtml(memoryText)}</div>`;
}

function portfolioMemoryText(item) {
  if (item.memory_signal_text) return item.memory_signal_text;
  const signals = item.memory_signals || [];
  if (!signals.length) return "";
  const labels = signals.slice(0, 3).map((signal) => {
    const label = signal.label || "记忆";
    const title = signal.title || "";
    return title ? `${label}：${title}` : label;
  });
  if (signals.length > 3) labels.push(`另 ${signals.length - 3} 条`);
  return labels.join("；");
}

function renderPortfolioAction(item) {
  const action = item.portfolio_action || "";
  if (action === "accept_candidate") {
    return `<button type="button" data-action="candidate-accept" data-code="${escapeAttr(item.code || "")}" data-name="${escapeAttr(displayStockName(item, ""))}" data-run-id="${escapeAttr(item.run_id || "")}">跟踪样本</button>`;
  }
  if (action === "add_holding_to_watchlist") {
    return `<button type="button" data-action="portfolio-watchlist-add" data-code="${escapeAttr(item.code || "")}" data-name="${escapeAttr(displayStockName(item, ""))}">补入</button>`;
  }
  return "";
}

function priorityText(value) {
  const labels = { high: "高", medium: "中", low: "低" };
  return labels[value] || value || "--";
}

function categoryText(value) {
  const labels = {
    watchlist: "观察池样本",
    candidate: "候选样本",
    holding: "持仓",
  };
  return labels[value] || value || "--";
}

async function refreshPortfolioRecommendations() {
  try {
    const response = await fetch(portfolioRecommendationsUrl, { cache: "no-store" });
    const data = await response.json();
    renderPortfolioRecommendations(data || {});
  } catch (error) {
    const body = document.getElementById("portfolioBody");
    if (body) body.innerHTML = `<tr><td colspan="11" class="empty">组合复核暂不可用</td></tr>`;
  }
}

async function refreshTradingMemoryStatus() {
  try {
    const response = await fetch(tradingMemoryStatusUrl, { cache: "no-store" });
    const data = await response.json();
    renderTradingMemoryStatus(data || {});
  } catch (error) {
    renderTradingMemoryStatus({ available: false, message: "决策记忆暂不可用" });
  }
}

async function refreshPostmarketReviewJobStatus() {
  try {
    const response = await fetch(postmarketReviewJobUrl, { cache: "no-store" });
    const data = await response.json();
    renderPostmarketReviewJobStatus(data || {});
    return data || {};
  } catch (error) {
    renderPostmarketReviewJobStatus({
      status: "failed",
      label: "状态不可用",
      message: "暂时无法读取盘后复盘任务状态。",
    });
    return {};
  }
}

function renderPostmarketReviewJobStatus(job) {
  latestPostmarketReviewJob = job || {};
  const node = document.getElementById("postmarketReviewJobStatus");
  if (!node) return;
  const status = latestPostmarketReviewJob.status || "idle";
  const label = latestPostmarketReviewJob.label || (status === "idle" ? "未手动运行" : status);
  const message = latestPostmarketReviewJob.message || "";
  const target = latestPostmarketReviewJob.target_postmarket_date ? ` · 交易日 ${latestPostmarketReviewJob.target_postmarket_date}` : "";
  const due = latestPostmarketReviewJob.postmarket_learning_due_status ? ` · 学习窗 ${postmarketLearningDueLabel(latestPostmarketReviewJob.postmarket_learning_due_status)}` : "";
  const readyAfter = latestPostmarketReviewJob.postmarket_learning_ready_after ? ` ${latestPostmarketReviewJob.postmarket_learning_ready_after} ${latestPostmarketReviewJob.time_zone_label || "中国大陆时间/北京时间"}` : "";
  const report = latestPostmarketReviewJob.existing_markdown ? ` · 报告 ${latestPostmarketReviewJob.latest_markdown_path || "已有"}` : "";
  const ai = latestPostmarketReviewJob.ai_status ? ` · AI ${latestPostmarketReviewJob.ai_status}` : "";
  const started = latestPostmarketReviewJob.started_at ? ` · 开始 ${fmtTime(latestPostmarketReviewJob.started_at)}` : "";
  const finished = latestPostmarketReviewJob.finished_at ? ` · 结束 ${fmtTime(latestPostmarketReviewJob.finished_at)}` : "";
  const log = latestPostmarketReviewJob.log && latestPostmarketReviewJob.log.name ? ` · 日志 ${latestPostmarketReviewJob.log.name}` : "";
  const officialPlanNote = renderCurrentOfficialPlanPostmarketNote(latestPostmarketReviewJob);
  node.className = `job-status ${escapeAttr(status)}`;
  node.innerHTML = `<strong>盘后复盘：${escapeHtml(label)}</strong><span>${escapeHtml(message)}${escapeHtml(target)}${escapeHtml(due)}${escapeHtml(readyAfter)}${escapeHtml(report)}${escapeHtml(ai)}${escapeHtml(started)}${escapeHtml(finished)}${escapeHtml(log)}${officialPlanNote}</span>`;
  setPostmarketReviewButtonDisabled(status === "running" || latestPostmarketReviewJob.can_run_ai_review === false);
}

function renderCurrentOfficialPlanPostmarketNote(job) {
  const info = (job || {}).current_official_plan_postmarket || {};
  if (!info || !info.target_postmarket_date || !job.current_official_plan_target_differs) return "";
  const status = info.postmarket_learning_due_status
    ? ` · ${postmarketLearningDueLabel(info.postmarket_learning_due_status)}`
    : "";
  const message = info.message || "";
  return ` · 当前正式计划 ${escapeHtml(info.target_postmarket_date)}${escapeHtml(status)}${message ? `：${escapeHtml(message)}` : ""}`;
}

function postmarketLearningDueLabel(value) {
  return {
    due: "已到",
    not_due_before_postmarket_window: "未到15:30",
    not_due_future_trading_date: "未来交易日",
    no_target: "无目标日",
  }[value] || value || "--";
}

function setPostmarketReviewButtonDisabled(disabled) {
  const button = document.getElementById("runPostmarketReviewBtn");
  if (button) button.disabled = !!disabled;
}

async function startPostmarketReviewJob(button) {
  const confirmText = [
    "生成 AI 盘后复盘并写入正式学习记忆？",
    "这会读取本地盘前冻结计划、提醒事件、持仓快照，并显式刷新只读委托/成交证据。",
    "只有 AI 复核成功才会写入学习记忆；AI 未配置或质量门槛未过会保留草稿并显示失败。",
    "不会下单、不会撤单、不会读取密码。",
  ].join("\n");
  if (!window.confirm(confirmText)) return;

  const originalText = button ? button.textContent : "";
  if (button) {
    button.disabled = true;
    button.textContent = "启动中";
  }
  setPostmarketReviewButtonDisabled(true);
  try {
    const response = await fetch(postmarketReviewJobUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        confirm: true,
        collect_activity: true,
        confirm_read_account: true,
        archive_activity: true,
        write_memory: true,
      }),
    });
    const data = await response.json();
    if (!response.ok || data.ok === false) {
      throw new Error(data.error || "盘后复盘启动失败");
    }
    renderPostmarketReviewJobStatus((data || {}).job || {});
    schedulePostmarketReviewJobPolling();
    await refreshTradingMemoryStatus();
    await refreshTodayActions();
  } catch (error) {
    renderPostmarketReviewJobStatus({
      status: "failed",
      label: "启动失败",
      message: error.message || String(error),
    });
  } finally {
    if (button) button.textContent = originalText || "AI盘后复盘";
    if ((latestPostmarketReviewJob || {}).status !== "running") {
      setPostmarketReviewButtonDisabled(false);
    }
  }
}

function schedulePostmarketReviewJobPolling() {
  if (postmarketReviewJobPollTimer) return;
  postmarketReviewJobPollTimer = window.setInterval(async () => {
    const job = await refreshPostmarketReviewJobStatus();
    if ((job || {}).status !== "running") {
      window.clearInterval(postmarketReviewJobPollTimer);
      postmarketReviewJobPollTimer = null;
      await refreshTradingMemoryStatus();
      await refreshDailyPlan();
      await refreshGoalProgress();
      await refreshTodayActions();
      await refreshPortfolioRecommendations();
    }
  }, 5000);
}

async function refreshReportLibrary() {
  try {
    const response = await fetch(reportLibraryUrl, { cache: "no-store" });
    const data = await response.json();
    if (!response.ok || data.ok === false) {
      throw new Error(data.error || "报告文档库读取失败");
    }
    latestReportLibraryData = data || {};
    renderReportLibrary(latestReportLibraryData);
    renderLatestAccountReviewSummary((latestReportLibraryData || {}).latest_account_review || {});
    const first = (reportLibraryVisibleItems() || [])[0];
    if (!reportLibrarySelectedPath && first && first.relative_path) {
      previewReportDocument(first.relative_path);
    }
  } catch (error) {
    const node = document.getElementById("reportLibraryList");
    if (node) node.innerHTML = `<div class="empty-block">${escapeHtml(error.message || "报告文档库读取失败")}</div>`;
    renderLatestAccountReviewSummary({});
    setText("reportLibrarySummary", "读取失败");
  }
}

function reportLibraryVisibleItems() {
  const items = Array.isArray(latestReportLibraryData.items) ? latestReportLibraryData.items : [];
  return items.filter((item) => reportLibraryItemMatchesFilter(item, reportLibraryFilter));
}

function reportLibraryItemMatchesFilter(item, filter) {
  if (!filter || filter === "all") return true;
  const category = (item || {}).category || "";
  const kind = (item || {}).document_kind || "";
  if (filter === "account_review") {
    return kind === "account_review";
  }
  if (filter === "postmarket") {
    return ["postmarket_review", "postmarket_readiness"].includes(kind)
      || (!kind && category === "postmarket");
  }
  if (filter === "qmt_support") {
    return kind === "qmt_support_request";
  }
  if (filter === "activity") {
    return ["activity", "activity_evidence", "activity_failure"].includes(category)
      || ["activity_evidence_report", "activity_diagnostic"].includes(kind);
  }
  if (filter === "decision_basis") {
    return ["decision_basis", "objective_evidence", "learning_loop"].includes(category)
      || kind === "decision_basis_report";
  }
  return category === filter;
}

function renderReportLibrary(data) {
  const items = reportLibraryVisibleItems();
  setText("reportLibrarySummary", `${intText((data || {}).item_count || 0)} 篇 · ${fmtChinaTimestamp((data || {}).generated_at)}`);
  document.querySelectorAll("[data-report-filter]").forEach((button) => {
    button.classList.toggle("active", (button.dataset.reportFilter || "all") === reportLibraryFilter);
  });
  const node = document.getElementById("reportLibraryList");
  if (!node) return;
  if (!items.length) {
    node.innerHTML = `<div class="empty-block">当前分类暂无报告文档</div>`;
    return;
  }
  node.innerHTML = items.map((item) => renderReportLibraryItem(item)).join("");
}

function renderReportLibraryItem(item) {
  const selected = item.relative_path && item.relative_path === reportLibrarySelectedPath ? " selected" : "";
  return `
    <button type="button" class="report-item${selected}" data-report-path="${escapeAttr(item.relative_path || "")}">
      <span class="report-item-top">
        <strong>${escapeHtml(item.title || item.name || "--")}</strong>
        <em>${escapeHtml(item.document_kind_label || item.category_label || "--")}</em>
      </span>
      <span class="report-item-meta">
        ${escapeHtml(item.report_date || "无日期")} · ${escapeHtml(item.suffix || "")} · ${fmtNumber((item.size_bytes || 0) / 1024, 1)} KB
      </span>
      <small>${escapeHtml(item.relative_path || "")}</small>
    </button>
  `;
}

function moneyText(value, digits = 0) {
  const num = Number(value);
  if (!Number.isFinite(num)) return "--";
  return `${num.toFixed(digits)} 元`;
}

function compactReportAmount(value, digits = 0) {
  const num = Number(value);
  if (!Number.isFinite(num)) return "--";
  const sign = num > 0 ? "+" : "";
  return `${sign}${num.toFixed(digits)}`;
}

function renderLatestAccountReviewSummary(review) {
  const node = document.getElementById("latestAccountReviewSummary");
  if (!node) return;
  if (!review || !review.available) {
    node.innerHTML = `<div class="empty-block">暂无可用的收盘账户报告。生成后会在这里显示盈亏和明日调整摘要。</div>`;
    return;
  }
  const asset = review.asset || {};
  const pnl = review.pnl || {};
  const activity = review.activity || {};
  const actions = Array.isArray(review.tomorrow_actions) ? review.tomorrow_actions : [];
  const gaps = Array.isArray(review.data_gaps) ? review.data_gaps : [];
  const pnlValue = Number(pnl.reported_pnl);
  const pnlTone = Number.isFinite(pnlValue) && pnlValue >= 0 ? "positive" : "negative";
  const mtmValue = Number(pnl.intraday_buy_mtm_pnl_estimate);
  const mtmAvailable = Boolean(pnl.intraday_buy_mtm_available);
  const mtmTone = mtmAvailable && Number.isFinite(mtmValue) && mtmValue >= 0 ? "positive" : "negative";
  const activityMatches = Boolean(activity.matches_report_date);
  const activityLabel = activityMatches ? "目标日委托/成交" : (activity.available ? "历史委托/成交快照" : "委托/成交缺失");
  const activityAmountText = activityMatches
    ? `净买入 ${moneyText(activity.net_buy_amount, 0)}`
    : (activity.available ? `历史净买入 ${moneyText(activity.raw_net_buy_amount, 0)}，不作今日成交` : "未读取目标日活动");
  const openPath = review.markdown_path || review.relative_path || "";
  const topActions = actions.slice(0, 3).map((item, index) => `
    <li>
      <strong>${intText(index + 1)}. ${escapeHtml(item.title || "--")}</strong>
      <span>${escapeHtml([item.code, item.name].filter(Boolean).join(" ") || item.scope || "组合")}</span>
      <small>${escapeHtml(item.detail || "")}</small>
    </li>
  `).join("");
  node.innerHTML = `
    <div class="account-review-card">
      <div class="account-review-head">
        <div>
          <strong>${escapeHtml(review.title || "最新收盘账户报告")}</strong>
          <span>${escapeHtml(review.trading_date || "--")} · ${fmtChinaTimestamp(review.generated_at, "生成")}</span>
        </div>
        ${openPath ? `<button type="button" data-report-path="${escapeAttr(openPath)}">打开完整报告</button>` : ""}
      </div>
      <div class="account-review-facts">
        <div>
          <em>总资产 / 仓位</em>
          <strong>${moneyText(asset.total_asset, 0)}</strong>
          <span>持仓 ${moneyText(asset.market_value, 0)} · 现金 ${moneyText(asset.cash, 0)} · 仓位 ${pctText(asset.invested_pct)}</span>
        </div>
        <div class="${pnlTone}">
          <em>${escapeHtml(pnl.label || "当前持仓浮盈亏")}</em>
          <strong>${compactReportAmount(pnl.reported_pnl, 0)} 元</strong>
          <span>胜 ${intText(pnl.winner_count)} / 负 ${intText(pnl.loser_count)} · ${pctText(pnl.floating_pnl_pct)}</span>
        </div>
        <div class="${mtmTone}">
          <em>今日买入盯市估算</em>
          <strong>${mtmAvailable ? `${compactReportAmount(pnl.intraday_buy_mtm_pnl_estimate, 0)} 元` : "未计算"}</strong>
          <span>${escapeHtml(pnl.intraday_buy_note || "只覆盖报告中可匹配的当日买入持仓")}</span>
        </div>
        <div>
          <em>${escapeHtml(activityLabel)}</em>
          <strong>${intText(activity.order_count)} 委托 / ${intText(activity.trade_count)} 成交</strong>
          <span>${escapeHtml(activityAmountText)} · 日期 ${escapeHtml(activity.snapshot_date || "--")} · ${escapeHtml(activity.source || "--")}</span>
        </div>
      </div>
      <div class="account-review-actions">
        <div>
          <b>明日调整重点</b>
          <ul>${topActions || "<li><small>报告暂无明日调整条目。</small></li>"}</ul>
        </div>
        <div class="account-review-boundary">
          <b>数据口径</b>
          ${activity.date_mismatch_message ? `<p>${escapeHtml(activity.date_mismatch_message)}</p>` : ""}
          <p>${escapeHtml(gaps[0] || review.safety_note || "本报告是本地只读复盘文档，不是券商逐笔已实现盈亏账单。")}</p>
          <p>${escapeHtml(activity.realized_pnl_note || "未提供券商逐笔已实现盈亏字段时，不计算真实已实现盈亏。")}</p>
        </div>
      </div>
    </div>
  `;
}

async function previewReportDocument(relativePath) {
  if (!relativePath) return;
  reportLibrarySelectedPath = relativePath;
  renderReportLibrary(latestReportLibraryData || {});
  setText("reportPreviewTitle", "读取报告...");
  setText("reportPreviewMeta", relativePath);
  setText("reportPreviewContent", "");
  try {
    const response = await fetch(`${reportDocumentUrl}?path=${encodeURIComponent(relativePath)}`, { cache: "no-store" });
    const data = await response.json();
    if (!response.ok || data.ok === false) {
      throw new Error(data.error || "报告读取失败");
    }
    const file = data.file || {};
    setText("reportPreviewTitle", file.title || file.name || relativePath);
    setText("reportPreviewMeta", `${file.document_kind_label || file.category_label || ""} · ${fmtChinaTimestamp(file.updated_at)} · ${fmtNumber((file.size_bytes || 0) / 1024, 1)} KB`);
    setText("reportPreviewContent", data.content || "");
  } catch (error) {
    setText("reportPreviewTitle", "报告读取失败");
    setText("reportPreviewMeta", relativePath);
    setText("reportPreviewContent", error.message || String(error));
  }
}

function setPostmarketAccountReportStatus(message, kind = "") {
  const node = document.getElementById("postmarketAccountReportStatus");
  if (!node) return;
  node.hidden = !message;
  node.textContent = message || "";
  node.className = `panel-subline report-generate-status ${kind}`;
}

async function generatePostmarketAccountReport(button) {
  const confirmText = [
    "生成今天的收盘账户报告？",
    "这只会读取本地持仓快照、活动快照和持仓计划，写入 reports/postmarket 下的 Markdown/JSON。",
    "报告会明确区分快照浮盈亏、推断和真实委托/成交快照；不会下单、不会撤单、不会调用 AI。",
  ].join("\n");
  if (!window.confirm(confirmText)) return;
  const originalText = button ? button.textContent : "";
  if (button) {
    button.disabled = true;
    button.textContent = "生成中";
  }
  setPostmarketAccountReportStatus("正在生成本地收盘账户报告...", "warning");
  try {
    const response = await fetch(postmarketAccountReportUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ confirm: true }),
    });
    const data = await response.json();
    if (!response.ok || data.ok === false) {
      throw new Error(data.error || "收盘报告生成失败");
    }
    latestReportLibraryData = data.library || latestReportLibraryData || {};
    renderReportLibrary(latestReportLibraryData);
    const markdownPath = data.markdown_report && data.markdown_report.path
      ? reportPathFromAbsolute(data.markdown_report.path)
      : "";
    setPostmarketAccountReportStatus("收盘账户报告已生成并进入报告文档库。", "ok");
    await refreshReportLibrary();
    if (markdownPath) {
      await previewReportDocument(markdownPath);
    }
  } catch (error) {
    setPostmarketAccountReportStatus(`收盘报告生成失败：${error.message || String(error)}`, "error");
  } finally {
    if (button) {
      button.disabled = false;
      button.textContent = originalText || "生成收盘报告";
    }
  }
}

function reportPathFromAbsolute(path) {
  const value = String(path || "").replace(/\\/g, "/");
  const marker = "/reports/";
  const index = value.toLowerCase().lastIndexOf(marker);
  if (index >= 0) return value.slice(index + marker.length);
  return value;
}

function updateTradingMemoryArchiveButton(data) {
  const button = document.getElementById("archiveTradingMemoryBtn");
  if (!button) return;
  const summary = (data && data.summary) || {};
  const archiveTargetDate = summary.archive_target_date || "";
  const targetSnapshotArchived = Boolean(summary.target_snapshot_archived);
  const canArchive = data && data.status === "can_archive";
  button.disabled = !canArchive;
  if (canArchive) {
    button.title = `将当前本地 holdings_snapshot.yaml 归档为${archiveTargetDate || "目标交易日"}决策记忆`;
  } else if (data && data.status === "missing_snapshot") {
    button.title = "先在持仓区域导入本地持仓快照";
  } else if (targetSnapshotArchived) {
    button.title = `${archiveTargetDate || "目标交易日"}持仓快照已经归档`;
  } else if (summary.latest_snapshot_today) {
    button.title = "今日持仓快照已经归档";
  } else {
    button.title = "当前没有可归档的本地持仓快照";
  }
}

async function archiveTradingMemoryHoldings(target) {
  if (!target || target.disabled) return;
  const ok = window.confirm("确认把当前本地持仓快照归档到决策记忆？这只会写入本地 trading_memory.sqlite3，不会查询账户或交易。");
  if (!ok) return;
  const originalText = target.textContent || "归档快照";
  target.disabled = true;
  target.textContent = "归档中...";
  try {
    const response = await fetch(tradingMemoryArchiveHoldingsUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
    });
    const data = await response.json();
    if (!response.ok || !data.ok) {
      throw new Error((data && data.error) || "归档失败");
    }
    if (data.trading_memory) {
      renderTradingMemoryStatus(data.trading_memory);
    } else {
      await refreshTradingMemoryStatus();
    }
    if (data.portfolio) {
      renderPortfolioRecommendations(data.portfolio);
    } else {
      await refreshPortfolioRecommendations();
    }
    await refreshTodayActions();
    target.textContent = data.skipped ? "已归档" : "已归档";
  } catch (error) {
    target.textContent = "归档失败";
    window.alert(error && error.message ? error.message : "归档失败");
  }
  window.setTimeout(() => {
    target.textContent = originalText;
    updateTradingMemoryArchiveButton(latestTradingMemoryStatus || {});
  }, 1400);
}

function renderTradingMemoryStatus(data) {
  const node = document.getElementById("tradingMemoryStatus");
  if (!node) return;
  latestTradingMemoryStatus = data || {};
  updateTradingMemoryArchiveButton(data || {});
  setText("tradingMemoryGenerated", fmtChinaTimestamp(data.generated_at));

  if (!data.available && data.status === "missing_db") {
    node.innerHTML = `
      <div class="memory-empty">
        <strong>${escapeHtml(data.label || "交易记忆未初始化")}</strong>
        <p>${escapeHtml(data.message || "暂无交易记忆数据库")}</p>
        <code>${escapeHtml((data.commands || {}).init || ".\\run_trading_memory.ps1 init")}</code>
      </div>
    `;
    return;
  }

  if (!data.available) {
    node.innerHTML = `<div class="empty-block">${escapeHtml(data.message || "暂无决策记忆状态")}</div>`;
    return;
  }

  const summary = data.summary || {};
  const holdings = data.holdings_status || {};
  const archiveCommand = (data.commands || {}).archive_holdings || "";
  node.innerHTML = `
    <div class="memory-summary ${escapeAttr(data.status || "ready")}">
      <div>
        <strong>${escapeHtml(data.label || "--")}</strong>
        <span>${escapeHtml(data.message || "")}</span>
      </div>
      <small>${escapeHtml(data.time_zone_label || "中国大陆时间/北京时间")}</small>
    </div>
    <div class="memory-facts">
      ${memoryFact("最近建议", summary.advice_count)}
      ${memoryFact("组合快照", summary.snapshot_count)}
      ${memoryFact("今日计划", summary.today_plan_count)}
      ${memoryFact("待复盘", summary.due_review_count)}
      ${memoryFact("本地持仓", holdings.available ? `${intText(holdings.position_count)} 条` : "未导入")}
    </div>
    ${archiveCommand ? `<div class="memory-command"><span>归档提示</span><code>${escapeHtml(archiveCommand)}</code></div>` : ""}
    <div class="memory-sections">
      ${renderMemorySnapshotSection(data.snapshots || [])}
      ${renderMemoryAdviceSection(data.advice || [])}
      ${renderMemoryPlanSection(data.plans || [])}
      ${renderMemoryReviewSection(data.reviews || [])}
    </div>
  `;
}

function memoryFact(label, value) {
  return `
    <div>
      <small>${escapeHtml(label)}</small>
      <strong>${escapeHtml(value === undefined || value === null ? "--" : value)}</strong>
    </div>
  `;
}

function renderMemorySnapshotSection(items) {
  if (!items.length) return renderMemoryEmptySection("组合快照", "暂无组合快照");
  return `
    <section class="memory-section">
      <h3>组合快照</h3>
      <ul>
        ${items.slice(0, 4).map((item) => `
          <li>
            <strong>${escapeHtml(item.trading_date || "--")} · ${fmtNumber(item.total_asset, 0)}</strong>
            <span>仓位 ${pctText(item.invested_pct)} · 市值 ${fmtNumber(item.market_value, 0)} · 持仓 ${intText(item.position_count)}</span>
          </li>
        `).join("")}
      </ul>
    </section>
  `;
}

function renderMemoryAdviceSection(items) {
  if (!items.length) return renderMemoryEmptySection("最近建议", "暂无建议记录");
  return `
    <section class="memory-section">
      <h3>最近建议</h3>
      <ul>
        ${items.slice(0, 5).map((item) => `
          <li>
            <strong>${escapeHtml(item.title || "--")}</strong>
            <span>${escapeHtml(item.summary || "")}</span>
            <small>${fmtTime(item.created_at)} · ${escapeHtml(memoryTagsText(item.tags))}</small>
            ${renderMemoryAdviceReviewAction(item)}
          </li>
        `).join("")}
      </ul>
    </section>
  `;
}

function renderMemoryAdviceReviewAction(item) {
  if (item.reviewed) {
    return `<em class="memory-review-status">已复盘</em>`;
  }
  if (!item.review_due) return "";
  return `
    <button type="button"
      class="primary compact memory-review-btn"
      data-action="record-memory-review"
      data-advice-id="${escapeAttr(item.id || "")}"
      data-advice-title="${escapeAttr(item.title || "")}">
      记录复盘
    </button>
  `;
}

function renderMemoryPlanSection(items) {
  if (!items.length) return renderMemoryEmptySection("决策计划", "暂无计划记录");
  return `
    <section class="memory-section">
      <h3>决策计划</h3>
      <ul>
        ${items.slice(0, 5).map((item) => `
          <li>
            <strong>${escapeHtml(item.plan_date || "--")} · ${escapeHtml(item.title || "--")}</strong>
            <span>${escapeHtml(item.planned_manual_action || "")}</span>
            <small>${escapeHtml(item.code || item.scenario || "")}</small>
          </li>
        `).join("")}
      </ul>
    </section>
  `;
}

function renderMemoryReviewSection(items) {
  if (!items.length) return renderMemoryEmptySection("复盘记录", "暂无复盘记录");
  return `
    <section class="memory-section">
      <h3>复盘记录</h3>
      <ul>
        ${items.slice(0, 5).map((item) => `
          <li>
            <strong>${escapeHtml(item.review_date || "--")} · ${escapeHtml(item.execution_quality || "复盘")}</strong>
            <span>${escapeHtml(item.outcome || "")}</span>
            <small>${escapeHtml(item.lessons || "")}</small>
          </li>
        `).join("")}
      </ul>
    </section>
  `;
}

function renderMemoryEmptySection(title, text) {
  return `
    <section class="memory-section empty-memory-section">
      <h3>${escapeHtml(title)}</h3>
      <p>${escapeHtml(text)}</p>
    </section>
  `;
}

function memoryTagsText(tags) {
  return Array.isArray(tags) && tags.length ? tags.join(", ") : "未标记";
}

async function copyTradingMemory(target) {
  if (!latestTradingMemoryStatus || !Object.keys(latestTradingMemoryStatus).length) {
    await refreshTradingMemoryStatus();
  }
  const data = latestTradingMemoryStatus || {};
  if (!data.available) {
    flashButtonText(target, "暂无记忆");
    return;
  }
  const originalText = target.textContent || "复制记忆";
  target.disabled = true;
  try {
    await copyTextToClipboard(formatTradingMemoryCopy(data));
    target.textContent = "已复制";
  } catch (error) {
    target.textContent = "复制失败";
  }
  window.setTimeout(() => {
    target.textContent = originalText;
    target.disabled = false;
  }, 1200);
}

function formatTradingMemoryCopy(data) {
  const summary = data.summary || {};
  const lines = [
    "AShare Copilot 决策记忆摘要",
    `生成时间: ${fmtTimeWithChinaLabel(data.generated_at)}`,
    `状态: ${data.label || "--"} - ${data.message || ""}`,
    `统计: 建议 ${intText(summary.advice_count)}，组合快照 ${intText(summary.snapshot_count)}，计划 ${intText(summary.plan_count)}，复盘 ${intText(summary.review_count)}，待复盘 ${intText(summary.due_review_count)}`,
    "说明: 这份摘要只读取本地交易记忆，不读取券商账户、不调用 AI、不生成交易指令。",
    "",
  ];
  addMemoryCopySection(lines, "组合快照", data.snapshots || [], (item) =>
    `${item.trading_date || "--"} | 总资产 ${fmtNumber(item.total_asset, 0)} | 仓位 ${pctText(item.invested_pct)} | 持仓 ${intText(item.position_count)}`
  );
  addMemoryCopySection(lines, "最近建议", data.advice || [], (item) =>
    `${item.title || "--"} | ${item.summary || ""} | ${fmtTime(item.created_at)}`
  );
  addMemoryCopySection(lines, "决策计划", data.plans || [], (item) =>
    `${item.plan_date || "--"} | ${item.title || "--"} | ${item.planned_manual_action || ""}`
  );
  addMemoryCopySection(lines, "复盘记录", data.reviews || [], (item) =>
    `${item.review_date || "--"} | ${item.outcome || ""} | ${item.lessons || ""}`
  );
  return lines.join("\n").trim();
}

function addMemoryCopySection(lines, title, items, formatter) {
  lines.push(`[${title}]`);
  if (!items.length) {
    lines.push("- 暂无");
    lines.push("");
    return;
  }
  items.slice(0, 6).forEach((item, index) => {
    lines.push(`${index + 1}. ${formatter(item)}`);
  });
  lines.push("");
}

async function addPortfolioHoldingToWatchlist(target) {
  const button = target;
  const code = target.dataset.code || "";
  if (!code) {
    setSaveStatus("缺少股票代码", "error");
    return;
  }
  if (button) button.disabled = true;
  setSaveStatus("补入观察池中...");
  try {
    const response = await fetch(portfolioWatchlistAddUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        code,
        name: target.dataset.name || "",
      }),
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || "补入失败");
    }
    if (payload.stocks) {
      editorDirty = false;
      renderEditor(payload.stocks);
    }
    setSaveStatus(payload.message || "已加入本地观察池", "ok");
    await refresh();
    await refreshHoldingsStatus();
    await refreshPositionAdvice();
    await refreshPortfolioRecommendations();
    await refreshDailyPlan();
    await refreshTodayActions();
  } catch (error) {
    setSaveStatus(error.message || String(error), "error");
    if (button) button.disabled = false;
  }
}

function dailyPlanFilterCounts(items) {
  const rows = items || [];
  return {
    core: rows.filter((item) => item && item.plan_core).length,
    extended: rows.filter((item) => item && !item.plan_core).length,
    all: rows.length,
  };
}

function renderDailyPlanFilterCounts(items) {
  const counts = dailyPlanFilterCounts(items || []);
  const labels = {
    core: "推荐持仓",
    extended: "扩展仅复核",
    all: "总复核",
  };
  document.querySelectorAll("[data-daily-plan-filter]").forEach((button) => {
    const key = button.dataset.dailyPlanFilter || "core";
    button.textContent = `${labels[key] || key} ${intText(counts[key] || 0)}`;
    button.classList.toggle("active", key === dailyPlanFilter);
  });
}

function dailyPlanVisibleItems(items) {
  const rows = items || [];
  if (dailyPlanFilter === "core") {
    return rows.filter((item) => item && item.plan_core);
  }
  if (dailyPlanFilter === "extended") {
    return rows.filter((item) => item && !item.plan_core);
  }
  return rows;
}

function dailyPlanFilterLabel(value) {
  return {
    core: "推荐持仓",
    extended: "扩展仅复核",
    all: "总复核",
  }[value] || "推荐持仓";
}

function setDailyPlanFilter(nextFilter) {
  if (!["core", "extended", "all"].includes(nextFilter)) return;
  dailyPlanFilter = nextFilter;
  renderDailyPlanFilterCounts((latestDailyPlanData || {}).items || []);
  if (latestDailyPlanData && Array.isArray(latestDailyPlanData.items)) {
    renderDailyPlanEditable(latestDailyPlanData);
  }
}

function activityConnectionProbeText(source) {
  const data = source || {};
  const results = Array.isArray(data.activity_connection_probe_connect_results)
    ? data.activity_connection_probe_connect_results
    : (Array.isArray(data.connection_probe_connect_results) ? data.connection_probe_connect_results : []);
  const status = data.activity_connection_probe_status || data.connection_probe_status || "";
  const hasOk = Object.prototype.hasOwnProperty.call(data, "activity_connection_probe_ok")
    || Object.prototype.hasOwnProperty.call(data, "connection_probe_ok");
  const ok = Object.prototype.hasOwnProperty.call(data, "activity_connection_probe_ok")
    ? data.activity_connection_probe_ok
    : data.connection_probe_ok;
  const attempts = data.activity_connection_probe_attempt_count || data.connection_probe_attempt_count || 0;
  const notEvidence = Object.prototype.hasOwnProperty.call(data, "activity_connection_probe_not_activity_evidence")
    ? data.activity_connection_probe_not_activity_evidence
    : data.connection_probe_not_activity_evidence;
  if (!status && !results.length && !attempts && !hasOk) return "";
  return [
    `连接预检 ${status || "--"}`,
    hasOk ? `ok=${ok ? "true" : "false"}` : "",
    `attempts=${intText(attempts || 0)}`,
    results.length ? `results=${results.slice(0, 4).join(" / ")}` : "",
    notEvidence === true ? "非活动证据" : "",
  ].filter(Boolean).join(" · ");
}

function holdingPlanSummaryText(summary, generatedAt) {
  const sourceTotal = Number(summary.source_total || 0);
  const included = Number(summary.included_count || 0);
  const coreTarget = Number(summary.core_target || 8);
  const maxItems = Number(summary.max_items || 15);
  const coreIncluded = Number(summary.core_included_count || 0);
  const extendedIncluded = Number(summary.extended_included_count || Math.max(0, included - coreIncluded));
  const overflow = Number(summary.overflow_count || 0);
  const observationOnly = Number(summary.watchlist_observation_only_count || 0);
  const holdingReviewText = summary.holding_review_prioritized
    ? ` · 持仓复核${intText(summary.holding_review_included_count || 0)}/${intText(summary.holding_review_candidate_count || summary.holding_count || 0)}`
    : "";
  const cashText = Number(summary.suggested_buy_value || 0) > 0
    ? ` · 买入约${fmtNumber(summary.suggested_buy_value, 0)} / ${pctText(summary.buy_value_pct_of_total_asset)}`
    : "";
  const riskText = Number(summary.suggested_risk || 0) > 0
    ? ` · 下行风控可卖${sharesText(summary.suggested_risk_shares)}`
    : "";
  const overflowText = overflow > 0 ? ` · 自动剔除${intText(overflow)}` : "";
  const observationText = observationOnly > 0 ? ` · 观察池仅保留${intText(observationOnly)}` : "";
  const limitedText = summary.cash_allocation_limited ? " · 已按现金缩减" : "";
  const coreOnlyText = summary.buy_allocation_core_only ? " · 买入只分配推荐持仓" : "";
  const candidateSignalText = summary.buy_allocation_requires_candidate_signal
    ? ` · 推荐只取候选${intText(summary.recommendation_candidate_count || summary.core_candidate_supported_count || 0)}`
    : "";
  const contract = summary.holding_recommendation_contract || {};
  const sampleSizingText = contract.sample_pool_buy_sizing_visible === false ? " · 样本池不出股数" : "";
  const memoryText = Number(summary.memory_rank_adjustment_count || 0) > 0
    ? ` · 复盘修正${intText(summary.memory_rank_adjustment_count)}(${intText(summary.memory_rank_positive_count || 0)}升/${intText(summary.memory_rank_negative_count || 0)}降)`
    : "";
  const frozen = summary.official_frozen_plan || {};
  const frozenQualityText = frozen.holding_snapshot_quality
    ? ` · 持仓质量${frozen.holding_snapshot_quality}${frozen.holding_snapshot_available ? "" : "/不可用"}`
    : "";
  const frozenText = frozen.official_manual_reference
    ? " · 盘前正式已冻结"
    : (frozen.available && frozen.ai_status === "ok" && !frozen.holding_snapshot_available ? " · 盘前冻结质量缺口" : (frozen.available ? " · 盘前冻结待AI" : " · 尚无正式冻结"));
  const marketAccessText = marketAccessFilterText(summary.market_access);
  const aiText = summary.ai_required_for_final_plan
    ? ` · ${summary.decision_status_label || "本地草稿，等待 AI 复核"}`
    : "";
  const sellablePolicyText = Number(summary.sellable_position_mismatch_count || 0) > 0
    ? ` · T+1锁定${intText(summary.sellable_position_mismatch_count)}行`
    : "";
  return `推荐持仓${intText(coreIncluded)}/${intText(coreTarget)} · 复核上限${intText(included)}/${intText(maxItems)} · 样本池${intText(sourceTotal || included)} · 扩展仅复核${intText(extendedIncluded)}${holdingReviewText} · 候选${intText(summary.candidate_pool_count)} · 买/上行卖出/下行风控 ${intText(summary.suggested_buy)}/${intText(summary.suggested_sell)}/${intText(summary.suggested_risk)}${cashText}${riskText}${overflowText}${observationText}${limitedText}${coreOnlyText}${candidateSignalText}${sampleSizingText}${sellablePolicyText}${memoryText}${frozenText}${frozenQualityText}${marketAccessText}${aiText} · ${fmtTime(generatedAt)}`;
}

function frozenPlanPreviewRows(frozen) {
  if (!frozen || !Array.isArray(frozen.preview_items)) return [];
  return frozen.preview_items.filter((item) => item && item.plan_core !== false).slice(0, 8);
}

function frozenPlanPreviewMode(frozen) {
  if (!frozen) return "";
  if (frozen.fixed_reference_mode === "official") return "official";
  if (frozen.fixed_reference_mode === "local_reference") return "local_reference";
  if (frozen.official_manual_reference) return "official";
  if (frozen.available && frozen.ai_status === "ok") return "local_reference";
  return "";
}

function compactPlanText(value) {
  if (value === undefined || value === null) return "";
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") {
    return String(value).trim();
  }
  if (Array.isArray(value)) {
    return value.map((item) => compactPlanText(item)).filter(Boolean).join("；");
  }
  if (typeof value === "object") {
    const preferredFields = [
      "summary",
      "message",
      "label",
      "finding",
      "decision_effect",
      "missing_policy",
      "reason",
      "status",
      "text",
      "note",
    ];
    for (const field of preferredFields) {
      const text = compactPlanText(value[field]);
      if (text) return text;
    }
    return Object.entries(value)
      .slice(0, 4)
      .map(([key, item]) => {
        const text = compactPlanText(item);
        return text ? `${key}:${text}` : "";
      })
      .filter(Boolean)
      .join("；");
  }
  return "";
}

function frozenPlanActionText(item) {
  const parts = [];
  if (Number(item.buy_price) > 0) {
    parts.push(`买入观察线 ${fmtNumber(item.buy_price, 2)} / 上限 ${sharesText(item.buy_shares)} / 约${fmtNumber(item.buy_value, 0)}`);
  }
  if (Number(item.profit_price) > 0) {
    parts.push(`上行卖出观察 ${fmtNumber(item.profit_price, 2)} / ${sharesText(item.profit_shares)}`);
  }
  if (Number(item.risk_price) > 0) {
    parts.push(`下行风控/减仓线 ${fmtNumber(item.risk_price, 2)} / ${sharesText(item.risk_shares)}`);
  }
  return parts.join(" · ") || "等待盘中触发复核";
}

function renderFrozenPlanPreview(frozen) {
  const rows = frozenPlanPreviewRows(frozen);
  const mode = frozenPlanPreviewMode(frozen);
  if (!rows.length || !mode) return "";
  const isOfficial = mode === "official";
  const localReferenceNote = isOfficial ? "" : "AI本地固定参考，非正式账户计划；同日持仓/现金/可卖质量通过前不能当作正式计划。";
  const boundaryLines = [
    "不是一键全买清单；推荐持仓目标≤8，总复核≤15，扩展复核只做候补/观察。",
    "若实仓已超过8-10只：停止新增；T+1后优先减扩展、证据弱、超配或跌破风控线的仓位。",
    "今日新买且可卖为0的行只记录风险线，不把总持仓当今日可卖。",
  ];
  const html = rows.map((item) => {
    const evidence = compactPlanText(item.evidence_priority_status || item.cross_evidence_summary || item.plan_reason || "");
    const blocker = formatCrossEvidenceBlockerSummary(item.cross_evidence_blocker);
    return `
      <li>
        <strong>${escapeHtml(displayCodeName(item))}</strong>
        <small>#${intText(item.plan_rank || 0)} · ${escapeHtml(frozenPlanActionText(item))}</small>
        ${evidence ? `<small>${escapeHtml(evidence)}</small>` : ""}
        ${blocker ? `<small class="cross-blocker-line">互证阻断：${escapeHtml(blocker)}</small>` : ""}
      </li>
    `;
  }).join("");
  return `
    <div class="frozen-plan-preview ${isOfficial ? "official" : "local-reference"}">
      <span>盘前核心参考：不等于一键全买，盘中只做触发对照</span>
      ${localReferenceNote ? `<small class="frozen-plan-note">${escapeHtml(localReferenceNote)}</small>` : ""}
      <div class="frozen-plan-boundary">
        <strong>操作边界</strong>
        ${boundaryLines.map((line) => `<small>${escapeHtml(line)}</small>`).join("")}
      </div>
      <ul>${html}</ul>
    </div>
  `;
}

function formatFrozenPlanPreviewCopy(frozen) {
  const rows = frozenPlanPreviewRows(frozen);
  const mode = frozenPlanPreviewMode(frozen);
  if (!rows.length || !mode) return [];
  const lines = [
    "正式冻结核心参考行（不是一键全买清单；盘中实时表只做触发对照）:",
    "操作边界: 推荐持仓目标≤8；总复核≤15；扩展复核只做候补/观察。",
    "超配处理: 若实仓已超过8-10只，先停止新增；T+1后按扩展、证据弱、超配、跌破风控线顺序减回核心。",
  ];
  if (mode !== "official") {
    lines.splice(0, 1, "AI本地固定核心参考行（非正式账户计划，不是一键全买清单；盘中实时表只做触发对照）:");
    lines.push("说明: 已通过AI本地复核，但同日持仓/现金/可卖质量通过前不能当作正式账户计划。");
  }
  rows.forEach((item, index) => {
    const evidence = compactPlanText(item.evidence_priority_status || item.cross_evidence_summary || item.plan_reason || "--") || "--";
    const blocker = formatCrossEvidenceBlockerSummary(item.cross_evidence_blocker);
    const sellable = item.sellable_position !== undefined && item.sellable_position !== null
      ? item.sellable_position
      : (item.available_position || 0);
    const positionText = [
      `持仓 ${sharesText(item.position)}`,
      `可卖 ${sharesText(sellable)}`,
    ].join(" / ");
    lines.push(
      `${index + 1}. ${displayCodeName(item)} | #${intText(item.plan_rank || 0)} | ${frozenPlanActionText(item)} | ${positionText} | 依据 ${evidence}${blocker ? ` | 互证阻断 ${blocker}` : ""}`
    );
  });
  return lines;
}

function activitySupportRequestFromSummary(summary) {
  const data = summary || {};
  const basisContract = data.decision_basis_contract || {};
  const activityPolicy = basisContract.historical_activity_policy || {};
  return activityPolicy.broker_support_request || data.activity_broker_support_request || {};
}

function formatActivitySupportRequestCopy(summary) {
  const data = summary || {};
  const request = activitySupportRequestFromSummary(data);
  if (!request || !request.requested_capability) return "";
  const officialCopyMessage = typeof request.copy_message_zh === "string" ? request.copy_message_zh.trim() : "";
  if (officialCopyMessage) {
    return officialCopyMessage;
  }
  const observation = request.current_observation || {};
  const questions = Array.isArray(request.questions) ? request.questions.filter(Boolean) : [];
  const notRequested = Array.isArray(request.not_requested) ? request.not_requested.filter(Boolean) : [];
  const connectionText = activityConnectionProbeText(observation) || activityConnectionProbeText(data);
  const lines = [
    "AShare Copilot 只读委托/成交通道支持请求",
    "",
    `请求能力: ${request.requested_capability}`,
    `用途: ${request.purpose || "确认本地 QMT/XtQuant 只读当日委托、委托状态、成交查询能力，用于人工复盘和 AI 研究审稿。"}`,
    "",
    "当前本地观察:",
    `- 行情侧: miniquote=${observation.miniquote_running} / XtMiniQmt=${observation.xtmini_running} / 58610=${observation.quote_port_58610_open}`,
    `- 账户活动侧: minibroker=${observation.minibroker_running} / minibroker.exe存在=${observation.minibroker_file_exists} / BrokerProxy.exe存在=${observation.brokerproxy_file_exists} / 58600=${observation.full_client_port_58600_open}`,
    `- readiness=${observation.readiness_status || "--"} / activity_failure=${observation.activity_failure_status || "--"} / evidence=${observation.activity_evidence_level || "--"} / ready_to_probe=${observation.ready_to_probe}`,
    `- 连接预检: ${connectionText || "--"}`,
    `- 本地接口观察: orders_scope=${observation.orders_scope || "--"} / trades_scope=${observation.trades_scope || "--"} / historical_backfill_available=${observation.historical_backfill_available}`,
    "",
    "请帮忙确认:",
  ];
  questions.forEach((item) => lines.push(`- ${item}`));
  lines.push("");
  lines.push("我不需要也不请求:");
  notRequested.forEach((item) => lines.push(`- ${item}`));
  lines.push("");
  lines.push("安全边界: 只需要本地只读委托/委托状态/成交快照用于人工复盘和 AI 研究审稿；不提交订单、不撤单、不做批量/预埋/CSV/文件单、不保存密码、不自动登录券商账户。");
  return lines.join("\n");
}

function renderActivitySupportRequestBlock(summary) {
  const request = activitySupportRequestFromSummary(summary);
  if (!request || !request.requested_capability) return "";
  const observation = request.current_observation || {};
  const questions = Array.isArray(request.questions) ? request.questions.filter(Boolean) : [];
  const notRequested = Array.isArray(request.not_requested) ? request.not_requested.filter(Boolean) : [];
  const connectionText = activityConnectionProbeText(observation) || activityConnectionProbeText(summary);
  const statusText = [
    observation.readiness_status ? `readiness=${observation.readiness_status}` : "",
    observation.activity_failure_status ? `failure=${observation.activity_failure_status}` : "",
    Object.prototype.hasOwnProperty.call(observation, "ready_to_probe") ? `ready_to_probe=${observation.ready_to_probe ? "true" : "false"}` : "",
  ].filter(Boolean).join(" / ");
  const questionText = questions.slice(0, 2).join("；");
  return `
    <div class="plan-governance-card missing activity-support-card">
      <div>
        <strong>只读委托/成交通道支持请求</strong>
        <span>${escapeHtml(request.requested_capability)}</span>
        <small>${escapeHtml(statusText || "当前没有可用的只读委托/成交快照。")}</small>
        ${connectionText ? `<small>${escapeHtml(connectionText)}</small>` : ""}
        ${questionText ? `<small>优先确认：${escapeHtml(questionText)}</small>` : ""}
        <small>不请求：${escapeHtml(notRequested.slice(0, 7).join(" / ") || "--")}</small>
        <button type="button" class="compact-action" data-action="copy-activity-support-request">复制给客户经理/QMT支持</button>
      </div>
    </div>
  `;
}

async function copyActivitySupportRequest(target) {
  const summary = (latestDailyPlanData || {}).summary || {};
  const text = formatActivitySupportRequestCopy(summary);
  if (!text) {
    flashButtonText(target, "暂无请求");
    return;
  }
  const originalText = target.textContent || "复制";
  target.disabled = true;
  try {
    await copyTextToClipboard(text);
    target.textContent = "已复制";
  } catch (error) {
    target.textContent = "复制失败";
  }
  window.setTimeout(() => {
    target.textContent = originalText;
    target.disabled = false;
  }, 1400);
}

function renderDailyPlanGovernance(summary, items = []) {
  const node = document.getElementById("dailyPlanGovernance");
  if (!node) return;
  const data = summary || {};
  const planItems = Array.isArray(items) ? items : [];
  const frozen = data.official_frozen_plan || {};
  const basis = Array.isArray(data.decision_basis_weights) ? data.decision_basis_weights : [];
  const crossChecks = Array.isArray(data.decision_cross_check_requirements) ? data.decision_cross_check_requirements : [];
  const frozenClass = frozen.official_manual_reference ? "ok" : (frozen.available ? "warning" : "missing");
  const frozenMeta = frozen.available
    ? [
        `交易日 ${frozen.target_date || "--"}`,
        `AI ${frozen.ai_status || "unknown"}`,
        `持仓质量 ${frozen.holding_snapshot_quality || "--"}${frozen.holding_snapshot_available ? "" : "/不可用"}`,
        `推荐 ${intText(frozen.core_count || 0)}/${intText((data.core_target || 8))}`,
        `情景 ${intText(frozen.scenario_count || 0)}`,
        frozen.activity_evidence_label || "",
      ].join(" · ")
    : [
        `目标 ${frozen.target_date || "--"}`,
        frozen.latest_available_date ? `最近快照 ${frozen.latest_available_date}` : "",
      ].filter(Boolean).join(" · ");
  const basisItems = basis.slice(0, 6).map((item, index) => {
    const priority = item.priority || index + 1;
    const weight = item.weight !== undefined ? ` · 权重${item.weight}` : "";
    const role = item.role ? ` · ${basisRoleText(item.role)}` : "";
    return `<li><strong>${intText(priority)}. ${escapeHtml(item.label || item.key || "--")}</strong><small>${escapeHtml(weight + role)}</small></li>`;
  }).join("");
  const crossText = crossChecks.slice(0, 6).map((item) => `<span>${escapeHtml(item)}</span>`).join("");
  const activityLabel = data.activity_evidence_label || (data.activity_snapshot_available ? "只读委托/成交已读" : "只读委托/成交快照缺失");
  const activityMessage = data.activity_evidence_message || (data.activity_snapshot_available
    ? "委托/成交活动会参与当前计划的交叉验证。"
    : "相关对照会标记为缺失，不能当成支持依据。");
  const activityDateText = [
    data.activity_snapshot_date ? `快照 ${data.activity_snapshot_date}` : "",
    data.activity_latest_archive_date ? `最近归档 ${data.activity_latest_archive_date}` : "",
  ].filter(Boolean).join("，");
  const activityHistoryText = [
    data.activity_archive_snapshot_count ? `历史快照 ${intText(data.activity_archive_snapshot_count || 0)}` : "",
    data.activity_historical_code_count ? `历史代码 ${intText(data.activity_historical_code_count || 0)}` : "",
    data.activity_evidence_code_count && !data.activity_snapshot_available ? `证据代码 ${intText(data.activity_evidence_code_count || 0)}` : "",
  ].filter(Boolean).join("，");
  const activityText = data.activity_snapshot_available
    ? `${activityLabel}：代码 ${intText(data.activity_snapshot_code_count || 0)}，委托 ${intText(data.activity_snapshot_order_count || 0)}，成交 ${intText(data.activity_snapshot_trade_count || 0)}，历史快照 ${intText(data.activity_archive_snapshot_count || 0)}${activityDateText ? `，${activityDateText}` : ""}。${activityMessage}`
    : `${activityLabel}：${activityMessage}${activityHistoryText ? `；${activityHistoryText}` : ""}${activityDateText ? `（${activityDateText}）` : ""}`;
  const marketBenchmarkText = data.market_benchmark_available
    ? `本地宽基对照：样本 ${intText(data.market_benchmark_sample_code_count || 0)} 只，最新 ${data.market_benchmark_latest_trade_date || "--"}，20日中位 ${fmtNumber(data.market_benchmark_pct_20d_median, 2)}%，20日上涨占比 ${fmtNumber(data.market_benchmark_pct_20d_positive_ratio, 1)}%。${data.market_benchmark_policy || ""}`
    : `本地宽基对照：暂缺全市场日线样本基准；行业/大盘对照会保留为证据缺口。${data.market_benchmark_policy || ""}`;
  const memoryText = `复盘学习：正式 AI 样本 ${intText(data.memory_official_review_count || 0)}，跳过草稿/手动备注 ${intText(data.memory_draft_review_skipped_count || 0)}，本次排序修正 ${intText(data.memory_rank_adjustment_count || 0)}`;
  const evidenceRankText = data.evidence_ranking_applied
    ? `证据预审排序：修正 ${intText(data.evidence_rank_adjustment_count || 0)}，升 ${intText(data.evidence_rank_positive_count || 0)} / 降 ${intText(data.evidence_rank_negative_count || 0)}，冲突 ${intText(data.evidence_rank_conflict_count || 0)}，待补 ${intText(data.evidence_rank_missing_count || 0)}，自适应复核 ${intText(data.adaptive_review_total || 0)}。${data.evidence_rank_policy || ""} ${data.adaptive_review_policy || ""}`
    : "证据预审排序尚未运行；推荐持仓仍需等待本地证据上下文。";
  const sellableMismatchCount = Number(data.sellable_position_mismatch_count || 0);
  const sellablePolicyText = data.sellable_quantity_policy || "上行卖出和下行风控股数只按可卖数量计算；可卖未知或为 0 时只显示价格线，不填股数。";
  const sellablePolicyClass = sellableMismatchCount > 0 ? "warning" : "ok";
  const sellablePolicyMeta = sellableMismatchCount > 0
    ? `有 ${intText(sellableMismatchCount)} 行总持仓大于今日可卖，已按可卖数量封顶。`
    : "当前持仓计划没有发现总持仓大于可卖数量的行。";
  const seatPolicy = data.seat_policy || "推荐持仓采用每日小组合席位制，推荐持仓最多 8 行，总复核清单最多 15 行。";
  const samplePoolPolicy = data.sample_pool_policy || "观察池和候选只是样本池，跟踪记录不会直接增加推荐仓位。";
  const rebalancePolicy = data.daily_rebalance_policy || data.subtraction_policy || "每次刷新都会重新排序，低排名样本留在观察/研究池。";
  const contract = data.holding_recommendation_contract || {};
  const reviewContract = data.decision_review_contract || {};
  const workflowContract = data.formal_workflow_contract || {};
  const basisContract = data.decision_basis_contract || {};
  const basisCadence = basisContract.cadence || {};
  const basisAiPolicy = basisContract.ai_policy || {};
  const basisActivityPolicy = basisContract.historical_activity_policy || {};
  const activityOrdersScope = basisActivityPolicy.interface_orders_scope || data.activity_interface_orders_scope || "--";
  const activityTradesScope = basisActivityPolicy.interface_trades_scope || data.activity_interface_trades_scope || "--";
  const activityHistoricalMethods = Array.isArray(basisActivityPolicy.historical_order_trade_methods)
    ? basisActivityPolicy.historical_order_trade_methods
    : (Array.isArray(data.activity_interface_historical_order_trade_methods) ? data.activity_interface_historical_order_trade_methods : []);
  const activityInterfaceSummary = basisActivityPolicy.interface_summary || data.activity_interface_summary || "";
  const activityFailureStatus = basisActivityPolicy.failure_status || data.activity_failure_status || "";
  const activitySupportRequest = basisActivityPolicy.broker_support_request || data.activity_broker_support_request || {};
  const activitySupportQuestions = Array.isArray(activitySupportRequest.questions) ? activitySupportRequest.questions : [];
  const activitySupportNotRequested = Array.isArray(activitySupportRequest.not_requested) ? activitySupportRequest.not_requested : [];
  const activitySupportObservation = activitySupportRequest.current_observation || {};
  const activitySupportConnectionText = activityConnectionProbeText(activitySupportObservation) || activityConnectionProbeText(data);
  const activitySupportText = activitySupportRequest.requested_capability
    ? `Broker/QMT support: ${activitySupportRequest.requested_capability}; ${activitySupportConnectionText || "connect preflight --"}; not requested: ${activitySupportNotRequested.slice(0, 7).join(" / ") || "--"}; first question: ${activitySupportQuestions[0] || "--"}`
    : "";
  const activitySupportBlock = renderActivitySupportRequestBlock(data);
  const reviewGate = reviewContract.official_gate || {};
  const aiReadiness = data.ai_readiness || {};
  const aiEnv = aiReadiness.environment || {};
  const aiPackagePolicy = aiReadiness.package_policy || {};
  const aiReadinessReady = Boolean(aiReadiness.can_request_ai);
  const aiReadinessClass = aiReadinessReady ? "ok" : "missing";
  const aiMissingText = Array.isArray(aiReadiness.missing_requirements) && aiReadiness.missing_requirements.length
    ? aiReadiness.missing_requirements.join(", ")
    : "none";
  const aiReadinessText = [
    aiReadiness.label || (aiReadinessReady ? "AI ready" : "AI missing"),
    `enabled=${aiEnv.enabled_flag_active ? "yes" : "no"}`,
    `key=${aiEnv.api_key_present ? "present" : "missing"}`,
    `model=${aiEnv.model || "--"}`,
    `missing=${aiMissingText}`,
  ].join(" · ");
  const aiSafetyText = [
    aiReadiness.no_network_call ? "readiness check does not call AI" : "readiness check needs review",
    aiEnv.api_key_value_returned === false ? "API key value hidden" : "API key visibility needs review",
    aiPackagePolicy.compact_packages_only ? "compact packages only" : "package policy missing",
    aiPackagePolicy.raw_tick_streams_allowed === false ? "no raw ticks" : "raw tick policy missing",
  ].join(" · ");
  const reviewCrossChecks = Array.isArray(reviewContract.required_cross_checks) ? reviewContract.required_cross_checks : [];
  const selfSelectImpactText = contract.self_select_impact === "expands_sample_pool_only" ? "只扩样本" : "需检查";
  const dailyUpdateText = contract.daily_update_mode === "rerank_and_subtract_each_refresh" ? "重排减法" : "需检查";
  const sampleSizingText = contract.sample_pool_buy_sizing_visible === false ? "隐藏" : "需检查";
  const recommendationIndependenceText = contract.recommendation_count_independent_from_watchlist_count ? "独立" : "需检查";
  const aiContractText = reviewContract.version ? "已挂载" : "缺失";
  const basisContractText = basisContract.status === "ready" ? "已锁定" : "需检查";
  const workflowText = workflowContract.status === "ready" ? "已锁定" : "待检查";
  const aiGateText = reviewGate.premarket_plan_requires_ai && reviewGate.premarket_brief_requires_ai && reviewGate.postmarket_learning_requires_ai
    ? "必须"
    : "待查";
  const contractChips = [
    ["观察池", "样本"],
    ["推荐持仓", `${intText(data.recommended_holding_count || data.core_included_count || 0)}/${intText(data.recommended_holding_limit || data.core_target || 8)}`],
    ["总复核", `${intText(data.included_count || data.review_row_count || 0)}/${intText(data.max_items || data.review_hard_limit || 15)}`],
    ["自动剔除", intText(data.overflow_count || 0)],
    ["自选影响", selfSelectImpactText],
    ["样本池股数", sampleSizingText],
    ["推荐独立", recommendationIndependenceText],
    ["每日更新", dailyUpdateText],
    ["可卖口径", sellableMismatchCount > 0 ? `${intText(sellableMismatchCount)}行锁定` : "已校验"],
    ["买入分配", data.buy_allocation_requires_candidate_signal ? "候选信号" : "待复核"],
    ["AI复核契约", aiContractText],
    ["依据节奏", basisContractText],
    ["互证阻断", data.cross_evidence_blocker_report_available ? `${intText(data.cross_evidence_blocker_rows_with_unresolved || 0)}行` : "未生成"],
    ["AI环境", aiReadinessReady ? "就绪" : "缺口"],
    ["正式门槛", aiGateText],
    ["正式工作流", workflowText],
  ].map((item) => `
    <span class="plan-contract-chip">
      <strong>${escapeHtml(item[0])}</strong>
      <em>${escapeHtml(item[1])}</em>
    </span>
  `).join("");
  node.innerHTML = `
    <div class="plan-compact-strip">
      <div class="plan-contract-strip">${contractChips}</div>
      <div class="plan-compact-note">
        <strong>${escapeHtml(frozen.label || "持仓计划")}</strong>
        <span>${escapeHtml(frozenMeta || "实时计划")}</span>
        <span>${escapeHtml(activityLabel)}：${escapeHtml(activityMessage)}</span>
        <span>${escapeHtml(sellablePolicyMeta)}</span>
      </div>
    </div>
  `;
}

function renderDecisionBasisPriorityMap(summary, items) {
  const data = summary || {};
  const model = decisionBasisPriorityModel(data);
  if (!model.length) return "";
  const itemList = Array.isArray(items) ? items : [];
  const aggregate = aggregateEvidencePriorityRows(itemList);
  const totalRows = itemList.length || Number(data.included_count || data.review_row_count || 0);
  const rows = model.map((item, index) => {
    const key = item.key || "";
    const agg = aggregate[key] || {};
    const priority = Number(item.priority || index + 1);
    const supported = Number(agg.supported || 0);
    const partial = Number(agg.partial || 0);
    const missing = Number(agg.missing || 0);
    const review = Number(agg.review || 0);
    const conflict = Number(agg.conflict || 0);
    const missingInputs = Number(agg.missingInputs || 0);
    const covered = Number(agg.total || 0);
    const hardGate = Boolean(agg.hardGate || item.hard_gate || item.role === "gating");
    const statusClass = covered <= 0
      ? "missing"
      : ((missing + review + conflict + partial + missingInputs) > 0 ? "warning" : "ok");
    const effect = agg.decisionEffect || basisDecisionEffect(key);
    const missingPolicy = agg.missingPolicy || basisMissingPolicy(key);
    const role = basisRoleText(item.role || (hardGate ? "gating" : ""));
    const weight = item.weight !== undefined ? `权重 ${item.weight}` : "";
    const statusText = [
      `覆盖 ${intText(covered)}/${intText(totalRows)}`,
      supported ? `支 ${intText(supported)}` : "",
      partial ? `部 ${intText(partial)}` : "",
      review ? `待 ${intText(review)}` : "",
      conflict ? `冲 ${intText(conflict)}` : "",
      missing ? `缺 ${intText(missing)}` : "",
      missingInputs ? `缺输入 ${intText(missingInputs)}` : "",
    ].filter(Boolean).join(" · ");
    return `
      <div class="basis-priority-row ${escapeAttr(statusClass)}">
        <div class="basis-priority-rank">${intText(priority)}</div>
        <div class="basis-priority-main">
          <strong>${escapeHtml(item.label || key || "--")}</strong>
          <span>${escapeHtml([role, weight, hardGate ? "硬门槛" : ""].filter(Boolean).join(" · ") || "--")}</span>
          <small>${escapeHtml(effect)}</small>
          <small>${escapeHtml(missingPolicy)}</small>
        </div>
        <div class="basis-priority-status">${escapeHtml(statusText)}</div>
      </div>
    `;
  }).join("");
  const aiPolicy = data.decision_basis_contract || {};
  return `
    <div class="basis-overview-section">
      <div class="basis-overview-head">
        <strong>选股依据优先级地图</strong>
        <span>不是只看盘面或现价：先硬约束，再历史强度，再行业/大盘、国际新闻、公司事件、委托活动和复盘记忆互证。</span>
      </div>
      <div class="basis-priority-map">${rows}</div>
      <small>${escapeHtml(aiPolicy.context_expansion_policy || "AI 复核必须主动补充上下文对照；缺失或冲突只降低置信度，不能当成支持理由。")}</small>
    </div>
  `;
}

function renderPairwiseCrossEvidenceOverview(summary, items) {
  const data = summary || {};
  const itemList = Array.isArray(items) ? items : [];
  const aggregate = aggregatePairwiseEvidenceRows(itemList);
  const labels = pairwiseEvidenceLabels(data, itemList);
  if (!labels.length) return "";
  const totalRows = itemList.length || Number(data.included_count || data.review_row_count || 0);
  const completeRows = itemList.filter((item) => pairwiseRowsForItem(item).length >= 11).length;
  const totalCounts = Object.values(aggregate).reduce((acc, row) => {
    acc.supported += Number(row.supported || 0);
    acc.review += Number(row.review || 0);
    acc.conflict += Number(row.conflict || 0);
    acc.missing += Number(row.missing || 0);
    acc.total += Number(row.total || 0);
    return acc;
  }, { supported: 0, review: 0, conflict: 0, missing: 0, total: 0 });
  const rows = labels.map((item, index) => {
    const key = item.key || `check_${index + 1}`;
    const agg = aggregate[key] || {};
    const supported = Number(agg.supported || 0);
    const review = Number(agg.review || 0);
    const conflict = Number(agg.conflict || 0);
    const missing = Number(agg.missing || 0);
    const covered = Number(agg.total || 0);
    const statusClass = covered <= 0
      ? "missing"
      : ((review + conflict + missing) > 0 ? "warning" : "ok");
    const detail = [
      supported ? `支 ${intText(supported)}` : "",
      review ? `待 ${intText(review)}` : "",
      conflict ? `冲 ${intText(conflict)}` : "",
      missing ? `缺 ${intText(missing)}` : "",
    ].filter(Boolean).join(" · ") || `覆盖 ${intText(covered)}`;
    return `
      <span class="pairwise-check-pill ${escapeAttr(statusClass)}">
        <strong>${intText(item.priority || index + 1)}. ${escapeHtml(item.label || crossEvidenceBlockerKeyText(key))}</strong>
        <em>${escapeHtml(detail)}</em>
      </span>
    `;
  }).join("");
  const reviewContract = data.decision_review_contract || {};
  const expansion = reviewContract.context_expansion_rule || (data.decision_basis_contract || {}).context_expansion_policy || "";
  return `
    <div class="basis-overview-section">
      <div class="basis-overview-head">
        <strong>互证矩阵覆盖</strong>
        <span>行内 11 项互证覆盖 ${intText(completeRows)}/${intText(totalRows)}；合计 支 ${intText(totalCounts.supported)} / 待 ${intText(totalCounts.review)} / 冲 ${intText(totalCounts.conflict)} / 缺 ${intText(totalCounts.missing)}。</span>
      </div>
      <div class="pairwise-check-map">${rows}</div>
      <small>${escapeHtml(expansion || "用户列举的因素只是最低清单，AI 必须按当天上下文继续补充对照和盘后验证问题。")}</small>
    </div>
  `;
}

function renderPointEvidenceAdjustmentOverview(summary, items) {
  const data = summary || {};
  const itemList = Array.isArray(items) ? items : [];
  const version = data.point_evidence_adjustment_version || "";
  if (!version && !itemList.some((item) => item && item.evidence_point_adjustment)) return "";
  const totalRows = itemList.length || Number(data.included_count || data.review_row_count || 0);
  const adjusted = Number(data.point_evidence_adjusted_row_count || 0);
  const gapRows = Number(data.point_evidence_gap_row_count || 0);
  const buyReduced = Number(data.point_evidence_buy_size_reduced_count || 0);
  const buySuppressed = Number(data.point_evidence_buy_suppressed_count || 0);
  const buyDeeper = Number(data.point_evidence_buy_deeper_count || 0);
  const sellTightened = Number(data.point_evidence_sell_tightened_count || 0);
  const riskTightened = Number(data.point_evidence_risk_tightened_count || 0);
  const actionCounts = aggregatePointAdjustmentActions(itemList);
  const actionPills = Object.entries(actionCounts).map(([key, count]) => `
    <span class="point-adjustment-pill ${escapeAttr(pointAdjustmentActionClass(key))}">
      <strong>${escapeHtml(pointAdjustmentActionText(key))}</strong>
      <em>${intText(count)}行</em>
    </span>
  `).join("");
  const stats = [
    ["已调节", `${intText(adjusted)}/${intText(totalRows)}`],
    ["证据缺口", `${intText(gapRows)}行`],
    ["买入股数压缩", `${intText(buyReduced)}行`],
    ["买入暂缓", `${intText(buySuppressed)}行`],
    ["买点更深", `${intText(buyDeeper)}行`],
    ["止盈收近", `${intText(sellTightened)}行`],
    ["风控收紧", `${intText(riskTightened)}行`],
  ].map((item) => `
    <span class="point-adjustment-stat">
      <strong>${escapeHtml(item[0])}</strong>
      <em>${escapeHtml(item[1])}</em>
    </span>
  `).join("");
  return `
    <div class="basis-overview-section point-adjustment-overview">
      <div class="basis-overview-head">
        <strong>证据实际调节点位/股数</strong>
        <span>本地扫描先给初始线，再由证据置信度、冲突、缺口、活动/复盘缺失去压缩买入、加深买点、收近止盈或收紧风控。</span>
      </div>
      <div class="point-adjustment-stats">${stats}</div>
      ${actionPills ? `<div class="point-adjustment-actions">${actionPills}</div>` : ""}
      <small>${escapeHtml(data.point_evidence_adjustment_policy || "证据调节只改变本地人工观察线和参考股数，不生成券商指令；缺失或冲突不能当作支持。")}</small>
    </div>
  `;
}

function renderPremarketScenarioOverview(summary, items) {
  const data = summary || {};
  const itemList = Array.isArray(items) ? items : [];
  const aggregate = aggregatePremarketScenarioRows(itemList);
  const total = Number(data.scenario_plan_total_count || aggregate.total || 0);
  const rowsWithScenarios = Number(data.scenario_plan_row_count || aggregate.rows || 0);
  if (total <= 0) return "";
  const stats = [
    ["覆盖行", `${intText(rowsWithScenarios)}/${intText(itemList.length || data.included_count || data.review_row_count || 0)}`],
    ["分支总数", intText(total)],
    ["买入/补仓", intText(data.scenario_buy_or_replenish_count || aggregate.buy_or_replenish || 0)],
    ["止盈/做T", intText(data.scenario_profit_take_or_t_count || aggregate.profit_take_or_t || 0)],
    ["下行风控", intText(data.scenario_risk_control_count || aggregate.risk_control || 0)],
    ["等待", intText(data.scenario_wait_count || aggregate.wait || 0)],
  ].map((item) => `
    <span class="scenario-stat">
      <strong>${escapeHtml(item[0])}</strong>
      <em>${escapeHtml(item[1])}</em>
    </span>
  `).join("");
  const samples = scenarioSampleRows(itemList).slice(0, 8).map((row) => `
    <span class="scenario-sample ${escapeAttr(scenarioActionClass(row.action_type))}">
      <strong>${escapeHtml(displayCodeName(row.item || {}))}</strong>
      <em>${escapeHtml(scenarioActionText(row.action_type))}</em>
      <small>${escapeHtml(scenarioLineText(row.scenario || {}))}</small>
    </span>
  `).join("");
  return `
    <div class="basis-overview-section scenario-overview">
      <div class="basis-overview-head">
        <strong>盘前情景/操作分支</strong>
        <span>把买入/补仓、止盈/做T、下行风控和等待先固定成盘前复核分支；盘中只记录触发，盘后再按成功/失败/未验证学习。</span>
      </div>
      <div class="scenario-stats">${stats}</div>
      ${samples ? `<div class="scenario-samples">${samples}</div>` : ""}
      <small>${escapeHtml(data.scenario_plan_policy || "所有分支只做人工复核，不是交易指令；缺少同日或日期匹配的只读委托/成交证据时，只能写推断或未验证。")}</small>
    </div>
  `;
}

function decisionBasisPriorityModel(summary) {
  const data = summary || {};
  const contract = data.decision_basis_contract || {};
  const review = data.decision_review_contract || {};
  if (Array.isArray(contract.evidence_priority_model) && contract.evidence_priority_model.length) {
    return contract.evidence_priority_model;
  }
  if (Array.isArray(review.evidence_priority_model) && review.evidence_priority_model.length) {
    return review.evidence_priority_model;
  }
  if (Array.isArray(data.decision_basis_weights) && data.decision_basis_weights.length) {
    return data.decision_basis_weights;
  }
  return [];
}

function aggregateEvidencePriorityRows(items) {
  const result = {};
  (Array.isArray(items) ? items : []).forEach((item) => {
    evidencePriorityRowsForItem(item).forEach((row) => {
      const key = row.key || "";
      if (!key) return;
      if (!result[key]) {
        result[key] = {
          total: 0,
          supported: 0,
          partial: 0,
          review: 0,
          conflict: 0,
          missing: 0,
          missingInputs: 0,
          hardGate: false,
          decisionEffect: "",
          missingPolicy: "",
        };
      }
      const agg = result[key];
      const status = String(row.current_status || "").toLowerCase();
      agg.total += 1;
      agg.missingInputs += Number(row.missing_input_count || 0);
      agg.hardGate = agg.hardGate || Boolean(row.hard_gate);
      if (!agg.decisionEffect && row.decision_effect) agg.decisionEffect = row.decision_effect;
      if (!agg.missingPolicy && row.missing_policy) agg.missingPolicy = row.missing_policy;
      if (status === "supported" || status === "ready") agg.supported += 1;
      else if (status === "conflict") agg.conflict += 1;
      else if (status === "missing") agg.missing += 1;
      else if (status === "needs_ai_review" || status === "review") agg.review += 1;
      else agg.partial += 1;
    });
  });
  return result;
}

function evidencePriorityRowsForItem(item) {
  const chain = (item || {}).decision_basis_chain || {};
  const components = chain.components || {};
  const priority = components.evidence_priority_status || {};
  if (Array.isArray(priority.rows) && priority.rows.length) return priority.rows;
  const evidence = (item || {}).decision_evidence || {};
  const pointBasis = (item || {}).point_basis || {};
  const model = Array.isArray(evidence.priority_model)
    ? evidence.priority_model
    : (Array.isArray(pointBasis.priority_model) ? pointBasis.priority_model : []);
  const factors = Array.isArray(evidence.factors) ? evidence.factors : [];
  return (model.length ? model : factors).map((row) => ({
    key: row.key || "",
    current_status: row.current_status || row.status || "",
    missing_input_count: Array.isArray(row.missing_inputs) ? row.missing_inputs.length : Number(row.missing_input_count || 0),
    hard_gate: Boolean(row.hard_gate || row.role === "gating"),
    decision_effect: row.decision_effect || "",
    missing_policy: row.missing_policy || "",
  }));
}

function aggregatePairwiseEvidenceRows(items) {
  const result = {};
  (Array.isArray(items) ? items : []).forEach((item) => {
    pairwiseRowsForItem(item).forEach((row) => {
      const key = row.key || "";
      if (!key) return;
      if (!result[key]) {
        result[key] = { total: 0, supported: 0, review: 0, conflict: 0, missing: 0 };
      }
      const agg = result[key];
      const status = String(row.status || "").toLowerCase();
      agg.total += 1;
      if (status === "supported") agg.supported += 1;
      else if (status === "conflict") agg.conflict += 1;
      else if (status === "needs_ai_review" || status === "review") agg.review += 1;
      else agg.missing += 1;
    });
  });
  return result;
}

function pairwiseRowsForItem(item) {
  const chain = (item || {}).decision_basis_chain || {};
  const components = chain.components || {};
  const matrix = components.pairwise_cross_evidence_matrix || {};
  if (Array.isArray(matrix.rows) && matrix.rows.length) return matrix.rows;
  return pairwiseMatrixRows((item || {}).decision_evidence || {});
}

function pairwiseEvidenceLabels(summary, items) {
  const firstWithRows = (Array.isArray(items) ? items : [])
    .map((item) => pairwiseRowsForItem(item))
    .find((rows) => rows.length);
  if (firstWithRows && firstWithRows.length) {
    return firstWithRows.map((row, index) => ({
      key: row.key || "",
      label: row.label || crossEvidenceBlockerKeyText(row.key),
      priority: row.priority || index + 1,
    }));
  }
  const review = (summary || {}).decision_review_contract || {};
  const checks = Array.isArray(review.required_cross_checks)
    ? review.required_cross_checks
    : (Array.isArray((summary || {}).decision_cross_check_requirements) ? summary.decision_cross_check_requirements : []);
  return checks.map((item, index) => {
    if (typeof item === "string") {
      return { key: `check_${index + 1}`, label: item, priority: index + 1 };
    }
    return {
      key: item.key || `check_${index + 1}`,
      label: item.label || item.key || "--",
      priority: item.priority || index + 1,
    };
  });
}

function aggregatePointAdjustmentActions(items) {
  const counts = {};
  (Array.isArray(items) ? items : []).forEach((item) => {
    const adjustment = pointEvidenceAdjustmentForItem(item);
    const actions = Array.isArray(adjustment.applied_actions) ? adjustment.applied_actions : [];
    actions.forEach((action) => {
      if (!action) return;
      counts[action] = (counts[action] || 0) + 1;
    });
  });
  return counts;
}

function pointEvidenceAdjustmentForItem(item) {
  const data = item || {};
  if (data.evidence_point_adjustment && typeof data.evidence_point_adjustment === "object") {
    return data.evidence_point_adjustment;
  }
  const suggestion = data.suggestion || {};
  if (suggestion.evidence_point_adjustment && typeof suggestion.evidence_point_adjustment === "object") {
    return suggestion.evidence_point_adjustment;
  }
  const pointBasis = data.point_basis || {};
  if (pointBasis.evidence_point_adjustment && typeof pointBasis.evidence_point_adjustment === "object") {
    return pointBasis.evidence_point_adjustment;
  }
  return {};
}

function pointAdjustmentActionText(action) {
  const mapping = {
    buy_size_reduced_by_evidence: "买入股数压缩",
    buy_suppressed_by_evidence: "买入暂缓",
    buy_level_suppressed_near_risk: "买点贴近风控暂缓",
    buy_level_deeper_by_evidence: "买点更深",
    sell_level_tightened_by_evidence: "止盈/做T收近",
    risk_level_tightened_by_evidence: "风控收紧",
  };
  return mapping[action] || action || "证据调节";
}

function pointAdjustmentActionClass(action) {
  if (String(action || "").includes("risk")) return "risk";
  if (String(action || "").includes("sell")) return "sell";
  if (String(action || "").includes("suppressed")) return "missing";
  if (String(action || "").includes("buy")) return "buy";
  return "";
}

function formatPointEvidenceAdjustmentSummary(adjustment) {
  const data = adjustment || {};
  const actions = Array.isArray(data.applied_actions) ? data.applied_actions : [];
  const parts = actions.map(pointAdjustmentActionText);
  const multiplier = Number(data.buy_size_multiplier);
  const pullback = Number(data.buy_extra_pullback_pct);
  const sellCap = Number(data.sell_cap_above_price_pct);
  const riskTighten = Number(data.risk_tighten_below_price_pct);
  if (Number.isFinite(multiplier) && multiplier >= 0 && multiplier < 1) parts.push(`买入系数 ${multiplier.toFixed(2)}`);
  if (Number.isFinite(pullback) && pullback > 0) parts.push(`买点额外回落 ${pullback.toFixed(1)}%`);
  if (Number.isFinite(sellCap) && sellCap > 0) parts.push(`止盈上限 +${sellCap.toFixed(1)}%`);
  if (Number.isFinite(riskTighten) && riskTighten > 0) parts.push(`风控距现价 ${riskTighten.toFixed(1)}%`);
  if (data.reason_summary) parts.push(data.reason_summary);
  return parts.join("；");
}

function scenarioPlanForItem(item) {
  const data = item || {};
  if (data.scenario_plan && typeof data.scenario_plan === "object") return data.scenario_plan;
  const chain = data.decision_basis_chain || {};
  const components = chain.components || {};
  if (components.scenario_plan && typeof components.scenario_plan === "object") return components.scenario_plan;
  return {};
}

function scenariosForItem(item) {
  const plan = scenarioPlanForItem(item);
  if (Array.isArray(plan.scenarios)) return plan.scenarios.filter((row) => row && typeof row === "object");
  if (Array.isArray(plan.items)) return plan.items.filter((row) => row && typeof row === "object");
  return [];
}

function aggregatePremarketScenarioRows(items) {
  const counts = { rows: 0, total: 0, buy_or_replenish: 0, profit_take_or_t: 0, risk_control: 0, wait: 0 };
  (Array.isArray(items) ? items : []).forEach((item) => {
    const rows = scenariosForItem(item);
    if (rows.length) counts.rows += 1;
    counts.total += rows.length;
    rows.forEach((scenario) => {
      const key = scenarioActionKey(scenario.action_type);
      counts[key] = (counts[key] || 0) + 1;
    });
  });
  return counts;
}

function scenarioSampleRows(items) {
  const rows = [];
  (Array.isArray(items) ? items : []).forEach((item) => {
    scenariosForItem(item).forEach((scenario) => {
      rows.push({ item, scenario, action_type: scenarioActionKey(scenario.action_type) });
    });
  });
  const priority = { buy_or_replenish: 1, profit_take_or_t: 2, risk_control: 3, wait: 4 };
  return rows.sort((a, b) => (priority[a.action_type] || 9) - (priority[b.action_type] || 9));
}

function scenarioActionKey(action) {
  const text = String(action || "").trim();
  if (["buy", "replenish", "add", "buy_or_add", "buy_or_replenish"].includes(text)) return "buy_or_replenish";
  if (["profit_take", "t", "sell_high", "profit_take_or_t"].includes(text)) return "profit_take_or_t";
  if (["risk", "risk_sell", "stop_loss", "risk_control"].includes(text)) return "risk_control";
  return "wait";
}

function scenarioActionText(action) {
  const mapping = {
    buy_or_replenish: "买入/补仓",
    profit_take_or_t: "止盈/做T",
    risk_control: "下行风控",
    wait: "等待",
  };
  return mapping[scenarioActionKey(action)] || "等待";
}

function scenarioActionClass(action) {
  const key = scenarioActionKey(action);
  if (key === "buy_or_replenish") return "buy";
  if (key === "profit_take_or_t") return "sell";
  if (key === "risk_control") return "risk";
  return "wait";
}

function scenarioLineText(scenario) {
  const data = scenario || {};
  const level = Number(data.level || (data.point_basis_ref || {}).basis_level || 0);
  const shares = Number(data.shares || (data.point_basis_ref || {}).basis_shares || 0);
  const levelText = Number.isFinite(level) && level > 0 ? fmtNumber(level, 2) : "";
  const sharesLabel = Number.isFinite(shares) && shares > 0 ? sharesText(shares) : "";
  const trigger = String(data.trigger || "").trim();
  return [data.label || scenarioActionText(data.action_type), levelText, sharesLabel, trigger].filter(Boolean).join(" · ");
}

function formatScenarioCompactSummary(item) {
  const rows = scenariosForItem(item);
  if (!rows.length) return "";
  return rows.slice(0, 3).map((scenario) => {
    const action = scenarioActionText(scenario.action_type);
    const level = Number(scenario.level || (scenario.point_basis_ref || {}).basis_level || 0);
    const shares = Number(scenario.shares || (scenario.point_basis_ref || {}).basis_shares || 0);
    const levelText = Number.isFinite(level) && level > 0 ? fmtNumber(level, 2) : "";
    const sharesLabel = Number.isFinite(shares) && shares > 0 ? sharesText(shares) : "";
    return [action, levelText, sharesLabel].filter(Boolean).join(" ");
  }).join(" / ");
}

function basisDecisionEffect(key) {
  const mapping = {
    position_cash_and_risk: "决定是否能给买入股数、卖出股数和风险线，是仓位计划的硬约束。",
    historical_price_action: "用于判断候选强度、价格区域和点位是否有历史支撑。",
    sector_market_structure: "用于区分个股强弱来自自身，还是来自行业/大盘共振。",
    global_macro_and_news: "用于折扣隔夜海外、政策、商品、汇率和风险偏好带来的不确定性。",
    company_fundamentals_events: "用于校验业绩、公告、事件兑现和估值敏感性。",
    trading_memory_and_activity: "只让真实只读活动证据和 AI 通过的复盘样本影响后续信心。",
  };
  return mapping[key] || "用于影响排序、点位置信度或复核优先级。";
}

function basisMissingPolicy(key) {
  const mapping = {
    position_cash_and_risk: "缺少当前持仓/现金/可卖数量时，不能把总持仓当今日可卖，也不能生成正式账户计划。",
    historical_price_action: "缺历史走势时只能留作复核，不能凭现价强弱直接升为高置信推荐。",
    sector_market_structure: "缺行业/大盘对照时降低置信度，保留给 AI 或人工补证。",
    global_macro_and_news: "缺国际/新闻映射时不得忽略外部风险，只能标为证据缺口。",
    company_fundamentals_events: "缺业绩/公告/事件对照时，买入和止盈点位保持复核口径。",
    trading_memory_and_activity: "缺委托/成交证据不是没有交易，缺正式复盘也不能给记忆加分。",
  };
  return mapping[key] || "缺失或冲突必须显示为缺口，不能当作支持理由。";
}

function basisRoleText(role) {
  if (role === "gating") return "硬约束";
  if (role === "primary_evidence") return "主证据";
  if (role === "cross_check") return "交叉验证";
  if (role === "learning_feedback") return "学习反馈";
  return role || "";
}

function renderDailyPlanExcluded(summary) {
  const node = document.getElementById("dailyPlanExcluded");
  if (!node) return;
  const data = summary || {};
  const excluded = Array.isArray(data.excluded_preview) ? data.excluded_preview : [];
  const overflow = Number(data.overflow_count || 0);
  const observationOnly = Number(data.watchlist_observation_only_count || 0);
  if (!excluded.length && overflow <= 0 && observationOnly <= 0) {
    node.innerHTML = "";
    return;
  }
  const policy = data.subtraction_policy || "未入选项会留在观察/研究池，下一次刷新重新排序。";
  const header = `今日自动减法 · 未进推荐/复核 ${intText(overflow)} · 观察池仅保留 ${intText(observationOnly)}`;
  const rows = excluded.slice(0, 12).map((item) => {
    const scoreText = Number(item.candidate_score || 0) > 0 ? ` · 评分 ${fmtNumber(item.candidate_score, 1)}` : "";
    const evidenceText = Number(item.preselection_evidence_score || 0) > 0 || Number(item.preselection_rank_adjustment || 0) !== 0
      ? ` · 证据${fmtNumber(item.preselection_evidence_score, 1)} 排序${fmtSignedNumber(item.preselection_rank_adjustment || 0, 1)}`
      : "";
    const subtractionReason = item.subtraction_reason || item.why_excluded || "今日未进入持仓计划，继续留在观察/研究池。";
    const subtractionGaps = Array.isArray(item.subtraction_evidence_gaps) ? item.subtraction_evidence_gaps.filter(Boolean).join(" / ") : "";
    const subtractionNext = item.subtraction_next_action || "下一次盘前或手动刷新重新排序。";
    return `
      <li>
        <strong>#${intText(item.plan_rank)} ${escapeHtml(displayCodeName(item))}</strong>
        <span>${escapeHtml(item.plan_source_label || "--")}${escapeHtml(scoreText)}${escapeHtml(evidenceText)}</span>
        <small>减法依据：${escapeHtml(subtractionReason)}</small>
        <small>${subtractionGaps ? `待补：${escapeHtml(subtractionGaps)} · ` : ""}下一步：${escapeHtml(subtractionNext)}</small>
        <small>${escapeHtml(item.why_excluded || "今日未进入持仓计划，继续留在观察/研究池。")}</small>
      </li>
    `;
  }).join("");
  const moreText = overflow > excluded.length ? `<div class="plan-excluded-more">还有 ${intText(overflow - excluded.length)} 个来源未在预览中显示。</div>` : "";
  node.innerHTML = `
    <div class="plan-excluded-head">
      <strong>${escapeHtml(header)}</strong>
      <span>${escapeHtml(policy)}</span>
    </div>
    ${rows ? `<ul>${rows}</ul>` : `<div class="plan-excluded-more">今日没有可预览的未入选项。</div>`}
    ${moreText}
  `;
}

function dailyPlanRowClass(item) {
  const classes = [item.plan_core ? "plan-core-row" : "plan-extended-row"];
  if (item.plan_actionable === false) classes.push("plan-observation-row");
  return classes.join(" ");
}

function renderDailyPlan(data) {
  const body = document.getElementById("dailyPlanBody");
  if (!body) return;
  const summary = data.summary || {};
  const allItems = data.items || [];
  setText("dailyPlanSummary", holdingPlanSummaryText(summary, data.generated_at));
  renderDailyPlanGovernance(summary, allItems);
  renderDailyPlanExcluded(summary);
  renderDailyPlanFilterCounts(allItems);
  const items = dailyPlanVisibleItems(allItems);
  rememberStockNames(items);
  if (items.length === 0) {
    body.innerHTML = `<tr><td colspan="4" class="empty">当前视图暂无${escapeHtml(dailyPlanFilterLabel(dailyPlanFilter))}</td></tr>`;
    return;
  }

  body.innerHTML = items.map((item) => renderDailyPlanCompactRow(item)).join("");
  renderEvents(latestRawEvents);
}

function renderPlanStatus(plan) {
  const data = plan || {};
  const status = data.status || "unset";
  return `
    <span class="plan-status ${escapeAttr(status)}">${escapeHtml(data.label || "--")}</span>
    <span class="muted">${escapeHtml(planDistanceText(data))}</span>
  `;
}

function planDistanceText(plan) {
  const status = String((plan || {}).status || "");
  if (["unset", "holding", "no_position", "wait_quote", "restricted"].includes(status)) {
    return plan.message || "";
  }
  const value = Number(plan.distance_pct);
  if (!Number.isFinite(value)) return plan.message || "";
  if (value <= 0) return `已越过 ${Math.abs(value).toFixed(2)}%`;
  return `距离 ${value.toFixed(2)}%`;
}

function renderDailyPlanEditable(data) {
  const body = document.getElementById("dailyPlanBody");
  if (!body) return;
  latestDailyPlanData = data || {};
  const summary = data.summary || {};
  const allItems = data.items || [];
  setText("dailyPlanSummary", holdingPlanSummaryText(summary, data.generated_at));
  renderDailyPlanGovernance(summary, allItems);
  renderDailyPlanExcluded(summary);
  renderDailyPlanFilterCounts(allItems);

  if (document.activeElement && document.activeElement.closest("#dailyPlanBody")) {
    return;
  }

  const items = dailyPlanVisibleItems(allItems);
  rememberStockNames(items);
  if (items.length === 0) {
    body.innerHTML = `<tr><td colspan="4" class="empty">当前视图暂无${escapeHtml(dailyPlanFilterLabel(dailyPlanFilter))}</td></tr>`;
    return;
  }

  body.innerHTML = items.map((item) => renderDailyPlanCompactRow(item)).join("");
}

function renderDailyPlanCompactRow(item) {
  return `
    <tr class="${dailyPlanRowClass(item)}" data-plan-code="${escapeAttr(item.code || "")}">
      <td>${renderDailyPlanTargetCell(item)}</td>
      <td>${renderDailyPlanHoldingCell(item)}</td>
      <td>${renderDailyPlanDecisionCell(item)}</td>
      <td>${renderDailyPlanEvidenceCell(item)}</td>
    </tr>
  `;
}

function renderDailyPlanTargetCell(item) {
  const rank = Number((item || {}).plan_rank || 0);
  const score = Number((item || {}).candidate_score || 0);
  const rankText = rank > 0 ? `#${intText(rank)}` : "--";
  const role = (item || {}).plan_core ? "推荐持仓" : "扩展复核";
  const scoreText = score > 0 ? `评分 ${fmtNumber(score, 1)}` : "";
  return `
    <div class="plan-target-cell">
      <strong>${escapeHtml(displayCodeName(item))}</strong>
      <span>${escapeHtml(role)} ${escapeHtml(rankText)}${scoreText ? ` · ${escapeHtml(scoreText)}` : ""}</span>
      <small>${escapeHtml(dailyPlanPriceSourceText(item))} · 最新/收盘 ${fmtNumber((item || {}).latest_price)}</small>
    </div>
  `;
}

function renderDailyPlanHoldingCell(item) {
  return `
    <div class="plan-holding-cell">
      ${renderDailyPlanPositionCell(item)}
      ${renderDailyPlanPositionAdvice(item)}
      <small>${escapeHtml(dailyPlanSellableConstraintText(item))}</small>
    </div>
  `;
}

function renderDailyPlanDecisionCell(item) {
  const headline = dailyPlanDecisionHeadline(item);
  const pills = dailyPlanDecisionPills(item);
  const priceAction = renderDailyPlanPriceActionLogic(item);
  const levelLockText = dailyPlanLevelLockText(item);
  const scenario = formatScenarioCompactSummary(item || {});
  const blocker = formatCrossEvidenceBlockerSummary((item || {}).cross_evidence_blocker);
  return `
    <div class="plan-decision-cell ${escapeAttr(headline.className)}">
      <strong>${escapeHtml(headline.text)}</strong>
      <div class="plan-decision-pills">${pills}</div>
      ${priceAction}
      ${levelLockText ? `<small class="level-lock-line">${escapeHtml(levelLockText)}</small>` : ""}
      ${scenario ? `<small>情景 ${escapeHtml(scenario)}</small>` : ""}
      ${blocker ? `<small class="cross-blocker-line">互证阻断：${escapeHtml(blocker)}</small>` : ""}
    </div>
  `;
}

function renderDailyPlanPriceActionLogic(item) {
  const logic = (item || {}).price_action_logic || {};
  const lines = Array.isArray(logic.lines) ? logic.lines : [];
  const summary = String(logic.summary || "").trim();
  if (!summary && !lines.length) return "";
  const rows = lines.slice(0, 3).map((line) => {
    const side = String((line || {}).side || "wait");
    const state = String((line || {}).state || "waiting");
    const price = Number((line || {}).trigger_price || 0);
    const shares = Number((line || {}).shares || 0);
    const message = String((line || {}).message || "").trim();
    const action = String((line || {}).action || "").trim();
    const shareText = shares > 0 ? ` / ${sharesText(shares)}` : "";
    const trigger = price > 0 ? `${fmtNumber(price, 2)}${shareText}` : "--";
    return `
      <span class="price-action-line ${escapeAttr(side)} ${escapeAttr(state)}">
        <b>${escapeHtml(action || priceActionSideText(side))}</b>
        <em>${escapeHtml(trigger)}</em>
        <small>${escapeHtml(message)}</small>
      </span>
    `;
  }).join("");
  return `
    <div class="price-action-logic">
      ${summary ? `<small>${escapeHtml(summary)}</small>` : ""}
      ${rows}
    </div>
  `;
}

function priceActionSideText(side) {
  if (side === "upside") return "上行";
  if (side === "downside") return "下行";
  if (side === "buy") return "买入观察";
  return "等待";
}

function dailyPlanLevelLockText(item) {
  const lock = (item || {}).daily_plan_level_lock || {};
  const levels = lock.levels || {};
  const names = [];
  if (levels.buy) names.push("买入");
  if (levels.sell) names.push("上行");
  if (levels.risk) names.push("下行");
  if (!names.length) return "";
  const date = lock.trading_date || "";
  return `点位已锁定${date ? ` ${date}` : ""}：${names.join("/")}；盘中只做触发对照，不随行情浮动。`;
}

function dailyPlanDecisionHeadline(item) {
  const data = item || {};
  const position = Number(data.position || 0);
  const sellable = Number(data.sellable_position !== undefined ? data.sellable_position : data.available_position);
  const hasPosition = Number.isFinite(position) && position > 0;
  const hasSellable = Number.isFinite(sellable) && sellable > 0;
  if (!data.plan_core && hasPosition) return { text: "减仓/风险复核", className: "trim" };
  if (!data.plan_core) return { text: "扩展观察，不分配买入", className: "watch" };
  if (hasPosition && !hasSellable) return { text: "持有观察，今日不可卖", className: "hold" };
  if (hasPosition) return { text: "持仓复核，看卖出/风控", className: "hold" };
  if (data.buy_allocation_eligible === false || (data.suggestion || {}).buy_allocation_eligible === false) {
    return { text: "不新增，等待复核", className: "watch" };
  }
  return { text: "候选买入观察", className: "buy" };
}

function dailyPlanDecisionPills(item) {
  const data = item || {};
  const suggestion = data.suggestion || {};
  const position = Number(data.position || 0);
  const hasPosition = Number.isFinite(position) && position > 0;
  const pills = [];
  const buy = Number(suggestion.planned_buy_price);
  const buyShares = Number(suggestion.buy_shares || suggestion.allocated_additional_shares || suggestion.additional_shares || 0);
  const buyValue = Number(suggestion.planned_buy_value || 0);
  const sell = Number(suggestion.planned_sell_price);
  const sellShares = Number(suggestion.sell_shares || 0);
  const risk = Number(suggestion.planned_risk_price);
  const riskShares = Number(suggestion.risk_shares || 0);

  if (!hasPosition && data.plan_core && Number.isFinite(buy) && buy > 0 && Number.isFinite(buyShares) && buyShares > 0) {
    pills.push(planDecisionPill("buy", "买入观察", `${fmtNumber(buy, 2)} / ${sharesText(buyShares)}${buyValue > 0 ? ` / 约${fmtNumber(buyValue, 0)}` : ""}`));
  }
  if (hasPosition && Number.isFinite(sell) && sell > 0) {
    pills.push(planDecisionPill("sell", "上行处理", `${fmtNumber(sell, 2)}${sellShares > 0 ? ` / ${sharesText(sellShares)}` : " / 看可卖"}`));
  }
  if (hasPosition && Number.isFinite(risk) && risk > 0) {
    pills.push(planDecisionPill("risk", "下行减仓", `${fmtNumber(risk, 2)}${riskShares > 0 ? ` / ${sharesText(riskShares)}` : " / 看可卖"}`));
  }
  if (!pills.length && Number.isFinite(risk) && risk > 0) {
    pills.push(planDecisionPill("risk", "风险观察", fmtNumber(risk, 2)));
  }
  if (!pills.length) {
    pills.push(planDecisionPill("wait", "等待", "缺少可执行复核点"));
  }
  return pills.join("");
}

function planDecisionPill(kind, label, value) {
  return `
    <span class="plan-decision-pill ${escapeAttr(kind)}">
      <em>${escapeHtml(label)}</em>
      <strong>${escapeHtml(value)}</strong>
    </span>
  `;
}

function renderDailyPlanEvidenceCell(item) {
  return `
    <div class="plan-evidence-main">
      ${renderDailyPlanNotes(item)}
    </div>
  `;
}

function sharesTextWithZero(value) {
  const num = Number(value);
  if (!Number.isFinite(num) || num < 0) return "--";
  return `${Math.floor(num)}股`;
}

function dailyPlanAvailablePositionText(item) {
  const known = Boolean((item || {}).available_position_known);
  if (!known) return "未知";
  return sharesTextWithZero((item || {}).available_position);
}

function dailyPlanSellableConstraintText(item) {
  const data = item || {};
  const known = Boolean(data.available_position_known);
  const position = Number(data.position || 0);
  const available = Number(data.available_position || 0);
  const sellable = Number(data.sellable_position || 0);
  const locked = known ? Number(data.locked_position || Math.max(0, position - sellable)) : 0;
  if (!known) {
    return "可卖数量未知；上行卖出/下行风控只保留价格线，不填股数。";
  }
  if (!Number.isFinite(position) || position <= 0) {
    return `无持仓；今日可卖 ${sharesTextWithZero(available)}。`;
  }
  if (!Number.isFinite(available) || available <= 0 || !Number.isFinite(sellable) || sellable <= 0) {
    return `总持仓 ${sharesText(position)}；今日可卖 0股；上行卖出/下行风控不填股数。`;
  }
  if (Number.isFinite(locked) && locked > 0) {
    return `总持仓 ${sharesText(position)}；今日可卖 ${sharesText(sellable)}；T+1/冻结 ${sharesText(locked)}；卖出/风控按今日可卖封顶。`;
  }
  return `总持仓 ${sharesText(position)}；今日可卖 ${sharesText(sellable)}；卖出/风控按今日可卖计算。`;
}

function dailyPlanPriceSourceText(item) {
  const data = item || {};
  const quote = data.quote || {};
  const source = String(data.price_source || quote.price_source || quote.source || "");
  const tradeDate = data.price_trade_date || quote.price_trade_date || quote.latest_trade_date || "";
  let label = data.price_source_label || quote.price_source_label || "";
  if (!label) {
    if (source === "local_daily_bars_close") label = "日线收盘";
    else if (source === "holding_snapshot_price") label = "持仓快照价";
    else if (source === "candidate_close") label = "候选收盘";
    else if (source === "stock_latest_price") label = "本地价";
    else if (source) label = source;
    else label = "等待行情";
  }
  return tradeDate ? `${label} ${tradeDate}` : label;
}

function renderDailyPlanPriceCell(item) {
  return `
    <div class="plan-price-cell">
      <strong>${fmtNumber((item || {}).latest_price)}</strong>
      <small>${escapeHtml(dailyPlanPriceSourceText(item))}</small>
    </div>
  `;
}

function renderDailyPlanPositionCell(item) {
  const data = item || {};
  const known = Boolean(data.available_position_known);
  const available = Number(data.available_position || 0);
  const locked = known ? Number(data.locked_position || 0) : 0;
  const availableClass = known && available > 0 ? "" : "muted";
  const lockText = known && Number.isFinite(locked) && locked > 0
    ? `<small class="warning">T+1/冻结 ${sharesTextWithZero(locked)}</small>`
    : "";
  return `
    <div class="plan-position-cell">
      <strong>${sharesText(data.position)}</strong>
      <small class="${availableClass}">今日可卖 ${escapeHtml(dailyPlanAvailablePositionText(data))}</small>
      ${lockText}
    </div>
  `;
}

function renderDailyPlanRecommendation(item, side) {
  const suggestion = (item || {}).suggestion || {};
  const isBuy = side === "buy";
  const isRisk = side === "risk";
  const sideLabel = isBuy ? "买入" : (isRisk ? "下行风控" : "上行卖出");
  const pointBasisText = formatPointBasisSideSummary((item || {}).point_basis || {}, side);
  const buyEligible = suggestion.buy_allocation_eligible !== false && (item || {}).buy_allocation_eligible !== false;
  const price = Number(isBuy
    ? suggestion.planned_buy_price
    : (isRisk ? suggestion.planned_risk_price : suggestion.planned_sell_price));
  const shares = Number(isBuy
    ? (suggestion.buy_shares || suggestion.allocated_additional_shares || suggestion.additional_shares || 0)
    : (isRisk ? (suggestion.risk_shares || 0) : (suggestion.sell_shares || 0)));
  const value = Number(isBuy
    ? suggestion.planned_buy_value
    : (isRisk ? suggestion.planned_risk_value : suggestion.planned_sell_value));
  const reason = isBuy
    ? (suggestion.buy_reason || suggestion.message || "")
    : (isRisk ? (suggestion.risk_reason || suggestion.message || "") : (suggestion.sell_reason || suggestion.message || ""));
  const emptyLabel = isBuy
    ? (buyEligible ? "暂无买入建议" : "扩展仅复核不分配买入")
    : (isRisk ? "暂无下行风控建议" : "暂无上行卖出建议");
  const shareLabel = isBuy ? sharesText(shares) : `按今日可卖 ${sharesText(shares)}`;

  if (Number.isFinite(price) && price > 0 && Number.isFinite(shares) && shares > 0) {
    return `
      <div class="plan-recommendation ${isBuy ? "buy" : (isRisk ? "risk" : "sell")}" title="${escapeAttr(reason)}">
        <strong>${escapeHtml(sideLabel)} ${fmtNumber(price, 2)} / ${shareLabel}</strong>
        <small>${Number.isFinite(value) && value > 0 ? `约${fmtNumber(value, 0)}` : ""}</small>
        ${reason ? `<em>${escapeHtml(reason)}</em>` : ""}
        ${pointBasisText ? `<small class="point-basis-line">${escapeHtml(pointBasisText)}</small>` : ""}
      </div>
    `;
  }

  if (!isBuy && Number.isFinite(price) && price > 0) {
    const availableKnown = Boolean(suggestion.available_position_known || (item || {}).available_position_known);
    const available = availableKnown
      ? (suggestion.available_position !== null && suggestion.available_position !== undefined
        ? suggestion.available_position
        : (item || {}).available_position)
      : null;
    const availabilityText = availableKnown ? `可卖 ${sharesTextWithZero(available)}` : "可卖未知";
    return `
      <div class="plan-recommendation ${isRisk ? "risk" : "sell"}" title="${escapeAttr(reason)}">
        <strong>${escapeHtml(sideLabel)} ${fmtNumber(price, 2)}</strong>
        <small>${escapeHtml(availabilityText)}，不填股数</small>
        ${reason ? `<em>${escapeHtml(reason)}</em>` : ""}
        ${pointBasisText ? `<small class="point-basis-line">${escapeHtml(pointBasisText)}</small>` : ""}
      </div>
    `;
  }

  return `
    <div class="plan-recommendation muted" title="${escapeAttr(reason)}">
      <strong>${emptyLabel}</strong>
      ${reason ? `<em>${escapeHtml(reason)}</em>` : ""}
      ${pointBasisText ? `<small class="point-basis-line">${escapeHtml(pointBasisText)}</small>` : ""}
    </div>
  `;
}

function renderDailyPlanNotes(item) {
  const notes = String((item || {}).notes || "").trim();
  const rank = Number((item || {}).plan_rank || 0);
  const source = String((item || {}).plan_source_label || "").trim();
  const reason = String((item || {}).plan_reason || "").trim();
  const candidateScore = Number((item || {}).candidate_score || 0);
  const suggestion = (item || {}).suggestion || {};
  const evidence = (item || {}).decision_evidence || {};
  const pointBasis = (item || {}).point_basis || {};
  const activityReview = (item || {}).activity_review || {};
  const adaptiveReviewText = formatAdaptiveReviewSummary(item || {}, evidence);
  const activityReviewText = formatActivityReviewSummary(activityReview);
  const evidenceCard = renderDailyPlanEvidenceCard(item || {}, evidence, pointBasis);
  const message = String(suggestion.message || "").trim();
  const staleManualLineReason = String((item || {}).stale_manual_line_reason || "").trim();
  const parts = [];
  if (rank > 0) {
    const coreText = item.plan_core ? "推荐持仓" : "扩展仅复核";
    const scoreText = candidateScore > 0 ? ` · 评分 ${fmtNumber(candidateScore, 1)}` : "";
    parts.push(`<span>${escapeHtml(coreText)} #${intText(rank)} · ${source || "计划池"}${scoreText}</span>`);
    if (!item.plan_core) {
      const extendedText = item.plan_actionable === false
        ? "扩展仅复核只保留在今日样本里，不是推荐持仓，也不生成需要保存的持仓动作。"
        : "扩展仅复核只保留上行卖出/下行风控复核，不是推荐持仓，不参与今日买入资金分配。";
      parts.push(`<small>${escapeHtml(extendedText)}</small>`);
    }
  }
  if (Number(item.preselection_evidence_score || 0) > 0 || Number(item.preselection_rank_adjustment || 0) !== 0) {
    const adjustment = Number(item.preselection_rank_adjustment || 0);
    const adjustmentText = adjustment !== 0 ? ` · 排序${fmtSignedNumber(adjustment, 1)}` : "";
    const reviewCount = Number(item.preselection_needs_review_count || 0) + Number(item.preselection_missing_count || 0);
    parts.push(`<small>证据预审 ${fmtNumber(item.preselection_evidence_score, 1)} · ${escapeHtml(item.preselection_evidence_confidence || "low")}${escapeHtml(adjustmentText)} · 互证 ${intText(item.preselection_supported_count || 0)} / 冲突 ${intText(item.preselection_conflict_count || 0)} / 待补 ${intText(reviewCount)}</small>`);
  }
  if (reason) parts.push(`<small>${escapeHtml(reason)}</small>`);
  if (staleManualLineReason) parts.push(`<small class="warning">${escapeHtml(staleManualLineReason)}</small>`);
  if (evidenceCard) parts.push(evidenceCard);
  if (evidence && evidence.rationale_summary) {
    const filteredMissingCross = filterDailyPlanEvidenceGaps(Array.isArray(evidence.missing_cross_checks) ? evidence.missing_cross_checks : []);
    const missing = filteredMissingCross.length
      ? ` · 待补 ${filteredMissingCross.slice(0, 2).join(" / ")}`
      : "";
    parts.push(`<small>多因子依据 ${fmtNumber(evidence.score, 1)} · ${escapeHtml(evidence.confidence || "low")}${escapeHtml(missing)}</small>`);
    parts.push(`<small>${escapeHtml(evidence.rationale_summary)}</small>`);
  }
  const crossBlockerText = formatCrossEvidenceBlockerSummary((item || {}).cross_evidence_blocker);
  if (crossBlockerText) parts.push(`<small class="cross-blocker-line">互证阻断：${escapeHtml(crossBlockerText)}</small>`);
  if (adaptiveReviewText) parts.push(`<small>自适应复核：${escapeHtml(adaptiveReviewText)}</small>`);
  if (activityReviewText) parts.push(`<small>委托/成交复核：${escapeHtml(activityReviewText)}</small>`);
  const pointBasisText = formatPointBasisSummary(pointBasis);
  if (pointBasisText) parts.push(`<small>点位依据：${escapeHtml(pointBasisText)}</small>`);
  if (notes) parts.push(`<span>${escapeHtml(notes)}</span>`);
  if (message) parts.push(`<small>${escapeHtml(message)}</small>`);
  return `<div class="plan-notes">${parts.join("") || "<span>--</span>"}</div>`;
}

function formatAdaptiveReviewSummary(item, evidence) {
  const data = item || {};
  const ev = evidence || {};
  const topSummary = String(data.adaptive_review_summary || ev.adaptive_review_summary || "").trim();
  const preSummary = String(data.preselection_adaptive_review_summary || "").trim();
  const queue = Array.isArray(data.adaptive_review_queue)
    ? data.adaptive_review_queue
    : (Array.isArray(ev.adaptive_review_queue) ? ev.adaptive_review_queue : []);
  const preCount = Number(data.preselection_adaptive_review_count || 0);
  const count = queue.length || preCount;
  const queueText = queue.slice(0, 2)
    .map((row) => row && (row.title || row.key || row.ai_question || ""))
    .filter(Boolean)
    .join(" / ");
  const parts = [];
  if (count > 0) parts.push(`${intText(count)}项`);
  if (topSummary) parts.push(topSummary);
  else if (preSummary) parts.push(preSummary);
  if (queueText) parts.push(queueText);
  return parts.join("；");
}

function formatActivityReviewSummary(activityReview) {
  const data = activityReview || {};
  const status = String(data.status || "").trim();
  const label = String(data.label || "").trim();
  const impact = String(data.decision_impact || data.finding || "").trim();
  const matches = Array.isArray(data.matches) ? data.matches.filter(Boolean) : [];
  const orders = Number(data.order_count || 0);
  const trades = Number(data.trade_count || 0);
  const active = Number(data.active_or_unfilled_order_count || 0);
  const cancelled = Number(data.cancelled_order_count || 0);
  const failed = Number(data.failed_order_count || 0);
  const history = Number(data.historical_snapshot_count || 0);
  const counts = [];
  if (orders > 0 || trades > 0) counts.push(`委托${intText(orders)} / 成交${intText(trades)}`);
  if (active > 0) counts.push(`未完${intText(active)}`);
  if (cancelled > 0) counts.push(`撤单${intText(cancelled)}`);
  if (failed > 0) counts.push(`失败${intText(failed)}`);
  if (history > 0) counts.push(`历史${intText(history)}份`);
  const parts = [];
  if (status) parts.push(status);
  if (label) parts.push(label);
  if (counts.length) parts.push(counts.join("，"));
  if (matches.length) parts.push(matches.slice(0, 2).join(" / "));
  if (impact) parts.push(impact);
  return parts.join("；");
}

function formatPointBasisSummary(pointBasis) {
  const data = pointBasis || {};
  const summary = String(data.summary || "").trim();
  const activity = String(data.activity_status || "").trim();
  const riskFlags = Array.isArray(data.risk_flags) ? data.risk_flags.slice(0, 2).filter(Boolean).join("；") : "";
  const missingValues = filterDailyPlanEvidenceGaps(Array.isArray(data.missing_cross_checks) ? data.missing_cross_checks : []);
  const missing = missingValues.slice(0, 2).filter(Boolean).join(" / ");
  const parts = [];
  if (summary) parts.push(summary);
  if (activity) parts.push(activity);
  if (riskFlags) parts.push(`待审/冲突 ${riskFlags}`);
  if (missing) parts.push(`缺口 ${missing}`);
  return parts.join("；");
}

function renderDailyPlanEvidenceCard(item, evidence, pointBasis) {
  const data = item || {};
  const ev = evidence || {};
  const point = pointBasis || {};
  const chain = data.decision_basis_chain || {};
  const adjustmentSummary = formatPointEvidenceAdjustmentSummary(pointEvidenceAdjustmentForItem(data));
  const scenarioSummary = formatScenarioCompactSummary(data);
  const pairwiseCounts = pairwiseEvidenceCounts(ev);
  const priorityTags = rowEvidencePriorityTags(ev, point);
  const pointTags = ["buy", "sell", "risk"]
    .map((side) => formatPointBasisSideCompact(point, side))
    .filter(Boolean);
  const missingInputs = filterDailyPlanEvidenceGaps(Array.isArray(ev.missing_inputs) ? ev.missing_inputs.filter(Boolean) : []);
  const missingCross = filterDailyPlanEvidenceGaps(Array.isArray(ev.missing_cross_checks) ? ev.missing_cross_checks.filter(Boolean) : []);
  const blocker = formatCrossEvidenceBlockerSummary(data.cross_evidence_blocker);
  const adaptive = formatAdaptiveReviewSummary(data, ev);
  const chainSummary = String(chain.summary || "").trim();
  const totalPairwise = pairwiseCounts.total;
  const rows = [];

  const headline = [
    chain.version ? `链 ${chain.version.replace(/^.*decision-basis-chain-/, "")}` : "",
    totalPairwise ? `互证 ${intText(totalPairwise)} 条` : "",
    `支${intText(pairwiseCounts.supported)}`,
    `冲${intText(pairwiseCounts.conflict)}`,
    `待${intText(pairwiseCounts.review)}`,
    `缺${intText(pairwiseCounts.missing)}`,
  ].filter(Boolean).join(" · ");
  if (headline) {
    rows.push(`<div class="evidence-card-row"><span class="evidence-pill evidence-pill-main">${escapeHtml(headline)}</span></div>`);
  }

  if (priorityTags.length) {
    rows.push(`<div class="evidence-priority-tags">${priorityTags.map((tag) => `
      <span class="${escapeAttr(tag.className)}">${escapeHtml(tag.text)}</span>
    `).join("")}</div>`);
  }

  if (pointTags.length) {
    rows.push(`<div class="evidence-card-row"><span class="evidence-card-label">点位链</span><span>${escapeHtml(pointTags.join(" / "))}</span></div>`);
  }

  if (adjustmentSummary) {
    rows.push(`<div class="evidence-card-row point-adjustment-row"><span class="evidence-card-label">点位调节</span><span>${escapeHtml(adjustmentSummary)}</span></div>`);
  }

  if (scenarioSummary) {
    rows.push(`<div class="evidence-card-row scenario-card-row"><span class="evidence-card-label">情景分支</span><span>${escapeHtml(scenarioSummary)}</span></div>`);
  }

  const gapParts = [];
  if (missingInputs.length) gapParts.push(`缺输入 ${missingInputs.slice(0, 3).join(" / ")}`);
  if (missingCross.length) gapParts.push(`缺互证 ${missingCross.slice(0, 2).join(" / ")}`);
  if (blocker) gapParts.push(blocker);
  if (gapParts.length) {
    rows.push(`<div class="evidence-card-row evidence-gap-row"><span class="evidence-card-label">缺口</span><span>${escapeHtml(gapParts.join("；"))}</span></div>`);
  }

  if (adaptive) {
    rows.push(`<div class="evidence-card-row"><span class="evidence-card-label">AI追问</span><span>${escapeHtml(adaptive)}</span></div>`);
  }

  if (chainSummary) {
    rows.push(`<details class="evidence-chain-detail"><summary>展开完整依据链</summary><small>${escapeHtml(chainSummary)}</small></details>`);
  }

  if (!rows.length) return "";
  return `
    <div class="plan-evidence-card">
      <strong>多证据依据</strong>
      ${rows.join("")}
      <small class="evidence-boundary">本地人工参考，不是交易指令；缺失项必须按缺口处理。</small>
    </div>
  `;
}

function pairwiseEvidenceCounts(evidence) {
  const rows = pairwiseMatrixRows(evidence);
  const counts = { total: rows.length, supported: 0, conflict: 0, review: 0, missing: 0 };
  rows.forEach((row) => {
    const status = row && row.status;
    if (status === "supported") counts.supported += 1;
    else if (status === "conflict") counts.conflict += 1;
    else if (status === "needs_ai_review") counts.review += 1;
    else counts.missing += 1;
  });
  return counts;
}

function rowEvidencePriorityTags(evidence, pointBasis) {
  const data = evidence || {};
  const pointData = pointBasis || {};
  const model = Array.isArray(data.priority_model)
    ? data.priority_model
    : (Array.isArray(pointData.priority_model) ? pointData.priority_model : []);
  const factors = Array.isArray(data.factors) ? data.factors : [];
  const factorByKey = {};
  factors.forEach((factor) => {
    if (factor && factor.key) factorByKey[factor.key] = factor;
  });
  return (model.length ? model : factors)
    .slice()
    .sort((a, b) => Number(a.priority || 99) - Number(b.priority || 99))
    .slice(0, 6)
    .map((item, index) => {
      const key = item.key || "";
      const factor = factorByKey[key] || item || {};
      const label = shortBasisLabel(item.label || factor.label || key || "--");
      const priority = Number(item.priority || index + 1);
      const score = Number(factor.score);
      const missingCount = Array.isArray(factor.missing_inputs) ? factor.missing_inputs.filter(Boolean).length : 0;
      const band = Number.isFinite(score) ? evidenceScoreBand(score) : "待查";
      const className = missingCount > 0
        ? "evidence-priority-tag missing"
        : (band === "强" ? "evidence-priority-tag strong" : (band === "中" ? "evidence-priority-tag medium" : "evidence-priority-tag weak"));
      return {
        className,
        text: `${intText(priority)} ${label} ${band}${missingCount ? ` 缺${intText(missingCount)}` : ""}`,
      };
    });
}

function formatPointBasisSideSummary(pointBasis, side) {
  const data = pointBasis || {};
  const sideData = data[side] || {};
  const label = String(sideData.label || (side === "buy" ? "买入依据" : (side === "risk" ? "风控依据" : "止盈依据"))).trim();
  const status = String(sideData.status || "").trim();
  const formula = String(sideData.local_formula_reason || "").trim();
  const prerequisites = Array.isArray(sideData.prerequisites) ? sideData.prerequisites.filter(Boolean).slice(0, 3).join(" / ") : "";
  const checks = Array.isArray(sideData.must_cross_check) ? sideData.must_cross_check.filter(Boolean).slice(0, 4).join(" / ") : "";
  const invalidIf = Array.isArray(sideData.invalid_if) ? sideData.invalid_if.filter(Boolean).slice(0, 2).join(" / ") : "";
  const activity = String(data.activity_status || "").trim();
  const reviewFocus = String(sideData.postmarket_review_focus || "").trim();
  const parts = [];
  if (label) parts.push(label);
  if (status) parts.push(status);
  if (formula) parts.push(formula);
  if (prerequisites) parts.push(`前提 ${prerequisites}`);
  if (checks) parts.push(`互证 ${checks}`);
  if (invalidIf) parts.push(`失效 ${invalidIf}`);
  if (activity) parts.push(activity);
  if (reviewFocus) parts.push(`盘后 ${reviewFocus}`);
  return parts.join("；");
}

function formatPointBasisSideCompact(pointBasis, side) {
  const data = pointBasis || {};
  const sideData = data[side] || {};
  const label = side === "buy" ? "买" : (side === "risk" ? "风控" : "卖");
  const level = Number(sideData.basis_level || sideData.level || 0);
  const shares = Number(sideData.basis_shares || sideData.shares || 0);
  const status = String(sideData.status || "").trim();
  const checks = Array.isArray(sideData.must_cross_check)
    ? sideData.must_cross_check.filter(Boolean).slice(0, 2).join("/")
    : "";
  const invalidIf = Array.isArray(sideData.invalid_if)
    ? sideData.invalid_if.filter(Boolean).slice(0, 1).join("/")
    : "";
  const parts = [label];
  if (Number.isFinite(level) && level > 0) parts.push(fmtNumber(level, 2));
  if (Number.isFinite(shares) && shares > 0) parts.push(sharesText(shares));
  if (status) parts.push(status);
  if (checks) parts.push(`互证 ${checks}`);
  if (invalidIf) parts.push(`失效 ${invalidIf}`);
  return parts.length > 1 ? parts.join(" ") : "";
}

function pairwiseMatrixRows(evidence) {
  const data = evidence || {};
  const matrix = data.pairwise_cross_evidence_matrix || {};
  if (Array.isArray(matrix)) return matrix;
  if (Array.isArray(matrix.rows)) return matrix.rows;
  if (Array.isArray(matrix.checks)) return matrix.checks;
  if (Array.isArray(matrix.items)) return matrix.items;
  return [];
}

function formatPairwiseEvidenceSummary(evidence) {
  const rows = pairwiseMatrixRows(evidence);
  if (!rows.length) return "";
  return rows.slice(0, 6).map((item) => {
    const key = crossEvidenceBlockerKeyText(item && (item.key || item.pair_key));
    const status = crossEvidenceBlockerStatusText(item && item.status);
    return `${key}${status ? `=${status}` : ""}`;
  }).join("；");
}

function formatRowDecisionBasisChain(item, evidence, pointBasis) {
  const data = item || {};
  const ev = evidence || data.decision_evidence || {};
  const point = pointBasis || data.point_basis || {};
  const parts = [];
  const priority = formatRowEvidencePrioritySummary(ev, point);
  const pairwise = formatPairwiseEvidenceSummary(ev);
  const cross = formatCrossEvidenceCounts(ev, point);
  const blocker = formatCrossEvidenceBlockerSummary(data.cross_evidence_blocker);
  const pointSides = ["buy", "sell", "risk"]
    .map((side) => formatPointBasisSideCompact(point, side))
    .filter(Boolean)
    .join(" / ");
  const preScore = Number(data.preselection_evidence_score || 0);
  const preAdjust = Number(data.preselection_rank_adjustment || 0);
  if (preScore > 0 || preAdjust !== 0) {
    const reviewCount = Number(data.preselection_needs_review_count || 0) + Number(data.preselection_missing_count || 0);
    parts.push(`预审 ${fmtNumber(preScore, 1)} ${data.preselection_evidence_confidence || "low"} 排序${fmtSignedNumber(preAdjust, 1)} 支${intText(data.preselection_supported_count || 0)}/冲${intText(data.preselection_conflict_count || 0)}/待${intText(reviewCount)}`);
  }
  if (priority) parts.push(`六类优先级 ${priority}`);
  if (pairwise) parts.push(`互证矩阵 ${pairwise}`);
  else if (cross) parts.push(`互证计数 ${cross}`);
  if (pointSides) parts.push(`点位链 ${pointSides}`);
  if (blocker) parts.push(`阻断 ${blocker}`);
  const filteredEvidenceGaps = filterDailyPlanEvidenceGaps(ev && Array.isArray(ev.missing_inputs) ? ev.missing_inputs : []);
  if (filteredEvidenceGaps.length) {
    parts.push(`缺口 ${filteredEvidenceGaps.slice(0, 3).join("/")}`);
  }
  const adaptive = formatAdaptiveReviewSummary(data, ev);
  if (adaptive) parts.push(`AI追问 ${adaptive}`);
  return parts.join("；");
}

function formatRowEvidencePrioritySummary(evidence, pointBasis) {
  const data = evidence || {};
  const pointData = pointBasis || {};
  const model = Array.isArray(data.priority_model)
    ? data.priority_model
    : (Array.isArray(pointData.priority_model) ? pointData.priority_model : []);
  const factors = Array.isArray(data.factors) ? data.factors : [];
  if (!model.length && !factors.length) return "";
  const factorByKey = {};
  factors.forEach((factor) => {
    if (factor && factor.key) factorByKey[factor.key] = factor;
  });
  const modelRows = (model.length ? model : factors)
    .slice()
    .sort((a, b) => Number(a.priority || 99) - Number(b.priority || 99))
    .slice(0, 6)
    .map((item, index) => {
      const key = item.key || "";
      const factor = factorByKey[key] || item || {};
      const label = shortBasisLabel(item.label || factor.label || key || "--");
      const priority = Number(item.priority || index + 1);
      const score = Number(factor.score);
      const missingCount = Array.isArray(factor.missing_inputs) ? factor.missing_inputs.filter(Boolean).length : 0;
      const roleText = item.role ? basisRoleText(item.role) : "";
      const scoreText = Number.isFinite(score) ? evidenceScoreBand(score) : (roleText || "待查");
      const missingText = missingCount > 0 ? `/缺${intText(missingCount)}` : "";
      return `${intText(priority)}${label}=${scoreText}${missingText}`;
    });
  const crossText = formatCrossEvidenceCounts(data, pointData);
  return [modelRows.join("；"), crossText].filter(Boolean).join("；");
}

function shortBasisLabel(label) {
  const text = String(label || "").trim();
  const mapping = {
    "持仓/现金/风险预算": "持仓风险",
    "历史盘面与候选强度": "历史盘面",
    "行业与大盘结构": "行业大盘",
    "国际市场与新闻风险": "国际新闻",
    "公司业绩/公告/事件": "公司事件",
    "历史决策/委托成交活动": "委托记忆",
  };
  return mapping[text] || text.replace(/与/g, "").replace(/\/公告\/事件/g, "事件").slice(0, 6);
}

function evidenceScoreBand(score) {
  const value = Number(score);
  if (!Number.isFinite(value)) return "待查";
  if (value >= 75) return "强";
  if (value >= 55) return "中";
  if (value >= 40) return "弱";
  return "缺";
}

function formatCrossEvidenceCounts(evidence, pointBasis) {
  const checks = Array.isArray((evidence || {}).cross_evidence_checks) ? evidence.cross_evidence_checks : [];
  let supported = 0;
  let conflict = 0;
  let pending = 0;
  if (checks.length) {
    checks.forEach((item) => {
      const status = item && item.status;
      if (status === "supported") supported += 1;
      else if (status === "conflict") conflict += 1;
      else if (status === "missing" || status === "needs_ai_review") pending += 1;
    });
  } else if (pointBasis && pointBasis.cross_status_counts) {
    const counts = pointBasis.cross_status_counts || {};
    supported = Number(counts.supported || 0);
    conflict = Number(counts.conflict || 0);
    pending = Number(counts.missing || 0) + Number(counts.needs_ai_review || 0);
  }
  if (!supported && !conflict && !pending) return "";
  return `互证支${intText(supported)}/冲${intText(conflict)}/待${intText(pending)}`;
}

function formatCrossEvidenceSummary(evidence) {
  const data = evidence || {};
  const summary = String(data.cross_evidence_summary || "").trim();
  const checks = Array.isArray(data.cross_evidence_checks) ? data.cross_evidence_checks : [];
  const priorityChecks = checks
    .filter((item) => item && (item.status === "conflict" || item.status === "needs_ai_review" || item.status === "missing"))
    .slice(0, 2)
    .map((item) => `${item.label || "--"} ${crossEvidenceStatusText(item.status)}${item.finding ? `：${item.finding}` : ""}`);
  if (priorityChecks.length) {
    return `${summary || "待复核"}；${priorityChecks.join("；")}`;
  }
  return summary;
}

function crossEvidenceBlockerKeyText(key) {
  const mapping = {
    company_event_vs_price: "公司事件/价格",
    news_vs_price_level: "新闻/价位",
    price_move_vs_news: "价格/新闻",
    sector_market_vs_stock: "行业大盘/个股",
    activity_vs_position_plan: "委托成交/计划",
    review_memory_vs_selection: "复盘记忆/入选",
    global_macro_vs_sector_beta: "海外宏观/行业",
    industry_policy_vs_company_event: "产业政策/公司",
    earnings_report_vs_news_expectation: "业绩预期/新闻",
    historical_activity_vs_price_points: "历史活动/点位",
    liquidity_volume_vs_fundamental_conviction: "量能流动/基本面",
  };
  return mapping[key] || key || "未知互证";
}

function crossEvidenceBlockerStatusText(status) {
  if (status === "conflict") return "冲突";
  if (status === "needs_ai_review") return "待审";
  if (status === "supported") return "已支持";
  return "缺失";
}

function dailyPlanHasCashEvidence() {
  const summary = (latestDailyPlanData || {}).summary || {};
  return Boolean(
    summary.holding_snapshot_available
    || summary.holding_available
    || summary.holding_quality === "valid"
    || summary.holding_snapshot_quality === "valid"
    || Number(summary.available_cash || 0) > 0
  );
}

function dailyPlanHasHoldingReference() {
  const summary = (latestDailyPlanData || {}).summary || {};
  const input = summary.input_recovery_status || {};
  return Boolean(summary.holding_reference_snapshot_available || input.holding_reference_available);
}

function dailyPlanHasExternalReference() {
  const summary = (latestDailyPlanData || {}).summary || {};
  const input = summary.input_recovery_status || {};
  return Boolean(
    summary.research_notes_available
    || summary.external_notes_available
    || input.external_notes_available
    || input.research_notes_available
    || input.external_input_status === "restored_reference"
    || Number(summary.research_notes_item_count || 0) > 0
  );
}

function dailyPlanHasCurrentActivityEvidence() {
  const summary = (latestDailyPlanData || {}).summary || {};
  return Boolean(
    summary.activity_snapshot_available
    || summary.activity_current_snapshot_available
    || summary.activity_evidence_status === "current_day_snapshot"
    || summary.activity_evidence_quality === "fresh"
    || Number(summary.activity_snapshot_order_count || 0) > 0
    || Number(summary.activity_snapshot_trade_count || 0) > 0
  );
}

function isDailyPlanCashGap(value) {
  const text = String(value || "");
  return /可用资金|现金快照|available cash|cash snapshot/i.test(text);
}

function isDailyPlanActivityGap(value) {
  const text = String(value || "");
  return /委托|成交|activity snapshot|read-only qmt activity|order\/trade/i.test(text);
}

function dailyPlanEvidenceGapText(value) {
  const text = String(value || "").trim();
  if (!text) return "";
  if (isDailyPlanCashGap(text) && dailyPlanHasHoldingReference() && !dailyPlanHasCashEvidence()) {
    return "今日可用资金/现金约束未确认（已有最近有效参考，不用于今日可卖/现金封顶）";
  }
  if (/所属行业与外部行业线索|行业线索.*映射|行业映射/.test(text) && dailyPlanHasExternalReference()) {
    return "外部/研究线索已恢复，该标的行业映射待校准";
  }
  if (/公司公告|业绩报告|事件线索|公司事件/.test(text) && dailyPlanHasExternalReference()) {
    return "外部/研究线索已恢复，该标的公司事件待映射";
  }
  return text;
}

function filterDailyPlanEvidenceGaps(values) {
  const list = Array.isArray(values) ? values : [];
  const hasCash = dailyPlanHasCashEvidence();
  const hasActivity = dailyPlanHasCurrentActivityEvidence();
  return list.map((item) => dailyPlanEvidenceGapText(item)).filter((item) => {
    if (hasCash && isDailyPlanCashGap(item)) return false;
    if (hasActivity && isDailyPlanActivityGap(item)) return false;
    return Boolean(item);
  });
}

function formatCrossEvidenceBlockerSummary(blocker) {
  const data = blocker || {};
  const count = Number(data.unresolved_pair_count || 0);
  const activityReady = dailyPlanHasCurrentActivityEvidence();
  const rawPairs = Array.isArray(data.unresolved_pairs) ? data.unresolved_pairs : [];
  const pairs = activityReady
    ? rawPairs.filter((item) => {
      const key = String((item || {}).key || "");
      const text = [
        key,
        (item || {}).finding,
        (item || {}).decision_effect,
        (item || {}).missing_policy,
      ].join(" ");
      return key !== "activity_vs_position_plan"
        && key !== "historical_activity_vs_price_points"
        && !isDailyPlanActivityGap(text);
    })
    : rawPairs;
  if (!count && !pairs.length) return "";
  const pairText = pairs.slice(0, 3).map((item) => {
    const key = crossEvidenceBlockerKeyText(item && item.key);
    const status = crossEvidenceBlockerStatusText(item && item.status);
    const finding = compactPlanText(item && (item.finding || item.missing_policy || item.decision_effect));
    return `${key}${status ? ` ${status}` : ""}${finding ? `：${finding}` : ""}`;
  }).join("；");
  const actions = Array.isArray(data.next_actions)
    ? data.next_actions.map((item) => compactPlanText(item)).filter((item) => item && !(activityReady && isDailyPlanActivityGap(item)))
    : [];
  const actionText = actions.length ? `；下一步 ${actions[0]}` : "";
  const visibleCount = pairs.length || (activityReady ? 0 : count);
  if (!visibleCount && !pairText && !actionText) return "";
  return `阻断${intText(visibleCount)}项${pairText ? `：${pairText}` : ""}${actionText}`;
}

function crossEvidenceStatusText(status) {
  if (status === "supported") return "互证";
  if (status === "conflict") return "冲突";
  if (status === "needs_ai_review") return "待审";
  return "缺失";
}

function renderPlanDraft(suggestion) {
  const draft = suggestion || {};
  const buy = Number(draft.planned_buy_price);
  const sell = Number(draft.planned_sell_price);
  const risk = Number(draft.planned_risk_price);
  const parts = [];
  if (Number.isFinite(buy) && buy > 0) {
    const shares = Number(draft.allocated_additional_shares || draft.additional_shares || 0);
    const value = Number(draft.planned_buy_value || 0);
    const suffix = shares > 0 ? ` / ${sharesText(shares)} / 约${fmtNumber(value, 0)}` : "";
    parts.push(`买 ${fmtNumber(buy, 2)}${suffix}`);
  }
  if (Number.isFinite(sell) && sell > 0) {
    const sellShares = Number(draft.sell_shares || 0);
    const sellValue = Number(draft.planned_sell_value || 0);
    const suffix = sellShares > 0 ? ` / 按今日可卖 ${sharesText(sellShares)} / 约${fmtNumber(sellValue, 0)}` : "";
    parts.push(`上行卖出 ${fmtNumber(sell, 2)}${suffix}`);
  }
  if (Number.isFinite(risk) && risk > 0) {
    const riskShares = Number(draft.risk_shares || 0);
    const riskValue = Number(draft.planned_risk_value || 0);
    const suffix = riskShares > 0 ? ` / 按今日可卖 ${sharesText(riskShares)} / 约${fmtNumber(riskValue, 0)}` : "";
    parts.push(`下行风控 ${fmtNumber(risk, 2)}${suffix}`);
  }
  if (parts.length === 0) {
    return `<div class="plan-draft muted">${escapeHtml(draft.message || "暂无扫描建议")}</div>`;
  }
  const title = [draft.buy_reason, draft.sell_reason, draft.risk_reason].filter(Boolean).join(" ");
  return `<div class="plan-draft" title="${escapeAttr(title || draft.message || "")}">扫描：${escapeHtml(parts.join(" · "))}</div>`;
}

function renderDailyPlanPositionAdvice(itemOrAdvice) {
  const item = itemOrAdvice || {};
  const data = item.position_advice || itemOrAdvice || {};
  const reference = dailyPlanPositionAdviceText(data, item.position_advice ? item : {});
  const source = data.holding_source === "snapshot" ? "持仓快照" : "观察池手填";
  const message = data.message && !(item.position > 0) ? ` · ${data.message}` : "";
  return `
    <div class="daily-position-reference">
      <span>${escapeHtml(reference)}</span>
      <small>${escapeHtml(source + message)}</small>
    </div>
  `;
}

function dailyPlanPositionAdviceText(advice, item = {}) {
  const data = advice || {};
  if (!data.available) {
    return data.position_reference || data.message || "等待仓位参考";
  }
  const current = Number(data.current_shares || item.position || 0);
  const sellable = Number(data.sellable_position !== undefined ? data.sellable_position : item.sellable_position);
  const locked = Number(data.locked_position !== undefined ? data.locked_position : item.locked_position);
  if (Number.isFinite(current) && current > 0) {
    const parts = [`现 ${sharesText(current)}`];
    if (Number.isFinite(sellable)) parts.push(`今日可卖 ${sharesTextWithZero(sellable)}`);
    if (Number.isFinite(locked) && locked > 0) parts.push(`T+1/冻结 ${sharesTextWithZero(locked)}`);
    if (!item.plan_core) parts.push("扩展复核不新增");
    parts.push("上行/下行按可卖数量");
    return parts.join("；");
  }
  const parts = [];
  if (data.position_reference && item.plan_core) parts.push(data.position_reference);
  if (data.price_zone) parts.push(data.price_zone);
  if (Number(data.stop_price) > 0) parts.push(`风险线 ${fmtNumber(data.stop_price, 2)}`);
  const rr = Number(data.reward_to_risk);
  if (Number.isFinite(rr) && rr > 0) parts.push(`盈亏比 ${rr.toFixed(2)}`);
  if (data.risk_note) parts.push(data.risk_note);
  return parts.join("；") || data.message || "--";
}

async function copyDailyPlan(target) {
  const items = dailyPlanVisibleItems((latestDailyPlanData || {}).items || []);
  if (!items.length) {
    flashButtonText(target, "暂无计划");
    return;
  }
  const originalText = target.textContent || "复制计划";
  target.disabled = true;
  try {
    await copyTextToClipboard(formatDailyPlanCopy(latestDailyPlanData));
    target.textContent = "已复制";
  } catch (error) {
    target.textContent = "复制失败";
  }
  window.setTimeout(() => {
    target.textContent = originalText;
    target.disabled = false;
  }, 1400);
}

function formatDailyPlanCopy(data) {
  const plan = data || {};
  const summary = plan.summary || {};
  const allItems = plan.items || [];
  const items = dailyPlanVisibleItems(allItems);
  const excludedPreview = Array.isArray(summary.excluded_preview) ? summary.excluded_preview : [];
  const frozen = summary.official_frozen_plan || {};
  const activityConnectionText = activityConnectionProbeText(summary);
  const lines = [
    "AShare Copilot 精选持仓计划",
    `生成时间: ${fmtTime(plan.generated_at)}（中国大陆时间/北京时间）`,
    `正式盘前冻结: ${frozen.label || "尚未生成盘前冻结计划"} / 目标 ${frozen.target_date || "--"} / AI ${frozen.ai_status || "missing"} / 正式 ${frozen.official_manual_reference ? "是" : "否"} / 持仓质量 ${frozen.holding_snapshot_quality || "--"} / schema ${frozen.holding_snapshot_quality_package_current ? "当前" : "缺失或旧"} / usable ${frozen.holding_snapshot_available ? "是" : "否"} / ${frozen.message || "实时表只作为本地草稿和触发对照。"}`,
    `当前操作视图: ${dailyPlanFilterLabel(dailyPlanFilter)}（复制当前可见建议；默认只看推荐持仓）`,
    `摘要: 推荐持仓 ${intText(summary.core_included_count || 0)} / ${intText(summary.core_target || 8)}；总复核 ${intText(summary.included_count)} / ${intText(summary.max_items || 15)}；持仓复核 ${intText(summary.holding_review_included_count || 0)} / ${intText(summary.holding_review_candidate_count || summary.holding_count || 0)}；样本来源 ${intText(summary.source_total)}；候选精选来源 ${intText(summary.recommendation_candidate_count || 0)}；扩展仅复核 ${intText(summary.extended_included_count || 0)}；自动剔除 ${intText(summary.overflow_count)}；候选池 ${intText(summary.candidate_pool_count)}；推荐持仓只来自当日研究候选且未被交易权限屏蔽的标的，买入资金只分配给这些推荐持仓行（${intText(summary.core_candidate_supported_count || 0)} 行）；复盘排序修正 ${intText(summary.memory_rank_adjustment_count || 0)} 条（升 ${intText(summary.memory_rank_positive_count || 0)} / 降 ${intText(summary.memory_rank_negative_count || 0)}）；扫描建议 买/上行卖出/下行风控 ${intText(summary.suggested_buy)}/${intText(summary.suggested_sell)}/${intText(summary.suggested_risk)}；扫描买入 ${sharesText(summary.suggested_buy_shares)} / 约 ${fmtNumber(summary.suggested_buy_value, 0)}；上行卖出按今日可卖 ${sharesText(summary.suggested_sell_shares)} / 约 ${fmtNumber(summary.suggested_sell_value, 0)}；下行风控按今日可卖 ${sharesText(summary.suggested_risk_shares)} / 约 ${fmtNumber(summary.suggested_risk_value, 0)}${summary.suggested_sell_price_only ? `；${intText(summary.suggested_sell_price_only)} 条上行卖出价因可卖数量未知或为 0 未给股数` : ""}${summary.suggested_risk_price_only ? `；${intText(summary.suggested_risk_price_only)} 条下行风控价因可卖数量未知或为 0 未给股数` : ""}${summary.sellable_position_mismatch_count ? `；${intText(summary.sellable_position_mismatch_count)} 行总持仓大于今日可卖，已按可卖数量封顶` : ""}${summary.cash_allocation_limited ? "；买入侧已按真实可用资金缩减" : ""}；边界 不是一键全买清单，超出8-10只后进入减仓收敛`,
    `推荐持仓席位: ${summary.seat_policy || "推荐持仓采用每日小组合席位制，推荐持仓最多 8 行，总复核清单最多 15 行。"}`,
    `样本池: ${summary.sample_pool_policy || "观察池和候选只是样本池；跟踪记录不会直接增加推荐仓位。"}`,
    `持仓推荐契约: ${(summary.holding_recommendation_contract || {}).summary || "自选/观察池只扩大样本量；推荐持仓每天重排减法，买入股数只出现在推荐持仓行。"}；样本池股数 ${(summary.holding_recommendation_contract || {}).sample_pool_buy_sizing_visible === false ? "隐藏" : "待查"}；推荐数量 ${(summary.holding_recommendation_contract || {}).recommendation_count_independent_from_watchlist_count ? "独立于观察池数量" : "待查"}；减仓收敛 超出8-10只后先停止新增，按扩展复核、证据弱、超配、跌破风控线顺序减回核心`,
    `依据优先级: ${formatDecisionBasisCopy(summary)}`,
    `证据预审排序: 修正 ${intText(summary.evidence_rank_adjustment_count || 0)} 条（升 ${intText(summary.evidence_rank_positive_count || 0)} / 降 ${intText(summary.evidence_rank_negative_count || 0)}）；冲突 ${intText(summary.evidence_rank_conflict_count || 0)}；待补 ${intText(summary.evidence_rank_missing_count || 0)}；自适应复核 ${intText(summary.adaptive_review_total || 0)}；${summary.evidence_rank_policy || "观察池身份本身不加推荐分。"} ${summary.adaptive_review_policy || ""}`,
    summary.market_benchmark_available
      ? `宽基市场对照: 本地样本 ${intText(summary.market_benchmark_sample_code_count || 0)} 只；最新 ${summary.market_benchmark_latest_trade_date || "--"}；20日中位 ${fmtNumber(summary.market_benchmark_pct_20d_median, 2)}%；20日上涨占比 ${fmtNumber(summary.market_benchmark_pct_20d_positive_ratio, 1)}%；${summary.market_benchmark_policy || ""}`
      : `宽基市场对照: 暂缺本地全市场样本基准；${summary.market_benchmark_policy || "行业/大盘对照会保留为证据缺口。"}`,
    `交叉验证: ${formatCrossCheckCopy(summary)}`,
    `委托/成交与复盘: ${summary.activity_evidence_label || (summary.activity_snapshot_available ? "委托活动已读" : "委托活动缺失")}；${summary.activity_evidence_message || "--"}；${activityConnectionText ? `${activityConnectionText}；` : ""}覆盖代码 ${intText(summary.activity_snapshot_code_count || 0)}，今日/当前快照日期 ${summary.activity_snapshot_date || "--"}，历史活动快照 ${intText(summary.activity_archive_snapshot_count || 0)}，最近归档 ${summary.activity_latest_archive_date || "--"}；正式 AI 复盘样本 ${intText(summary.memory_official_review_count || 0)}，跳过草稿/手动备注 ${intText(summary.memory_draft_review_skipped_count || 0)}。`,
    `选择规则: ${summary.selection_policy || "观察池和候选只是样本池，精选持仓计划只取排名靠前的少数行。"}`,
    `推荐持仓规则: ${summary.core_selection_policy || "推荐持仓不超过 8 行，买入资金只分配给推荐持仓行。"}`,
    `AI门槛: ${summary.official_plan_policy || "实时持仓计划只是本地草稿；盘前冻结并 AI 复核成功后才可作为当天正式人工参考。"}`,
    `说明: ${plan.disclaimer || "本计划只用于本地观察提醒，不是交易指令。"}`,
    "",
  ];
  lines.splice(8, 0, `AI/多证据复核契约: ${formatDecisionReviewContractCopy(summary)}`);
  lines.splice(9, 0, `正式工作流契约: ${formatFormalWorkflowContractCopy(summary)}`);
  const frozenPreviewLines = formatFrozenPlanPreviewCopy(frozen);
  if (frozenPreviewLines.length) {
    lines.splice(3, 0, ...frozenPreviewLines, "");
  }
  if (excludedPreview.length > 0) {
    lines.push("观察池未入选预览:");
    excludedPreview.forEach((item) => {
      const subtractionReason = item.subtraction_reason || item.why_excluded || "未进入今日持仓计划";
      const subtractionGaps = Array.isArray(item.subtraction_evidence_gaps) ? item.subtraction_evidence_gaps.filter(Boolean).join(" / ") : "--";
      const subtractionNext = item.subtraction_next_action || "下一次盘前或手动刷新重新排序。";
      const scoreText = Number(item.candidate_score || 0) > 0 ? ` / 评分 ${fmtNumber(item.candidate_score, 1)}` : "";
      lines.push(`- #${intText(item.plan_rank)} ${displayCodeName(item)} / ${item.plan_source_label || "--"}${scoreText} / ${item.why_excluded || "未进入今日持仓计划"}`);
      lines.push(`  减法依据: ${subtractionReason} / 待补: ${subtractionGaps} / 下一步: ${subtractionNext}`);
    });
    lines.push("");
  }
  items.forEach((item, index) => {
    const suggestion = item.suggestion || {};
    const decision = dailyPlanDecisionHeadline(item);
    const draftBuy = Number(suggestion.planned_buy_price);
    const draftSell = Number(suggestion.planned_sell_price);
    const draftRisk = Number(suggestion.planned_risk_price);
    const draftShares = Number(suggestion.buy_shares || suggestion.allocated_additional_shares || suggestion.additional_shares || 0);
    const draftValue = Number(suggestion.planned_buy_value || 0);
    const draftSellShares = Number(suggestion.sell_shares || 0);
    const draftSellValue = Number(suggestion.planned_sell_value || 0);
    const draftRiskShares = Number(suggestion.risk_shares || 0);
    const draftRiskValue = Number(suggestion.planned_risk_value || 0);
    const draftParts = [];
    if (Number.isFinite(draftBuy) && draftBuy > 0) draftParts.push(`扫描买 ${fmtNumber(draftBuy, 2)} / ${sharesText(draftShares)} / 约${fmtNumber(draftValue, 0)}`);
    if (Number.isFinite(draftSell) && draftSell > 0) draftParts.push(`上行卖出 ${fmtNumber(draftSell, 2)} / 按今日可卖 ${sharesText(draftSellShares)} / 约${fmtNumber(draftSellValue, 0)}`);
    if (Number.isFinite(draftRisk) && draftRisk > 0) draftParts.push(`下行风控 ${fmtNumber(draftRisk, 2)} / 按今日可卖 ${sharesText(draftRiskShares)} / 约${fmtNumber(draftRiskValue, 0)}`);
    const positionAdvice = dailyPlanPositionAdviceText(item.position_advice, item);
    const evidence = item.decision_evidence || {};
    const pointBasis = item.point_basis || {};
    const evidenceText = evidence.rationale_summary
      ? ` | 多因子依据 ${fmtNumber(evidence.score, 1)} ${evidence.confidence || "low"} | ${evidence.rationale_summary}`
      : "";
    const priorityEvidenceText = formatRowEvidencePrioritySummary(evidence, pointBasis)
      ? ` | 依据优先级 ${formatRowEvidencePrioritySummary(evidence, pointBasis)}`
      : "";
    const crossEvidenceText = formatCrossEvidenceSummary(evidence)
      ? ` | 跨证据对照 ${formatCrossEvidenceSummary(evidence)}`
      : "";
    const crossBlockerText = formatCrossEvidenceBlockerSummary(item.cross_evidence_blocker)
      ? ` | 互证阻断 ${formatCrossEvidenceBlockerSummary(item.cross_evidence_blocker)}`
      : "";
    const filteredMissingEvidence = filterDailyPlanEvidenceGaps(Array.isArray(evidence.missing_inputs) ? evidence.missing_inputs : []);
    const missingEvidence = filteredMissingEvidence.length
      ? ` | 缺失证据 ${filteredMissingEvidence.slice(0, 4).join("；")}`
      : "";
    const pointBasisText = formatPointBasisSummary(pointBasis)
      ? ` | 点位依据 ${formatPointBasisSummary(pointBasis)}`
      : "";
    const basisChainText = formatRowDecisionBasisChain(item, evidence, pointBasis)
      ? ` | 决策依据链 ${formatRowDecisionBasisChain(item, evidence, pointBasis)}`
      : "";
    const adaptiveText = formatAdaptiveReviewSummary(item, evidence)
      ? ` | 自适应复核 ${formatAdaptiveReviewSummary(item, evidence)}`
      : "";
    const activityReviewText = formatActivityReviewSummary(item.activity_review || {});
    const planLabel = item.plan_rank
      ? `${item.plan_core ? "推荐持仓" : "扩展仅复核"}#${intText(item.plan_rank)} ${item.plan_source_label || "--"}${item.plan_core ? "" : "（不分配买入）"}`
      : "--";
    const scoreText = Number(item.candidate_score || 0) > 0 ? ` | 评分 ${fmtNumber(item.candidate_score, 1)}` : "";
    const memoryRankText = Number(item.memory_rank_adjustment || 0) !== 0
      ? ` | 复盘修正 ${fmtSignedNumber(item.memory_rank_adjustment, 0)} ${item.memory_rank_reason || ""}`
      : "";
    const preselectionRankText = Number(item.preselection_evidence_score || 0) > 0 || Number(item.preselection_rank_adjustment || 0) !== 0
      ? ` | 证据预审 ${fmtNumber(item.preselection_evidence_score, 1)} ${item.preselection_evidence_confidence || "low"} 排序${fmtSignedNumber(item.preselection_rank_adjustment || 0, 1)} 互证${intText(item.preselection_supported_count || 0)} 冲突${intText(item.preselection_conflict_count || 0)} 待补${intText(Number(item.preselection_missing_count || 0) + Number(item.preselection_needs_review_count || 0))}`
      : "";
    lines.push(
      `${index + 1}. ${displayCodeName(item)} | ${planLabel}${scoreText}${memoryRankText}${preselectionRankText} | 最新/收盘 ${fmtNumber(item.latest_price)} | 持仓 ${sharesText(item.position)} | 今日可卖 ${dailyPlanAvailablePositionText(item)} | 系统建议 ${decision.text} | 建议点位 ${draftParts.join(" / ") || "--"} | 可卖约束 ${dailyPlanSellableConstraintText(item)} | 仓位参考 ${positionAdvice} | 入选依据 ${item.plan_reason || "--"}${evidenceText}${priorityEvidenceText}${basisChainText}${crossEvidenceText}${crossBlockerText}${missingEvidence}${adaptiveText}${pointBasisText} | 备注 ${item.notes || "--"}`
    );
    if (activityReviewText) {
      lines.push(`  委托/成交复核: ${activityReviewText}`);
    }
  });
  return lines.join("\n");
}

function formatDecisionBasisCopy(summary) {
  const basis = Array.isArray((summary || {}).decision_basis_weights)
    ? summary.decision_basis_weights
    : [];
  if (!basis.length) return summary.decision_basis_policy || "--";
  return basis.slice(0, 6).map((item, index) => {
    const priority = item.priority || index + 1;
    const weight = item.weight !== undefined ? `权重${item.weight}` : "";
    const role = item.role ? basisRoleText(item.role) : "";
    return `${priority}.${item.label || item.key || "--"}${weight ? `(${weight}${role ? `/${role}` : ""})` : ""}`;
  }).join("；");
}

function formatDecisionReviewContractCopy(summary) {
  const contract = (summary || {}).decision_review_contract || {};
  const boundary = contract.portfolio_boundary || {};
  const gate = contract.official_gate || {};
  const crossChecks = Array.isArray(contract.required_cross_checks) ? contract.required_cross_checks : [];
  const model = Array.isArray(contract.evidence_priority_model) ? contract.evidence_priority_model : [];
  if (!contract.version) {
    return "缺失；实时持仓计划尚未暴露 AI/多证据复核契约。";
  }
  const gates = [
    gate.premarket_plan_requires_ai ? "持仓计划AI" : "",
    gate.premarket_brief_requires_ai ? "盘前报告AI" : "",
    gate.postmarket_learning_requires_ai ? "盘后学习AI" : "",
  ].filter(Boolean).join("/");
  return [
    contract.version,
    `依据族 ${intText(model.length)}`,
    `交叉验证 ${intText(crossChecks.length)}`,
    `推荐 ${intText(boundary.recommended_holding_count || 0)}/${intText(boundary.recommended_holding_limit || 8)}`,
    `总复核 ${intText(boundary.review_row_count || 0)}/${intText(boundary.review_row_limit || 15)}`,
    `正式门槛 ${gates || "待查"}`,
    contract.context_expansion_rule || "缺少AI主动补充对照规则",
  ].filter(Boolean).join("；");
}

function formatDecisionBasisContractCopy(summary) {
  const contract = (summary || {}).decision_basis_contract || {};
  if (!contract.version) {
    return "缺失；实时持仓计划尚未暴露选股依据与节奏契约。";
  }
  const cadence = contract.cadence || {};
  const aiPolicy = contract.ai_policy || {};
  const activity = contract.historical_activity_policy || {};
  const current = contract.current_state || {};
  const activityHistoricalMethods = Array.isArray(activity.historical_order_trade_methods) ? activity.historical_order_trade_methods : [];
  const brokerSupport = activity.broker_support_request || {};
  const brokerSupportNotRequested = Array.isArray(brokerSupport.not_requested) ? brokerSupport.not_requested : [];
  const brokerSupportConnectionText = activityConnectionProbeText(brokerSupport.current_observation || activity);
  const brokerSupportText = brokerSupport.requested_capability
    ? `Broker/QMT support ${brokerSupport.requested_capability}; ${brokerSupportConnectionText || "connect preflight --"}; not requested ${brokerSupportNotRequested.slice(0, 7).join("/") || "--"}`
    : "";
  const gates = [
    aiPolicy.premarket_plan_requires_ai ? "盘前计划AI" : "",
    aiPolicy.postmarket_learning_requires_ai ? "盘后学习AI" : "",
    aiPolicy.must_add_context_specific_cross_check ? "AI举一反三" : "",
  ].filter(Boolean).join("/");
  return [
    contract.version,
    `状态 ${contract.status || "unknown"}`,
    `正式 ${cadence.official_plan_frequency || "盘前一次"}`,
    `盘中 ${cadence.intraday_live_plan_role || "草稿对照"}`,
    cadence.intraday_recompute_can_change_official_plan === false ? "盘中不改正式计划" : "盘中规则待查",
    `AI门槛 ${gates || "待查"}`,
    activity.missing_activity_is_evidence_gap ? "委托缺失=证据缺口" : "委托口径待查",
    `委托范围 ${activity.interface_orders_scope || "--"}`,
    `成交范围 ${activity.interface_trades_scope || "--"}`,
    `历史方法 ${intText(activityHistoricalMethods.length)}`,
    activity.broker_historical_backfill_available === false ? "券商历史回填未接入" : "券商历史回填待查",
    brokerSupportText,
    `当前冻结 ${current.frozen_official ? "正式" : "非正式"}/${current.frozen_ai_status || "missing"}`,
  ].join("；");
}

function formatFormalWorkflowContractCopy(summary) {
  const contract = (summary || {}).formal_workflow_contract || {};
  if (!contract.version) {
    return "缺失；当前持仓计划尚未暴露正式工作流契约。";
  }
  const state = contract.current_state || {};
  const historicalMethods = Array.isArray(contract.historical_order_trade_methods) ? contract.historical_order_trade_methods : [];
  const parts = [
    contract.version,
    `状态 ${contract.status || "unknown"}`,
    `实时表 ${contract.live_daily_plan_role || "draft"}`,
    `盘前计划 ${contract.premarket_plan_requires_ai ? "AI必需" : "待查"}`,
    `盘前报告 ${contract.premarket_brief_requires_ai ? "AI必需" : "待查"}`,
    `盘后学习 ${contract.postmarket_learning_requires_ai ? "AI必需" : "待查"}`,
    `活动证据 ${contract.qmt_activity_query_scope || contract.activity_evidence_scope || "read_only"}`,
    `历史方法 ${intText(historicalMethods.length)}`,
    `当前冻结 ${state.frozen_official ? "正式" : "非正式"}/${state.frozen_ai_status || "missing"}`,
    contract.broker_historical_backfill_available === false ? "券商历史回填未接入，只能用本地归档" : "",
  ].filter(Boolean);
  return parts.join("；");
}

function formatCrossCheckCopy(summary) {
  const checks = Array.isArray((summary || {}).decision_cross_check_requirements)
    ? summary.decision_cross_check_requirements
    : [];
  return checks.length ? checks.slice(0, 6).join("；") : "--";
}

function dailyPlanHasUsableItems(data) {
  return Boolean(data && Array.isArray(data.items) && data.items.length > 0);
}

function updateDailyPlanSummaryStatus(suffix) {
  const data = latestDailyPlanData || {};
  const summary = data.summary || {};
  const base = holdingPlanSummaryText(summary, data.generated_at);
  setText("dailyPlanSummary", suffix ? `${base} · ${suffix}` : base);
}

async function refreshDailyPlan() {
  if (dailyPlanRefreshInFlight) return;
  dailyPlanRefreshInFlight = true;
  const hadUsableData = dailyPlanHasUsableItems(latestDailyPlanData);
  if (hadUsableData) {
    updateDailyPlanSummaryStatus("刷新中，保留上一版");
  }
  try {
    const response = await fetch(dailyPlanUrl, { cache: "no-store" });
    if (!response.ok) throw new Error(`daily plan ${response.status}`);
    const data = await response.json();
    if (dailyPlanHasUsableItems(data)) {
      renderDailyPlanEditable(data || {});
    } else if (hadUsableData) {
      updateDailyPlanSummaryStatus("本次未返回新结果，继续保留上一版");
      renderEvents(latestRawEvents);
    } else {
      renderDailyPlanEditable(data || {});
    }
  } catch (error) {
    const body = document.getElementById("dailyPlanBody");
    if (hadUsableData) {
      updateDailyPlanSummaryStatus("刷新失败，保留上一版");
    } else if (body) {
      body.innerHTML = `<tr><td colspan="4" class="empty">精选持仓计划暂不可用</td></tr>`;
    }
  } finally {
    dailyPlanRefreshInFlight = false;
  }
}

function setActivityRefreshStatus(message, kind = "") {
  const node = document.getElementById("activityRefreshStatus");
  if (!node) return;
  node.textContent = message || "";
  node.className = `panel-subline activity-refresh-status ${kind}`;
  node.hidden = !message;
}

async function refreshActivityEvidence(target) {
  const confirmText = [
    "刷新只读委托/成交活动证据？",
    "这会复用看板实时持仓的只读 QMT 账户会话，读取当日委托/成交摘要并写入本地证据快照和归档。",
    "不会下单、不会撤单、不会读取密码，也不会改写本地持仓计划。",
  ].join("\n");
  if (!window.confirm(confirmText)) return;

  const originalText = target ? target.textContent : "";
  if (target) {
    target.disabled = true;
    target.textContent = "刷新中";
  }
  setActivityRefreshStatus("正在读取本地 QMT 只读委托/成交活动证据...", "warning");
  try {
    const response = await fetch(activityRefreshUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ confirm_read_account: true, archive: true }),
    });
    const data = await response.json();
    if (!response.ok || data.ok === false) {
      throw new Error(data.error || "活动证据刷新失败");
    }
    const snapshot = data.snapshot || {};
    const summary = snapshot.summary || {};
    const parts = [
      `委托 ${intText(summary.order_count || 0)}`,
      `成交 ${intText(summary.trade_count || 0)}`,
      `代码 ${intText(summary.code_count || 0)}`,
      snapshot.timestamp ? `快照 ${fmtTime(snapshot.timestamp)}` : "",
      data.archive_path ? "已归档" : "",
    ].filter(Boolean);
    setActivityRefreshStatus(`活动证据已刷新：${parts.join(" · ")}。只读本地证据已进入持仓计划互证。`, "ok");
    await refreshDailyPlan();
    await refreshPremarketReadiness();
    await refreshGoalProgress();
    await refreshGoalCompletionSummary();
    await refreshTodayActions();
    await refreshPortfolioRecommendations();
  } catch (error) {
    setActivityRefreshStatus(`活动证据刷新失败：${error.message || String(error)}。如果看板尚未重启，请重启后再试。`, "error");
  } finally {
    if (target) {
      target.textContent = originalText || "刷新活动证据";
      target.disabled = false;
    }
  }
}

function holdingsSnapshotText(snapshot) {
  if (!snapshot) return "手填";
  if (snapshot.available) return `快照 ${fmtTime(snapshot.timestamp)}`;
  return "手填";
}

function holdingSourceText(source) {
  return source === "snapshot" ? "持仓快照" : "手填";
}

async function refreshHoldingsStatus() {
  try {
    const response = await fetch(holdingsStatusUrl, { cache: "no-store" });
    const data = await response.json();
    renderHoldingsStatus(data || {});
  } catch (error) {
    renderHoldingsStatus({ status: "read_error", message: "持仓状态暂不可用" });
  }
}

function renderHoldingsStatus(data) {
  const node = document.getElementById("holdingsStatus");
  if (!node) return;
  latestHoldingsStatusData = data || {};
  setText("holdingsGenerated", fmtChinaTimestamp(data.generated_at, "查询"));
  const available = Boolean(data.available);
  const asset = data.asset || {};
  const positions = data.positions || [];
  const unmatched = data.unmatched_positions || [];
  const live = data.live_refresh || {};
  const activityLive = data.activity_live_refresh || {};

  node.innerHTML = `
    <div class="status-grid holdings-grid">
      <div class="status-item">
        <span>状态</span>
        <strong>${escapeHtml(holdingsStatusText(data.status))}</strong>
        <small>${escapeHtml(data.freshness_label || data.message || "")}</small>
      </div>
      <div class="status-item">
        <span>快照时间</span>
        <strong>${fmtTime(data.timestamp)}</strong>
        <small>${escapeHtml(data.account_id_masked || "未读取账号")}</small>
      </div>
      <div class="status-item">
        <span>持仓</span>
        <strong>${intText(data.position_count)}</strong>
        <small>观察池匹配 ${intText(data.watchlist_match_count)} · 未匹配 ${intText(data.unmatched_count)}</small>
      </div>
      <div class="status-item">
        <span>资产</span>
        <strong>${fmtNumber(asset.total_asset, 0)}</strong>
        <small>市值 ${fmtNumber(asset.market_value, 0)} · 现金 ${fmtNumber(asset.cash, 0)}</small>
      </div>
    </div>
    <div class="holdings-live-line ${escapeAttr(live.status || "disabled")}">
      <strong>实时持仓：${escapeHtml(live.label || "未开启实时持仓")}</strong>
      <span>${escapeHtml(holdingsLiveRefreshText(live))}</span>
    </div>
    <div class="holdings-live-line ${escapeAttr(activityLive.status || "disabled")}">
      <strong>只读委托/成交：${escapeHtml(activityLive.label || "未开启自动轮询")}</strong>
      <span>${escapeHtml(activityLiveRefreshText(activityLive))}</span>
    </div>
    ${renderHoldingsGuide(data)}
    <div class="holdings-actions">
      <button id="copyHoldingsSummaryBtn" type="button" class="primary">复制持仓摘要</button>
      <span>优先复制最近一次预览；没有预览时复制当前快照状态。</span>
    </div>
    <div class="holdings-command">
      <div><strong>真实数据来源</strong></div>
      <code>QMT tick 推送 + QMT 只读持仓轮询</code>
      <div class="muted-line">行情价格来自已登录 QMT 的 tick/快照；持仓数量、成本和可用资金来自本地 QMT 只读刷新。</div>
      <div class="muted-line">页面不再展示手动导入入口；如只读刷新异常，维护命令仍保留在项目里作为 fallback。</div>
    </div>
    ${available ? renderHoldingsTable(positions, unmatched) : ""}
  `;
}

function holdingsLiveRefreshText(live) {
  if (!live || !live.enabled) {
    return "一键看板默认开启；如已打开旧看板，请关闭后重新启动";
  }
  const parts = [];
  if (live.interval_seconds) parts.push(`间隔 ${intText(live.interval_seconds)} 秒`);
  if (live.refresh_count) parts.push(`已刷新 ${intText(live.refresh_count)} 次`);
  if (live.last_refresh_at) parts.push(`最近 ${fmtTime(live.last_refresh_at)}`);
  if (live.position_count) parts.push(`持仓 ${intText(live.position_count)} 条`);
  if (live.last_error) parts.push(`错误 ${live.last_error}`);
  return parts.join(" · ") || live.message || "只读持仓轮询启动中";
}

function activityLiveRefreshText(live) {
  if (!live || !live.enabled) {
    return "默认关闭；启动看板时添加 --live-activity 才会轮询，只读、不下单、不撤单";
  }
  const parts = [];
  if (live.interval_seconds) parts.push(`间隔 ${intText(live.interval_seconds)} 秒`);
  if (live.refresh_count) parts.push(`已刷新 ${intText(live.refresh_count)} 次`);
  if (live.last_refresh_at) parts.push(`最近 ${fmtTime(live.last_refresh_at)}`);
  if (live.order_count || live.trade_count) {
    parts.push(`委托 ${intText(live.order_count || 0)} / 成交 ${intText(live.trade_count || 0)}`);
  }
  if (live.code_count) parts.push(`代码 ${intText(live.code_count)}`);
  if (live.last_error) parts.push(`错误 ${live.last_error}`);
  return parts.join(" · ") || live.message || "只读委托/成交轮询启动中";
}

function renderHoldingsGuide(data) {
  const checks = Array.isArray((data || {}).quality_checks) ? data.quality_checks : [];
  const steps = Array.isArray((data || {}).next_steps) ? data.next_steps : [];
  const status = (data || {}).diagnostic_status || "missing";
  const title = (data || {}).diagnostic_label || holdingsStatusText((data || {}).status);
  const message = (data || {}).diagnostic_message || (data || {}).message || "";
  return `
    <div class="holdings-guide ${escapeAttr(status)}">
      <div class="holdings-guide-head">
        <div>
          <strong>${escapeHtml(title)}</strong>
          <span>${escapeHtml(message)}</span>
        </div>
        <small>${escapeHtml((data || {}).time_zone_label || "中国大陆时间/北京时间")}</small>
      </div>
      ${checks.length ? `
        <div class="holdings-checks">
          ${checks.map((check) => `
            <div class="holdings-check ${escapeAttr(check.status || "missing")}">
              <small>${escapeHtml(check.label || check.key || "--")}</small>
              <strong>${escapeHtml(check.message || "--")}</strong>
            </div>
          `).join("")}
        </div>
      ` : ""}
      ${steps.length ? `
        <div class="holdings-next-steps">
          ${steps.map((step, index) => `
            <button type="button" class="holdings-step" data-action="scroll-target" data-target-id="${escapeAttr(step.target || "holdingsStatus")}">
              <strong>${index + 1}. ${escapeHtml(step.label || "--")}</strong>
              <span>${escapeHtml(step.detail || "")}</span>
            </button>
          `).join("")}
        </div>
      ` : ""}
    </div>
  `;
}

function renderHoldingsImportForm() {
  return `
    <div class="holdings-import">
      <div class="holdings-import-head">
        <strong>本地 CSV 导入</strong>
        <span>文件只在浏览器本地读取</span>
      </div>
      <div class="holdings-import-grid">
        <input id="holdingsCashInput" type="number" min="0" step="0.01" placeholder="现金，可选">
        <input id="holdingsTotalAssetInput" type="number" min="0" step="0.01" placeholder="总资产，可选">
        <input id="holdingsAccountLabelInput" placeholder="快照标签，可选">
      </div>
      <div class="holdings-file-row">
        <input id="holdingsFileInput" type="file" accept=".csv,.txt,text/csv,text/plain">
        <select id="holdingsFileEncoding" aria-label="CSV 文件编码">
          <option value="utf-8">UTF-8</option>
          <option value="gb18030">GBK / GB18030</option>
        </select>
        <button id="loadHoldingsFileBtn" type="button">读取文件</button>
      </div>
      <textarea id="holdingsCsvText" rows="5" placeholder="粘贴持仓 CSV/TSV/表格：code,name,position,available_position,cost_price,market_value"></textarea>
      <div class="holdings-import-actions">
        <button id="previewHoldingsBtn" type="button">预览</button>
        <button id="importHoldingsBtn" type="button" class="primary">导入快照</button>
        <button id="fillHoldingsTemplateBtn" type="button">填模板</button>
        <button id="copyHoldingsTemplateBtn" type="button">复制模板</button>
        <button id="clearHoldingsCsvBtn" type="button">清空</button>
        <span id="holdingsImportStatus"></span>
      </div>
      <div id="holdingsTemplateHint" class="holdings-template-hint"></div>
      <div id="holdingsImportPreview" class="holdings-import-preview"></div>
    </div>
  `;
}

function holdingsStatusText(status) {
  const labels = {
    snapshot_available: "已有快照",
    missing_snapshot: "无快照",
    read_error: "读取失败",
    invalid_snapshot: "格式异常",
  };
  return labels[status] || status || "--";
}

function renderHoldingsTable(positions, unmatched) {
  rememberStockNames(positions || []);
  const rows = (positions || []).slice(0, 20).map((item) => `
    <tr class="${item.in_watchlist ? "" : "holding-unmatched"}">
      <td>${escapeHtml(item.code || "--")}</td>
      <td>${escapeHtml(displayStockName(item))}</td>
      <td>${sharesText(item.position)}</td>
      <td>${sharesText(item.available_position)}</td>
      <td>${sharesText(item.frozen_position)}</td>
      <td>${fmtNumber(item.cost_price, 3)}</td>
      <td>${fmtNumber(item.market_value, 0)}</td>
      <td>${renderHoldingWatchlistState(item)}</td>
      <td>${renderHoldingAction(item)}</td>
    </tr>
  `).join("");
  const unmatchedText = unmatched && unmatched.length
    ? `<div class="muted-line">有 ${intText(unmatched.length)} 只持仓未在当前本地观察池，可在表格中点“补入”。</div>`
    : "";
  return `
    <div class="holdings-table-wrap">
      <table class="holdings-table">
        <thead>
          <tr>
            <th>代码</th>
            <th>名称</th>
            <th>持仓</th>
            <th>可用</th>
            <th>冻结</th>
            <th>成本</th>
            <th>市值</th>
            <th>观察池</th>
            <th></th>
          </tr>
        </thead>
        <tbody>${rows || `<tr><td colspan="9" class="empty">快照中暂无持仓</td></tr>`}</tbody>
      </table>
    </div>
    ${unmatchedText}
  `;
}

function renderHoldingWatchlistState(item) {
  if (item.in_watchlist) {
    return `<span class="holding-match matched">已观察</span>`;
  }
  return `<span class="holding-match unmatched">未观察</span>`;
}

function renderHoldingAction(item) {
  if (item.in_watchlist) return "";
  return `<button type="button" class="primary compact" data-action="portfolio-watchlist-add" data-code="${escapeAttr(item.code || "")}" data-name="${escapeAttr(displayStockName(item, ""))}">补入</button>`;
}

function holdingsImportPayload(csvText) {
  return {
    csv_text: csvText,
    cash: inputValue("holdingsCashInput"),
    total_asset: inputValue("holdingsTotalAssetInput"),
    account_label: inputValue("holdingsAccountLabelInput"),
  };
}

async function previewHoldingsSnapshot() {
  const button = document.getElementById("previewHoldingsBtn");
  const textNode = document.getElementById("holdingsCsvText");
  const statusNode = document.getElementById("holdingsImportStatus");
  const previewNode = document.getElementById("holdingsImportPreview");
  const csvText = textNode ? textNode.value.trim() : "";
  if (!csvText) {
    setInlineStatus(statusNode, "请先粘贴持仓 CSV/表格", "error");
    return;
  }

  if (button) button.disabled = true;
  setInlineStatus(statusNode, "预览中...");
  if (previewNode) previewNode.innerHTML = "";
  try {
    const response = await fetch(holdingsImportPreviewUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(holdingsImportPayload(csvText)),
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || "预览失败");
    }
    renderHoldingsImportPreview(payload);
    const summary = payload.summary || {};
    setInlineStatus(
      statusNode,
      `预览 ${intText(summary.position_count)} 条，匹配观察池 ${intText(summary.watchlist_match_count)} 条，未入观察池 ${intText(summary.unmatched_count)} 条`,
      "ok",
    );
  } catch (error) {
    setInlineStatus(statusNode, error.message || String(error), "error");
  } finally {
    if (button) button.disabled = false;
  }
}

function renderHoldingsImportPreview(payload) {
  const previewNode = document.getElementById("holdingsImportPreview");
  if (!previewNode) return;
  latestHoldingsPreviewData = payload || {};
  const preview = payload.preview || {};
  const summary = payload.summary || {};
  const asset = preview.asset || {};
  const readiness = payload.import_readiness || preview.import_readiness || {};
  const positions = preview.positions || [];
  const rows = positions.slice(0, 8).map((item) => `
    <tr class="${item.in_watchlist ? "" : "holding-unmatched"}">
      <td>${escapeHtml(item.code || "--")}</td>
      <td>${escapeHtml(displayStockName(item))}</td>
      <td>${sharesText(item.position)}</td>
      <td>${sharesText(item.available_position)}</td>
      <td>${fmtNumber(item.cost_price, 3)}</td>
      <td>${fmtNumber(item.market_value, 0)}</td>
      <td>${item.in_watchlist ? "已观察" : "未观察"}</td>
    </tr>
  `).join("");
  const moreText = positions.length > 8 ? `<div class="muted-line">仅预览前 8 行，共 ${intText(positions.length)} 条。</div>` : "";
  previewNode.innerHTML = `
    <div class="holdings-preview-head">
      <strong>预览结果</strong>
      <span>${escapeHtml(readiness.label || summary.quality_label || "预览")} · 读取 ${intText(summary.input_rows)} 行 · 有效 ${intText(summary.position_count)} 条 · 忽略 ${intText(summary.ignored_rows)} 行 · 市值 ${fmtNumber(asset.market_value, 0)}</span>
    </div>
    ${renderHoldingsGuide(preview)}
    <div class="holdings-table-wrap preview">
      <table class="holdings-table">
        <thead>
          <tr>
            <th>代码</th>
            <th>名称</th>
            <th>持仓</th>
            <th>可用</th>
            <th>成本</th>
            <th>市值</th>
            <th>观察池</th>
          </tr>
        </thead>
        <tbody>${rows || `<tr><td colspan="7" class="empty">暂无可预览持仓</td></tr>`}</tbody>
      </table>
    </div>
    ${moreText}
    ${renderHoldingsPortfolioPreview(payload.portfolio_preview || {})}
    <div class="muted-line">预览不会写入 holdings_snapshot.yaml；确认无误后再点“导入快照”。</div>
  `;
}

function renderHoldingsPortfolioPreview(portfolioPreview) {
  const summary = (portfolioPreview || {}).summary || {};
  const items = Array.isArray((portfolioPreview || {}).items) ? portfolioPreview.items : [];
  if (!items.length && !summary.total) return "";
  const flags = Array.isArray(summary.risk_flags) ? summary.risk_flags : [];
  const rows = items.map((item) => `
    <tr>
      <td>${priorityText(item.priority)}</td>
      <td>${categoryText(item.category)}</td>
      <td>${escapeHtml(item.code || "--")}</td>
      <td>${escapeHtml(displayStockName(item))}</td>
      <td>${escapeHtml(item.action || "--")}</td>
      <td>${escapeHtml(item.position_reference || "--")}</td>
      <td>${escapeHtml(item.reason || "--")}</td>
    </tr>
  `).join("");
  return `
    <div class="holdings-portfolio-preview">
      <div class="holdings-preview-head">
        <strong>临时组合复核</strong>
        <span>重点 ${intText(Number(summary.high || 0) + Number(summary.medium || 0))} · 未匹配 ${intText(summary.unmatched_holdings)} · 候选 ${intText(summary.pending_candidates)} · 仓位 ${pctText(summary.invested_pct)}</span>
      </div>
      ${flags.length ? `<div class="holdings-preview-flags">${flags.slice(0, 3).map((flag) => `<span>${escapeHtml(flag)}</span>`).join("")}</div>` : ""}
      <div class="holdings-table-wrap preview">
        <table class="holdings-table">
          <thead>
            <tr>
              <th>优先级</th>
              <th>类型</th>
              <th>代码</th>
              <th>名称</th>
              <th>动作</th>
              <th>仓位参考</th>
              <th>依据</th>
            </tr>
          </thead>
          <tbody>${rows || `<tr><td colspan="7" class="empty">暂无重点复核行</td></tr>`}</tbody>
        </table>
      </div>
      <div class="muted-line">${escapeHtml((portfolioPreview || {}).disclaimer || "临时复核不写入持仓快照。")}</div>
    </div>
  `;
}

async function copyHoldingsSummary(target) {
  const payload = currentHoldingsSummaryPayload();
  const originalText = target.textContent || "复制持仓摘要";
  target.disabled = true;
  try {
    await copyTextToClipboard(formatHoldingsSummaryCopy(payload));
    target.textContent = "已复制";
  } catch (error) {
    target.textContent = "复制失败";
  }
  window.setTimeout(() => {
    target.textContent = originalText;
    target.disabled = false;
  }, 1400);
}

function currentHoldingsSummaryPayload() {
  const previewPayload = latestHoldingsPreviewData || {};
  const preview = previewPayload.preview || {};
  if (previewPayload.summary && (Array.isArray(preview.positions) || previewPayload.summary.position_count !== undefined)) {
    return {
      source: "preview",
      source_label: "导入预览（尚未写入 holdings_snapshot.yaml）",
      data: preview,
      summary: previewPayload.summary || {},
      message: previewPayload.message || preview.message || "",
    };
  }
  const data = latestHoldingsStatusData || {};
  return {
    source: "snapshot",
    source_label: data.available ? "本地持仓快照" : "本地持仓状态",
    data,
    summary: holdingsSummaryFromStatus(data),
    message: data.message || "",
  };
}

function holdingsSummaryFromStatus(data) {
  const asset = (data || {}).asset || {};
  const positions = Array.isArray((data || {}).positions) ? data.positions : [];
  return {
    position_count: data.position_count !== undefined ? data.position_count : positions.length,
    watchlist_match_count: data.watchlist_match_count || 0,
    unmatched_count: data.unmatched_count || 0,
    market_value: asset.market_value,
    cash: asset.cash,
    total_asset: asset.total_asset,
    timestamp: data.timestamp || data.generated_at || "",
    time_zone_label: data.time_zone_label || "中国大陆时间/北京时间",
  };
}

function formatHoldingsSummaryCopy(payload) {
  const data = payload.data || {};
  const summary = payload.summary || {};
  const asset = data.asset || {};
  const positions = Array.isArray(data.positions) ? data.positions : [];
  const unmatched = Array.isArray(data.unmatched_positions)
    ? data.unmatched_positions
    : positions.filter((item) => !item.in_watchlist);
  const generatedAt = data.generated_at || summary.timestamp || data.timestamp || (latestHoldingsStatusData || {}).generated_at;
  const statusText = payload.source === "preview" ? "预览" : holdingsStatusText(data.status);
  const inputText = summary.input_rows !== undefined ? `读取行 ${intText(summary.input_rows)}，` : "";
  const ignoredText = summary.ignored_rows !== undefined ? `，忽略 ${intText(summary.ignored_rows)}` : "";
  const readiness = data.import_readiness || {};
  const qualityLabel = readiness.label || summary.quality_label || data.diagnostic_label || "--";
  const qualityMessage = readiness.message || summary.quality_message || data.diagnostic_message || "";
  const lines = [
    "AShare Copilot 持仓摘要",
    `来源: ${payload.source_label || "--"}`,
    `生成时间: ${fmtTime(generatedAt)}（中国大陆时间/北京时间）`,
    `状态: ${statusText}${payload.message ? `，${payload.message}` : ""}`,
    `质量: ${qualityLabel}${qualityMessage ? `，${qualityMessage}` : ""}`,
    `新鲜度: ${data.freshness_label || "--"} / ${data.diagnostic_label || "--"}`,
    `资产: 总资产 ${fmtNumber(asset.total_asset !== undefined ? asset.total_asset : summary.total_asset, 0)}，市值 ${fmtNumber(asset.market_value !== undefined ? asset.market_value : summary.market_value, 0)}，现金 ${fmtNumber(asset.cash !== undefined ? asset.cash : summary.cash, 0)}`,
    `统计: ${inputText}有效持仓 ${intText(summary.position_count !== undefined ? summary.position_count : positions.length)}，观察池匹配 ${intText(summary.watchlist_match_count)}，未匹配 ${intText(summary.unmatched_count)}${ignoredText}`,
    "说明: 本摘要只用于本地持仓复核和分析，不是交易指令。",
    "",
    "持仓明细:",
  ];
  if (!positions.length) {
    lines.push("暂无可用持仓明细。");
  } else {
    positions.forEach((item, index) => {
      lines.push(
        `${index + 1}. ${displayCodeName(item)} | 持仓 ${sharesText(item.position)} | 可用 ${sharesText(item.available_position)} | 冻结 ${sharesText(item.frozen_position)} | 成本 ${fmtNumber(item.cost_price, 3)} | 市值 ${fmtNumber(item.market_value, 0)} | ${holdingWatchlistCopyText(item)}`
      );
    });
  }
  if (unmatched.length) {
    lines.push("");
    lines.push("未匹配观察池:");
    unmatched.forEach((item, index) => {
      lines.push(`${index + 1}. ${displayCodeName(item)} | 持仓 ${sharesText(item.position)} | 市值 ${fmtNumber(item.market_value, 0)}`);
    });
  }
  lines.push("");
  lines.push(`下一步: ${holdingsSummaryNextStep(payload.source, data, summary, unmatched)}`);
  return lines.join("\n");
}

function holdingWatchlistCopyText(item) {
  return item && item.in_watchlist ? "已在观察池" : "未在观察池";
}

function holdingsSummaryNextStep(source, data, summary, unmatched) {
  if (source === "preview") {
    return "先确认代码、数量、成本和市值是否正确；确认后再点击“导入快照”，然后查看组合复核里的重点复核。";
  }
  if (!data || !data.available) {
    return "先在持仓状态面板粘贴或读取本地持仓表并点击“预览”；确认无误后再导入快照。";
  }
  if (unmatched && unmatched.length) {
    return "优先确认未匹配持仓是否需要补入本地观察池，再按组合复核的“重点”筛选复核仓位。";
  }
  return "进入组合复核面板，按“重点”筛选复核仓位上限、防守线、目标线和候选补充。";
}

async function importHoldingsSnapshot() {
  const button = document.getElementById("importHoldingsBtn");
  const textNode = document.getElementById("holdingsCsvText");
  const statusNode = document.getElementById("holdingsImportStatus");
  const previewNode = document.getElementById("holdingsImportPreview");
  const csvText = textNode ? textNode.value.trim() : "";
  if (!csvText) {
    setInlineStatus(statusNode, "请先粘贴持仓 CSV/表格", "error");
    return;
  }

  if (button) button.disabled = true;
  setInlineStatus(statusNode, "导入中...");
  try {
    const response = await fetch(holdingsImportUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(holdingsImportPayload(csvText)),
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || "导入失败");
    }
    latestHoldingsPreviewData = {};
    if (textNode) textNode.value = "";
    if (previewNode) previewNode.innerHTML = "";
    const summary = payload.summary || {};
    const inputRows = intText(summary.input_rows);
    const ignoredRows = intText(summary.ignored_rows);
    const unmatchedRows = intText(summary.unmatched_count);
    const parts = [
      `已导入 ${intText(payload.position_count)} 条`,
      `匹配观察池 ${intText(payload.watchlist_match_count)} 条`,
    ];
    if (Number(summary.input_rows || 0) > 0) parts.unshift(`读取 ${inputRows} 行`);
    if (Number(summary.ignored_rows || 0) > 0) parts.push(`忽略 ${ignoredRows} 行`);
    if (Number(summary.unmatched_count || 0) > 0) parts.push(`未入观察池 ${unmatchedRows} 条`);
    if (payload.holdings_status) renderHoldingsStatus(payload.holdings_status);
    setInlineStatus(
      document.getElementById("holdingsImportStatus") || statusNode,
      parts.join("，"),
      "ok",
    );
    await refreshPositionAdvice();
    await refreshPortfolioRecommendations();
    await refreshTradingMemoryStatus();
    await refreshTodayActions();
  } catch (error) {
    setInlineStatus(statusNode, error.message || String(error), "error");
  } finally {
    if (button) button.disabled = false;
  }
}

async function fetchHoldingsImportTemplate() {
  if (latestHoldingsTemplateData && latestHoldingsTemplateData.template_text) {
    return latestHoldingsTemplateData;
  }
  try {
    const response = await fetch(holdingsImportTemplateUrl, { cache: "no-store" });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || "模板读取失败");
    }
    latestHoldingsTemplateData = payload || {};
    return latestHoldingsTemplateData;
  } catch (error) {
    return {
      ok: false,
      template_text: holdingsExampleCsv,
      notes: ["模板接口暂不可用，已使用页面内置示例。"],
      safety: "本地示例只用于整理持仓快照，不会查询账户或交易。",
    };
  }
}

function renderHoldingsTemplateHint(payload) {
  const hintNode = document.getElementById("holdingsTemplateHint");
  if (!hintNode) return;
  const required = (payload.required_fields || []).map((item) => item.field).filter(Boolean);
  const optional = (payload.optional_fields || []).map((item) => item.field).filter(Boolean).slice(0, 6);
  const notes = payload.notes || [];
  hintNode.innerHTML = `
    <div><strong>必填</strong> ${escapeHtml(required.join(" / ") || "代码 / 持仓")}</div>
    <div><strong>可选</strong> ${escapeHtml(optional.join(" / ") || "名称 / 成本 / 市值")}</div>
    <div>${escapeHtml((notes[0] || payload.safety || "模板只用于本地持仓快照整理。"))}</div>
  `;
}

async function fillHoldingsImportTemplate() {
  const textNode = document.getElementById("holdingsCsvText");
  const statusNode = document.getElementById("holdingsImportStatus");
  latestHoldingsPreviewData = {};
  const previewNode = document.getElementById("holdingsImportPreview");
  if (textNode && textNode.value.trim()) {
    const ok = window.confirm("文本框里已经有内容。确认用持仓导入模板覆盖吗？");
    if (!ok) return;
  }
  const template = await fetchHoldingsImportTemplate();
  if (textNode) textNode.value = template.template_text || holdingsExampleCsv;
  if (previewNode) previewNode.innerHTML = "";
  renderHoldingsTemplateHint(template);
  setInlineStatus(statusNode, "已填入模板，请改成你的真实持仓后先预览");
}

async function copyHoldingsImportTemplate(target) {
  const originalText = target.textContent || "复制模板";
  target.disabled = true;
  try {
    const template = await fetchHoldingsImportTemplate();
    renderHoldingsTemplateHint(template);
    await copyTextToClipboard(formatHoldingsTemplateCopy(template));
    target.textContent = "已复制";
    setInlineStatus(document.getElementById("holdingsImportStatus"), "已复制持仓导入模板", "ok");
  } catch (error) {
    target.textContent = "复制失败";
    setInlineStatus(document.getElementById("holdingsImportStatus"), error.message || String(error), "error");
  }
  window.setTimeout(() => {
    target.textContent = originalText;
    target.disabled = false;
  }, 1400);
}

function formatHoldingsTemplateCopy(payload) {
  const lines = [
    "AShare Copilot 持仓导入模板",
    `生成时间: ${fmtTime(payload.generated_at)}（${payload.time_zone_label || "中国大陆时间/北京时间"}）`,
    payload.safety || "本模板只用于本地持仓快照整理，不查询账户、不交易。",
    "",
    payload.template_text || holdingsExampleCsv,
  ];
  const notes = payload.notes || [];
  if (notes.length) {
    lines.push("");
    lines.push("说明:");
    notes.forEach((note, index) => lines.push(`${index + 1}. ${note}`));
  }
  return lines.join("\n").trim() + "\n";
}

function clearHoldingsCsvText() {
  const textNode = document.getElementById("holdingsCsvText");
  const fileInput = document.getElementById("holdingsFileInput");
  const statusNode = document.getElementById("holdingsImportStatus");
  const previewNode = document.getElementById("holdingsImportPreview");
  latestHoldingsPreviewData = {};
  if (textNode) textNode.value = "";
  if (fileInput) fileInput.value = "";
  if (previewNode) previewNode.innerHTML = "";
  setInlineStatus(statusNode, "");
}

async function loadHoldingsCsvFile() {
  const fileInput = document.getElementById("holdingsFileInput");
  const encodingNode = document.getElementById("holdingsFileEncoding");
  const textNode = document.getElementById("holdingsCsvText");
  const statusNode = document.getElementById("holdingsImportStatus");
  const previewNode = document.getElementById("holdingsImportPreview");
  const file = fileInput && fileInput.files && fileInput.files[0];
  if (!file) {
    setInlineStatus(statusNode, "请先选择本地 CSV 文件", "error");
    return;
  }
  const encoding = encodingNode ? encodingNode.value : "utf-8";
  setInlineStatus(statusNode, "读取文件中...");
  try {
    const text = (await readLocalTextFile(file, encoding)).replace(/^\uFEFF/, "");
    if (!text.trim()) {
      throw new Error("文件内容为空");
    }
    latestHoldingsPreviewData = {};
    if (textNode) textNode.value = text;
    if (previewNode) previewNode.innerHTML = "";
    const lineCount = text.split(/\r\n|\r|\n/).filter((line) => line.trim()).length;
    setInlineStatus(statusNode, `已读取 ${file.name}，${lineCount} 行；确认无误后再导入快照`, "ok");
  } catch (error) {
    setInlineStatus(statusNode, error.message || String(error), "error");
  }
}

async function readLocalTextFile(file, encoding) {
  if (file.arrayBuffer && typeof TextDecoder !== "undefined") {
    const buffer = await file.arrayBuffer();
    try {
      return new TextDecoder(encoding || "utf-8").decode(buffer);
    } catch (error) {
      if (encoding && encoding !== "utf-8") {
        return new TextDecoder("utf-8").decode(buffer);
      }
      throw error;
    }
  }
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(reader.error || new Error("读取文件失败"));
    reader.readAsText(file, encoding || "utf-8");
  });
}

function inputValue(id) {
  const node = document.getElementById(id);
  return node ? node.value.trim() : "";
}

function setInlineStatus(node, text, kind = "") {
  if (!node) return;
  node.textContent = text || "";
  node.className = kind;
}

function sharesText(value) {
  const num = Number(value);
  if (!Number.isFinite(num) || num <= 0) return "--";
  return `${Math.floor(num)}股`;
}

async function refreshPositionAdvice() {
  try {
    const response = await fetch(positionAdviceUrl, { cache: "no-store" });
    const data = await response.json();
    renderPositionAdvice(data || {});
  } catch (error) {
    const body = document.getElementById("adviceBody");
    if (body) body.innerHTML = `<tr><td colspan="10" class="empty">观察池风险测算暂不可用</td></tr>`;
  }
}

function renderStatus(data) {
  const tz = data.time_zone_label || "中国大陆时间/北京时间";
  setText("subtitle", `${data.status_message || "本地行情监控"} · 启动 ${fmtTime(data.started_at)} ${tz}`);
  setText("modeBadge", data.mode === "mock" ? "模拟行情" : "QMT 行情");
  setText("statusText", data.status_message || "--");
  setText("stockCount", String((data.stocks || []).length));
  setText("tickCount", String(data.tick_count || 0));
  setText("serverTime", fmtChinaTimeWithZone(data.server_time));

  const status = document.getElementById("statusBadge");
  if (status) {
    status.textContent = data.status || "--";
    status.className = `status ${data.status || "starting"}`;
  }
}

function renderQuotes(stocks) {
  const body = document.getElementById("quotesBody");
  if (!body) return;
  rememberStockNames(stocks || []);

  if (!stocks || stocks.length === 0) {
    body.innerHTML = `<tr><td colspan="13" class="empty">watchlist 为空</td></tr>`;
    return;
  }

  body.innerHTML = stocks.map((stock) => {
    const quote = stock.quote || {};
    const changeClass = classForChange(quote.day_change_pct);
    return `
      <tr>
        <td>${escapeHtml(stock.code || "--")}</td>
        <td>${escapeHtml(displayStockName(stock))}</td>
        <td class="price">${fmtNumber(quote.latest_price)}</td>
        <td class="${changeClass}">${changeText(quote.day_change_pct)}</td>
        <td>${fmtNumber(quote.previous_close)}</td>
        <td>${fmtNumber(stock.cost_price, 2)}</td>
        <td>${fmtNumber(stock.stop_loss, 2)}</td>
        <td>${fmtNumber(stock.planned_buy_price, 2)}</td>
        <td>${fmtNumber(stock.planned_sell_price, 2)}</td>
        <td>${fmtNumber(stock.target_price, 2)}</td>
        <td>${fmtTime(quote.received_at || quote.updated_at)}</td>
        <td>${renderQuoteStatus(quote)}</td>
        <td>${sourceLabel(quote.source)}</td>
      </tr>
    `;
  }).join("");
}

function renderEditor(stocks) {
  if (editorDirty) return;
  latestStocks = (stocks || []).map((stock) => ({
    code: stock.code || "",
    name: stock.name || "",
    cost_price: stock.cost_price || 0,
    stop_loss: stock.stop_loss || 0,
    target_price: stock.target_price || 0,
    planned_buy_price: stock.planned_buy_price || 0,
    planned_sell_price: stock.planned_sell_price || 0,
    position: stock.position || 0,
    notes: stock.notes || "",
  }));
  rememberStockNames(latestStocks);
  drawEditorRows();
}

function renderCandidates(candidates, metadata = latestCandidateMetadata) {
  const body = document.getElementById("candidatesBody");
  if (!body) return;
  latestCandidateMetadata = metadata || {};
  latestCandidates = (candidates || []).map((item) => ({
    ...item,
    _status: candidateStatus(item),
  }));
  rememberStockNames(latestCandidates);
  renderCandidateMetadata(latestCandidateMetadata);
  renderCandidateFilterCounts(latestCandidates);

  const visibleCandidates = filterVisibleCandidates(latestCandidates);
  latestVisibleCandidates = visibleCandidates;
  setText("candidateCount", `${visibleCandidates.length}/${latestCandidates.length}`);
  updateAcceptVisibleCandidatesButton(visibleCandidates);

  if (latestCandidates.length === 0) {
    body.innerHTML = `<tr><td colspan="11" class="empty">暂无候选，请先运行研究同步。</td></tr>`;
    return;
  }
  if (visibleCandidates.length === 0) {
    body.innerHTML = `<tr><td colspan="11" class="empty">当前筛选下暂无候选。</td></tr>`;
    return;
  }

  body.innerHTML = visibleCandidates.map((item) => {
    const status = item._status || candidateStatus(item);
    const accepted = status.key === "accepted";
    const rejected = status.key === "rejected";
    const rejectDisabled = accepted || rejected;
    return `
    <tr class="${rejected ? "candidate-muted" : ""}">
      <td>${escapeHtml(item.code || "--")}</td>
      <td>${escapeHtml(displayStockName(item))}</td>
      <td>${fmtNumber(item.score, 1)}</td>
      <td>${fmtNumber(item.close)}</td>
      <td class="candidate-metric ${classForChange(item.pct_5d)}">${changeText(item.pct_5d)}</td>
      <td class="candidate-metric ${classForChange(item.pct_20d)}">${changeText(item.pct_20d)}</td>
      <td class="candidate-metric ${classForChange(item.pct_60d)}">${changeText(item.pct_60d)}</td>
      <td class="candidate-metric volatility">${pctText(item.volatility_20d)}</td>
      <td>${renderCandidateReasonCell(item)}</td>
      <td><span class="decision-badge ${status.key}">${escapeHtml(status.label)}</span></td>
      <td class="candidate-actions">
        <button type="button" data-action="candidate-accept" data-code="${escapeAttr(item.code || "")}" data-name="${escapeAttr(displayStockName(item, ""))}" data-run-id="${escapeAttr(item.run_id || "")}" ${accepted ? "disabled" : ""}>跟踪样本</button>
        <button type="button" class="danger" data-action="candidate-reject" data-code="${escapeAttr(item.code || "")}" data-name="${escapeAttr(displayStockName(item, ""))}" data-run-id="${escapeAttr(item.run_id || "")}" ${rejectDisabled ? "disabled" : ""}>隐藏</button>
      </td>
    </tr>
  `;
  }).join("");
}

function filterVisibleCandidates(candidates) {
  return (candidates || []).filter((item) => (
    candidateFilter === "all" || (item._status || {}).key === candidateFilter
  )).filter((item) => (
    candidateScoreFilter === "all" || candidateScoreBand(item) === candidateScoreFilter
  )).filter((item) => (
    candidateTagFilter === "all" || candidateHasTag(item, candidateTagFilter)
  ));
}

function renderCandidateFilterCounts(candidates) {
  const counts = { pending: 0, accepted: 0, rejected: 0, all: candidates.length };
  for (const item of candidates) {
    const status = item._status || candidateStatus(item);
    if (Object.prototype.hasOwnProperty.call(counts, status.key)) {
      counts[status.key] += 1;
    }
  }
  const labels = {
    pending: "未跟踪",
    accepted: "已跟踪",
    rejected: "已隐藏",
    all: "全部",
  };
  document.querySelectorAll("[data-candidate-filter]").forEach((button) => {
    const key = button.dataset.candidateFilter || "pending";
    button.textContent = `${labels[key] || key} ${counts[key] || 0}`;
    button.classList.toggle("active", key === candidateFilter);
  });
  renderCandidateScoreFilterCounts(candidates);
  renderCandidateTagFilterCounts(candidates);
}

function setCandidateFilter(nextFilter) {
  if (!["pending", "accepted", "rejected", "all"].includes(nextFilter)) return;
  candidateFilter = nextFilter;
  try {
    window.localStorage.setItem("candidateFilter", candidateFilter);
  } catch (error) {
    // Ignore storage failures; filtering still works for this page session.
  }
  renderCandidates(latestCandidates, latestCandidateMetadata);
}

function renderCandidateScoreFilterCounts(candidates) {
  const statusFiltered = (candidates || []).filter((item) => (
    candidateFilter === "all" || (item._status || {}).key === candidateFilter
  ));
  const counts = { all: statusFiltered.length, high: 0, medium: 0, watch: 0 };
  for (const item of statusFiltered) {
    const band = candidateScoreBand(item);
    if (Object.prototype.hasOwnProperty.call(counts, band)) {
      counts[band] += 1;
    }
  }
  const labels = {
    all: "全部分数",
    high: "高分",
    medium: "中分",
    watch: "观察",
  };
  document.querySelectorAll("[data-candidate-score-filter]").forEach((button) => {
    const key = button.dataset.candidateScoreFilter || "all";
    button.textContent = `${labels[key] || key} ${counts[key] || 0}`;
    button.classList.toggle("active", key === candidateScoreFilter);
  });
}

function setCandidateScoreFilter(nextFilter) {
  if (!["all", "high", "medium", "watch"].includes(nextFilter)) return;
  candidateScoreFilter = nextFilter;
  try {
    window.localStorage.setItem("candidateScoreFilter", candidateScoreFilter);
  } catch (error) {
    // Ignore storage failures; filtering still works for this page session.
  }
  renderCandidates(latestCandidates, latestCandidateMetadata);
}

function renderCandidateTagFilterCounts(candidates) {
  const filtered = (candidates || []).filter((item) => (
    candidateFilter === "all" || (item._status || {}).key === candidateFilter
  )).filter((item) => (
    candidateScoreFilter === "all" || candidateScoreBand(item) === candidateScoreFilter
  ));
  const counts = { all: filtered.length, trend: 0, strength: 0, liquidity: 0, volatility: 0, heat: 0, risk: 0 };
  for (const item of filtered) {
    for (const tag of item.reason_tags || []) {
      if (Object.prototype.hasOwnProperty.call(counts, tag.key)) {
        counts[tag.key] += 1;
      }
    }
  }
  const labels = {
    all: "全部标签",
    trend: "趋势",
    strength: "强势",
    liquidity: "量能",
    volatility: "低波动",
    heat: "热度",
    risk: "风险",
  };
  document.querySelectorAll("[data-candidate-tag-filter]").forEach((button) => {
    const key = button.dataset.candidateTagFilter || "all";
    button.textContent = `${labels[key] || key} ${counts[key] || 0}`;
    button.classList.toggle("active", key === candidateTagFilter);
  });
}

function setCandidateTagFilter(nextFilter) {
  if (!["all", "trend", "strength", "liquidity", "volatility", "heat", "risk"].includes(nextFilter)) return;
  candidateTagFilter = nextFilter;
  try {
    window.localStorage.setItem("candidateTagFilter", candidateTagFilter);
  } catch (error) {
    // Ignore storage failures; filtering still works for this page session.
  }
  renderCandidates(latestCandidates, latestCandidateMetadata);
}

function candidateHasTag(item, key) {
  return (item.reason_tags || []).some((tag) => tag.key === key);
}

function candidateIsRestricted(item) {
  const access = (item && item.market_access) || {};
  return Boolean(access.restricted);
}

function candidateCanBulkAccept(item) {
  const status = (item && item._status) || candidateStatus(item || {});
  return status.key === "pending"
    && !candidateIsRestricted(item || {})
    && Boolean(normalizeStockCode((item || {}).code))
    && Number((item || {}).run_id || 0) > 0;
}

function bulkAcceptableCandidates(candidates) {
  return (candidates || []).filter(candidateCanBulkAccept);
}

function updateAcceptVisibleCandidatesButton(visibleCandidates) {
  const button = document.getElementById("acceptVisibleCandidatesBtn");
  if (!button) return;
  const count = bulkAcceptableCandidates(visibleCandidates).length;
  button.disabled = count <= 0;
  button.textContent = count > 0 ? `跟踪样本 ${count}` : "跟踪样本";
}

async function acceptVisibleCandidates(target) {
  const items = bulkAcceptableCandidates(latestVisibleCandidates);
  if (!items.length) {
    flashButtonText(target, "暂无可跟踪");
    return;
  }
  if (editorDirty) {
    const saved = await saveEditorBeforeSampleTracking();
    if (!saved) return;
  }
  const skipped = latestVisibleCandidates.length - items.length;
  const skippedNote = skipped > 0 ? `；已跳过 ${skipped} 只不符合观察池记录条件` : "";

  const button = target;
  const originalText = button ? button.textContent : "";
  if (button) button.disabled = true;
  let successCount = 0;
  const failures = [];
  let latestPayload = null;

  try {
    for (let index = 0; index < items.length; index += 1) {
      const item = items[index];
      if (button) button.textContent = `跟踪中 ${index + 1}/${items.length}`;
      try {
        const response = await fetch(candidateReviewUrl, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            action: "accept",
            code: item.code || "",
            name: displayStockName(item, ""),
            run_id: item.run_id || "",
          }),
        });
        const payload = await response.json();
        if (!response.ok || !payload.ok) {
          throw new Error(payload.error || "候选处理失败");
        }
        successCount += 1;
        latestPayload = payload;
      } catch (error) {
        failures.push(`${displayCodeName(item)}：${error.message || String(error)}`);
      }
    }

    if (latestPayload) {
      if (latestPayload.stocks) {
        editorDirty = false;
        renderEditor(latestPayload.stocks);
      }
      renderCandidates(latestPayload.candidates || [], latestPayload.metadata || latestCandidateMetadata);
    } else {
      updateAcceptVisibleCandidatesButton(latestVisibleCandidates);
    }

    await refreshCandidateReviews();
    if (successCount > 0) {
      await refresh();
      await refreshPositionAdvice();
      await refreshPortfolioRecommendations();
      await refreshDailyPlan();
      await refreshTodayActions();
    }

    if (failures.length) {
      setSaveStatus(`已跟踪样本 ${successCount} 只；${failures.length} 只未跟踪。${failures.slice(0, 2).join("；")}${skippedNote}`, successCount > 0 ? "ok" : "error");
    } else {
      setSaveStatus(`已跟踪 ${successCount} 只候选样本；推荐持仓仍由每日持仓计划自动排序决定${skippedNote}`, "ok");
    }
  } catch (error) {
    setSaveStatus(error.message || String(error), "error");
    if (button) {
      button.textContent = originalText || "跟踪样本";
      button.disabled = false;
    }
  }
}

async function acceptVisiblePortfolioCandidates(target) {
  const items = bulkAcceptablePortfolioCandidates(latestVisiblePortfolioItems);
  if (!items.length) {
    flashButtonText(target, "暂无可跟踪");
    return;
  }
  if (editorDirty) {
    const saved = await saveEditorBeforeSampleTracking();
    if (!saved) return;
  }
  const skipped = latestVisiblePortfolioItems.length - items.length;
  const skippedNote = skipped > 0 ? `；已跳过 ${skipped} 只不符合观察池记录条件` : "";

  const button = target;
  const originalText = button ? button.textContent : "";
  if (button) button.disabled = true;
  let successCount = 0;
  const failures = [];
  let latestPayload = null;

  try {
    for (let index = 0; index < items.length; index += 1) {
      const item = items[index];
      if (button) button.textContent = `跟踪中 ${index + 1}/${items.length}`;
      try {
        const response = await fetch(candidateReviewUrl, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            action: "accept",
            code: item.code || "",
            name: displayStockName(item, ""),
            run_id: item.run_id || "",
          }),
        });
        const payload = await response.json();
        if (!response.ok || !payload.ok) {
          throw new Error(payload.error || "候选处理失败");
        }
        successCount += 1;
        latestPayload = payload;
      } catch (error) {
        failures.push(`${displayCodeName(item)}：${error.message || String(error)}`);
      }
    }

    if (latestPayload) {
      if (latestPayload.stocks) {
        editorDirty = false;
        renderEditor(latestPayload.stocks);
      }
      renderCandidates(latestPayload.candidates || [], latestPayload.metadata || latestCandidateMetadata);
    } else {
      updateAcceptVisiblePortfolioCandidatesButton(latestVisiblePortfolioItems);
    }

    await refreshCandidateReviews();
    if (successCount > 0) {
      await refresh();
      await refreshPositionAdvice();
      await refreshPortfolioRecommendations();
      await refreshDailyPlan();
      await refreshTodayActions();
    }

    if (failures.length) {
      setSaveStatus(`已跟踪样本 ${successCount} 只；${failures.length} 只未跟踪。${failures.slice(0, 2).join("；")}${skippedNote}`, successCount > 0 ? "ok" : "error");
    } else {
      setSaveStatus(`已跟踪 ${successCount} 只候选样本；推荐持仓仍由每日持仓计划自动排序决定${skippedNote}`, "ok");
    }
  } catch (error) {
    setSaveStatus(error.message || String(error), "error");
    if (button) {
      button.textContent = originalText || "跟踪样本";
      button.disabled = false;
    }
  }
}

async function copyVisibleCandidates(target) {
  if (!latestVisibleCandidates.length) {
    flashButtonText(target, "暂无候选");
    return;
  }
  const originalText = target.textContent || "复制可见";
  target.disabled = true;
  try {
    await copyTextToClipboard(formatVisibleCandidateCopy(latestVisibleCandidates, latestCandidateMetadata));
    target.textContent = "已复制";
  } catch (error) {
    target.textContent = "复制失败";
  }
  window.setTimeout(() => {
    target.textContent = originalText;
    target.disabled = false;
  }, 1400);
}

function formatVisibleCandidateCopy(items, metadata) {
  const lines = [
    "AShare Copilot 候选样本池",
    `生成时间: ${fmtTimeWithChinaLabel((metadata || {}).generated_at)}`,
    `筛选: 状态=${candidateFilterLabel(candidateFilter)} · 分数=${candidateScoreFilterLabel(candidateScoreFilter)} · 标签=${candidateTagFilterLabel(candidateTagFilter)}`,
    `数量: ${items.length}/${latestCandidates.length}`,
    "说明: 本清单只用于本地样本复核；候选会自动参与持仓计划排序，跟踪状态不代表推荐仓位，也不是交易指令。",
    "",
  ];
  items.forEach((item, index) => {
    const status = item._status || candidateStatus(item);
    const reason = candidateReasonText(item);
    lines.push(
      `${index + 1}. ${displayCodeName(item)} | 分数 ${fmtNumber(item.score, 1)} | 收盘 ${fmtNumber(item.close)} | 5日 ${changeText(item.pct_5d)} | 20日 ${changeText(item.pct_20d)} | 60日 ${changeText(item.pct_60d)} | 波动 ${pctText(item.volatility_20d)} | 状态 ${status.label || "--"} | ${reason}`
    );
  });
  return lines.join("\n");
}

function candidateReasonText(item) {
  const reasons = Array.isArray(item.reasons) ? item.reasons : [];
  if (reasons.length) return reasons.slice(0, 3).join("；");
  const tags = Array.isArray(item.reason_tags) ? item.reason_tags : [];
  if (tags.length) return tags.map((tag) => tag.label || tag.key).filter(Boolean).slice(0, 4).join("；");
  return "暂无理由";
}

function candidateFilterLabel(value) {
  const labels = { pending: "未跟踪", accepted: "已跟踪", rejected: "已隐藏", all: "全部" };
  return labels[value] || value || "--";
}

function candidateScoreFilterLabel(value) {
  const labels = { all: "全部分数", high: "高分", medium: "中分", watch: "观察" };
  return labels[value] || value || "--";
}

function candidateTagFilterLabel(value) {
  const labels = {
    all: "全部标签",
    trend: "趋势",
    strength: "强势",
    liquidity: "量能",
    volatility: "低波动",
    heat: "热度",
    risk: "风险",
  };
  return labels[value] || value || "--";
}

function renderCandidateReasonCell(item) {
  const reasonText = escapeHtml((item.reasons || []).join("；"));
  const tags = (item.reason_tags || []).map((tag) => (
    `<span class="reason-tag ${escapeAttr(tag.key || "")}">${escapeHtml(tag.label || tag.key || "")}</span>`
  )).join("");
  const basisNote = "候选只是历史盘面/流动性初筛样本；跟踪样本不会直接变成推荐仓位，买入/止盈/止损点位要在持仓计划里再过持仓现金、行业大盘、国际新闻、公司事件、委托活动和复盘记忆互证。";
  return `<div class="candidate-reasons">${reasonText || "--"}</div><div class="reason-tags">${tags}</div><small class="candidate-basis-note">${escapeHtml(basisNote)}</small>`;
}

function candidateScoreBand(item) {
  const score = Number((item || {}).score);
  if (!Number.isFinite(score)) return "watch";
  if (score >= 98) return "high";
  if (score >= 95) return "medium";
  return "watch";
}

function candidateStatus(item) {
  if (item.in_watchlist) return { key: "accepted", label: "已跟踪" };
  const decision = item.decision || {};
  if (decision.decision === "accepted") return { key: "accepted", label: "已跟踪" };
  if (decision.decision === "rejected") return { key: "rejected", label: "已隐藏" };
  return { key: "pending", label: "未跟踪" };
}

function renderCandidateMetadata(metadata) {
  const node = document.getElementById("candidateMeta");
  if (!node) return;
  const data = metadata || {};
  const status = ["fresh", "stale", "unknown"].includes(data.freshness_status)
    ? data.freshness_status
    : "unknown";
  const parts = [];
  if (data.run_id) parts.push(`Run #${data.run_id}`);
  parts.push(data.generated_at ? `生成 ${fmtTime(data.generated_at)}` : "生成 --");
  parts.push(data.freshness_label || "状态未知");
  parts.push(
    `未跟踪 ${intText(data.pending_count)} / 已跟踪 ${intText(data.accepted_count)} / 已隐藏 ${intText(data.rejected_count)}`,
  );
  if (data.holding_plan_policy) parts.push(data.holding_plan_policy);
  const marketAccessText = marketAccessFilterText(data.market_access).replace(/^ · /, "");
  if (marketAccessText) parts.push(marketAccessText);
  if (data.time_zone_label) parts.push(data.time_zone_label);
  node.textContent = parts.join(" · ");
  node.className = `panel-subline candidate-meta ${status}`;
}

async function refreshCandidates() {
  try {
    const response = await fetch(candidatesUrl, { cache: "no-store" });
    const data = await response.json();
    renderCandidates(data.candidates || [], data.metadata || {});
  } catch (error) {
    renderCandidates([], { freshness_status: "unknown", freshness_label: "候选读取失败" });
  }
}

function renderCandidateReviews(reviews) {
  const body = document.getElementById("candidateReviewsBody");
  if (!body) return;
  setText("candidateReviewCount", String((reviews || []).length));
  if (!reviews || reviews.length === 0) {
    body.innerHTML = `<tr><td colspan="7" class="empty">暂无候选跟踪记录</td></tr>`;
    return;
  }

  body.innerHTML = reviews.map((review) => {
    const snapshot = review.candidate_snapshot || {};
    const status = review.decision === "accepted"
      ? { key: "accepted", label: "已跟踪" }
      : { key: "rejected", label: "已隐藏" };
    return `
      <tr>
        <td>${fmtTime(review.decided_at)}</td>
        <td>${escapeHtml(review.code || "--")}</td>
        <td>${escapeHtml(displayStockName(review))}</td>
        <td><span class="decision-badge ${status.key}">${status.label}</span></td>
        <td>${fmtNumber(snapshot.score, 1)}</td>
        <td>${escapeHtml((snapshot.reasons || []).join("；"))}</td>
        <td>${escapeHtml(review.notes || "")}</td>
      </tr>
    `;
  }).join("");
}

async function refreshCandidateReviews() {
  try {
    const response = await fetch(candidateReviewsUrl, { cache: "no-store" });
    const data = await response.json();
    renderCandidateReviews(data.reviews || []);
  } catch (error) {
    renderCandidateReviews([]);
  }
}

async function refreshResearchStatus() {
  try {
    const response = await fetch(researchStatusUrl, { cache: "no-store" });
    const data = await response.json();
    const progress = data.latest_progress || {};
    const total = Number(progress.total_count || 0);
    const next = Number(progress.next_offset || 0);
    const progressText = total > 0 ? ` ${Math.min(next, total)}/${total}` : "";
    setText(
      "researchStatus",
      `股票${data.stock_count || 0} 日线${data.daily_bars_count || 0} 候选${data.candidate_count || 0}${progressText}`,
    );
  } catch (error) {
    setText("researchStatus", "--");
  }
}

async function refreshResearchRunStatus() {
  try {
    const response = await fetch(researchRunStatusUrl, { cache: "no-store" });
    const data = await response.json();
    renderResearchRunStatus(data || {});
  } catch (error) {
    renderResearchRunStatus({});
  }
}

async function refreshScheduleStatus() {
  try {
    const response = await fetch(scheduleStatusUrl, { cache: "no-store" });
    const data = await response.json();
    renderScheduleStatus(data || {});
  } catch (error) {
    renderScheduleStatus({ status: "query_error", note: "定时状态暂不可用" });
  }
}

async function refreshPremarketReadiness() {
  try {
    const response = await fetch(premarketReadinessUrl, { cache: "no-store" });
    const data = await response.json();
    renderPremarketReadiness(data || {});
    if (data && data.manual_job) {
      renderPremarketJobStatus(data.manual_job);
    }
  } catch (error) {
    renderPremarketReadiness({
      overall_status: "missing",
      overall_label: "盘前状态暂不可用",
      message: "本地看板暂时无法读取盘前准备状态。",
      checks: [],
    });
  }
}

async function refreshPreopenControl() {
  try {
    const response = await fetch(preopenControlUrl, { cache: "no-store" });
    const data = await response.json();
    renderPreopenControl(data || {});
  } catch (error) {
    renderPreopenControl({
      overall_status: "missing",
      generated_at: "",
      summary: {
        mode: "not_ready",
        headline: "预开盘控制状态暂不可用。",
        manual_reference_available: false,
        official_account_plan_available: false,
        blocking_gaps: ["dashboard_preopen_control_unavailable"],
        preopen_commands: [],
      },
    });
  }
}

function renderPreopenControl(data) {
  const node = document.getElementById("preopenControl");
  if (!node) return;
  setText("preopenControlGenerated", fmtChinaTimestamp(data.generated_at));
  const summary = data.summary || {};
  const status = data.overall_status || "missing";
  const counts = summary.local_reference_counts || {};
  const files = summary.local_reference_files || {};
  const officialFiles = summary.official_files || {};
  const delivery = summary.today_open_delivery_status || {};
  const handoff = summary.opening_handoff || {};
  const holdingsAttempt = summary.latest_holdings_refresh_attempt || {};
  const holdingsRetry = summary.latest_holdings_retry_status || {};
  const fixedManifest = summary.fixed_reference_manifest || {};
  const gaps = Array.isArray(summary.blocking_gaps) ? summary.blocking_gaps : [];
  const commands = Array.isArray(summary.preopen_commands) ? summary.preopen_commands : [];
  const objectiveMatrix = Array.isArray(summary.objective_requirement_matrix)
    ? summary.objective_requirement_matrix
    : (Array.isArray(data.objective_requirement_matrix) ? data.objective_requirement_matrix : []);
  const fileRows = [
    ["持仓计划草稿", files.holding_plan_draft],
    ["盘前报告草稿", files.premarket_brief_draft],
    ["盘后复盘草稿", files.postmarket_draft],
    ["正式持仓计划", officialFiles.holding_plan],
  ].filter((item) => item[1]);
  if (files.premarket_decision_basis_addendum) {
    fileRows.splice(2, 0, ["\u76d8\u524d\u4f9d\u636e\u94fe\u8865\u5145", files.premarket_decision_basis_addendum]);
  }
  if (files.fixed_reference_manifest) {
    fileRows.splice(3, 0, ["Fixed manifest", files.fixed_reference_manifest]);
  }
  node.innerHTML = `
    <div class="goal-progress-summary ${escapeAttr(status)}">
      <div>
        <strong>${escapeHtml(summary.mode || data.overall_label || "预开盘控制")}</strong>
        <span>${escapeHtml(summary.headline || "")}</span>
      </div>
      <small>目标 ${escapeHtml(summary.preopen_deadline || data.target_premarket_date || "--")} · 本地参考 ${summary.manual_reference_available ? "可用" : "不可用"} · 正式计划 ${summary.official_account_plan_available ? "可用" : "不可用"}</small>
    </div>
    ${renderPreopenActionStrip(summary, objectiveMatrix)}
    ${renderPreopenHoldingsAttempt(holdingsAttempt)}
    ${renderPreopenHoldingsRetry(holdingsRetry)}
    ${renderPreopenDeliveryStatus(delivery)}
    ${renderPreopenOpeningHandoff(handoff)}
    <div class="goal-progress-grid">
      ${renderPreopenFact("持仓计划行", counts.holding_plan_rows)}
      ${renderPreopenFact("证据链", counts.decision_basis_chain_rows)}
      ${renderPreopenFact("互证矩阵", counts.pairwise_matrix_rows)}
      ${renderPreopenFact("盘后场景", counts.postmarket_scenario_targets)}
      ${renderPreopenFact("固定参考", fixedManifest.status || "--")}
      ${renderPreopenFact("行情证明", summary.quote_status || "--")}
      ${renderPreopenFact("盘后学习契约", summary.postmarket_official_learning_contract_status || "--")}
    </div>
    ${renderPreopenObjectiveMatrix(objectiveMatrix)}
    <div class="preopen-control-gaps">
      ${(gaps.length ? gaps : ["none"]).map((gap) => `
        <div class="preopen-control-gap">
          <strong>${escapeHtml(gap === "none" ? "无阻塞项" : "阻塞项")}</strong>
          ${escapeHtml(gap)}
        </div>
      `).join("")}
    </div>
    <div class="preopen-control-files">
      ${fileRows.map((item) => `
        <div class="preopen-control-file">
          <strong>${escapeHtml(item[0])}</strong>
          ${escapeHtml(item[1])}
        </div>
      `).join("")}
    </div>
    <div class="preopen-control-commands">
      ${commands.map((command) => `
        <div class="readiness-command-row">
          <code class="readiness-command">${escapeHtml(command)}</code>
          <button type="button" data-action="copy-readiness-command" data-command="${escapeAttr(command)}">复制</button>
        </div>
      `).join("")}
    </div>
  `;
}

function renderPreopenOpeningHandoff(handoff) {
  if (!handoff || !handoff.status) return "";
  const useNow = Array.isArray(handoff.use_now) ? handoff.use_now : [];
  const beforeOpen = Array.isArray(handoff.before_open_steps) ? handoff.before_open_steps : [];
  const duringSession = Array.isArray(handoff.during_session_rules) ? handoff.during_session_rules : [];
  const postClose = Array.isArray(handoff.post_close_steps) ? handoff.post_close_steps : [];
  const gates = Array.isArray(handoff.gates) ? handoff.gates : [];
  const historySample = handoff.historical_activity_sample || {};
  const historyActions = Array.isArray(historySample.next_actions) ? historySample.next_actions : [];
  const groups = [
    ["现在可用", useNow],
    ["开盘前动作", beforeOpen],
    ["盘中纪律", duringSession],
    ["盘后复盘", postClose],
  ].filter((entry) => entry[1].length);
  return `
    <div class="preopen-handoff ${escapeAttr(handoff.status || "warning")}">
      <div class="preopen-handoff-head">
        <div>
          <strong>开盘前交接卡</strong>
          <span>${escapeHtml(handoff.headline || "")}</span>
        </div>
        <small>${escapeHtml(handoff.deadline || "")}</small>
      </div>
      <div class="preopen-handoff-gates">
        ${gates.map((gate) => `
          <div class="preopen-handoff-gate ${escapeAttr(gate.status || "missing")}">
            <strong>${escapeHtml(gate.label || gate.key || "--")}</strong>
            <span>${escapeHtml(readinessStatusText(gate.status || "missing"))}</span>
            <small>${escapeHtml(gate.message || "")}</small>
          </div>
        `).join("")}
      </div>
      ${historySample.status ? `
        <div class="preopen-handoff-history ${escapeAttr(historySample.status || "warning")}">
          <div class="preopen-handoff-history-top">
            <strong>历史委托/成交样本池</strong>
            <span>${escapeHtml(readinessStatusText(historySample.status || "warning"))}</span>
          </div>
          <div class="preopen-handoff-history-stats">
            <span>归档天数 ${escapeHtml(historySample.distinct_archive_days || 0)}/${escapeHtml(historySample.required_distinct_archive_days || 20)}</span>
            <span>代码 ${escapeHtml(historySample.code_count || 0)}</span>
            <span>委托 ${escapeHtml(historySample.order_count || 0)}</span>
            <span>成交 ${escapeHtml(historySample.trade_count || 0)}</span>
          </div>
          <p>${escapeHtml(historySample.archive_policy_ready ? "历史样本池已达到行为校准窗口；目标日活动仍优先看同日快照或同日归档。" : "样本池还不足，只作为缺口和收盘后归档任务；不能证明没有操作，也不能替代真实成交记录。")}</p>
          ${historyActions.length ? `
            <ul>
              ${historyActions.slice(0, 3).map((item) => `<li>${escapeHtml(item)}</li>`).join("")}
            </ul>
          ` : ""}
        </div>
      ` : ""}
      <div class="preopen-handoff-grid">
        ${groups.map(([title, rows]) => `
          <article class="preopen-handoff-group">
            <strong>${escapeHtml(title)}</strong>
            <ul>
              ${rows.map((row) => `<li>${escapeHtml(row)}</li>`).join("")}
            </ul>
          </article>
        `).join("")}
      </div>
      <small>${escapeHtml(handoff.activity_inference_required ? "委托/成交直读未校准前，盘后活动结论必须标注“推断”。" : "只读活动证据可用于校准盘后结论。")} ${escapeHtml(handoff.broker_action ? "" : "本卡不产生任何券商动作。")}</small>
    </div>
  `;
}

function renderPreopenHoldingsAttempt(attempt) {
  if (!attempt || !attempt.status) return "";
  const status = String(attempt.status || "warning");
  const statusClass = status === "success" ? "ready" : (status === "failed" ? "missing" : "warning");
  const title = "\u53ea\u8bfb\u6301\u4ed3\u5237\u65b0";
  const blocked = attempt.blocks_official_account_plan
    ? "\u963b\u6b62\u6b63\u5f0f\u8d26\u6237\u8ba1\u5212"
    : "\u4e0d\u963b\u6b62\u6b63\u5f0f\u8d26\u6237\u8ba1\u5212";
  const policy = "\u53ea\u8bfb\u6301\u4ed3/\u8d44\u4ea7/\u53ef\u7528\u6570\u91cf\uff1b\u4e0d\u8bfb\u59d4\u6258\u6210\u4ea4\uff0c\u4e0d\u8c03\u7528 AI\uff0c\u4e0d\u4ea7\u751f\u4efb\u4f55\u4ea4\u6613\u52a8\u4f5c";
  return `
    <div class="preopen-holdings-attempt ${escapeAttr(statusClass)}">
      <div class="preopen-holdings-attempt-top">
        <strong>${title}</strong>
        <span>${escapeHtml(status)}</span>
      </div>
      <p>${escapeHtml(attempt.message || "--")}</p>
      <small>${escapeHtml(fmtChinaTimestamp(attempt.generated_at, "\u66f4\u65b0"))} · ${escapeHtml(blocked)}</small>
      <small>${escapeHtml(policy)}</small>
    </div>
  `;
}

function renderPreopenHoldingsRetry(retry) {
  if (!retry || !retry.status) return "";
  const status = String(retry.status || "warning");
  const statusClass = status === "success" ? "ready" : (status === "exhausted" || status === "failed" ? "missing" : "warning");
  const title = "\u53ea\u8bfb\u6301\u4ed3\u91cd\u8bd5";
  const attemptText = `${retry.attempts_count || 0}/${retry.max_attempts || 0}`;
  const safety = "\u53ea\u8bfb\u6301\u4ed3/\u8d44\u4ea7/\u53ef\u7528\u6570\u91cf\uff1b\u4e0d\u8bfb\u59d4\u6258\u6210\u4ea4\uff0c\u4e0d\u8c03\u7528 AI\uff0c\u4e0d\u6267\u884c\u6b63\u5f0f\u5237\u65b0";
  return `
    <div class="preopen-holdings-attempt ${escapeAttr(statusClass)}">
      <div class="preopen-holdings-attempt-top">
        <strong>${title}</strong>
        <span>${escapeHtml(status)}</span>
      </div>
      <p>${escapeHtml(retry.message || "--")}</p>
      <small>${escapeHtml(fmtChinaTimestamp(retry.generated_at, "\u66f4\u65b0"))} · ${escapeHtml("\u5c1d\u8bd5 " + attemptText)} · holdings ${escapeHtml(retry.holdings_cash_status || "--")}</small>
      <small>${escapeHtml(safety)}</small>
    </div>
  `;
}

function renderPreopenDeliveryStatus(delivery) {
  if (!delivery || !delivery.status) return "";
  const items = Array.isArray(delivery.items) ? delivery.items : [];
  const timeParts = [
    delivery.deadline ? `目标 ${delivery.deadline}` : "",
    delivery.deadline_status === "before_open" && Number.isFinite(Number(delivery.minutes_to_open)) ? `距开盘约 ${Math.max(0, Number(delivery.minutes_to_open))} 分钟` : "",
    delivery.deadline_status === "after_open" ? "已过开盘时间" : "",
  ].filter(Boolean);
  return `
    <div class="preopen-delivery-status ${escapeAttr(delivery.status || "warning")}">
      <div class="preopen-delivery-head">
        <div>
          <strong>今日开盘前可用性</strong>
          <span>${escapeHtml(delivery.headline || "")}</span>
        </div>
        <small>${escapeHtml(timeParts.join(" · ") || "北京时间")}</small>
      </div>
      <div class="preopen-delivery-grid">
        ${items.map((item) => `
          <article class="preopen-delivery-item ${escapeAttr(item.status || "missing")}">
            <div>
              <strong>${escapeHtml(item.label || item.key || "--")}</strong>
              <span>${escapeHtml(readinessStatusText(item.status || "missing"))}</span>
            </div>
            <p>${escapeHtml(item.message || "")}</p>
          </article>
        `).join("")}
      </div>
      <small>${escapeHtml(delivery.must_label_activity_as_inference ? "委托/成交直读未校准前，盘后只能写“推断”，不能写成真实成交记录。" : "只读活动证据已可用于校准。")}</small>
    </div>
  `;
}

function preopenRequirementByKey(items, key) {
  const rows = Array.isArray(items) ? items : [];
  return rows.find((item) => item && item.key === key) || {};
}

function renderPreopenActionStrip(summary, objectiveMatrix) {
  const officialReady = !!(summary || {}).official_account_plan_available;
  const holdings = preopenRequirementByKey(objectiveMatrix, "current_holdings_cash_sellable");
  const official = preopenRequirementByKey(objectiveMatrix, "preopen_ai_fixed_plan");
  const localReferenceReady = !!(summary || {}).manual_reference_available;
  const holdingsStatus = holdings.status || ((summary || {}).holdings_cash_status === "ready" ? "ready" : "missing");
  const officialStatus = official.status || (officialReady ? "ready" : "warning");
  const jobRunning = (latestPreopenOfficialJob || {}).status === "running";
  return `
    <div class="preopen-action-strip">
      <article class="preopen-action-card ${escapeAttr(localReferenceReady ? "ready" : "missing")}">
        <div class="preopen-action-top">
          <strong>本地 AI 参考</strong>
          <span>${escapeHtml(localReferenceReady ? "可用" : "缺失")}</span>
        </div>
        <p>${escapeHtml(localReferenceReady ? "可先用于人工复核，仍非正式账户计划。" : "需要先生成本地参考。")}</p>
      </article>
      <article class="preopen-action-card ${escapeAttr(holdingsStatus)}">
        <div class="preopen-action-top">
          <strong>持仓/现金/可用数量</strong>
          <span>${escapeHtml(readinessStatusText(holdingsStatus))}</span>
        </div>
        <p>${escapeHtml(holdings.next_action || "刷新同日只读持仓快照。")}</p>
        <button type="button" data-action="preopen-refresh-holdings" data-preopen-official-button="true" ${jobRunning ? "disabled" : ""}>只读刷新持仓</button>
      </article>
      <article class="preopen-action-card ${escapeAttr(officialReady ? "ready" : officialStatus)}">
        <div class="preopen-action-top">
          <strong>正式持仓计划/盘前报告</strong>
          <span>${escapeHtml(officialReady ? "可用" : readinessStatusText(officialStatus))}</span>
        </div>
        <p>${escapeHtml(officialReady ? "正式账户计划已可用。" : (official.next_action || "持仓质量通过后刷新正式 AI 产物。"))}</p>
        <button type="button" class="primary" data-action="preopen-refresh-official" data-preopen-official-button="true" ${jobRunning ? "disabled" : ""}>刷新正式计划</button>
      </article>
    </div>
  `;
}

function renderPreopenObjectiveMatrix(items) {
  const rows = Array.isArray(items) ? items : [];
  if (!rows.length) return "";
  return `
    <div class="preopen-objective-matrix">
      <div class="preopen-objective-head">
        <strong>完整目标矩阵</strong>
        <small>区分“卡住正式盘前账户计划”和“卡住长期闭环”。</small>
      </div>
      <div class="preopen-objective-grid">
        ${rows.map((item) => {
          const status = item.status || "missing";
          const blockers = [
            item.blocks_preopen_official ? "卡正式盘前" : "",
            item.blocks_full_goal ? "卡完整目标" : "",
          ].filter(Boolean);
          return `
            <article class="preopen-objective-card ${escapeAttr(status)}">
              <div class="preopen-objective-card-top">
                <strong>${escapeHtml(item.requirement || item.key || "--")}</strong>
                <span>${escapeHtml(readinessStatusText(status))}</span>
              </div>
              <p>${escapeHtml(item.evidence || "--")}</p>
              <small>${escapeHtml(blockers.join(" / ") || "不阻塞")}</small>
              <em>${escapeHtml(item.next_action || "")}</em>
            </article>
          `;
        }).join("")}
      </div>
    </div>
  `;
}

function renderPreopenFact(label, value) {
  return `
    <article class="goal-progress-card ready">
      <div class="goal-progress-top">
        <strong>${escapeHtml(label)}</strong>
        <span>${escapeHtml(String(value == null ? "--" : value))}</span>
      </div>
      <p>预开盘控制摘要</p>
    </article>
  `;
}

async function refreshPreopenOfficialJobStatus() {
  try {
    const response = await fetch(preopenOfficialJobUrl, { cache: "no-store" });
    const data = await response.json();
    renderPreopenOfficialJobStatus(data || {});
    return data || {};
  } catch (error) {
    renderPreopenOfficialJobStatus({
      status: "failed",
      label: "状态不可用",
      message: "暂时无法读取预开盘正式刷新状态。",
    });
    return {};
  }
}

function renderPreopenOfficialJobStatus(job) {
  latestPreopenOfficialJob = job || {};
  const node = document.getElementById("preopenOfficialJobStatus");
  if (!node) return;
  const status = latestPreopenOfficialJob.status || "idle";
  const label = latestPreopenOfficialJob.label || (status === "idle" ? "未手动运行" : status);
  const message = latestPreopenOfficialJob.message || "";
  const started = latestPreopenOfficialJob.started_at ? ` · 开始 ${fmtTime(latestPreopenOfficialJob.started_at)}` : "";
  const finished = latestPreopenOfficialJob.finished_at ? ` · 结束 ${fmtTime(latestPreopenOfficialJob.finished_at)}` : "";
  const mode = latestPreopenOfficialJob.official_refresh ? " · 正式计划" : (latestPreopenOfficialJob.refresh_holdings ? " · 只读持仓" : "");
  const log = latestPreopenOfficialJob.log && latestPreopenOfficialJob.log.name ? ` · 日志 ${latestPreopenOfficialJob.log.name}` : "";
  node.className = `job-status ${escapeAttr(status)}`;
  node.innerHTML = `<strong>正式刷新：${escapeHtml(label)}</strong><span>${escapeHtml(message)}${escapeHtml(mode)}${escapeHtml(started)}${escapeHtml(finished)}${escapeHtml(log)}</span>`;
  setPreopenOfficialJobButtonsDisabled(status === "running");
}

function setPreopenOfficialJobButtonsDisabled(disabled) {
  const holdingsButton = document.getElementById("refreshPreopenHoldingsBtn");
  const officialButton = document.getElementById("runPreopenOfficialRefreshBtn");
  if (holdingsButton) holdingsButton.disabled = !!disabled;
  if (officialButton) officialButton.disabled = !!disabled;
  document.querySelectorAll("[data-preopen-official-button]").forEach((button) => {
    button.disabled = !!disabled;
  });
}

async function startPreopenOfficialRefresh(officialRefresh, button) {
  const actionText = officialRefresh ? "刷新正式计划" : "只读刷新持仓";
  const confirmText = officialRefresh
    ? "这会先只读读取本地 QMT 持仓、现金和可用数量，并刷新预开盘控制报告；只有持仓质量通过时，才会调用受控 OpenAI 压缩证据包刷新正式持仓计划和盘前简报。不会读取密码、不会下单、不会撤单。继续？"
    : "这会只读读取本地 QMT 持仓、现金和可用数量，并刷新预开盘控制报告；不会调用 AI，不会读取密码、不会下单、不会撤单。继续？";
  if (!window.confirm(confirmText)) return;

  const originalText = button ? button.textContent : "";
  if (button) button.textContent = "启动中";
  setPreopenOfficialJobButtonsDisabled(true);
  try {
    const response = await fetch(preopenOfficialJobUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        confirm: true,
        refresh_holdings: true,
        confirm_read_account: true,
        official_refresh: !!officialRefresh,
        confirm_official_refresh: !!officialRefresh,
      }),
    });
    const data = await response.json();
    if (!response.ok || data.ok === false) {
      throw new Error(data.error || `${actionText}失败`);
    }
    renderPreopenOfficialJobStatus((data || {}).job || {});
    schedulePreopenOfficialJobPolling();
    await refreshPreopenControl();
    await refreshHoldingsStatus();
  } catch (error) {
    renderPreopenOfficialJobStatus({
      status: "failed",
      label: "启动失败",
      message: error.message || String(error),
    });
  } finally {
    if (button) button.textContent = originalText || (officialRefresh ? "刷新正式计划" : "只读刷新持仓");
    if ((latestPreopenOfficialJob || {}).status !== "running") {
      setPreopenOfficialJobButtonsDisabled(false);
    }
  }
}

function schedulePreopenOfficialJobPolling() {
  if (preopenOfficialJobPollTimer) return;
  preopenOfficialJobPollTimer = window.setInterval(async () => {
    const job = await refreshPreopenOfficialJobStatus();
    if ((job || {}).status !== "running") {
      window.clearInterval(preopenOfficialJobPollTimer);
      preopenOfficialJobPollTimer = null;
      await refreshHoldingsStatus();
      await refreshPortfolioRecommendations();
      await refreshDailyPlan();
      await refreshPremarketReadiness();
      await refreshPreopenControl();
      await refreshPremarketBrief();
      await refreshGoalProgress();
      await refreshDecisionChainAudit();
      await refreshTodayActions();
    }
  }, 5000);
}

async function refreshPremarketJobStatus() {
  try {
    const response = await fetch(premarketJobUrl, { cache: "no-store" });
    const data = await response.json();
    renderPremarketJobStatus(data || {});
    return data || {};
  } catch (error) {
    renderPremarketJobStatus({
      status: "failed",
      label: "状态不可用",
      message: "暂时无法读取本地盘前刷新状态。",
    });
    return {};
  }
}

function renderPremarketJobStatus(job) {
  latestPremarketJob = job || {};
  const node = document.getElementById("premarketJobStatus");
  if (!node) return;
  const status = latestPremarketJob.status || "idle";
  const label = latestPremarketJob.label || (status === "idle" ? "未手动运行" : status);
  const message = latestPremarketJob.message || "";
  const started = latestPremarketJob.started_at ? ` · 开始 ${fmtTime(latestPremarketJob.started_at)}` : "";
  const finished = latestPremarketJob.finished_at ? ` · 结束 ${fmtTime(latestPremarketJob.finished_at)}` : "";
  const dryRun = latestPremarketJob.dry_run ? " · 试运行" : "";
  const log = latestPremarketJob.log && latestPremarketJob.log.name ? ` · 日志 ${latestPremarketJob.log.name}` : "";
  node.className = `job-status ${escapeAttr(status)}`;
  node.innerHTML = `<strong>盘前刷新：${escapeHtml(label)}</strong><span>${escapeHtml(message)}${escapeHtml(dryRun)}${escapeHtml(started)}${escapeHtml(finished)}${escapeHtml(log)}</span>`;
  setPremarketJobButtonsDisabled(status === "running");
}

function setPremarketJobButtonsDisabled(disabled) {
  const dryRunButton = document.getElementById("dryRunPremarketJobBtn");
  const runButton = document.getElementById("runPremarketJobBtn");
  if (dryRunButton) dryRunButton.disabled = !!disabled;
  if (runButton) runButton.disabled = !!disabled;
}

async function startPremarketJob(dryRun, button) {
  const actionText = dryRun ? "试运行盘前刷新" : "运行盘前刷新";
  const confirmText = dryRun
    ? "这会在本机预览只读盘前流水线，不刷新数据、不交易。正式流程会要求 AI 复核盘前简报和冻结持仓计划。继续？"
    : "这会在本机运行只读盘前流水线，刷新研究数据、候选清单、外部线索、盘前简报，并要求 AI 复核盘前简报和冻结持仓计划；AI 只有在环境变量开启并提供密钥时才会外呼，不会查询账户密码、不会交易。继续？";
  if (!window.confirm(confirmText)) return;
  if (!dryRun) {
    const activityConfirmText = "本次正式盘前刷新会同时读取本地 QMT 只读委托/成交状态，生成本地证据快照并归档；不会读取密码、不会下单、不会撤单。继续？";
    if (!window.confirm(activityConfirmText)) return;
  }

  const originalText = button ? button.textContent : "";
  if (button) button.textContent = "启动中";
  setPremarketJobButtonsDisabled(true);
  try {
    const response = await fetch(premarketJobUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        confirm: true,
        dry_run: !!dryRun,
        collect_external_news: true,
        collect_activity: true,
        confirm_read_account: true,
        archive_activity: true,
        require_ai_premarket_brief: true,
        require_ai_holding_plan: true,
      }),
    });
    const data = await response.json();
    if (!response.ok || data.ok === false) {
      throw new Error(data.error || `${actionText}失败`);
    }
    renderPremarketJobStatus((data || {}).job || {});
    schedulePremarketJobPolling();
    await refreshPremarketReadiness();
    await refreshScheduleStatus();
  } catch (error) {
    renderPremarketJobStatus({
      status: "failed",
      label: "启动失败",
      message: error.message || String(error),
    });
  } finally {
    if (button) button.textContent = originalText || (dryRun ? "试运行" : "运行刷新");
    if ((latestPremarketJob || {}).status !== "running") {
      setPremarketJobButtonsDisabled(false);
    }
  }
}

function schedulePremarketJobPolling() {
  if (premarketJobPollTimer) return;
  premarketJobPollTimer = window.setInterval(async () => {
    const job = await refreshPremarketJobStatus();
    if ((job || {}).status !== "running") {
      window.clearInterval(premarketJobPollTimer);
      premarketJobPollTimer = null;
      await refreshResearchStatus();
      await refreshResearchRunStatus();
      await refreshCandidates();
      await refreshPremarketBrief();
      await refreshExternalNotesStatus();
      await refreshPremarketReadiness();
      await refreshPreopenControl();
      await refreshTodayActions();
      await refreshPortfolioRecommendations();
    }
  }, 5000);
}

async function refreshResearchExpandJobStatus() {
  try {
    const response = await fetch(researchExpandJobUrl, { cache: "no-store" });
    const data = await response.json();
    renderResearchExpandJobStatus(data || {});
    return data || {};
  } catch (error) {
    renderResearchExpandJobStatus({
      status: "failed",
      label: "状态不可用",
      message: "暂时无法读取本地历史扩展状态。",
    });
    return {};
  }
}

function renderResearchExpandJobStatus(job) {
  latestResearchExpandJob = job || {};
  const node = document.getElementById("researchExpandJobStatus");
  if (!node) return;
  const status = latestResearchExpandJob.status || "idle";
  const label = latestResearchExpandJob.label || (status === "idle" ? "未手动运行" : status);
  const message = latestResearchExpandJob.message || "";
  const started = latestResearchExpandJob.started_at ? ` · 开始 ${fmtTime(latestResearchExpandJob.started_at)}` : "";
  const finished = latestResearchExpandJob.finished_at ? ` · 结束 ${fmtTime(latestResearchExpandJob.finished_at)}` : "";
  const dryRun = latestResearchExpandJob.dry_run ? " · 试运行" : "";
  const log = latestResearchExpandJob.log && latestResearchExpandJob.log.name ? ` · 日志 ${latestResearchExpandJob.log.name}` : "";
  node.className = `job-status ${escapeAttr(status)}`;
  node.innerHTML = `<strong>历史扩展：${escapeHtml(label)}</strong><span>${escapeHtml(message)}${escapeHtml(dryRun)}${escapeHtml(started)}${escapeHtml(finished)}${escapeHtml(log)}</span>`;
  setResearchExpandJobButtonsDisabled(status === "running");
}

function setResearchExpandJobButtonsDisabled(disabled) {
  const dryRunButton = document.getElementById("dryRunResearchExpandJobBtn");
  const runButton = document.getElementById("runResearchExpandJobBtn");
  if (dryRunButton) dryRunButton.disabled = !!disabled;
  if (runButton) runButton.disabled = !!disabled;
}

async function startResearchExpandJob(dryRun, button) {
  const actionText = dryRun ? "试运行历史扩展" : "扩展长期历史";
  const confirmText = dryRun
    ? "这只会预览长期历史扩展命令，不读取 QMT 行情，也不写本地研究库。继续？"
    : "这会在本机读取 QMT 历史行情并扩展本地研究库，可能运行很久；不会查询账户、不会调用 AI、不会交易。继续？";
  if (!window.confirm(confirmText)) return;

  const originalText = button ? button.textContent : "";
  if (button) button.textContent = "启动中";
  setResearchExpandJobButtonsDisabled(true);
  try {
    const response = await fetch(researchExpandJobUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        confirm: true,
        dry_run: !!dryRun,
      }),
    });
    const data = await response.json();
    if (!response.ok || data.ok === false) {
      throw new Error(data.error || `${actionText}失败`);
    }
    renderResearchExpandJobStatus((data || {}).job || {});
    scheduleResearchExpandJobPolling();
    await refreshResearchRunStatus();
    await refreshGoalProgress();
    await refreshTodayActions();
  } catch (error) {
    renderResearchExpandJobStatus({
      status: "failed",
      label: "启动失败",
      message: error.message || String(error),
    });
  } finally {
    if (button) button.textContent = originalText || (dryRun ? "试运行扩展" : "扩展历史");
    if ((latestResearchExpandJob || {}).status !== "running") {
      setResearchExpandJobButtonsDisabled(false);
    }
  }
}

function scheduleResearchExpandJobPolling() {
  if (researchExpandJobPollTimer) return;
  researchExpandJobPollTimer = window.setInterval(async () => {
    const job = await refreshResearchExpandJobStatus();
    if ((job || {}).status !== "running") {
      window.clearInterval(researchExpandJobPollTimer);
      researchExpandJobPollTimer = null;
      await refreshResearchStatus();
      await refreshResearchRunStatus();
      await refreshCandidates();
      await refreshGoalProgress();
      await refreshTodayActions();
      await refreshPortfolioRecommendations();
    }
  }, 8000);
}

function renderPremarketReadiness(data) {
  const node = document.getElementById("premarketReadiness");
  if (!node) return;
  setText(
    "premarketReadinessGenerated",
    fmtChinaTimestamp(data.generated_at)
  );

  const status = data.overall_status || "missing";
  const checks = data.checks || [];
  node.innerHTML = `
    <div class="readiness-summary ${escapeAttr(status)}">
      <div>
        <strong>${escapeHtml(data.overall_label || "盘前状态未知")}</strong>
        <span>${escapeHtml(data.message || "")}</span>
      </div>
      <small>${escapeHtml(data.time_zone_label || "中国大陆时间/北京时间")}</small>
    </div>
    <div class="readiness-checks">
      ${checks.map((check) => renderReadinessCheck(check)).join("") || `<div class="empty-block">暂无盘前检查项</div>`}
    </div>
  `;
}

function renderReadinessCheck(check) {
  const status = check.status || "missing";
  const critical = check.critical ? "核心" : "辅助";
  return `
    <article class="readiness-check ${escapeAttr(status)}">
      <div class="readiness-check-top">
        <strong>${escapeHtml(check.label || "--")}</strong>
        <span>${escapeHtml(check.status_label || readinessStatusText(status))}</span>
      </div>
      <p>${escapeHtml(check.detail || "")}</p>
      <small>${escapeHtml(critical)} · 更新时间 ${escapeHtml(fmtTimeWithChinaLabel(check.updated_at))}</small>
      ${check.action ? `<em>${escapeHtml(check.action)}</em>` : ""}
      ${check.command ? `
        <div class="readiness-command-row">
          <code class="readiness-command">${escapeHtml(check.command)}</code>
          <button type="button" data-action="copy-readiness-command" data-command="${escapeAttr(check.command)}">复制</button>
        </div>
      ` : ""}
    </article>
  `;
}

async function refreshGoalProgress() {
  try {
    const response = await fetch(goalProgressUrl, { cache: "no-store" });
    const data = await response.json();
    renderGoalProgress(data || {});
  } catch (error) {
    renderGoalProgress({
      overall_status: "missing",
      overall_label: "目标进度暂不可用",
      message: "本地看板暂时无法汇总目标状态。",
      items: [],
    });
  }
}

async function refreshGoalCompletionSummary() {
  try {
    const response = await fetch(goalCompletionSummaryUrl, { cache: "no-store" });
    const data = await response.json();
    renderGoalCompletionSummary(data || {});
  } catch (error) {
    renderGoalCompletionSummary({
      overall_status: "missing",
      overall_label: "总目标摘要暂不可用",
      status_counts: {},
      open_checks: [],
      disclaimer: "本地看板暂时无法汇总总目标完成度摘要。",
    });
  }
}

function renderGoalCompletionSummary(data) {
  const node = document.getElementById("goalCompletionSummary");
  if (!node) return;
  const status = data.overall_status || "missing";
  const counts = data.status_counts || {};
  const openChecks = Array.isArray(data.open_checks) ? data.open_checks : [];
  const openHtml = openChecks.length
    ? openChecks.map(renderGoalCompletionOpenItem).join("")
    : `<div class="goal-completion-open ready"><strong>暂无开放缺口</strong><span>当前只读证据覆盖所有总目标检查。</span></div>`;
  const operatorSummary = data.operator_summary || "";
  const completionScopeNote = data.completion_scope_note || "";
  const usableClass = data.base_loop_usable ? "usable" : "not-usable";
  const openTypeText = `外部/时间 ${intText(data.open_external_or_timing_count || 0)} · 本地待处理 ${intText(data.open_code_completable_count || 0)}`;
  node.innerHTML = `
    <div class="goal-completion-head ${escapeAttr(status)}">
      <div>
        <strong>${escapeHtml(data.overall_label || "总目标摘要")}</strong>
        <span>ready ${intText(counts.ready || data.ready_count || 0)} · warning ${intText(counts.warning || 0)} · missing ${intText(counts.missing || 0)} · 开放 ${intText(data.open_count || openChecks.length)} · ${escapeHtml(openTypeText)}</span>
        ${operatorSummary ? `<span class="goal-completion-operator ${escapeAttr(usableClass)}">${escapeHtml(operatorSummary)}</span>` : ""}
        ${completionScopeNote ? `<small>${escapeHtml(completionScopeNote)}</small>` : ""}
      </div>
      <small>${escapeHtml(fmtChinaTimestamp(data.generated_at) || data.time_zone_label || "")}</small>
    </div>
    <div class="goal-completion-open-list">
      ${openHtml}
    </div>
    ${data.dashboard_note ? `<div class="goal-progress-note">${escapeHtml(data.dashboard_note)}</div>` : ""}
  `;
}

function renderGoalCompletionOpenItem(item) {
  const status = item.status || "warning";
  const evidence = Array.isArray(item.evidence) ? item.evidence.slice(0, 2) : [];
  const blockerLabel = item.blocker_label || item.status_label || "";
  const owner = item.blocker_owner || "";
  const reason = item.blocking_reason || item.next_action || item.detail || "";
  const codeText = item.can_code_complete_now === false
    ? "继续写代码不能直接补齐"
    : "可由本地复核/代码继续处理";
  return `
    <article class="goal-completion-open ${escapeAttr(status)}">
      <strong>
        ${escapeHtml(item.label || item.key || "--")}
        ${blockerLabel ? `<em>${escapeHtml(blockerLabel)}</em>` : ""}
      </strong>
      <span>${escapeHtml(reason)}</span>
      ${owner ? `<small>归因: ${escapeHtml(owner)} · ${escapeHtml(codeText)}</small>` : ""}
      ${evidence.length ? `<small>${escapeHtml(evidence.join(" · "))}</small>` : ""}
    </article>
  `;
}

function renderGoalProgress(data) {
  const node = document.getElementById("goalProgress");
  if (!node) return;
  setText("goalProgressGenerated", fmtChinaTimestamp(data.generated_at));
  const status = data.overall_status || "missing";
  const items = data.items || [];
  node.innerHTML = `
    <div class="goal-progress-summary ${escapeAttr(status)}">
      <div>
        <strong>${escapeHtml(data.overall_label || "目标进度")}</strong>
        <span>${escapeHtml(data.message || "")}</span>
      </div>
      <small>就绪 ${intText(data.ready_count)} · 需补 ${intText(data.warning_count)} · 缺资料 ${intText(data.missing_count)} · ${escapeHtml(data.time_zone_label || "中国大陆时间/北京时间")}</small>
    </div>
    <div class="goal-progress-grid">
      ${items.map((item) => renderGoalProgressItem(item)).join("") || `<div class="empty-block">暂无目标进度</div>`}
    </div>
    ${data.disclaimer ? `<div class="goal-progress-note">${escapeHtml(data.disclaimer)}</div>` : ""}
  `;
}

function renderGoalProgressItem(item) {
  const status = item.status || "missing";
  const facts = item.facts || [];
  return `
    <article class="goal-progress-card ${escapeAttr(status)}">
      <div class="goal-progress-top">
        <strong>${escapeHtml(item.title || "--")}</strong>
        <span>${escapeHtml(item.status_label || readinessStatusText(status))}</span>
      </div>
      <p>${escapeHtml(item.detail || "")}</p>
      ${facts.length ? `
        <div class="goal-progress-facts">
          ${facts.map((fact) => renderGoalProgressFact(fact)).join("")}
        </div>
      ` : ""}
      <button type="button" data-action="scroll-target" data-target-id="${escapeAttr(item.target_id || "")}">
        ${escapeHtml(item.button_label || "去处理")}
      </button>
    </article>
  `;
}

function renderGoalProgressFact(fact) {
  return `
    <div>
      <small>${escapeHtml(fact.label || "--")}</small>
      <strong>${escapeHtml(fact.value || "--")}</strong>
    </div>
  `;
}

async function refreshDecisionChainAudit() {
  try {
    const response = await fetch(decisionChainAuditUrl, { cache: "no-store" });
    const data = await response.json();
    renderDecisionChainAudit(data || {});
  } catch (error) {
    renderDecisionChainAudit({
      overall_status: "missing",
      overall_label: "决策链暂不可用",
      checks: [],
      disclaimer: "本地看板暂时无法汇总决策链审计。",
    });
  }
}

function renderDecisionChainAudit(data) {
  const node = document.getElementById("decisionChainAudit");
  if (!node) return;
  setText("decisionChainAuditGenerated", fmtChinaTimestamp(data.generated_at));
  const status = data.overall_status || "missing";
  const counts = data.status_counts || {};
  const checks = data.checks || [];
  node.innerHTML = `
    <div class="goal-progress-summary ${escapeAttr(status)}">
      <div>
        <strong>${escapeHtml(data.overall_label || "决策链审计")}</strong>
        <span>${escapeHtml(decisionChainAuditMessage(data))}</span>
      </div>
      <small>就绪 ${intText(counts.ready)} · 需复核 ${intText(counts.warning)} · 缺口 ${intText(counts.missing)} · ${escapeHtml(data.time_zone_label || "中国大陆时间/北京时间")}</small>
    </div>
    <div class="goal-progress-grid">
      ${checks.map((item) => renderDecisionChainCheck(item)).join("") || `<div class="empty-block">暂无决策链审计</div>`}
    </div>
    ${data.disclaimer ? `<div class="goal-progress-note">${escapeHtml(data.disclaimer)}</div>` : ""}
  `;
}

function decisionChainAuditMessage(data) {
  if (data.overall_status === "ready") {
    return "推荐边界、依据、AI 门槛和学习链路当前均已覆盖。";
  }
  if (data.overall_status === "warning") {
    return "基础链路可用，但仍有互证或证据来源需要 AI/人工复核。";
  }
  return "仍有硬缺口，不能把实时持仓计划当作正式盘前人工参考。";
}

function renderDecisionChainCheck(item) {
  const status = item.status || "missing";
  const details = Array.isArray(item.details) ? item.details.slice(0, 4) : [];
  return `
    <article class="goal-progress-card ${escapeAttr(status)}">
      <div class="goal-progress-top">
        <strong>${escapeHtml(item.label || item.key || "--")}</strong>
        <span>${escapeHtml(item.status_label || readinessStatusText(status))}</span>
      </div>
      <p>${escapeHtml(item.summary || "")}</p>
      ${details.length ? `
        <div class="goal-progress-facts">
          ${details.map((detail, index) => renderDecisionChainDetail(detail, index)).join("")}
        </div>
      ` : ""}
      ${item.next_action ? `<p class="goal-progress-note">${escapeHtml(item.next_action)}</p>` : ""}
    </article>
  `;
}

function renderDecisionChainDetail(detail, index) {
  const text = String(detail || "");
  const parts = text.split("=");
  const label = parts.length > 1 ? parts.shift() : `依据 ${index + 1}`;
  const value = parts.length > 0 ? parts.join("=") : text;
  return `
    <div>
      <small>${escapeHtml(label || "--")}</small>
      <strong>${escapeHtml(value || "--")}</strong>
    </div>
  `;
}

async function refreshTodayActions() {
  try {
    const response = await fetch(todayActionsUrl, { cache: "no-store" });
    const data = await response.json();
    renderTodayActions(data || {});
  } catch (error) {
    renderTodayActions({
      overall_status: "missing",
      overall_label: "今日待办暂不可用",
      message: "本地看板暂时无法生成今日待办。",
      actions: [],
    });
  }
}

function renderTodayActions(data) {
  const node = document.getElementById("todayActions");
  if (!node) return;
  setText(
    "todayActionsGenerated",
    fmtChinaTimestamp(data.generated_at)
  );

  const status = data.overall_status || "missing";
  const actions = data.actions || [];
  node.innerHTML = `
    <div class="today-actions-summary ${escapeAttr(status)}">
      <div>
        <strong>${escapeHtml(data.overall_label || "今日待办")}</strong>
        <span>${escapeHtml(data.message || "")}</span>
      </div>
      <small>${escapeHtml(data.time_zone_label || "中国大陆时间/北京时间")}</small>
    </div>
    <div class="today-actions-grid">
      ${actions.map((item) => renderTodayAction(item)).join("") || `<div class="empty-block">暂无今日待办</div>`}
    </div>
    ${data.disclaimer ? `<div class="today-actions-note">${escapeHtml(data.disclaimer)}</div>` : ""}
  `;
}

function renderTodayAction(item) {
  const status = item.status || "missing";
  const facts = item.facts || [];
  return `
    <article class="today-action-card ${escapeAttr(status)}">
      <div class="today-action-top">
        <strong>${escapeHtml(item.title || "--")}</strong>
        <span>${escapeHtml(item.status_label || readinessStatusText(status))}</span>
      </div>
      <p>${escapeHtml(item.detail || "")}</p>
      ${facts.length ? `
        <div class="today-action-facts">
          ${facts.map((fact) => renderTodayActionFact(fact)).join("")}
        </div>
      ` : ""}
      <button type="button" data-action="scroll-target" data-target-id="${escapeAttr(item.target_id || "")}">
        ${escapeHtml(item.button_label || "去处理")}
      </button>
    </article>
  `;
}

function renderTodayActionFact(fact) {
  return `
    <div>
      <small>${escapeHtml(fact.label || "--")}</small>
      <strong>${escapeHtml(fact.value || "--")}</strong>
    </div>
  `;
}

function scrollToTarget(target) {
  const targetId = target.dataset.targetId || "";
  if (!targetId) return;
  const node = document.getElementById(targetId);
  if (!node) return;
  const panel = node.closest(".panel") || node;
  const view = dashboardViewForElement(panel);
  if (view && currentDashboardView !== view && currentDashboardView !== "all") {
    applyDashboardView(view);
  }
  panel.scrollIntoView({ behavior: "smooth", block: "start" });
  panel.classList.add("focus-pulse");
  window.setTimeout(() => panel.classList.remove("focus-pulse"), 1200);
}

async function copyAnalysisContext(target) {
  const originalText = target.textContent || "复制分析包";
  target.disabled = true;
  target.textContent = "生成中...";
  try {
    const response = await fetch(analysisContextUrl, { cache: "no-store" });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || "分析包生成失败");
    }
    await copyTextToClipboard(formatAnalysisContextCopy(data || {}));
    target.textContent = "已复制";
  } catch (error) {
    target.textContent = "复制失败";
  }
  window.setTimeout(() => {
    target.textContent = originalText;
    target.disabled = false;
  }, 1400);
}

function formatAnalysisContextCopy(data) {
  const runtime = data.runtime || {};
  const holdings = data.holdings || {};
  const holdingsAsset = holdings.asset || {};
  const portfolio = data.portfolio || {};
  const portfolioSummary = portfolio.summary || {};
  const dailyPlan = data.daily_plan || {};
  const dailySummary = dailyPlan.summary || {};
  const dailyActivityConnectionText = activityConnectionProbeText(dailySummary);
  const candidates = data.candidates || {};
  const candidateMeta = candidates.metadata || {};
  const premarket = data.premarket || {};
  const readiness = premarket.readiness || {};
  const brief = premarket.brief || {};
  const external = premarket.external_notes || {};
  const tradingMemory = data.trading_memory || {};
  const memorySummary = tradingMemory.summary || {};
  const latestMemorySnapshot = tradingMemory.latest_snapshot || {};
  const lines = [
    "AShare Copilot 本地分析上下文包",
    `生成时间: ${fmtTime(data.generated_at)}（中国大陆时间/北京时间）`,
    `运行: ${runtime.mode || "--"} / ${runtime.status || "--"} / ${runtime.status_message || "--"} / tick ${intText(runtime.tick_count)} / 报价 ${intText(runtime.quoted_count)}/${intText(runtime.stock_count)} / 来源 ${sourceCountsText(runtime.source_counts)}`,
    `持仓: ${holdingsStatusText(holdings.status)} / ${holdings.freshness_label || "--"} / ${holdings.diagnostic_label || "--"} / 持仓 ${intText(holdings.position_count)} / 观察池匹配 ${intText(holdings.watchlist_match_count)} / 未匹配 ${intText(holdings.unmatched_count)} / 市值 ${fmtNumber(holdingsAsset.market_value, 0)} / 现金 ${fmtNumber(holdingsAsset.cash, 0)} / 总资产 ${fmtNumber(holdingsAsset.total_asset, 0)}`,
    `组合: 高 ${intText(portfolioSummary.high)} / 中 ${intText(portfolioSummary.medium)} / 超上限 ${intText(portfolioSummary.over_cap_count)} / 接近上限 ${intText(portfolioSummary.near_cap_count)} / 待选候选 ${intText(portfolioSummary.pending_candidates)} / 仓位 ${pctText(portfolioSummary.invested_pct)} / 现金 ${pctText(portfolioSummary.cash_pct)}`,
    `精选持仓计划: 推荐持仓 ${intText(dailySummary.core_included_count || dailySummary.recommended_holding_count || 0)}/${intText(dailySummary.core_target || 8)} / 总复核上限${intText(dailySummary.max_items || 15)} / 当前复核 ${intText(dailySummary.included_count)} / 持仓复核 ${intText(dailySummary.holding_review_included_count || 0)}/${intText(dailySummary.holding_review_candidate_count || dailySummary.holding_count || 0)} / 来源样本 ${intText(dailySummary.source_total)} / 自动剔除 ${intText(dailySummary.overflow_count)}；扫描建议 买/上行卖出/下行风控 ${intText(dailySummary.suggested_buy)}/${intText(dailySummary.suggested_sell)}/${intText(dailySummary.suggested_risk)}；可卖锁定 ${intText(dailySummary.sellable_position_mismatch_count || 0)} 行；边界 ${dailyPlan.boundary_note || "推荐持仓不等于观察池或总复核清单"}；超出8-10只后先停止新增，按扩展/证据弱/超配/破风控线减回核心`,
    `候选: run ${candidateMeta.run_id || "--"} / ${candidateMeta.freshness_label || "--"} / 未跟踪 ${intText(candidateMeta.pending_count)} / 已跟踪 ${intText(candidateMeta.accepted_count)} / 已隐藏 ${intText(candidateMeta.rejected_count)}`,
    `盘前: ${readiness.overall_label || "--"} / 简报 ${brief.freshness_label || "--"} / 外部线索 ${external.available ? `${intText(external.total_count)} 条` : "不可用"} / ${sectionCountsText(external.sections)}`,
    `委托/成交证据: ${dailySummary.activity_evidence_label || "--"} / ${dailySummary.activity_evidence_message || "--"} / ${dailyActivityConnectionText || "连接预检 --"}`,
    `决策记忆: ${tradingMemory.label || "--"} / 建议 ${intText(memorySummary.advice_count)} / 组合快照 ${intText(memorySummary.snapshot_count)} / 待复盘 ${intText(memorySummary.due_review_count)} / 最新快照 ${latestMemorySnapshot.trading_date || "--"}`,
    `说明: ${data.disclaimer || "本上下文包只用于本地复核，不是交易指令。"}`,
  ];

  appendTemporaryHoldingsPreviewContext(lines);

  lines.push("");
  lines.push("观察池行情:");

  const watchlist = data.watchlist || [];
  if (!watchlist.length) {
    lines.push("暂无观察池股票。");
  } else {
    watchlist.forEach((item, index) => {
      lines.push(`${index + 1}. ${displayCodeName(item)} | 价 ${fmtNumber(item.latest_price)} | 涨跌 ${changeText(item.day_change_pct)} | 来源 ${sourceLabel(item.source)} | 成本 ${fmtNumber(item.cost_price, 2)} | 下行风控 ${fmtNumber(item.stop_loss, 2)} | 目标 ${fmtNumber(item.target_price, 2)} | 买入提醒 ${fmtNumber(item.planned_buy_price, 2)} | 上行卖出提醒 ${fmtNumber(item.planned_sell_price, 2)} | 持仓 ${sharesText(item.position)} | 更新时间 ${fmtTimeWithChinaLabel(item.updated_at)} | ${item.notes || ""}`);
    });
  }

  lines.push("");
  lines.push("今日推荐持仓明细:");
  const dailyRecommendedItems = Array.isArray(dailyPlan.recommended_items)
    ? dailyPlan.recommended_items
    : (dailyPlan.items || []).filter((item) => item && item.plan_core);
  const dailyExtendedItems = Array.isArray(dailyPlan.extended_review_items)
    ? dailyPlan.extended_review_items
    : (dailyPlan.items || []).filter((item) => item && !item.plan_core);
  if (!dailyRecommendedItems.length) {
    lines.push("暂无推荐持仓。");
  } else {
    dailyRecommendedItems.forEach((item, index) => {
      const planLabel = item.plan_rank
        ? `${item.plan_core ? "推荐" : "扩展"}#${intText(item.plan_rank)} ${item.plan_source_label || "--"}`
        : "--";
      const scoreText = Number(item.candidate_score || 0) > 0 ? ` | 评分 ${fmtNumber(item.candidate_score, 1)}` : "";
      const evidenceRankText = Number(item.preselection_evidence_score || 0) > 0 || Number(item.preselection_rank_adjustment || 0) !== 0
        ? ` | 证据预审 ${fmtNumber(item.preselection_evidence_score, 1)} 排序${fmtSignedNumber(item.preselection_rank_adjustment || 0, 1)} 冲突${intText(item.preselection_conflict_count || 0)} 待补${intText(Number(item.preselection_missing_count || 0) + Number(item.preselection_needs_review_count || 0))}`
        : "";
      const decision = dailyPlanDecisionHeadline(item);
      const pointParts = [];
      if (Number(item.draft_buy) > 0) pointParts.push(`买入观察 ${fmtNumber(item.draft_buy, 2)} / ${sharesText(item.draft_buy_shares)} / 约${fmtNumber(item.draft_buy_value, 0)}`);
      if (Number(item.draft_sell) > 0) pointParts.push(`上行处理 ${fmtNumber(item.draft_sell, 2)} / 按今日可卖 ${sharesText(item.draft_sell_shares)} / 约${fmtNumber(item.draft_sell_value, 0)}`);
      if (Number(item.draft_risk) > 0) pointParts.push(`下行减仓 ${fmtNumber(item.draft_risk, 2)} / 按今日可卖 ${sharesText(item.draft_risk_shares)} / 约${fmtNumber(item.draft_risk_value, 0)}`);
      const activityReviewText = formatActivityReviewSummary(item.activity_review || {});
      const basisChainText = formatRowDecisionBasisChain(item, item.decision_evidence || {}, item.point_basis || {});
      lines.push(`${index + 1}. ${displayCodeName(item)} | ${planLabel}${scoreText}${evidenceRankText} | 最新 ${fmtNumber(item.latest_price)} | 持仓 ${sharesText(item.position)} | 今日可卖 ${dailyPlanAvailablePositionText(item)} | 系统建议 ${decision.text} | 建议点位 ${pointParts.join(" / ") || "--"} | 可卖约束 ${dailyPlanSellableConstraintText(item)} | 委托/成交复核 ${activityReviewText || "缺少快照，不能确认今日委托/成交"} | 入选依据 ${item.plan_reason || "--"}${basisChainText ? ` | 决策依据链 ${basisChainText}` : ""} | 仓位参考 ${item.position_reference || "--"}`);
    });
  }

  lines.push("");
  lines.push("扩展仅复核（不作为推荐仓位）:");
  if (!dailyExtendedItems.length) {
    lines.push("暂无扩展复核。");
  } else {
    dailyExtendedItems.slice(0, 10).forEach((item, index) => {
      const evidenceRankText = Number(item.preselection_evidence_score || 0) > 0 || Number(item.preselection_rank_adjustment || 0) !== 0
        ? ` | 证据预审 ${fmtNumber(item.preselection_evidence_score, 1)} 排序${fmtSignedNumber(item.preselection_rank_adjustment || 0, 1)}`
        : "";
      const activityReviewText = formatActivityReviewSummary(item.activity_review || {});
      const basisChainText = formatRowDecisionBasisChain(item, item.decision_evidence || {}, item.point_basis || {});
      lines.push(`${index + 1}. ${displayCodeName(item)} | 扩展#${intText(item.plan_rank)} ${item.plan_source_label || "--"}${evidenceRankText} | 最新 ${fmtNumber(item.latest_price)} | 持仓 ${sharesText(item.position)} | 今日可卖 ${dailyPlanAvailablePositionText(item)} | 可卖约束 ${dailyPlanSellableConstraintText(item)} | 上行卖出 ${fmtNumber(item.draft_sell, 2)} / 按今日可卖 ${sharesText(item.draft_sell_shares)} | 下行风控 ${fmtNumber(item.draft_risk, 2)} / 按今日可卖 ${sharesText(item.draft_risk_shares)} | 委托/成交复核 ${activityReviewText || "缺少快照，不能确认今日委托/成交"}${basisChainText ? ` | 决策依据链 ${basisChainText}` : ""} | 说明 不分配买入资金，留作持仓/证据/风险复核`);
    });
  }

  lines.push("");
  lines.push("组合重点复核:");
  const focusItems = (portfolio.focus_items || []).slice(0, 12);
  if (!focusItems.length) {
    lines.push("暂无组合重点复核项。");
  } else {
    focusItems.forEach((item, index) => {
      lines.push(`${index + 1}. ${displayCodeName(item)} | ${priorityText(item.priority)} | ${categoryText(item.category)} | ${item.action || "--"} | 价 ${fmtNumber(item.price)} | 仓位 ${item.position_reference || "--"} | 评分 ${fmtNumber(item.score, 1)} | 依据 ${item.reason || "--"} | 下一步 ${item.next_step || "--"}`);
    });
  }

  lines.push("");
  lines.push("决策记忆摘要:");
  if (latestMemorySnapshot.id) {
    lines.push(`最新组合快照: ${latestMemorySnapshot.trading_date || "--"} | 总资产 ${fmtNumber(latestMemorySnapshot.total_asset, 0)} | 仓位 ${pctText(latestMemorySnapshot.invested_pct)} | 持仓 ${intText(latestMemorySnapshot.position_count)}`);
  } else {
    lines.push("暂无组合快照。");
  }
  const memoryAdvice = tradingMemory.recent_advice || [];
  if (!memoryAdvice.length) {
    lines.push("暂无最近建议记录。");
  } else {
    memoryAdvice.forEach((item, index) => {
      lines.push(`${index + 1}. ${item.title || "--"} | ${item.summary || ""} | ${fmtTime(item.created_at)}`);
    });
  }

  lines.push("");
  lines.push("未跟踪候选:");
  const pending = candidates.pending_top || [];
  if (!pending.length) {
    lines.push("暂无未跟踪候选。");
  } else {
    pending.forEach((item, index) => {
      lines.push(`${index + 1}. ${displayCodeName(item)} | 分 ${fmtNumber(item.score, 1)} | 收 ${fmtNumber(item.close)} | 5/20/60日 ${fmtSignedNumber(item.pct_5d)}%/${fmtSignedNumber(item.pct_20d)}%/${fmtSignedNumber(item.pct_60d)}% | 波动 ${fmtSignedNumber(item.volatility_20d)} | 标签 ${candidateTagsText(item)} | 理由 ${(item.reasons || []).join("；") || "--"}`);
    });
  }

  lines.push("");
  lines.push("近期提醒:");
  const events = data.recent_events || [];
  if (!events.length) {
    lines.push("暂无近期提醒。");
  } else {
    events.forEach((event, index) => {
      lines.push(`${index + 1}. ${fmtTime(event.timestamp)} | ${displayCodeName(event)} | ${eventLabel(event.event_type)} | 价 ${fmtNumber(event.price)} | ${event.message || ""}`);
    });
  }

  lines.push("");
  lines.push("请基于以上本地上下文，帮我做观察清单、价格位置、风险线、仓位上限和下一步复核建议。不要生成下单指令。");
  return lines.join("\n");
}

function appendTemporaryHoldingsPreviewContext(lines) {
  const payload = latestHoldingsPreviewData || {};
  const preview = payload.preview || {};
  const summary = payload.summary || {};
  if (!payload.summary || !preview || !Array.isArray(preview.positions)) return;

  const portfolioPreview = payload.portfolio_preview || {};
  const portfolioSummary = portfolioPreview.summary || {};
  const readiness = payload.import_readiness || preview.import_readiness || {};
  const asset = preview.asset || {};
  const positions = preview.positions || [];
  const unmatched = Array.isArray(preview.unmatched_positions)
    ? preview.unmatched_positions
    : positions.filter((item) => !item.in_watchlist);
  const riskFlags = Array.isArray(portfolioSummary.risk_flags) ? portfolioSummary.risk_flags : [];
  const focusRows = Array.isArray(portfolioPreview.items) ? portfolioPreview.items.slice(0, 8) : [];

  lines.push("");
  lines.push("临时持仓预览（尚未写入 holdings_snapshot.yaml）:");
  lines.push(`质量: ${readiness.label || summary.quality_label || "--"} / ${readiness.message || summary.quality_message || payload.message || "--"}`);
  lines.push(`资产: 总资产 ${fmtNumber(asset.total_asset !== undefined ? asset.total_asset : summary.total_asset, 0)} / 市值 ${fmtNumber(asset.market_value !== undefined ? asset.market_value : summary.market_value, 0)} / 现金 ${fmtNumber(asset.cash !== undefined ? asset.cash : summary.cash, 0)}`);
  lines.push(`统计: 有效持仓 ${intText(summary.position_count !== undefined ? summary.position_count : positions.length)} / 观察池匹配 ${intText(summary.watchlist_match_count)} / 未匹配 ${intText(summary.unmatched_count !== undefined ? summary.unmatched_count : unmatched.length)} / 忽略 ${intText(summary.ignored_rows)}`);

  if (portfolioSummary.total !== undefined || focusRows.length) {
    lines.push(`临时组合复核: 总 ${intText(portfolioSummary.total)} / 高 ${intText(portfolioSummary.high)} / 中 ${intText(portfolioSummary.medium)} / 待选候选 ${intText(portfolioSummary.pending_candidates)} / 仓位 ${pctText(portfolioSummary.invested_pct)} / 现金 ${pctText(portfolioSummary.cash_pct)} / 超上限 ${intText(portfolioSummary.over_cap_count)} / 接近上限 ${intText(portfolioSummary.near_cap_count)}`);
    if (riskFlags.length) {
      lines.push(`临时风险提示: ${riskFlags.slice(0, 5).join("；")}`);
    }
    if (focusRows.length) {
      lines.push("临时组合重点:");
      focusRows.forEach((item, index) => {
        lines.push(`${index + 1}. ${displayCodeName(item)} | ${priorityText(item.priority)} | ${categoryText(item.category)} | ${item.action || "--"} | 价 ${fmtNumber(item.price)} | 仓位 ${item.position_reference || "--"} | 依据 ${item.reason || "--"} | 下一步 ${item.next_step || "--"}`);
      });
    }
  }

  if (positions.length) {
    lines.push("临时持仓明细:");
    positions.slice(0, 12).forEach((item, index) => {
      lines.push(`${index + 1}. ${displayCodeName(item)} | 持仓 ${sharesText(item.position)} | 可用 ${sharesText(item.available_position)} | 成本 ${fmtNumber(item.cost_price, 3)} | 市值 ${fmtNumber(item.market_value, 0)} | ${holdingWatchlistCopyText(item)}`);
    });
    if (positions.length > 12) {
      lines.push(`还有 ${positions.length - 12} 条临时持仓未展开。`);
    }
  }

  lines.push("临时预览说明: 这部分来自浏览器最近一次持仓预览，只用于讨论和复核；未写入快照、不查询账户、不代表交易指令。");
}

function sourceCountsText(counts) {
  const entries = Object.entries(counts || {});
  if (!entries.length) return "--";
  return entries.map(([key, value]) => `${sourceLabel(key)} ${intText(value)}`).join("，");
}

function sectionCountsText(sections) {
  if (Array.isArray(sections)) {
    if (!sections.length) return "分区 --";
    return sections.map((section) => `${section.label || section.key || "--"} ${intText(section.count)}`).join("，");
  }
  const entries = Object.entries(sections || {});
  if (!entries.length) return "分区 --";
  return entries.map(([key, value]) => `${key} ${intText(value)}`).join("，");
}

function candidateTagsText(item) {
  const tags = (item.reason_tags || []).map((tag) => tag.label || tag.key).filter(Boolean);
  return tags.length ? tags.join("/") : "--";
}

async function copyReadinessCommand(target) {
  const command = target.dataset.command || "";
  if (!command) return;
  const originalText = target.textContent || "复制";
  target.disabled = true;
  try {
    await copyTextToClipboard(command);
    target.textContent = "已复制";
  } catch (error) {
    target.textContent = "复制失败";
  }
  window.setTimeout(() => {
    target.textContent = originalText;
    target.disabled = false;
  }, 1400);
}

async function copyTextToClipboard(text) {
  if (navigator.clipboard && window.isSecureContext) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const textarea = document.createElement("textarea");
  textarea.value = text;
  textarea.setAttribute("readonly", "");
  textarea.style.position = "fixed";
  textarea.style.left = "-9999px";
  document.body.appendChild(textarea);
  textarea.select();
  const copied = document.execCommand("copy");
  document.body.removeChild(textarea);
  if (!copied) {
    throw new Error("copy failed");
  }
}

function readinessStatusText(status) {
  const labels = {
    ready: "已准备",
    warning: "需复核",
    missing: "未准备",
  };
  return labels[status] || status || "--";
}

function renderScheduleStatus(data) {
  const node = document.getElementById("scheduleStatus");
  if (!node) return;
  setText("scheduleGenerated", fmtChinaTimestamp(data.generated_at, "查询"));

  const task = data.task || {};
  const registered = Boolean(data.registered);
  const statusText = scheduleStatusText(data.status);
  const nextRun = fmtScheduleChinaTime(task.next_run_time_china, task.next_run_time);
  const lastRun = fmtScheduleChinaTime(task.last_run_time_china, task.last_run_time);
  const nextRunNote = scheduleRawNote(task.next_run_time);
  const lastRunNote = scheduleRawNote(task.last_run_time);
  const lastResult = task.last_result || "--";
  const taskToRun = task.task_to_run || "--";
  const health = data.health || {};
  const countdownLabel = health.countdown_label || "";

  node.innerHTML = `
    <div class="status-grid schedule-grid">
      <div class="status-item">
        <span>任务</span>
        <strong>${escapeHtml(statusText)}</strong>
        <small>${escapeHtml(data.task_name || "--")}</small>
      </div>
      <div class="status-item">
        <span>目标时间</span>
        <strong>${escapeHtml(data.target_china_time || "--")}</strong>
        <small>${escapeHtml(data.time_zone_label || "中国大陆时间/北京时间")}</small>
      </div>
      <div class="status-item">
        <span>下次运行</span>
        <strong>${escapeHtml(nextRun)}</strong>
        <small>${escapeHtml(data.time_zone_label || "中国大陆时间/北京时间")}${countdownLabel ? ` · ${escapeHtml(countdownLabel)}` : ""}${nextRunNote ? ` · ${escapeHtml(nextRunNote)}` : ""}</small>
      </div>
      <div class="status-item">
        <span>上次运行</span>
        <strong>${escapeHtml(lastRun)}</strong>
        <small>${escapeHtml(data.time_zone_label || "中国大陆时间/北京时间")} · 结果 ${escapeHtml(lastResult)}${lastRunNote ? ` · ${escapeHtml(lastRunNote)}` : ""}</small>
      </div>
    </div>
    ${renderScheduleHealth(health)}
    <div class="schedule-command">
      <div><strong>${registered ? "当前执行" : "注册命令"}</strong></div>
      <code>${escapeHtml(registered ? taskToRun : (data.apply_command || "--"))}</code>
      <div class="muted-line">${escapeHtml(data.note || "")}</div>
      ${registered ? "" : `<div class="muted-line">先预览：<code>${escapeHtml(data.preview_command || "")}</code></div>`}
      ${task.message ? `<div class="schedule-message">${escapeHtml(task.message)}</div>` : ""}
    </div>
  `;
}

function renderScheduleHealth(health) {
  const data = health || {};
  const latestLog = data.latest_log || {};
  const latestReport = data.latest_report || {};
  const facts = [
    ["结果", data.result_label || "--"],
    ["流水线", schedulePipelineStatusText(data.pipeline_status)],
    ["最近日志", latestLog.name ? `${latestLog.name} · ${fmtTimeWithChinaLabel(latestLog.updated_at)}` : "--"],
    ["最近报告", latestReport.name ? `${latestReport.name} · ${fmtTimeWithChinaLabel(latestReport.updated_at)}` : "--"],
  ];
  return `
    <div class="schedule-health ${escapeAttr(data.status || "warning")}">
      <div class="schedule-health-top">
        <strong>${escapeHtml(data.title || "自动盘前状态")}</strong>
        <span>${escapeHtml(scheduleHealthStatusText(data.status))}</span>
      </div>
      <p>${escapeHtml(data.message || "")}</p>
      <div class="schedule-health-facts">
        ${facts.map(([label, value]) => `
          <div>
            <small>${escapeHtml(label)}</small>
            <strong>${escapeHtml(value)}</strong>
          </div>
        `).join("")}
      </div>
    </div>
  `;
}

function scheduleHealthStatusText(status) {
  const labels = {
    ready: "正常",
    running: "运行中",
    waiting: "等待首次运行",
    warning: "需复核",
    missing: "未注册",
  };
  return labels[status] || status || "需复核";
}

function schedulePipelineStatusText(status) {
  const labels = {
    finished: "已完成",
    running_or_incomplete: "运行中/未结束",
    needs_review: "需复核",
    unknown: "未知",
  };
  return labels[status] || status || "--";
}

function scheduleStatusText(status) {
  const labels = {
    registered: "已注册",
    not_registered: "未注册",
    query_error: "查询异常",
  };
  return labels[status] || status || "--";
}

function renderResearchRunStatus(data) {
  const node = document.getElementById("researchRunStatus");
  if (!node) return;
  setText("researchRunGenerated", fmtChinaTimestamp(data.generated_at));

  const research = data.research || {};
  const latestRun = research.latest_run || {};
  const progress = research.latest_progress || {};
  const range = data.daily_bar_range || {};
  const coverage = data.coverage || {};
  const coverageStats = coverage.stats || {};
  const coverageConfig = coverage.config || {};
  const pipeline = data.pipeline || {};
  const runs = data.recent_runs || [];
  renderResearchExpandJobStatus(data.history_job || latestResearchExpandJob || {});

  if (!latestRun.id && runs.length === 0) {
    node.innerHTML = `<div class="empty-block">暂无研究运行状态</div>`;
    return;
  }

  const progressText = progress.total_count
    ? `${Math.min(Number(progress.next_offset || 0), Number(progress.total_count || 0))}/${progress.total_count}`
    : "--";
  const completedText = progress.completed ? "已完成" : "进行中";
  const latestLog = pipeline.latest_log || {};
  const latestReport = pipeline.latest_report || {};
  const logTail = latestLog.tail || [];

  node.innerHTML = `
    <div class="status-grid">
      <div class="status-item">
        <span>最近分析</span>
        <strong>#${escapeHtml(latestRun.id || "--")}</strong>
        <small>${fmtTimeWithChinaLabel(latestRun.run_at)}</small>
      </div>
      <div class="status-item">
        <span>股票/日线</span>
        <strong>${intText(research.stock_count)} / ${intText(research.daily_bars_count)}</strong>
        <small>${escapeHtml(range.first_trade_date || "--")} - ${escapeHtml(range.latest_trade_date || "--")}</small>
      </div>
      <div class="status-item">
        <span>候选</span>
        <strong>${intText(research.candidate_count)}</strong>
        <small>${escapeHtml(latestRun.universe || "--")}</small>
      </div>
      <div class="status-item">
        <span>同步进度</span>
        <strong>${escapeHtml(progressText)}</strong>
        <small>${escapeHtml(completedText)} · ${fmtTimeWithChinaLabel(progress.updated_at)}</small>
      </div>
      <div class="status-item">
        <span>流水线</span>
        <strong>${pipelineStatusText(pipeline.status)}</strong>
        <small>${fmtTimeWithChinaLabel((latestLog || {}).updated_at)}</small>
      </div>
      <div class="status-item">
        <span>报告</span>
        <strong>${escapeHtml((latestReport || {}).name || "--")}</strong>
        <small>${fmtTimeWithChinaLabel((latestReport || {}).updated_at)}</small>
      </div>
    </div>
    ${renderResearchCoverage(coverage, coverageStats, coverageConfig)}
    <div class="research-table-wrap">
      <table class="research-table">
        <thead>
          <tr>
            <th>Run</th>
            <th>时间</th>
            <th>股票</th>
            <th>日线</th>
            <th>候选</th>
            <th>决策</th>
            <th>备注</th>
          </tr>
        </thead>
        <tbody>
          ${runs.map((run) => `
            <tr>
              <td>#${escapeHtml(run.id || "--")}</td>
              <td>${fmtTimeWithChinaLabel(run.run_at)}</td>
              <td>${intText(run.stock_count)}</td>
              <td>${intText(run.bars_count)}</td>
              <td>${intText(run.candidate_count)}</td>
              <td>${intText(run.accepted_count)} 跟踪 / ${intText(run.rejected_count)} 隐藏</td>
              <td>${escapeHtml(run.notes || "")}</td>
            </tr>
          `).join("")}
        </tbody>
      </table>
    </div>
    <div class="pipeline-tail">
      <div><strong>最近日志</strong> ${escapeHtml(latestLog.name || "--")}</div>
      ${(logTail.length ? logTail : ["暂无日志内容"]).map((line) => `<code>${escapeHtml(line)}</code>`).join("")}
    </div>
  `;
}

function renderResearchCoverage(coverage, stats, config) {
  const status = coverage.status || "missing";
  const command = coverage.expansion_command || "";
  return `
    <div class="research-coverage ${escapeAttr(status)}">
      <div class="research-coverage-head">
        <div>
          <strong>${escapeHtml(coverage.label || "历史覆盖")}</strong>
          <span>${escapeHtml(coverage.message || "")}</span>
        </div>
        <small>${escapeHtml(coverage.time_zone_label || "中国大陆时间/北京时间")}</small>
      </div>
      <div class="research-coverage-facts">
        <div><small>目标起点</small><strong>${escapeHtml(config.target_start || "--")}</strong></div>
        <div><small>覆盖股票</small><strong>${intText(stats.codes_with_bars)} / ${intText(stats.stock_count)}</strong></div>
        <div><small>长期覆盖</small><strong>${pctText(coverage.long_history_coverage_pct)} / ${pctText(coverage.completion_target_pct)}</strong></div>
        <div><small>最低日线</small><strong>${intText(config.min_bars_per_stock)}</strong></div>
        <div><small>交易日</small><strong>${intText(stats.trade_date_count)}</strong></div>
        <div><small>当前区间</small><strong>${escapeHtml(stats.first_trade_date || "--")} - ${escapeHtml(stats.latest_trade_date || "--")}</strong></div>
      </div>
      ${command ? `
        <div class="readiness-command-row research-command-row">
          <code class="readiness-command">${escapeHtml(command)}</code>
          <button type="button" data-action="copy-readiness-command" data-command="${escapeAttr(command)}">复制</button>
        </div>
      ` : ""}
      ${coverage.disclaimer ? `<p>${escapeHtml(coverage.disclaimer)}</p>` : ""}
    </div>
  `;
}

function pipelineStatusText(status) {
  const labels = {
    finished: "已完成",
    needs_review: "需复核",
    running_or_incomplete: "运行中/未完整",
    unknown: "--",
  };
  return labels[status] || status || "--";
}

async function refreshPremarketBrief() {
  try {
    const response = await fetch(premarketBriefUrl, { cache: "no-store" });
    const data = await response.json();
    renderPremarketBrief(data || {});
  } catch (error) {
    renderPremarketBrief({});
  }
}

async function refreshExternalNotesStatus() {
  try {
    const response = await fetch(externalNotesStatusUrl, { cache: "no-store" });
    const data = await response.json();
    renderExternalNotesStatus(data || {});
  } catch (error) {
    renderExternalNotesStatus({ available: false, message: "外部线索状态暂不可用" });
  }
}

function renderExternalNotesStatus(data) {
  const node = document.getElementById("externalNotesStatus");
  if (!node) return;
  setText("externalNotesGenerated", data.available ? fmtChinaTimestamp(data.generated_at, "采集") : "--");
  if (!data.available) {
    node.innerHTML = `<div class="empty-block">${escapeHtml(data.message || "暂无外部线索状态")}</div>`;
    return;
  }

  const sections = data.sections || [];
  const filters = data.filters || {};
  const config = data.config || {};
  const filterText = metadataObjectText(filters);
  const configText = externalConfigText(config);
  const ageText = data.max_age_days ? `最近${data.max_age_days}天` : "未限制时效";
  const sourceText = data.offline_sample ? "离线样例" : (data.source || "本地文件");

  node.innerHTML = `
    <div class="notes-summary">
      <strong>${intText(data.total_count)} 条</strong>
      <span>${escapeHtml(sourceText)} · ${escapeHtml(ageText)} · ${escapeHtml(data.time_zone_label || "中国大陆时间/北京时间")}</span>
    </div>
    <div class="notes-table-wrap">
      <table class="notes-table">
        <thead>
          <tr>
            <th>分区</th>
            <th>数量</th>
            <th>样例</th>
          </tr>
        </thead>
        <tbody>
          ${sections.map((section) => `
            <tr>
              <td>${escapeHtml(section.label || section.key || "--")}</td>
              <td>${intText(section.count)}</td>
              <td>${escapeHtml(section.sample || "--")}</td>
            </tr>
          `).join("")}
        </tbody>
      </table>
    </div>
    <div class="notes-sections">
      ${sections.map((section) => renderExternalNoteSection(section)).join("")}
    </div>
    <div class="notes-filters">
      <div>过滤: ${escapeHtml(filterText || "未记录过滤规则")}</div>
      <div>配置: ${escapeHtml(configText || "未记录配置")}</div>
    </div>
  `;
}

function metadataObjectText(obj) {
  const entries = Object.entries(obj || {});
  if (!entries.length) return "";
  return entries.map(([key, value]) => `${key}: ${metadataValueText(value)}`).join(" · ");
}

function metadataValueText(value) {
  if (Array.isArray(value)) {
    return value.length ? value.join(", ") : "空";
  }
  if (value && typeof value === "object") {
    return Object.entries(value)
      .map(([key, nested]) => `${key}=${metadataValueText(nested)}`)
      .join(", ");
  }
  if (value === true) return "true";
  if (value === false) return "false";
  if (value === null || value === undefined || value === "") return "--";
  return String(value);
}

function externalConfigText(config) {
  if (!config || !Object.keys(config).length) return "";
  const status = config.loaded ? "已加载" : "未加载";
  const path = config.path || "";
  const error = config.error ? `, 错误=${config.error}` : "";
  const counts = config.counts ? metadataObjectText(config.counts) : "";
  return `${status}${path ? `, ${path}` : ""}${error}${counts ? `, ${counts}` : ""}`;
}

function renderExternalNoteSection(section) {
  const items = section.items || [];
  if (items.length === 0) return "";
  return `
    <section class="notes-section">
      <h3>${escapeHtml(section.label || section.key || "--")}</h3>
      <ul>
        ${items.map((item) => renderExternalNoteItem(item)).join("")}
      </ul>
    </section>
  `;
}

function renderExternalNoteItem(item) {
  const title = escapeHtml(item.title || "--");
  const source = item.source ? escapeHtml(item.source) : "来源--";
  const time = item.published_at ? fmtTime(item.published_at) : "--";
  const url = String(item.url || "").trim();
  const titleNode = url
    ? `<a href="${escapeAttr(url)}" target="_blank" rel="noopener noreferrer">${title}</a>`
    : `<span>${title}</span>`;
  return `
    <li>
      ${titleNode}
      <small>${source} · ${time}</small>
    </li>
  `;
}

function renderPremarketBrief(brief) {
  const node = document.getElementById("premarketBrief");
  if (!node) return;
  const freshness = brief.freshness_label || "状态未知";
  setText("premarketDate", brief.brief_date ? `${freshness} · ${brief.brief_date}` : freshness);
  if (!brief || !brief.id) {
    latestPremarketBriefMarkdown = "";
    node.innerHTML = `<div class="empty-block">暂无盘前简报，请先运行生成脚本。</div>`;
    return;
  }
  latestPremarketBriefMarkdown = String(brief.markdown || "");
  const aiReview = brief.ai_review || {};
  const sections = (brief.sections || []).map((section) => `
    <section class="brief-section">
      <h3>${escapeHtml(section.title || "")}</h3>
      <ul>
        ${(section.items || []).map((item) => `<li>${escapeHtml(item)}</li>`).join("")}
      </ul>
    </section>
  `).join("");
  node.innerHTML = `
    <div class="brief-freshness ${escapeAttr(brief.freshness_status || "unknown")}">
      <strong>${escapeHtml(brief.freshness_label || "状态未知")}</strong>
      <span>生成 ${fmtTime(brief.generated_at)} · ${escapeHtml(brief.time_zone_label || "中国大陆时间/北京时间")}</span>
    </div>
    <div class="brief-actions">
      <button type="button" data-action="copy-premarket-markdown" ${latestPremarketBriefMarkdown ? "" : "disabled"}>复制全文</button>
      <span>${latestPremarketBriefMarkdown ? `Markdown ${intText(latestPremarketBriefMarkdown.length)} 字符` : "暂无 Markdown 全文"}</span>
    </div>
    <div class="brief-summary">${escapeHtml(brief.summary || "")} · 生成（中国大陆时间） ${fmtTime(brief.generated_at)}</div>
    <div class="brief-summary">AI门槛: ${escapeHtml(brief.official_brief_policy || "盘前简报 AI 复核成功后才可作为正式盘前报告。")} · ${escapeHtml(brief.brief_status_label || "等待 AI 复核")} · AI ${escapeHtml(aiReview.status || "unknown")}</div>
    ${sections}
  `;
}

async function copyPremarketMarkdown(target) {
  if (!latestPremarketBriefMarkdown) {
    flashButtonText(target, "暂无全文");
    return;
  }
  const originalText = target.textContent || "复制全文";
  target.disabled = true;
  try {
    await copyTextToClipboard(latestPremarketBriefMarkdown);
    target.textContent = "已复制";
  } catch (error) {
    target.textContent = "复制失败";
  }
  window.setTimeout(() => {
    target.textContent = originalText;
    target.disabled = false;
  }, 1400);
}

function drawEditorRows() {
  const body = document.getElementById("editorBody");
  if (!body) return;
  body.innerHTML = latestStocks.map((stock, index) => `
    <tr data-index="${index}">
      <td><input data-field="code" value="${escapeAttr(stock.code)}" autocomplete="off"></td>
      <td><input data-field="name" value="${escapeAttr(stock.name)}" autocomplete="off"></td>
      <td><input data-field="cost_price" type="number" min="0" step="0.001" value="${numValue(stock.cost_price)}"></td>
      <td><input data-field="stop_loss" type="number" min="0" step="0.001" value="${numValue(stock.stop_loss)}"></td>
      <td><input data-field="target_price" type="number" min="0" step="0.001" value="${numValue(stock.target_price)}"></td>
      <td><input data-field="planned_buy_price" type="number" min="0" step="0.001" value="${numValue(stock.planned_buy_price)}"></td>
      <td><input data-field="planned_sell_price" type="number" min="0" step="0.001" value="${numValue(stock.planned_sell_price)}"></td>
      <td><input data-field="position" type="number" min="0" step="1" value="${numValue(stock.position)}"></td>
      <td><input class="notes-input" data-field="notes" value="${escapeAttr(stock.notes)}" autocomplete="off"></td>
      <td><button type="button" class="danger" data-action="remove">移除</button></td>
    </tr>
  `).join("");
}

function collectEditorRows() {
  const rows = Array.from(document.querySelectorAll("#editorBody tr"));
  return rows.map((row) => {
    const stock = {};
    row.querySelectorAll("input").forEach((input) => {
      stock[input.dataset.field] = input.value.trim();
    });
    return stock;
  });
}

function addEditorRow() {
  latestStocks.push({
    code: "",
    name: "",
    cost_price: 0,
    stop_loss: 0,
    target_price: 0,
    planned_buy_price: 0,
    planned_sell_price: 0,
    position: 0,
    notes: "",
  });
  editorDirty = true;
  drawEditorRows();
}

async function saveWatchlist() {
  const button = document.getElementById("saveWatchlistBtn");
  setSaveStatus("保存中...");
  if (button) button.disabled = true;
  try {
    const response = await fetch(watchlistUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ stocks: collectEditorRows() }),
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || "保存失败");
    }
    editorDirty = false;
    setSaveStatus("已保存", "ok");
    await refresh();
  } catch (error) {
    setSaveStatus(error.message || String(error), "error");
  } finally {
    if (button) button.disabled = false;
  }
}

async function saveEditorBeforeSampleTracking() {
  if (!editorDirty) return true;
  setSaveStatus("先保存观察池编辑，再跟踪样本...");
  try {
    const response = await fetch(watchlistUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ stocks: collectEditorRows() }),
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || "保存观察池失败");
    }
    editorDirty = false;
    if (payload.stocks) renderEditor(payload.stocks);
    setSaveStatus("观察池编辑已保存；继续跟踪样本", "ok");
    return true;
  } catch (error) {
    setSaveStatus(`跟踪样本前保存观察池失败：${error.message || String(error)}`, "error");
    return false;
  }
}

function flashButtonText(button, text) {
  if (!button) return;
  const originalText = button.textContent;
  button.textContent = text;
  button.disabled = true;
  window.setTimeout(() => {
    button.textContent = originalText;
    button.disabled = false;
  }, 1400);
}

function parseNonNegativeNumber(value, label) {
  const text = String(value || "").trim();
  if (!text) return 0;
  const number = Number(text);
  if (!Number.isFinite(number) || number < 0) {
    setSaveStatus(`${label}必须是大于等于 0 的数字`, "error");
    return null;
  }
  return number;
}

function normalizeStockCode(value) {
  return String(value || "").trim().toUpperCase();
}

async function clearEvents() {
  const button = document.getElementById("clearEventsBtn");
  if (!window.confirm("清空本地提醒事件记录？")) return;
  if (button) button.disabled = true;
  try {
    const response = await fetch(clearEventsUrl, { method: "POST" });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || "清空失败");
    }
    renderEvents([]);
    await refreshTodayActions();
  } catch (error) {
    window.alert(error.message || String(error));
  } finally {
    if (button) button.disabled = false;
  }
}

async function reviewCandidate(action, target) {
  if (editorDirty && action === "accept") {
    const saved = await saveEditorBeforeSampleTracking();
    if (!saved) return;
  }
  const button = target;
  if (button) button.disabled = true;
  try {
    const response = await fetch(candidateReviewUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action,
        code: target.dataset.code || "",
        name: target.dataset.name || "",
        run_id: target.dataset.runId || "",
      }),
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || "候选处理失败");
    }
    if (payload.stocks) {
      editorDirty = false;
      renderEditor(payload.stocks);
    }
    renderCandidates(payload.candidates || [], payload.metadata || latestCandidateMetadata);
    await refreshCandidateReviews();
    if (action === "accept") {
      setSaveStatus(candidateAcceptMessage(payload), "ok");
    } else {
      setSaveStatus("已记录隐藏", "ok");
    }
    await refresh();
    await refreshPositionAdvice();
    await refreshPortfolioRecommendations();
    await refreshDailyPlan();
    await refreshTodayActions();
  } catch (error) {
    setSaveStatus(error.message || String(error), "error");
    if (button) button.disabled = false;
  }
}

function candidateAcceptMessage(payload) {
  const hint = payload.daily_plan_hint || {};
  if (hint.message) return hint.message;
  return "已跟踪为本地样本。候选本身已参加每日持仓计划排序；跟踪记录只是本地记录，只有推荐持仓行才生成买入价格和股数。";
}

function setSaveStatus(text, kind = "") {
  const node = document.getElementById("saveStatus");
  if (!node) return;
  node.textContent = text || "";
  node.className = `save-status ${kind}`;
}

function renderEvents(events) {
  const list = document.getElementById("eventsList");
  if (!list) return;
  const scope = currentEventPlanScope();
  if (!scope.ready) {
    setText("eventCount", "0");
    setText("eventScopeText", "等待精选持仓范围");
    renderEventFilterCounts([]);
    list.innerHTML = `<div class="empty-block">等待精选持仓计划加载后再显示当前提醒；观察池、扩展和历史事件只保留在复盘/归档上下文。</div>`;
    return;
  }

  const rawEvents = events || [];
  const scopedEvents = rawEvents
    .filter((event) => scope.codes.has(normalizeStockCode(event && event.code)))
    .map((event) => eventWithScope(event, scope))
    .filter((event) => eventAllowedForCurrentScope(event));
  const localHiddenCount = Math.max(0, rawEvents.length - scopedEvents.length);
  const serverHiddenCount = Number(latestEventScopeMeta.hidden_observation_event_count || 0);
  const hiddenCount = Math.max(localHiddenCount, Number.isFinite(serverHiddenCount) ? serverHiddenCount : 0);
  const scopeCount = Number(latestEventScopeMeta.code_count || scope.codes.size);
  const recommendedCount = scopedEvents.filter((event) => event.scopeCategory === "recommended").length;
  const heldRiskCount = scopedEvents.filter((event) => event.scopeCategory === "held").length;
  const filterHint = eventFilter === "recommended"
    ? "当前筛选: 精选持仓提醒（只看今日推荐计划）"
    : eventFilter === "held"
      ? "当前筛选: 持仓风控（非今日推荐，仅账户仍持有）"
      : "当前筛选: 分组查看（精选提醒和持仓风控分开显示）";
  const displayEvents = eventFilter === "all"
    ? scopedEvents
    : scopedEvents.filter((event) => event.scopeCategory === eventFilter);
  renderEventFilterCounts(scopedEvents);
  setText("eventCount", String(displayEvents.length));
  setText(
    "eventScopeText",
    `${filterHint} · 精选提醒 ${intText(recommendedCount)} · 持仓风控 ${intText(heldRiskCount)} · 范围 ${Number.isFinite(scopeCount) && scopeCount > 0 ? scopeCount : scope.codes.size} 个代码${hiddenCount ? ` · 已隐藏观察池/扩展/历史 ${hiddenCount}` : ""}`
  );

  if (scopedEvents.length === 0) {
    const hiddenText = hiddenCount ? `已隐藏 ${hiddenCount} 条观察池、扩展非持仓或历史提醒。` : "暂无事件。";
    list.innerHTML = `<div class="empty-block">当前精选持仓和真实持仓风控范围内暂无提醒事件。${escapeHtml(hiddenText)}</div>`;
    return;
  }

  if (displayEvents.length === 0) {
    list.innerHTML = `<div class="empty-block">当前筛选下暂无${escapeHtml(eventFilterLabel(eventFilter))}事件。</div>`;
    return;
  }

  if (eventFilter === "all") {
    list.innerHTML = [
      renderEventSection("精选持仓提醒", scopedEvents.filter((event) => event.scopeCategory === "recommended")),
      renderEventSection("持仓风控（非精选）", scopedEvents.filter((event) => event.scopeCategory === "held")),
      renderEventSection("其他当前范围", scopedEvents.filter((event) => event.scopeCategory === "other")),
    ].filter(Boolean).join("");
    return;
  }

  list.innerHTML = renderEventSection(eventFilterLabel(eventFilter), displayEvents, true);
}

function eventWithScope(event, scope) {
  const code = normalizeStockCode(event && event.code);
  const scopeLabel = (event && event.event_scope_label) || scope.reasons.get(code) || eventScopeLabelFromMeta(code);
  const scopeReason = (event && event.event_scope_reason) || scope.categories.get(code) || eventScopeReasonFromMeta(code);
  return {
    ...event,
    _scopeLabel: scopeLabel,
    _scopeReason: scopeReason,
    scopeCategory: eventScopeCategory(scopeReason, scopeLabel),
  };
}

function eventAllowedForCurrentScope(event) {
  const eventType = String((event && event.event_type) || "");
  if (!heldOnlySuppressedEventTypes.has(eventType)) return true;
  return event.scopeCategory !== "held";
}

function renderEventSection(title, events, flat = false) {
  if (!events || events.length === 0) return "";
  const body = events.map(renderEventCard).join("");
  if (flat) return body;
  return `
    <section class="event-section ${escapeHtml(eventSectionClass(title))}">
      <div class="event-section-head">
        <strong>${escapeHtml(title)}</strong>
        <span>${intText(events.length)}</span>
      </div>
      ${body}
    </section>
  `;
}

function renderEventCard(event) {
  const scopeLabel = eventScopeDisplayLabel(event);
  return `
    <article class="event">
      <div class="event-top">
        <span class="event-type ${escapeHtml(event.event_type || "")}">${eventLabel(event.event_type)}</span>
        <span class="event-time">${fmtTimeWithChinaLabel(event.timestamp)}</span>
      </div>
      <div class="event-symbol-row">
        <div class="event-symbol">${escapeHtml(displayCodeName(event))}</div>
        ${scopeLabel ? `<span class="event-origin">${escapeHtml(scopeLabel)}</span>` : ""}
      </div>
      <div class="event-message">${escapeHtml(event.message || "")}</div>
    </article>
  `;
}

function renderEventFilterCounts(events) {
  const rows = events || [];
  const counts = {
    all: rows.length,
    recommended: rows.filter((event) => event.scopeCategory === "recommended").length,
    held: rows.filter((event) => event.scopeCategory === "held").length,
  };
  document.querySelectorAll("[data-event-filter]").forEach((button) => {
    const key = button.dataset.eventFilter || "all";
    button.textContent = `${eventFilterLabel(key)} ${intText(counts[key] || 0)}`;
    button.classList.toggle("active", key === eventFilter);
  });
}

function eventFilterLabel(value) {
  return {
    all: "分组查看",
    recommended: "精选提醒",
    held: "持仓风控",
  }[value] || "分组查看";
}

function eventSectionClass(title) {
  if (title === "精选持仓提醒") return "recommended";
  if (String(title || "").startsWith("持仓风控")) return "held";
  return "other";
}

function eventScopeDisplayLabel(event) {
  const reason = String((event && event._scopeReason) || "");
  if (reason === "recommended_holding") return "精选持仓+实持";
  if (reason === "recommended") return "精选持仓";
  if (reason === "held") return "持仓风控（非精选）";
  return (event && event._scopeLabel) || "";
}

function setEventFilter(nextFilter) {
  if (!["all", "recommended", "held"].includes(nextFilter)) return;
  eventFilter = nextFilter;
  try {
    window.localStorage.setItem("eventFilter", eventFilter);
  } catch (error) {
    // localStorage can be unavailable in hardened browser modes.
  }
  renderEvents(latestRawEvents || []);
}

function eventScopeCategory(reason, label) {
  const reasonText = String(reason || "");
  const labelText = String(label || "");
  if (reasonText === "recommended" || reasonText === "recommended_holding") return "recommended";
  if (reasonText === "held") return "held";
  if (labelText.includes("推荐")) return "recommended";
  if (labelText.includes("持仓")) return "held";
  return "other";
}

function currentEventPlanScope() {
  const items = (latestDailyPlanData || {}).items || [];
  const codes = new Set();
  const reasons = new Map();
  const categories = new Map();
  if (Array.isArray(items) && items.length > 0) {
    items.forEach((item) => {
      const code = normalizeStockCode(item && item.code);
      const reason = dailyPlanItemEventScopeReason(item);
      if (code && reason.ready) {
        codes.add(code);
        reasons.set(code, reason.label);
        categories.set(code, reason.reason);
      }
    });
  }
  if (codes.size === 0 && Array.isArray(latestEventScopeMeta.codes)) {
    latestEventScopeMeta.codes.forEach((code) => {
      const normalized = normalizeStockCode(code);
      if (normalized) {
        codes.add(normalized);
        reasons.set(normalized, eventScopeLabelFromMeta(normalized));
        categories.set(normalized, eventScopeReasonFromMeta(normalized));
      }
    });
  }
  return { ready: codes.size > 0, codes, reasons, categories };
}

function dailyPlanItemInEventScope(item) {
  return dailyPlanItemEventScopeReason(item).ready;
}

function dailyPlanItemEventScopeReason(item) {
  if (!item || typeof item !== "object") return { ready: false, reason: "", label: "" };
  const isRecommended = Boolean(item.plan_core || item._plan_core);
  const fields = [
    "position",
    "available_position",
    "sellable_position",
    "current_shares",
    "shares",
    "volume",
    "holding_shares",
  ];
  const isHolding = Boolean(item._plan_is_holding) || fields.some((field) => {
    const value = Number(item[field]);
    return Number.isFinite(value) && value > 0;
  });
  if (isRecommended && isHolding) return { ready: true, reason: "recommended_holding", label: "推荐+持仓" };
  if (isRecommended) return { ready: true, reason: "recommended", label: "推荐" };
  if (isHolding) return { ready: true, reason: "held", label: "真实持仓" };
  return { ready: false, reason: "", label: "" };
}

function eventScopeLabelFromMeta(code) {
  const normalized = normalizeStockCode(code);
  const scopeMap = latestEventScopeMeta && latestEventScopeMeta.code_scope;
  if (!normalized || !scopeMap || typeof scopeMap !== "object") return "";
  const detail = scopeMap[normalized];
  if (!detail || typeof detail !== "object") return "";
  return detail.label || "";
}

function eventScopeReasonFromMeta(code) {
  const normalized = normalizeStockCode(code);
  const scopeMap = latestEventScopeMeta && latestEventScopeMeta.code_scope;
  if (!normalized || !scopeMap || typeof scopeMap !== "object") return "";
  const detail = scopeMap[normalized];
  if (!detail || typeof detail !== "object") return "";
  return detail.reason || "";
}

function eventLabel(type) {
  const labels = {
    below_cost: "跌破成本",
    stop_loss: "止损线",
    near_target: "接近目标",
    planned_buy: "买入观察",
    planned_sell: "止盈观察",
    rapid_rise: "快速上涨",
    rapid_fall: "快速下跌",
    high_volatility: "波动过大",
  };
  return labels[type] || type || "事件";
}

function sourceLabel(source) {
  const labels = {
    qmt_full_tick: "QMT快照",
    qmt_xtdata: "QMT实时",
    mock: "模拟",
  };
  return labels[source] || source || "--";
}

function renderQuoteStatus(quote) {
  const status = quoteStatus(quote);
  return `<span class="quote-status ${escapeAttr(status.key)}">${escapeHtml(status.label)}</span>`;
}

function quoteStatus(quote) {
  if (!quote || !Number.isFinite(Number(quote.latest_price)) || Number(quote.latest_price) <= 0) {
    return { key: "waiting", label: "等待报价" };
  }

  const source = String(quote.source || "");
  if (source === "qmt_xtdata") {
    return { key: "realtime", label: "QMT实时" };
  }
  if (source === "qmt_full_tick") {
    return { key: "snapshot", label: "QMT快照" };
  }
  if (source === "mock") {
    return { key: "mock", label: "模拟" };
  }
  return { key: "available", label: "已报价" };
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function escapeAttr(value) {
  return escapeHtml(value);
}

function numValue(value) {
  const num = Number(value);
  if (!Number.isFinite(num) || num <= 0) return "";
  return String(value);
}

async function refresh() {
  try {
    const response = await fetch(stateUrl, { cache: "no-store" });
    const data = await response.json();
    renderStatus(data);
    renderQuotes(data.stocks || []);
    renderEditor(data.stocks || []);
    latestEventScopeMeta = data.event_scope || {};
    latestRawEvents = data.events || [];
    renderEvents(latestRawEvents);
  } catch (error) {
    const status = document.getElementById("statusBadge");
    if (status) {
      status.textContent = "连接中断";
      status.className = "status error";
    }
    setText("statusText", "本地看板连接中断");
  }
}

document.addEventListener("input", (event) => {
  if (event.target && event.target.closest && event.target.closest("#editorBody")) {
    editorDirty = true;
  }
  if (event.target && event.target.closest && event.target.closest(".holdings-import")) {
    latestHoldingsPreviewData = {};
    const previewNode = document.getElementById("holdingsImportPreview");
    if (previewNode) previewNode.innerHTML = "";
  }
});

document.addEventListener("click", (event) => {
  const target = event.target;
  if (!target) return;
  if (target.dataset && target.dataset.dashboardView) {
    applyDashboardView(target.dataset.dashboardView);
    return;
  }
  if (target.id === "addStockBtn") {
    addEditorRow();
    return;
  }
  if (target.id === "saveWatchlistBtn") {
    saveWatchlist();
    return;
  }
  if (target.id === "clearEventsBtn") {
    clearEvents();
    return;
  }
  if (target.dataset && target.dataset.action === "copy-readiness-command") {
    copyReadinessCommand(target);
    return;
  }
  if (target.dataset && target.dataset.action === "copy-activity-support-request") {
    copyActivitySupportRequest(target);
    return;
  }
  if (target.dataset && target.dataset.action === "copy-premarket-markdown") {
    copyPremarketMarkdown(target);
    return;
  }
  if (target.dataset && target.dataset.action === "scroll-target") {
    scrollToTarget(target);
    return;
  }
  if (target.id === "copyAnalysisContextBtn") {
    copyAnalysisContext(target);
    return;
  }
  if (target.id === "importHoldingsBtn") {
    importHoldingsSnapshot();
    return;
  }
  if (target.id === "previewHoldingsBtn") {
    previewHoldingsSnapshot();
    return;
  }
  if (target.id === "loadHoldingsFileBtn") {
    loadHoldingsCsvFile();
    return;
  }
  if (target.id === "fillHoldingsTemplateBtn") {
    fillHoldingsImportTemplate();
    return;
  }
  if (target.id === "copyHoldingsTemplateBtn") {
    copyHoldingsImportTemplate(target);
    return;
  }
  if (target.id === "clearHoldingsCsvBtn") {
    clearHoldingsCsvText();
    return;
  }
  if (target.id === "copyHoldingsSummaryBtn") {
    copyHoldingsSummary(target);
    return;
  }
  if (target.dataset && target.dataset.action === "preopen-refresh-holdings") {
    startPreopenOfficialRefresh(false, target);
    return;
  }
  if (target.dataset && target.dataset.action === "preopen-refresh-official") {
    startPreopenOfficialRefresh(true, target);
    return;
  }
  if (target.id === "refreshPreopenHoldingsBtn") {
    startPreopenOfficialRefresh(false, target);
    return;
  }
  if (target.id === "runPreopenOfficialRefreshBtn") {
    startPreopenOfficialRefresh(true, target);
    return;
  }
  if (target.id === "saveRiskProfileBtn") {
    saveRiskProfile();
    return;
  }
  if (target.id === "savePremarketNewsConfigBtn") {
    savePremarketNewsConfig();
    return;
  }
  if (target.id === "dryRunPremarketJobBtn") {
    startPremarketJob(true, target);
    return;
  }
  if (target.id === "runPremarketJobBtn") {
    startPremarketJob(false, target);
    return;
  }
  if (target.id === "dryRunResearchExpandJobBtn") {
    startResearchExpandJob(true, target);
    return;
  }
  if (target.id === "runResearchExpandJobBtn") {
    startResearchExpandJob(false, target);
    return;
  }
  if (target.id === "refreshPremarketNewsQueryPreviewBtn") {
    refreshPremarketNewsQueryPreview();
    return;
  }
  if (target.id === "copyPremarketNewsQueriesBtn") {
    copyPremarketNewsQueries(target);
    return;
  }
  if (target.dataset && target.dataset.portfolioFilter) {
    setPortfolioFilter(target.dataset.portfolioFilter);
    return;
  }
  if (target.dataset && target.dataset.dailyPlanFilter) {
    setDailyPlanFilter(target.dataset.dailyPlanFilter);
    return;
  }
  if (target.dataset && target.dataset.eventFilter) {
    setEventFilter(target.dataset.eventFilter);
    return;
  }
  if (target.id === "copyVisiblePortfolioBtn") {
    copyVisiblePortfolioRecommendations(target);
    return;
  }
  if (target.id === "acceptVisiblePortfolioCandidatesBtn") {
    acceptVisiblePortfolioCandidates(target);
    return;
  }
  if (target.id === "recordPortfolioReviewBtn") {
    recordPortfolioReview(target);
    return;
  }
  if (target.id === "copyTradingMemoryBtn") {
    copyTradingMemory(target);
    return;
  }
  if (target.id === "archiveTradingMemoryBtn") {
    archiveTradingMemoryHoldings(target);
    return;
  }
  if (target.id === "runPostmarketReviewBtn") {
    startPostmarketReviewJob(target);
    return;
  }
  if (target.id === "generatePostmarketAccountReportBtn") {
    generatePostmarketAccountReport(target);
    return;
  }
  if (target.id === "refreshReportLibraryBtn") {
    refreshReportLibrary();
    return;
  }
  if (target.dataset && target.dataset.reportFilter) {
    reportLibraryFilter = target.dataset.reportFilter || "all";
    renderReportLibrary(latestReportLibraryData || {});
    const first = (reportLibraryVisibleItems() || [])[0];
    if (first && first.relative_path) {
      previewReportDocument(first.relative_path);
    }
    return;
  }
  const reportPathNode = target.closest ? target.closest("[data-report-path]") : null;
  if (reportPathNode) {
    previewReportDocument(reportPathNode.dataset.reportPath || "");
    return;
  }
  if (target.dataset && target.dataset.action === "record-memory-review") {
    recordMemoryOutcomeReview(target);
    return;
  }
  if (target.dataset && target.dataset.candidateFilter) {
    setCandidateFilter(target.dataset.candidateFilter);
    return;
  }
  if (target.dataset && target.dataset.candidateScoreFilter) {
    setCandidateScoreFilter(target.dataset.candidateScoreFilter);
    return;
  }
  if (target.dataset && target.dataset.candidateTagFilter) {
    setCandidateTagFilter(target.dataset.candidateTagFilter);
    return;
  }
  if (target.id === "copyVisibleCandidatesBtn") {
    copyVisibleCandidates(target);
    return;
  }
  if (target.id === "acceptVisibleCandidatesBtn") {
    acceptVisibleCandidates(target);
    return;
  }
  if (target.dataset && target.dataset.action === "remove") {
    const row = target.closest("tr");
    const index = Number(row && row.dataset.index);
    if (Number.isInteger(index)) {
      latestStocks.splice(index, 1);
      editorDirty = true;
      drawEditorRows();
    }
  }
  if (target.dataset && target.dataset.action === "candidate-accept") {
    reviewCandidate("accept", target);
    return;
  }
  if (target.dataset && target.dataset.action === "portfolio-watchlist-add") {
    addPortfolioHoldingToWatchlist(target);
    return;
  }
  if (target.dataset && target.dataset.action === "candidate-reject") {
    reviewCandidate("reject", target);
    return;
  }
  if (target.id === "copyDailyPlanBtn") {
    copyDailyPlan(target);
    return;
  }
  if (target.id === "refreshActivityEvidenceBtn") {
    refreshActivityEvidence(target);
    return;
  }
});

initDashboardNavigation();
refresh();
refreshCandidates();
refreshCandidateReviews();
refreshResearchStatus();
refreshResearchRunStatus();
refreshPremarketReadiness();
refreshPreopenControl();
refreshPreopenOfficialJobStatus();
refreshPremarketJobStatus();
refreshResearchExpandJobStatus();
refreshGoalProgress();
refreshGoalCompletionSummary();
refreshDecisionChainAudit();
refreshTodayActions();
refreshScheduleStatus();
refreshHoldingsStatus();
refreshPremarketBrief();
refreshExternalNotesStatus();
refreshPremarketNewsConfig();
refreshPremarketNewsQueryPreview();
refreshRiskProfile();
refreshPositionAdvice();
refreshPortfolioRecommendations();
refreshTradingMemoryStatus();
refreshPostmarketReviewJobStatus();
refreshReportLibrary();
refreshDailyPlan();
setInterval(refresh, 1500);
setInterval(refreshCandidates, 60000);
setInterval(refreshCandidateReviews, 60000);
setInterval(refreshResearchStatus, 60000);
setInterval(refreshResearchRunStatus, 60000);
setInterval(refreshPremarketReadiness, 60000);
setInterval(refreshPreopenControl, 60000);
setInterval(refreshPreopenOfficialJobStatus, 30000);
setInterval(refreshPremarketJobStatus, 30000);
setInterval(refreshResearchExpandJobStatus, 30000);
setInterval(refreshGoalProgress, 30000);
setInterval(refreshGoalCompletionSummary, 300000);
setInterval(refreshDecisionChainAudit, 30000);
setInterval(refreshTodayActions, 30000);
setInterval(refreshScheduleStatus, 60000);
setInterval(refreshHoldingsStatus, 60000);
setInterval(refreshPremarketBrief, 60000);
setInterval(refreshExternalNotesStatus, 60000);
setInterval(refreshPremarketNewsConfig, 60000);
setInterval(refreshPremarketNewsQueryPreview, 60000);
setInterval(refreshRiskProfile, 60000);
setInterval(refreshPositionAdvice, 5000);
setInterval(refreshPortfolioRecommendations, 5000);
setInterval(refreshTradingMemoryStatus, 30000);
setInterval(refreshPostmarketReviewJobStatus, 30000);
setInterval(refreshReportLibrary, 60000);
setInterval(refreshDailyPlan, 15000);
