const DATA = window.REVIEW_BACKEND;
const EMOTION_API_URLS = [
  "http://127.0.0.1:8770/api/emotion",
  "http://127.0.0.1:8769/api/emotion",
  "http://127.0.0.1:8768/api/emotion",
  "http://127.0.0.1:8767/api/emotion",
  "http://127.0.0.1:8766/api/emotion",
  "http://127.0.0.1:8765/api/emotion",
  "http://127.0.0.1:8771/api/emotion",
  "http://127.0.0.1:8772/api/emotion",
];
const EMOTION_REFRESH_MS = 5000;
const EMOTION_TONES = ["hot", "strong", "repair", "split", "cold", "neutral"];
const SEVEN_SEGMENTS = {
  "0": ["a", "b", "c", "d", "e", "f"],
  "1": ["b", "c"],
  "2": ["a", "b", "g", "e", "d"],
  "3": ["a", "b", "c", "d", "g"],
  "4": ["f", "g", "b", "c"],
  "5": ["a", "f", "g", "c", "d"],
  "6": ["a", "f", "e", "d", "c", "g"],
  "7": ["a", "b", "c"],
  "8": ["a", "b", "c", "d", "e", "f", "g"],
  "9": ["a", "b", "c", "d", "f", "g"],
  "-": ["g"],
};
let emotionPollingTimer = null;
let emotionPollingMode = "";
let customScrollBound = false;
let customScrollRaf = 0;

function byDate(date) {
  return DATA.reviews.find((item) => item.date === date);
}

function premarketByDate(date) {
  return (DATA.premarketPlans || []).find((item) => item.date === date);
}

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function signed(value) {
  return `${value >= 0 ? "+" : ""}${Number(value).toFixed(2)}%`;
}

function directionClass(value) {
  if (value > 0) return "up";
  if (value < 0) return "down";
  return "neutral";
}

function detailHref(date) {
  return document.body.dataset.repoRoot === "true"
    ? `workspace/site/review_site/${date}.html`
    : `review_site/${date}.html`;
}

function premarketHref(date) {
  return document.body.dataset.repoRoot === "true"
    ? `workspace/site/premarket_site/${date}.html`
    : `premarket_site/${date}.html`;
}

function dateLabel(itemOrDate) {
  if (typeof itemOrDate === "string") {
    const match = itemOrDate.match(/^\d{4}-(\d{2})-(\d{2})$/);
    return match ? `${match[1]}${match[2]}` : itemOrDate;
  }
  return itemOrDate.displayDate || dateLabel(itemOrDate.date);
}

function emotionColor(score) {
  const value = Number(score);
  if (!Number.isFinite(value)) return "";
  const ratio = Math.min(100, Math.max(0, value)) / 100;
  const cold = [255, 242, 0];
  const hot = [255, 0, 0];
  const rgb = cold.map((channel, index) => Math.round(channel + (hot[index] - channel) * ratio));
  return `rgb(${rgb.join(", ")})`;
}

function emotionStyleAttr(emotion) {
  const color = emotionColor(emotion && emotion.score);
  return color ? ` style="--emotion-color: ${color};"` : "";
}

function emotionLevel(score) {
  const value = Number(score);
  if (!Number.isFinite(value)) return "";
  if (value >= 75) return "热";
  if (value >= 60) return "强";
  if (value >= 45) return "修复";
  if (value >= 30) return "分歧";
  return "冰点";
}

function emotionTone(score) {
  const value = Number(score);
  if (!Number.isFinite(value)) return "neutral";
  if (value >= 75) return "hot";
  if (value >= 60) return "strong";
  if (value >= 45) return "repair";
  if (value >= 30) return "split";
  return "cold";
}

function normalizeEmotion(emotion) {
  if (!emotion || emotion.score === undefined) return null;
  const score = Math.round(Number(emotion.score));
  if (!Number.isFinite(score)) return null;
  return {
    ...emotion,
    score,
    level: emotion.level || emotionLevel(score),
    tone: emotion.tone || emotionTone(score),
  };
}

