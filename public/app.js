(() => {
  const state = {
    currentData: null,
    selectedChannel: "all",
    onlyImages: false,
  };

  const $ = (id) => document.getElementById(id);

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function pctClass(val) {
    if (val > 0) return "up";
    if (val < 0) return "down";
    return "flat";
  }

  function formatPct(val) {
    const n = Number(val || 0);
    return `${n > 0 ? "+" : ""}${n.toFixed(2)}%`;
  }

  function renderSparkline(points, isUp) {
    if (!points || points.length < 2) return "";
    const w = 96;
    const h = 36;
    const min = Math.min(...points);
    const max = Math.max(...points);
    const range = max - min || 1;
    const coords = points.map((v, i) => {
      const x = (i / (points.length - 1)) * w;
      const y = h - 3 - ((v - min) / range) * (h - 6);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    });
    const stroke = isUp ? "var(--up)" : "var(--down)";
    return `
      <svg class="sparkline" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true">
        <polyline fill="none" stroke="${stroke}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" points="${coords.join(" ")}" />
      </svg>
    `;
  }

  function renderIndices(indices) {
    const el = $("indices-grid");
    el.innerHTML = (indices || [])
      .map((item) => {
        if (item.error) {
          return `
            <article class="index-card">
              <div class="index-top">
                <div>
                  <div class="index-name">${escapeHtml(item.name)}</div>
                  <div class="index-code">${escapeHtml(item.code)}</div>
                </div>
              </div>
              <div class="muted">获取失败：${escapeHtml(item.error)}</div>
            </article>
          `;
        }
        const cls = pctClass(item.change_pct);
        const above = item.above_ma10;
        const maBadge =
          above === true
            ? `<span class="ma10-pill yes">在10日线上</span>`
            : above === false
            ? `<span class="ma10-pill no">跌破10日线</span>`
            : `<span class="ma10-pill na">-</span>`;
        const maInfo =
          item.ma10 != null
            ? `MA10: ${Number(item.ma10).toFixed(2)} (${formatPct(item.ma10_diff_pct)})`
            : `成交 ${Number(item.amount_yi || 0).toLocaleString()} 亿`;
        return `
          <article class="index-card" title="${escapeHtml(item.desc || "")}">
            <div class="index-top">
              <div>
                <div class="index-name">${escapeHtml(item.name)}</div>
                <div class="index-code">${escapeHtml(item.code)} · ${escapeHtml(item.trade_date || "")}</div>
              </div>
              <span class="index-pct ${cls}">${formatPct(item.change_pct)}</span>
            </div>
            <div class="index-main">
              <div>
                <div class="index-close ${cls}">${Number(item.close).toFixed(2)}</div>
                <div class="index-amount">成交 ${Number(item.amount_yi || 0).toLocaleString()} 亿</div>
              </div>
              ${renderSparkline(item.sparkline, item.change_pct >= 0)}
            </div>
            <div class="ma10-status-row">
              <span class="muted">${escapeHtml(maInfo)}</span>
              ${maBadge}
            </div>
          </article>
        `;
      })
      .join("");
  }

  function renderMa10Matrix(matrix) {
    const thead = $("ma10-head");
    const tbody = $("ma10-body");
    const cols = matrix?.columns || [];
    const rows = matrix?.rows || [];

    if (!cols.length || !rows.length) {
      thead.innerHTML = "";
      tbody.innerHTML = `<tr><td class="muted">暂无 10 日线矩阵数据</td></tr>`;
      return;
    }

    thead.innerHTML = `
      <tr>
        <th>日期</th>
        ${cols
          .map(
            (c) =>
              `<th>${escapeHtml(c.name)}<br /><span class="muted" style="font-weight:400;">在10日线上</span></th>`
          )
          .join("")}
      </tr>
    `;

    tbody.innerHTML = rows
      .map((r) => {
        const tds = cols
          .map((c) => {
            const cell = r.cells?.[c.code];
            if (!cell) {
              return `<td><span class="ma10-pill na">-</span></td>`;
            }
            const yes = Boolean(cell.above_ma10);
            const tip = `收盘 ${Number(cell.close).toFixed(2)} / MA10 ${Number(cell.ma10).toFixed(2)} (${formatPct(cell.diff_pct)})`;
            return `<td title="${escapeHtml(tip)}"><span class="ma10-pill ${yes ? "yes" : "no"}">${yes ? "是" : "否"}</span></td>`;
          })
          .join("");
        return `
          <tr>
            <td>${escapeHtml(r.label)}</td>
            ${tds}
          </tr>
        `;
      })
      .join("");
  }

  function renderAiReport(ai) {
    const meta = $("ai-meta");
    const brief = $("ai-brief-box");
    const themesEl = $("themes-grid");
    const insightsWrap = $("image-insights-wrap");
    const insightsGrid = $("image-insights-grid");

    if (!ai) {
      brief.textContent = "暂无 AI 分析数据。";
      return;
    }

    const statusMap = {
      ok: `${ai.model} · 已完成`,
      partial: `${ai.model} · 部分完成`,
      skipped_no_key: "未配置 GEMINI_API_KEY",
      empty: "无消息可分析",
    };
    meta.textContent = statusMap[ai.status] || ai.model || "Gemini";
    brief.textContent = ai.daily_brief || "暂无今日总览。";

    const themes = ai.themes || [];
    themesEl.innerHTML = themes
      .map(
        (t) => `
        <article class="theme-card">
          <div class="theme-title">${escapeHtml(t.name)}</div>
          <p class="theme-logic">${escapeHtml(t.logic)}</p>
          <div class="tag-row">
            ${(t.tickers || []).map((tk) => `<span class="tag">${escapeHtml(tk)}</span>`).join("")}
          </div>
        </article>
      `
      )
      .join("");

    const insights = ai.image_insights || [];
    if (insights.length > 0) {
      insightsWrap.hidden = false;
      insightsGrid.innerHTML = insights
        .map((ins) => {
          const thumb = (ins.images || [])[0] || "";
          return `
            <article class="insight-card">
              ${
                thumb
                  ? `<img class="insight-thumb" src="${escapeHtml(thumb)}" alt="${escapeHtml(ins.title)}" loading="lazy" data-full="${escapeHtml(thumb)}" />`
                  : `<div class="insight-thumb"></div>`
              }
              <div class="insight-body">
                <h4>${escapeHtml(ins.title)} <span class="tag">${escapeHtml(ins.category || "图表")}</span></h4>
                <div class="muted" style="font-size:12px;">
                  ${escapeHtml(ins.channel_name)} · ${escapeHtml(ins.published_at)} ·
                  <a class="msg-link" href="${escapeHtml(ins.url)}" target="_blank" rel="noopener">原文↗</a>
                </div>
                <ul>
                  ${(ins.key_points || []).map((p) => `<li>${escapeHtml(p)}</li>`).join("")}
                </ul>
                <div class="tag-row">
                  ${(ins.tickers || []).map((tk) => `<span class="tag">${escapeHtml(tk)}</span>`).join("")}
                </div>
              </div>
            </article>
          `;
        })
        .join("");
    } else {
      insightsWrap.hidden = true;
      insightsGrid.innerHTML = "";
    }
  }

  function renderHotStocks(stocks) {
    const tbody = $("hot-stocks-body");
    if (!stocks || !stocks.length) {
      tbody.innerHTML = `<tr><td colspan="4" class="muted">暂无热股数据</td></tr>`;
      return;
    }
    tbody.innerHTML = stocks
      .map((s) => {
        const cls = pctClass(s.change_pct);
        return `
          <tr class="stock-row-clickable" title="点击展开/收起异动原因">
            <td class="num muted">${s.rank}</td>
            <td>
              <div>
                <span class="stock-name">${escapeHtml(s.name)}</span>
                <span class="stock-code">${escapeHtml(s.code)}</span>
              </div>
              ${s.analyse ? `<div class="stock-analyse">${escapeHtml(s.analyse)}</div>` : ""}
            </td>
            <td class="num ${cls}"><strong>${formatPct(s.change_pct)}</strong></td>
            <td class="num muted">${Number(s.hot_score_wan || 0).toFixed(1)}</td>
          </tr>
        `;
      })
      .join("");

    tbody.querySelectorAll(".stock-row-clickable").forEach((tr) => {
      tr.addEventListener("click", () => tr.classList.toggle("expanded"));
    });
  }

  function renderTopTurnover(topTurnover) {
    const summaryEl = $("turnover-summary");
    const tbody = $("turnover-body");
    const sum = topTurnover?.summary || {};
    const stocks = topTurnover?.stocks || [];

    if (stocks.length) {
      const cls = pctClass(sum.avg_change_pct);
      summaryEl.innerHTML = `总计 ${sum.total_amount_yi ?? "-"} 亿 · 均值 <strong class="${cls}">${formatPct(sum.avg_change_pct)}</strong> (涨${sum.up_count ?? 0}/跌${sum.down_count ?? 0})`;
    } else {
      summaryEl.textContent = "暂无数据";
    }

    tbody.innerHTML = stocks.length
      ? stocks
          .map((s) => {
            const cls = pctClass(s.change_pct);
            return `
              <tr>
                <td class="num muted">${s.rank}</td>
                <td>
                  <span class="stock-name">${escapeHtml(s.name)}</span>
                  <span class="stock-code">${escapeHtml(s.code)}</span>
                </td>
                <td class="muted">${escapeHtml(s.industry || "-")}</td>
                <td class="num ${cls}"><strong>${formatPct(s.change_pct)}</strong></td>
                <td class="num">${Number(s.amount_yi || 0).toFixed(2)}</td>
              </tr>
            `;
          })
          .join("")
      : `<tr><td colspan="5" class="muted">暂无成交额前 20 数据</td></tr>`;
  }

  function renderTelegramSection(tg) {
    const stats = tg?.stats || {};
    const totalAds = (stats.rule_filtered_ads || 0) + (stats.ai_filtered_ads || 0);
    $("tg-stats").textContent = `保留 ${stats.kept_messages ?? 0} 条 · 含图 ${stats.total_images ?? 0} 张 · 已筛除广告 ${totalAds} 条`;

    const tabsEl = $("channel-tabs");
    const channels = tg?.channels || [];
    const tabs = [{ id: "all", name: "全部频道" }, ...channels.map((c) => ({ id: c.id, name: c.name }))];
    tabsEl.innerHTML = tabs
      .map(
        (t) =>
          `<button class="tab-btn ${state.selectedChannel === t.id ? "active" : ""}" data-ch="${escapeHtml(t.id)}">${escapeHtml(t.name)}</button>`
      )
      .join("");

    tabsEl.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.selectedChannel = btn.dataset.ch;
        renderTelegramSection(tg);
      });
    });

    const listEl = $("messages-list");
    let msgs = tg?.messages || [];
    if (state.selectedChannel !== "all") {
      msgs = msgs.filter((m) => m.channel_id === state.selectedChannel);
    }
    if (state.onlyImages) {
      msgs = msgs.filter((m) => (m.images || []).length > 0);
    }

    if (!msgs.length) {
      listEl.innerHTML = `<div class="msg-card muted">当前筛选条件下暂无消息。</div>`;
      return;
    }

    listEl.innerHTML = msgs
      .map((m) => {
        const imgsHtml = (m.images || [])
          .map(
            (url) =>
              `<img class="msg-img" src="${escapeHtml(url)}" alt="频道图片" loading="lazy" data-full="${escapeHtml(url)}" />`
          )
          .join("");
        return `
          <article class="msg-card">
            <div class="msg-head">
              <div class="msg-source">
                <span class="msg-channel">${escapeHtml(m.channel_name)}</span>
                ${m.ai_tag ? `<span class="tag">${escapeHtml(m.ai_tag)}</span>` : ""}
                <span class="muted">${escapeHtml(m.published_at)}</span>
              </div>
              <a class="msg-link" href="${escapeHtml(m.url)}" target="_blank" rel="noopener">Telegram 原文 ↗</a>
            </div>
            ${m.ai_summary ? `<p class="msg-summary">${escapeHtml(m.ai_summary)}</p>` : ""}
            ${m.text ? `<p class="msg-text">${escapeHtml(m.text)}</p>` : ""}
            ${imgsHtml ? `<div class="msg-images">${imgsHtml}</div>` : ""}
          </article>
        `;
      })
      .join("");
  }

  function renderPage(data) {
    state.currentData = data;
    $("meta-updated").textContent = `复盘日期：${data.date} · 更新于 ${data.generated_at}`;
    renderIndices(data.market?.ths_indices);
    renderMa10Matrix(data.market?.ma10_matrix);
    renderAiReport(data.telegram?.ai_report);
    renderHotStocks(data.market?.ths_hot_stocks);
    renderTopTurnover(data.market?.top_turnover);
    renderTelegramSection(data.telegram);
  }

  async function loadDate(dateStr) {
    try {
      const resp = await fetch(`./data/${dateStr}.json?t=${Date.now()}`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      renderPage(data);
    } catch (err) {
      $("meta-updated").textContent = `加载 ${dateStr} 数据失败：${err.message}`;
    }
  }

  function initTheme() {
    const saved = localStorage.getItem("senbo-theme");
    if (saved) document.documentElement.setAttribute("data-theme", saved);
    $("theme-toggle").addEventListener("click", () => {
      const current = document.documentElement.getAttribute("data-theme");
      const next = current === "light" ? "dark" : "light";
      document.documentElement.setAttribute("data-theme", next);
      localStorage.setItem("senbo-theme", next);
    });
  }

  function initLightbox() {
    const box = $("lightbox");
    const img = $("lightbox-img");
    document.body.addEventListener("click", (e) => {
      const target = e.target.closest("[data-full]");
      if (target) {
        img.src = target.getAttribute("data-full");
        box.hidden = false;
      }
    });
    const close = () => {
      box.hidden = true;
      img.src = "";
    };
    $("lightbox-close").addEventListener("click", close);
    box.addEventListener("click", (e) => {
      if (e.target === box) close();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !box.hidden) close();
    });
  }

  function syncTopbarHeight() {
    const header = document.querySelector(".topbar");
    if (header) {
      document.documentElement.style.setProperty("--topbar-height", `${header.offsetHeight}px`);
    }
  }

  async function init() {
    syncTopbarHeight();
    window.addEventListener("resize", syncTopbarHeight);
    initTheme();
    initLightbox();

    $("only-images-toggle").addEventListener("change", (e) => {
      state.onlyImages = e.target.checked;
      if (state.currentData) renderTelegramSection(state.currentData.telegram);
    });

    try {
      const resp = await fetch(`./data/index.json?t=${Date.now()}`);
      if (!resp.ok) throw new Error("未找到历史索引 index.json");
      const idx = await resp.json();
      const select = $("date-select");
      select.innerHTML = (idx.dates || [])
        .map((d) => `<option value="${escapeHtml(d)}">${escapeHtml(d)}</option>`)
        .join("");
      select.addEventListener("change", () => loadDate(select.value));
      if (idx.latest) {
        select.value = idx.latest;
        await loadDate(idx.latest);
      }
    } catch (err) {
      $("meta-updated").textContent = `初始化失败：${err.message}（请先运行 python3 scripts/fetch_daily.py）`;
    }
  }

  init();
})();