function renderSevenSegmentNumber(value) {
  const text = Number.isFinite(Number(value)) ? String(Math.round(Number(value))).padStart(2, "0") : "--";
  const digits = Array.from(text).map((char) => {
    const active = new Set(SEVEN_SEGMENTS[char] || SEVEN_SEGMENTS["-"]);
    const segments = ["a", "b", "c", "d", "e", "f", "g"]
      .map((segment) => `<i class="seven-seg seven-seg-${segment}${active.has(segment) ? " is-on" : ""}"></i>`)
      .join("");
    return `<span class="seven-digit" aria-hidden="true">${segments}</span>`;
  }).join("");
  return `<span class="seven-number" aria-label="${text}">${digits}</span>`;
}

function renderEmotionLine(emotion) {
  const normalized = normalizeEmotion(emotion);
  if (!normalized) return "";
  return `<div class="day-emotion emotion-${normalized.tone || "neutral"}">情绪: <span class="emotion-level-text">${normalized.level}</span></div><div class="day-emotion-score">${renderSevenSegmentNumber(normalized.score)}</div>`;
}

function renderEmotionPanel(emotion, title = "当日情绪值") {
  const normalized = normalizeEmotion(emotion);
  if (!normalized) return "";
  return `
    <section class="emotion-panel emotion-${normalized.tone || "neutral"}"${emotionStyleAttr(normalized)}>
      <div class="emotion-score">
        <span>${title}</span>
        <strong class="emotion-score-value">${renderSevenSegmentNumber(normalized.score)}</strong>
        <b class="emotion-level-text">${normalized.level}</b>
      </div>
      <div class="emotion-metrics">
        <div><span>AR</span><strong data-emotion-metric="ar">${normalized.ar ?? "-"}</strong></div>
        <div><span>BR</span><strong data-emotion-metric="br">${normalized.br ?? "-"}</strong></div>
        <div><span>周期</span><strong data-emotion-metric="period">${normalized.period ?? "-"}</strong></div>
      </div>
    </section>`;
}

function pageLinkAttrs(href) {
  return `href="${href}" target="_blank" rel="noreferrer"`;
}

function setText(selector, value) {
  const node = document.querySelector(selector);
  if (node) node.textContent = value;
}

function renderNavbar(rootPrefix = "") {
  const home = `${rootPrefix}index.html`;
  return `
    <nav class="navbar">
      <div class="nav-links">
        <a class="nav-pill" href="${home}#home">概览</a>
        <a class="nav-pill" href="${home}#calendar">复盘日历</a>
        <a class="nav-pill" href="${home}#reviews">每日复盘</a>
        <a class="nav-pill" href="${rootPrefix}workspace/site/tools/main-uptrend-decision.html">主升决策</a>
        <a class="nav-pill" href="${rootPrefix}workspace/site/tools/tail-close-overnight.html">尾盘隔夜法</a>
      </div>
    </nav>`;
}

function renderFooter() {
  return `
    <footer class="footer shell">
      <div>Generated by <span>爱小蟹</span> · 数据仅用于复盘与策略训练，不构成投资建议</div>
      <div>ReviewStock Codex</div>
    </footer>`;
}

function renderCustomScroll() {
  return `
    <div class="custom-scroll" aria-hidden="true">
      <div class="custom-scroll-track"></div>
      <div class="custom-scroll-thumb"><span></span></div>
    </div>`;
}

function updateCustomScroll() {
  const indicator = document.querySelector(".custom-scroll");
  if (!indicator) return;
  const thumb = indicator.querySelector(".custom-scroll-thumb");
  if (!thumb) return;
  const doc = document.documentElement;
  const maxScroll = Math.max(0, doc.scrollHeight - window.innerHeight);
  const ratio = maxScroll > 0 ? Math.min(1, Math.max(0, window.scrollY / maxScroll)) : 0;
  const travel = Math.max(0, indicator.clientHeight - thumb.offsetHeight);
  thumb.style.transform = `translate(-50%, ${Math.round(travel * ratio)}px)`;
  indicator.classList.toggle("is-static", maxScroll <= 4);
}

function requestCustomScrollUpdate() {
  if (customScrollRaf) return;
  const scheduleFrame = window.requestAnimationFrame || ((callback) => window.setTimeout(callback, 16));
  customScrollRaf = scheduleFrame(() => {
    customScrollRaf = 0;
    updateCustomScroll();
  });
}

function setupCustomScroll() {
  if (!document.querySelector(".custom-scroll")) {
    document.body.insertAdjacentHTML("beforeend", renderCustomScroll());
  }
  if (!customScrollBound) {
    window.addEventListener("scroll", requestCustomScrollUpdate, { passive: true });
    window.addEventListener("resize", requestCustomScrollUpdate);
    customScrollBound = true;
  }
  requestCustomScrollUpdate();
}

function normalizeTableColumnCounts(root = document) {
  root.querySelectorAll("table").forEach((table) => {
    const headerCount = table.querySelectorAll("thead th").length;
    if (!headerCount) return;
    table.querySelectorAll("tbody tr").forEach((row) => {
      const cells = Array.from(row.children).filter((cell) => cell.tagName === "TD" || cell.tagName === "TH");
      if (cells.length <= headerCount) return;
      if (
        headerCount === 8 &&
        cells.length === 9 &&
        cells[4]?.textContent.trim() === "数据缺失" &&
        cells[5]?.textContent.trim() === "待补" &&
        cells[6]?.textContent.trim() === "无"
      ) {
        cells[6].textContent = cells[7].textContent.trim();
        cells[7].textContent = cells[8].textContent.trim();
        cells[8].remove();
        return;
      }
      const lastCell = cells[headerCount - 1];
      lastCell.textContent = cells
        .slice(headerCount - 1)
        .map((cell) => cell.textContent.trim())
        .filter(Boolean)
        .join(" / ");
      cells.slice(headerCount).forEach((cell) => cell.remove());
    });
  });
}

function renderHistoryDock() {
  const items = DATA.historySummaries || [];
  if (!items.length) return "";
  const buttons = items.map((item, index) => `
    <button class="history-note history-note-${index + 1}" type="button" data-history="${escapeHtml(item.slug)}">
      <span>${escapeHtml(item.badge || "总结")}</span>
      <strong>${escapeHtml(item.title)}</strong>
    </button>`).join("");
  return `
    <aside class="history-dock" aria-label="历史总结">${buttons}</aside>
    <div class="history-modal" aria-hidden="true">
      <div class="history-modal-backdrop" data-history-close></div>
      <section class="history-page" role="dialog" aria-modal="true" aria-labelledby="history-modal-title">
        <button class="history-close" type="button" data-history-close aria-label="关闭历史总结">×</button>
        <div class="history-page-head">
          <span class="history-kicker">经验档案</span>
          <h2 id="history-modal-title">历史总结</h2>
        </div>
        <article class="article history-article"></article>
      </section>
    </div>`;
}

function bindHistoryDock() {
  const dock = document.querySelector(".history-dock");
  const modal = document.querySelector(".history-modal");
  if (!dock || !modal) return;
  const title = modal.querySelector("#history-modal-title");
  const article = modal.querySelector(".history-article");

  function openHistory(slug) {
    const item = (DATA.historySummaries || []).find((entry) => entry.slug === slug);
    if (!item) return;
    title.textContent = item.title;
    article.innerHTML = item.articleHtml || `<p>${escapeHtml(item.summary || "")}</p>`;
    modal.classList.add("is-open");
    modal.setAttribute("aria-hidden", "false");
    document.body.classList.add("history-open");
  }

  function closeHistory() {
    modal.classList.remove("is-open");
    modal.setAttribute("aria-hidden", "true");
    document.body.classList.remove("history-open");
  }

  dock.querySelectorAll("[data-history]").forEach((button) => {
    button.addEventListener("click", () => openHistory(button.dataset.history));
  });
  modal.querySelectorAll("[data-history-close]").forEach((node) => node.addEventListener("click", closeHistory));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && modal.classList.contains("is-open")) closeHistory();
  });
}

function renderTicker() {
  const cards = DATA.market.tickers.map((item) => `
    <div class="ticker-card">
      <div class="ticker-name">${item.name}</div>
      <div class="ticker-value">${Number(item.value).toFixed(2)}</div>
      <div class="ticker-change ${directionClass(item.pct)}">${signed(item.pct)}</div>
      <div class="ticker-amount">成交额 ${item.amountYi}亿（相较昨日${item.amountDirection}${item.amountChangeYi}亿）</div>
    </div>`).join("");
  const controls = DATA.market.tickers.map((_, index) => `<button class="ticker-control" type="button" aria-label="切换指数${index + 1}"></button>`).join("");
  return `
    <aside class="market-rotator">
      <strong>今日指数轮动</strong>
      <div class="ticker-window">${cards}</div>
      <div class="ticker-controls">${controls}</div>
    </aside>`;
}

function bindTickerControls() {
  const rotator = document.querySelector(".market-rotator");
  if (!rotator) return;

  const cards = Array.from(rotator.querySelectorAll(".ticker-card"));
  const controls = Array.from(rotator.querySelectorAll(".ticker-control"));
  const setActive = (activeIndex) => {
    rotator.classList.add("manual");
    cards.forEach((card, index) => card.classList.toggle("is-active", index === activeIndex));
    controls.forEach((control, index) => control.classList.toggle("is-active", index === activeIndex));
  };

  controls.forEach((control, index) => {
    control.addEventListener("click", () => setActive(index));
    control.addEventListener("focus", () => setActive(index));
  });
}

function bindCalendarTabs() {
  const panel = document.querySelector(".calendar-switch-panel");
  if (!panel) return;
  const tabs = Array.from(panel.querySelectorAll(".calendar-tab"));
  const panes = Array.from(panel.querySelectorAll(".calendar-month"));
  tabs.forEach((tabButton) => {
    tabButton.addEventListener("click", () => {
      const target = tabButton.dataset.month;
      tabs.forEach((item) => item.classList.toggle("is-active", item === tabButton));
      tabs.forEach((item) => item.setAttribute("aria-selected", item === tabButton ? "true" : "false"));
      panes.forEach((pane) => pane.classList.toggle("is-active", pane.dataset.month === target));
    });
  });
}

function chinaToday() {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(new Date()).reduce((acc, part) => {
    acc[part.type] = part.value;
    return acc;
  }, {});
  return `${parts.year}-${parts.month}-${parts.day}`;
}

function chinaTradingMinutes() {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: "Asia/Shanghai",
    weekday: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    hourCycle: "h23",
  }).formatToParts(new Date()).reduce((acc, part) => {
    acc[part.type] = part.value;
    return acc;
  }, {});
  const weekday = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].indexOf(parts.weekday);
  return { weekday, minutes: Number(parts.hour) * 60 + Number(parts.minute) };
}

function isAshareTradingTime() {
  const { weekday, minutes } = chinaTradingMinutes();
  if (weekday <= 0 || weekday >= 6) return false;
  return (minutes >= 9 * 60 + 30 && minutes <= 11 * 60 + 30) || (minutes >= 13 * 60 && minutes <= 15 * 60);
}

function isAshareTradingDay() {
  const { weekday } = chinaTradingMinutes();
  return weekday > 0 && weekday < 6;
}

function msUntilNextAshareSession() {
  const { weekday, minutes } = chinaTradingMinutes();
  if (weekday <= 0 || weekday >= 6) return null;
  const morningStart = 9 * 60 + 30;
  const morningEnd = 11 * 60 + 30;
  const afternoonStart = 13 * 60;
  if (minutes < morningStart) return Math.max(1000, (morningStart - minutes) * 60 * 1000);
  if (minutes > morningEnd && minutes < afternoonStart) return Math.max(1000, (afternoonStart - minutes) * 60 * 1000);
  return null;
}

function stopEmotionPolling() {
  if (!emotionPollingTimer) return;
  if (emotionPollingMode === "interval") window.clearInterval(emotionPollingTimer);
  else window.clearTimeout(emotionPollingTimer);
  emotionPollingTimer = null;
  emotionPollingMode = "";
}

function queueNextEmotionSession() {
  const delay = msUntilNextAshareSession();
  if (delay === null) return;
  emotionPollingMode = "timeout";
  emotionPollingTimer = window.setTimeout(() => {
    emotionPollingTimer = null;
    emotionPollingMode = "";
    maybeStartEmotionPolling();
  }, delay);
}

function applyEmotionClasses(node, emotion) {
  EMOTION_TONES.forEach((tone) => node.classList.remove(`emotion-${tone}`));
  node.classList.add(`emotion-${emotion.tone || "neutral"}`);
  node.classList.add("has-emotion");
  const color = emotionColor(emotion.score);
  if (color) node.style.setProperty("--emotion-color", color);
}

function updateCalendarEmotion(date, emotion) {
  const normalized = normalizeEmotion(emotion);
  if (!normalized) return;
  document.querySelectorAll(`[data-date="${date}"]`).forEach((node) => {
    applyEmotionClasses(node, normalized);
    let label = node.querySelector(".day-emotion");
    if (!label) {
      label = document.createElement("div");
      label.className = "day-emotion";
      const dateNode = node.querySelector(".date-num");
      if (dateNode) dateNode.insertAdjacentElement("afterend", label);
      else node.prepend(label);
    }
    label.className = `day-emotion emotion-${normalized.tone || "neutral"}`;
    label.innerHTML = `情绪: <span class="emotion-level-text">${normalized.level}</span>`;
    let score = node.querySelector(".day-emotion-score");
    if (!score) {
      score = document.createElement("div");
      score.className = "day-emotion-score";
      node.append(score);
    }
    score.innerHTML = renderSevenSegmentNumber(normalized.score);
  });
}

function updateEmotionPanel(emotion) {
  const normalized = normalizeEmotion(emotion);
  if (!normalized) return;
  let panel = document.querySelector(".emotion-panel");
  if (!panel) {
    const article = document.querySelector(".article.review-modules");
    if (article) {
      article.insertAdjacentHTML("beforebegin", renderEmotionPanel(normalized));
      panel = document.querySelector(".emotion-panel");
    }
  }
  if (!panel) return;
  applyEmotionClasses(panel, normalized);
  const value = panel.querySelector(".emotion-score-value");
  if (value) value.innerHTML = renderSevenSegmentNumber(normalized.score);
  const level = panel.querySelector(".emotion-level-text");
  if (level) level.textContent = normalized.level;
  const ar = panel.querySelector('[data-emotion-metric="ar"]');
  const br = panel.querySelector('[data-emotion-metric="br"]');
  const period = panel.querySelector('[data-emotion-metric="period"]');
  if (ar) ar.textContent = normalized.ar ?? "-";
  if (br) br.textContent = normalized.br ?? "-";
  if (period) period.textContent = normalized.period ?? "-";
}

function applyLiveEmotion(date, emotion) {
  updateCalendarEmotion(date, emotion);
  if (document.body.dataset.page === "detail" && document.body.dataset.date === date) {
    updateEmotionPanel(emotion);
  }
}

async function fetchLiveEmotion(date, options = {}) {
  let lastError = null;
  let fallbackPayload = null;
  const params = new URLSearchParams({ date });
  if (options.snapshot) params.set("snapshot", "1");
  for (const baseUrl of EMOTION_API_URLS) {
    try {
      const response = await fetch(`${baseUrl}?${params.toString()}`, { cache: "no-store" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const payload = await response.json();
      if (!payload || typeof payload !== "object" || !("active" in payload)) {
        throw new Error("unexpected payload");
      }
      if (normalizeEmotion(payload.emotion)) return payload;
      fallbackPayload = fallbackPayload || payload;
    } catch (error) {
      lastError = error;
    }
  }
  if (fallbackPayload) return fallbackPayload;
  throw lastError || new Error("emotion api unavailable");
}

function maybeStartEmotionPolling() {
  stopEmotionPolling();
  const today = chinaToday();
  const page = document.body.dataset.page || "home";
  const targetDate = page === "detail" ? document.body.dataset.date : today;
  if (page === "premarket-detail" || targetDate !== today) return;
  if (!document.querySelector(`[data-date="${today}"]`) && page !== "detail") return;
  if (!isAshareTradingDay()) return;

  const refreshOnce = async (snapshot = false) => {
    const payload = await fetchLiveEmotion(today, { snapshot });
    if (payload.emotion) applyLiveEmotion(today, payload.emotion);
    return payload;
  };

  if (!isAshareTradingTime()) {
    refreshOnce(true).catch(() => {});
    queueNextEmotionSession();
    return;
  }

  let failures = 0;
  const poll = async () => {
    if (!isAshareTradingTime()) {
      refreshOnce(true).catch(() => {});
      stopEmotionPolling();
      queueNextEmotionSession();
      return;
    }
    try {
      const payload = await refreshOnce(false);
      if (!payload.active) {
        stopEmotionPolling();
        return;
      }
      failures = payload.emotion ? 0 : failures + 1;
      if (failures >= 6) failures = 0;
    } catch (error) {
      failures += 1;
      if (failures >= 6) failures = 0;
    }
  };
  poll();
  emotionPollingMode = "interval";
  emotionPollingTimer = window.setInterval(poll, EMOTION_REFRESH_MS);
}

function renderCalendar() {
  const weekdays = ["周一", "周二", "周三", "周四", "周五"].map((day) => `<div class="weekday">${day}</div>`).join("");
  const calendarMonths = DATA.calendar || [];
  const activeMonth = calendarMonths.length ? calendarMonths[calendarMonths.length - 1].month : "";
  const tabs = calendarMonths.map((month) => {
    const active = month.month === activeMonth ? " is-active" : "";
    const selected = month.month === activeMonth ? "true" : "false";
    const label = `${Number(month.month.slice(5, 7))}月`;
    return `<button class="calendar-tab${active}" type="button" data-month="${month.month}" aria-selected="${selected}">${label}</button>`;
  }).join("");
  const months = calendarMonths.map((month) => {
    const active = month.month === activeMonth ? " is-active" : "";
    const days = month.days.map((item) => {
      if (item.blank) return `<div class="blank-day"></div>`;
      const classes = ["day"];
      if (item.hasReview) classes.push("has-review");
      if (item.hasPremarket) classes.push("has-premarket");
      if (item.emotion && item.emotion.score !== undefined) classes.push("has-emotion");
      if (item.emotion && item.emotion.tone) classes.push(`emotion-${item.emotion.tone}`);
      const content = `<div class="date-num">${item.day}</div>`;
      const dayContent = `${content}${renderEmotionLine(item.emotion)}`;
      const emotionStyle = emotionStyleAttr(item.emotion);
      if (item.hasReview) return `<a class="${classes.join(" ")}"${emotionStyle} data-date="${item.date}" ${pageLinkAttrs(detailHref(item.date))}>${dayContent}</a>`;
      if (item.hasPremarket) return `<a class="${classes.join(" ")}"${emotionStyle} data-date="${item.date}" ${pageLinkAttrs(premarketHref(item.date))}>${dayContent}</a>`;
      return `<div class="${classes.join(" ")}"${emotionStyle} data-date="${item.date}">${dayContent}</div>`;
    }).join("");
    return `
      <div class="calendar-month${active}" data-month="${month.month}">
        <h3>${month.title}</h3>
        <div class="calendar">${weekdays}${days}</div>
      </div>`;
  }).join("");
  return `
    <section id="calendar" class="panel calendar-switch-panel">
      <h2>复盘日历</h2>
      <div class="calendar-tabs" role="tablist" aria-label="月份切换">${tabs}</div>
      <div class="calendar-months">${months}</div>
    </section>`;
}

function renderReviewList() {
  return DATA.reviews.slice().reverse().slice(0, 9).map((item) => {
    return `
      <a class="review-link" ${pageLinkAttrs(detailHref(item.date))}>
        <strong>${item.title}</strong>
        <p>${item.summary}</p>
        <span class="badge">${dateLabel(item)}</span>
      </a>`;
  }).join("");
}

function renderPremarketList() {
  const plans = DATA.premarketPlans || [];
  if (!plans.length) return `<p class="subtitle">暂无盘前策略文件。</p>`;
  return plans.slice().reverse().slice(0, 9).map((item) => `
      <a class="review-link premarket-link" ${pageLinkAttrs(premarketHref(item.date))}>
        <strong>${item.title}</strong>
        <p>${item.summary}</p>
        <span class="badge">盘前 · ${dateLabel(item)}</span>
      </a>`).join("");
}

function renderArchivePanel() {
  return `
      <section id="reviews" class="panel review-mosaic-panel archive-switch-panel">
        <div class="archive-tabs" role="tablist" aria-label="内容类型">
          <button class="archive-tab archive-tab-premarket is-active" type="button" data-target="premarket" aria-selected="true">
            <span>盘前策略</span>
            <h2>盘前策略</h2>
          </button>
          <button class="archive-tab archive-tab-review" type="button" data-target="reviews" aria-selected="false">
            <span>每日复盘</span>
            <h2>每日复盘</h2>
          </button>
        </div>
        <div class="archive-pane is-active" data-pane="premarket">
          <div class="review-list review-grid-3x3">${renderPremarketList()}</div>
        </div>
        <div class="archive-pane" data-pane="reviews">
          <div class="review-list review-grid-3x3">${renderReviewList()}</div>
        </div>
      </section>`;
}

function renderDecisionToolsPanel() {
  return `
      <section id="tools" class="panel decision-tools-panel">
        <a class="tool-card-primary main-uptrend-card" href="workspace/site/tools/main-uptrend-decision.html">
          <span>主升决策模型</span>
          <h2>主升行情决策驾驶舱</h2>
          <p>先判市场阶段，再识别主线强度，最后筛选候选股票；把主升行情拆成市场、主线、个股和风险四层。</p>
          <strong class="nav-pill">进入主升决策</strong>
        </a>
      </section>`;
}

function bindArchiveTabs() {
  const panel = document.querySelector(".archive-switch-panel");
  if (!panel) return;
  const tabs = Array.from(panel.querySelectorAll(".archive-tab"));
  const panes = Array.from(panel.querySelectorAll(".archive-pane"));
  const activate = (target) => {
    tabs.forEach((item) => {
      const isActive = item.dataset.target === target;
      item.classList.toggle("is-active", isActive);
      item.setAttribute("aria-selected", isActive ? "true" : "false");
    });
    panes.forEach((pane) => pane.classList.toggle("is-active", pane.dataset.pane === target));
  };
  const activateFromHash = () => {
    if (window.location.hash === "#reviews") activate("reviews");
    if (window.location.hash === "#premarket") activate("premarket");
  };
  tabs.forEach((tabButton) => {
    tabButton.addEventListener("click", () => {
      activate(tabButton.dataset.target);
    });
  });
  activateFromHash();
  window.addEventListener("hashchange", activateFromHash);
}

function renderHome() {
  const latest = byDate(DATA.site.latestDate) || DATA.reviews[DATA.reviews.length - 1];
  document.title = "小蟹量化决策模型 · A股复盘";
  document.body.innerHTML = `
    ${renderNavbar("")}
    ${renderHistoryDock()}
    <main class="shell">
      <section id="home" class="hero">
        <p class="kicker">A 股每日复盘中枢</p>
        <h1>${DATA.site.title}</h1>
        <p class="subtitle">${DATA.site.subtitle}</p>
        <div class="badge-row"><span class="badge primary">共 ${DATA.reviews.length} 篇复盘</span><span class="badge">共 ${(DATA.premarketPlans || []).length} 篇盘前</span><span class="badge">最新 ${dateLabel(latest)}</span></div>
      </section>
      <section id="latest" class="panel latest-card">
        <div class="card">
          <strong>最近一次复盘</strong>
          <h2>${latest.title}</h2>
          <p class="subtitle">${latest.summary}</p>
          <a class="nav-pill" ${pageLinkAttrs(detailHref(latest.date))}>进入今日复盘</a>
        </div>
        ${renderTicker()}
      </section>
      ${renderDecisionToolsPanel()}
      ${renderCalendar()}
      ${renderArchivePanel()}
    </main>
    ${renderFooter()}`;
  bindTickerControls();
  bindCalendarTabs();
  bindArchiveTabs();
  bindHistoryDock();
  setupCustomScroll();
  maybeStartEmotionPolling();
}

function renderPremarketDetail() {
  const date = document.body.dataset.date;
  const plan = premarketByDate(date);
  if (!plan) {
    document.body.innerHTML = `${renderNavbar("../../../")}<main class="shell"><p class="loading">未找到该日盘前策略数据。</p></main>${renderFooter()}`;
    return;
  }
  document.title = `${plan.title} · 盘前策略`;
  document.body.innerHTML = `
    ${renderNavbar("../../../")}
    ${renderHistoryDock()}
    <main class="shell">
      <section class="hero premarket-hero">
        <p class="kicker">盘前策略</p>
        <h1>${plan.title}</h1>
        <p class="subtitle">开盘前建立主线假设、触发条件、失效条件和股票池动作，盘后用于回测预测正确率。</p>
        <div class="badge-row"><span class="badge primary">主线推演</span><span class="badge">预测命题</span><span class="badge">股票池动作</span><span class="badge">交易纪律</span></div>
      </section>
      <article class="article review-modules premarket-article">${plan.moduleHtml || plan.articleHtml}</article>
    </main>
    ${renderFooter()}`;
  normalizeTableColumnCounts();
  bindHistoryDock();
  setupCustomScroll();
}

function renderDetail() {
  const date = document.body.dataset.date;
  const review = byDate(date);
  const index = DATA.reviews.findIndex((item) => item.date === date);
  if (!review) {
    document.body.innerHTML = `${renderNavbar("../../../")}<main class="shell"><p class="loading">未找到该日复盘数据。</p></main>${renderFooter()}`;
    return;
  }
  document.title = `${review.title} · A股复盘`;
  document.body.innerHTML = `
    ${renderNavbar("../../../")}
    ${renderHistoryDock()}
    <main class="shell">
      <section class="hero">
        <h1>${review.title}</h1>
        <p class="subtitle">趋势优先，主线跟踪，股票池复盘。</p>
        <div class="badge-row"><span class="badge primary">涨停板复盘</span><span class="badge">持有跟踪</span><span class="badge">盘中回看</span><span class="badge">主线轮动</span></div>
      </section>
      ${renderEmotionPanel(review.emotion)}
      <article class="article review-modules">${review.moduleHtml || review.articleHtml}</article>
    </main>
    ${renderFooter()}`;
  normalizeTableColumnCounts();
  bindHistoryDock();
  setupCustomScroll();
  maybeStartEmotionPolling();
}

if (!DATA) {
  document.body.innerHTML = '<main class="shell"><p class="loading">数据层未加载，请检查 backend/review-data.js。</p></main>';
} else if (document.body.dataset.page === "detail") {
  renderDetail();
} else if (document.body.dataset.page === "premarket-detail") {
  renderPremarketDetail();
} else {
  renderHome();
}
