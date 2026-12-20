/**
 * Andrea Ravalli Portfolio Hub — Production Controller (CSP-Strict, Safe DOM APIs)
 * Styled after hyperliquid_bot landing page:
 *  - DaisyUI v5 theme switcher (night, abyss, dim, corporate)
 *  - Verified eToro data, benchmarks, computed gauges & real peak-to-trough drawdowns
 *  - Dedicated Referrals & Perks section (eToro, Pulsar Money, Nomadz)
 *  - Zero innerHTML, zero eval, no client-side secrets or fake traffic seeds
 */
(function () {
  "use strict";

  const ALLOWED_THEMES = ["night", "abyss", "dim", "corporate"];
  const LIGHT_THEMES = new Set(["corporate"]);
  const THEME_STORAGE_KEY = "ar_hub_theme";

  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const CHART_PALETTE = ["#10b981", "#38bdf8", "#f59e0b", "#8b5cf6", "#ec4899", "#f97316", "#64748b"];

  const dataNode = document.getElementById("portfolio-data");
  if (!dataNode) return;
  const DATA = JSON.parse(dataNode.textContent || "{}");

  const state = {
    gaugePeriod: "3Y",
    perfMode: "annual",
    holdingFilter: "ALL",
    holdingView: "cards",
    adminChartsReady: false,
    charts: {},
  };

  function el(tag, attrs, children) {
    const node = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        if (k === "className") {
          node.className = attrs[k];
        } else if (k === "text") {
          node.textContent = attrs[k];
        } else if (k === "style" && typeof attrs[k] === "object") {
          Object.assign(node.style, attrs[k]);
        } else {
          node.setAttribute(k, String(attrs[k]));
        }
      });
    }
    if (Array.isArray(children)) {
      children.forEach(function (c) {
        if (c === null || c === undefined) return;
        if (typeof c === "string" || typeof c === "number") {
          node.appendChild(document.createTextNode(String(c)));
        } else {
          node.appendChild(c);
        }
      });
    }
    return node;
  }

  function sanitizeHref(url) {
    const s = String(url || "").trim();
    if (!s) return "#";
    if (s.startsWith("#") || s.startsWith("./") || (s.startsWith("/") && !s.startsWith("//"))) return s;
    try {
      const parsed = new URL(s);
      if (parsed.protocol === "https:" || parsed.protocol === "http:") {
        return parsed.href;
      }
    } catch (_) {
      return "#";
    }
    return "#";
  }

  function createLogoImg(ticker, className, fallbackText) {
    const img = el("img", {
      src: "./assets/logos/" + encodeURIComponent(String(ticker || "")) + ".png",
      alt: String(ticker || ""),
      className: className,
      loading: "lazy",
    });
    img.addEventListener("error", function () {
      if (fallbackText) {
        const badge = el("span", {
          className: className + " grid place-items-center text-sm",
          text: fallbackText,
        });
        img.replaceWith(badge);
      } else {
        img.style.display = "none";
      }
    });
    return img;
  }

  function getChartColors() {
    const theme = document.documentElement.getAttribute("data-theme") || "night";
    const isLight = LIGHT_THEMES.has(theme);
    return {
      text: isLight ? "#334155" : "#cbd5e1",
      muted: isLight ? "#64748b" : "#94a3b8",
      grid: isLight ? "rgba(15, 23, 42, 0.08)" : "rgba(255, 255, 255, 0.07)",
      border: isLight ? "#f8fafc" : "#1d232a",
    };
  }

  function destroyChart(id) {
    if (state.charts[id]) {
      state.charts[id].destroy();
      delete state.charts[id];
    }
  }

  function setActiveButton(container, attrName, activeValue, activeClass, inactiveClass) {
    if (!container) return;
    container.querySelectorAll("button[" + attrName + "]").forEach(function (btn) {
      const isMatch = btn.getAttribute(attrName) === activeValue;
      btn.classList.toggle(activeClass, isMatch);
      btn.classList.toggle(inactiveClass, !isMatch);
    });
  }

  // ── Theme Switcher ───────────────────────────────────────────────────────
  function applyTheme(theme) {
    const chosen = ALLOWED_THEMES.includes(theme) ? theme : "night";
    document.documentElement.setAttribute("data-theme", chosen);
    try {
      localStorage.setItem(THEME_STORAGE_KEY, chosen);
    } catch (_) {}
    renderPerfChart();
    renderSimulator();
    renderSeasonalityChart();
    renderAllocationCharts();
    if (state.adminChartsReady) {
      renderAdminCharts(true);
    }
  }

  function initTheme() {
    let saved = "night";
    try {
      saved = localStorage.getItem(THEME_STORAGE_KEY) || "night";
    } catch (_) {}
    const chosen = ALLOWED_THEMES.includes(saved) ? saved : "night";
    document.documentElement.setAttribute("data-theme", chosen);
    document.querySelectorAll("#theme-menu button[data-set-theme]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        applyTheme(btn.getAttribute("data-set-theme"));
        if (document.activeElement && document.activeElement.blur) {
          document.activeElement.blur();
        }
      });
    });
  }

  // ── View Switching (Investor Hub vs Creator Analytics) ───────────────────
  function switchView(view) {
    const isAnalytics = view === "analytics";
    document.getElementById("view-investor").classList.toggle("active", !isAnalytics);
    document.getElementById("view-analytics").classList.toggle("active", isAnalytics);
    const navBtn = document.getElementById("nav-analytics-btn");
    if (navBtn) {
      navBtn.classList.toggle("btn-active", isAnalytics);
      navBtn.classList.toggle("text-secondary", isAnalytics);
    }
    if (isAnalytics) {
      renderAdminDashboard();
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
  }

  function initNavigation() {
    document.querySelectorAll("[data-switch-view]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        switchView(btn.getAttribute("data-switch-view"));
      });
    });
    document.querySelectorAll("a[data-jump-view]").forEach(function (link) {
      link.addEventListener("click", function () {
        const targetView = link.getAttribute("data-jump-view");
        if (targetView) switchView(targetView);
      });
    });
  }

  // ── Hero & Profile Telemetry ─────────────────────────────────────────────
  function renderHeroAndProfile() {
    const h = DATA.hero || {};
    const p = DATA.profile || {};
    const m = DATA.meta || {};
    const d = DATA.dividends || {};

    document.getElementById("nav-sync-label").textContent = "Verified · " + (m.synced_at || "--");
    document.getElementById("hero-total-return").textContent = h.total_return_str || "--";
    document.getElementById("hero-holdings-count").textContent = (h.holdings_count || 0) + " Assets";
    document.getElementById("hero-copiers-sub").textContent = (p.copiers || 0) + " Active Copiers";
    document.getElementById("hero-prof-months").textContent =
      (h.profitable_months_pct || 0).toFixed(1) + "% (" + (h.profitable_months_count || 0) + "/" + (h.total_months || 0) + ")";
    document.getElementById("hero-prof-progress").value = h.profitable_months_pct || 0;
    document.getElementById("hero-cagr").textContent = h.cagr_str || "--";
    document.getElementById("hero-doubling").textContent = h.doubling_str || "--";
    document.getElementById("hero-ytd").textContent = h.ytd_2026_str || "--";
    const ytdLbl = document.getElementById("hero-ytd-label");
    if (ytdLbl && m.current_year) {
      ytdLbl.textContent = String(m.current_year) + " YTD Return";
    }
    document.getElementById("hero-div-yield").textContent = d.portfolio_yield_str || "--";
    document.getElementById("hero-div-sub").textContent = (d.payers_count || 0) + "/" + (d.total_holdings || 0) + " payers";
    document.getElementById("hero-synced-at").textContent = m.synced_at || "--";
    document.getElementById("hero-chip-risk").textContent = "Risk Score " + (p.risk_score || "--") + "/10";

    document.querySelectorAll(".faq-holdings-count").forEach(function (span) {
      span.textContent = String(h.holdings_count || 37);
    });

    const badges = [
      { label: "eToro Risk Score", val: (p.risk_score || "--") + " / 10", tone: "badge-warning" },
      { label: "Low-Leverage Allocation", val: (p.low_lev_pct || 100).toFixed(0) + "% (1x)", tone: "badge-success" },
      { label: "1Y Win Rate", val: (p.win_rate_1y || 0).toFixed(1) + "% (" + (p.trades_1y || 0) + " trades)", tone: "badge-info" },
      { label: "2Y Win Rate", val: (p.win_rate_2y || 0).toFixed(1) + "%", tone: "badge-info" },
      { label: "Profitable Months", val: (h.profitable_months_pct || 0).toFixed(1) + "%", tone: "badge-primary" },
      { label: "Exposure", val: (p.long_pct || 100).toFixed(0) + "% Long-Only", tone: "badge-success" },
      { label: "AUM Tier", val: p.aum_tier || "--", tone: "badge-outline" },
    ];
    const row = document.getElementById("profile-badges-row");
    row.replaceChildren();
    badges.forEach(function (b) {
      row.appendChild(
        el("span", { className: "badge badge-soft gap-1.5 py-3 px-3 text-xs " + b.tone }, [
          el("span", { className: "opacity-75", text: b.label + ":" }),
          el("strong", { className: "font-mono-num", text: b.val }),
        ])
      );
    });

    const p2vBadge = document.getElementById("dd-etoro-1y-badge");
    if (p2vBadge) {
      p2vBadge.textContent = "eToro 1Y Peak-to-Valley: " + Number(p.peak_to_valley_1y || 0).toFixed(2) + "%";
    }
    const seasonBadge = document.getElementById("seasonality-months-badge");
    if (seasonBadge && h.total_months) {
      seasonBadge.textContent = String(h.total_months) + " Months";
    }
  }

  // ── 8 Computed Gauge Metrics ─────────────────────────────────────────────
  function renderGauges() {
    const m = DATA.meta || {};
    const list = (DATA.gauges && DATA.gauges[state.gaugePeriod]) || [];
    const windowStr = state.gaugePeriod === "3Y" ? m.gauge_window_3y : m.gauge_window_all;
    document.getElementById("gauge-window-subtitle").textContent =
      "Computed from monthly returns (" + (windowStr || "") + ") vs S&P 500 Total Return (^SP500TR) with Rf = " + (m.rf_rate_pct || 4) + "%.";

    const grid = document.getElementById("gauge-cards-grid");
    grid.replaceChildren();
    list.forEach(function (g) {
      let pct = ((g.pos - g.min) / (g.max - g.min)) * 100;
      pct = Math.max(4, Math.min(96, pct));

      const track = el("div", {
        className: "gauge-track " + (g.inverse ? "gauge-track-inverse" : ""),
      }, [
        el("div", { className: "gauge-pin", style: { left: pct + "%" } }),
      ]);

      const card = el("div", { className: "card bg-base-200/75 border border-base-content/10 shadow-md hover:border-primary/40 transition-colors" }, [
        el("div", { className: "card-body p-4 justify-between gap-3" }, [
          el("div", null, [
            el("div", { className: "flex items-center justify-between gap-2" }, [
              el("span", { className: "text-xs font-bold uppercase tracking-wider text-base-content/65", text: g.name }),
              el("div", { className: "dropdown dropdown-end dropdown-hover" }, [
                el("div", { tabindex: "0", role: "button", className: "btn btn-ghost btn-xs btn-circle text-info", "aria-label": "Explain " + g.name, text: "i" }),
                el("div", { tabindex: "0", className: "dropdown-content z-40 w-64 rounded-xl bg-base-300 p-3 shadow-xl border border-base-content/15 text-xs space-y-2" }, [
                  el("div", { className: "font-bold text-base-content", text: g.name }),
                  el("p", { className: "text-base-content/75 leading-relaxed", text: g.meaning }),
                  el("p", { className: "text-success font-medium leading-relaxed", text: g.copier_takeaway }),
                ]),
              ]),
            ]),
            el("div", { className: "font-mono-num text-3xl font-extrabold mt-1", text: g.value }),
          ]),
          el("div", null, [
            track,
            el("div", { className: "flex justify-between text-[10px] font-mono-num text-base-content/55 mt-1.5" }, [
              el("span", { text: g.min }),
              el("span", { text: g.max }),
            ]),
            el("p", { className: "text-xs text-base-content/65 mt-1", text: g.desc }),
          ]),
        ]),
      ]);
      grid.appendChild(card);
    });
  }

  // ── Monthly Returns Matrix ───────────────────────────────────────────────
  function renderMonthlyMatrix() {
    const md = DATA.monthly_data || {};
    const years = Object.keys(md).sort(function (a, b) { return Number(b) - Number(a); });
    if (years.length > 0) {
      document.getElementById("matrix-range-badge").textContent = years[years.length - 1] + " – " + years[0];
    }
    const tbody = document.getElementById("matrix-table-body");
    tbody.replaceChildren();
    years.forEach(function (y) {
      const row = md[y] || {};
      const cells = [el("td", { className: "text-left font-bold", text: y })];
      MONTHS.forEach(function (mon) {
        const val = row[mon];
        if (val === null || val === undefined) {
          cells.push(el("td", { className: "text-base-content/25", text: "–" }));
        } else {
          const cls = val >= 0 ? "heatmap-cell heatmap-pos" : "heatmap-cell heatmap-neg";
          const txt = (val >= 0 ? "+" : "") + Number(val).toFixed(1) + "%";
          cells.push(el("td", null, [el("span", { className: cls, text: txt })]));
        }
      });
      const tot = Number(row.Total || 0);
      cells.push(
        el("td", {
          className: "text-right font-extrabold border-l border-base-content/10 " + (tot >= 0 ? "text-success" : "text-error"),
          text: (tot >= 0 ? "+" : "") + tot.toFixed(2) + "%",
        })
      );
      tbody.appendChild(el("tr", null, cells));
    });
  }

  // ── Verified Benchmark Cards & Chart ─────────────────────────────────────
  function renderBenchmarkCards() {
    const heroRet = Number((DATA.hero && DATA.hero.total_return_pct) || 0);
    const bm = DATA.benchmarks || {};
    const order = ["SPX_TR", "MSCI_WORLD", "EUROSTOXX50", "CHINA50"];
    const grid = document.getElementById("benchmark-cards-grid");
    grid.replaceChildren();
    order.forEach(function (key) {
      const b = bm[key];
      if (!b) return;
      const diff = heroRet - Number(b.cumulative_pct || 0);
      const diffStr = (diff >= 0 ? "+" : "") + diff.toFixed(1) + " pp";
      grid.appendChild(
        el("div", { className: "card bg-base-100 border border-base-content/10 shadow-md" }, [
          el("div", { className: "card-body p-4 flex-row items-center justify-between gap-3" }, [
            el("div", { className: "min-w-0" }, [
              el("div", { className: "text-sm font-bold leading-snug", text: "vs " + b.label }),
              el("div", { className: "text-xs text-base-content/60 leading-snug", text: b.sub }),
              el("div", { className: "text-[11px] font-mono-num text-base-content/55 mt-0.5 whitespace-nowrap", text: "Index: " + (b.cumulative_pct >= 0 ? "+" : "") + b.cumulative_pct.toFixed(1) + "%" }),
            ]),
            el("div", { className: "font-mono-num text-lg xl:text-xl font-extrabold whitespace-nowrap shrink-0 " + (diff >= 0 ? "text-success" : "text-error"), text: diffStr }),
          ]),
        ])
      );
    });
  }

  function renderPerfChart() {
    const canvas = document.getElementById("perf-chart");
    if (!canvas || typeof Chart === "undefined") return;
    destroyChart("perf");
    const c = getChartColors();
    const md = DATA.monthly_data || {};
    const bm = DATA.benchmarks || {};
    const years = Object.keys(md).sort();
    const arAnnual = years.map(function (y) { return Number((md[y] && md[y].Total) || 0); });
    const spxAnnual = years.map(function (y) { return Number((bm.SPX_TR && bm.SPX_TR.years[y]) || 0); });
    const msciAnnual = years.map(function (y) { return Number((bm.MSCI_WORLD && bm.MSCI_WORLD.years[y]) || 0); });
    const euAnnual = years.map(function (y) { return Number((bm.EUROSTOXX50 && bm.EUROSTOXX50.years[y]) || 0); });

    if (state.perfMode === "annual") {
      state.charts.perf = new Chart(canvas.getContext("2d"), {
        type: "bar",
        data: {
          labels: years.map(function (y) { return y === String(DATA.meta.current_year) ? y + " YTD" : y; }),
          datasets: [
            { label: "Andrea Ravalli", data: arAnnual, backgroundColor: "rgba(16, 185, 129, 0.85)", borderColor: "#10b981", borderWidth: 1.5, borderRadius: 5 },
            { label: "S&P 500 TR", data: spxAnnual, backgroundColor: "rgba(56, 189, 248, 0.65)", borderColor: "#38bdf8", borderWidth: 1.5, borderRadius: 5 },
            { label: "MSCI World (URTH)", data: msciAnnual, backgroundColor: "rgba(245, 158, 11, 0.55)", borderColor: "#f59e0b", borderWidth: 1.5, borderRadius: 5 },
            { label: "EuroStoxx 50", data: euAnnual, backgroundColor: "rgba(139, 92, 246, 0.5)", borderColor: "#8b5cf6", borderWidth: 1.5, borderRadius: 5 },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: {
            legend: { labels: { color: c.text } },
            tooltip: { callbacks: { label: function (ctx) { return ctx.dataset.label + ": " + (ctx.raw >= 0 ? "+" : "") + ctx.raw.toFixed(2) + "%"; } } },
          },
          scales: {
            x: { grid: { color: c.grid }, ticks: { color: c.muted } },
            y: { grid: { color: c.grid }, ticks: { color: c.muted, callback: function (v) { return v + "%"; } } },
          },
        },
      });
    } else {
      function compoundSeries(arr) {
        let val = 10000;
        const out = [val];
        arr.forEach(function (r) {
          val = Math.round(val * (1 + r / 100));
          out.push(val);
        });
        return out;
      }
      state.charts.perf = new Chart(canvas.getContext("2d"), {
        type: "line",
        data: {
          labels: ["Start 2020"].concat(years.map(function (y) { return y === String(DATA.meta.current_year) ? y + " YTD" : y; })),
          datasets: [
            { label: "Andrea Ravalli", data: compoundSeries(arAnnual), borderColor: "#10b981", backgroundColor: "rgba(16, 185, 129, 0.14)", borderWidth: 3, fill: true, tension: 0.25 },
            { label: "S&P 500 TR", data: compoundSeries(spxAnnual), borderColor: "#38bdf8", borderWidth: 2, borderDash: [6, 4], tension: 0.25 },
            { label: "MSCI World (URTH)", data: compoundSeries(msciAnnual), borderColor: "#f59e0b", borderWidth: 2, borderDash: [3, 3], tension: 0.25 },
            { label: "EuroStoxx 50", data: compoundSeries(euAnnual), borderColor: "#8b5cf6", borderWidth: 1.8, borderDash: [2, 3], tension: 0.25 },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: {
            legend: { labels: { color: c.text } },
            tooltip: { callbacks: { label: function (ctx) { return ctx.dataset.label + ": $" + Number(ctx.raw).toLocaleString("en-US"); } } },
          },
          scales: {
            x: { grid: { color: c.grid }, ticks: { color: c.muted } },
            y: { grid: { color: c.grid }, ticks: { color: c.muted, callback: function (v) { return "$" + (v / 1000).toFixed(0) + "k"; } } },
          },
        },
      });
    }
  }

  // ── Dividends Suite ──────────────────────────────────────────────────────
  function renderDividends() {
    const d = DATA.dividends || {};
    document.getElementById("div-kpi-yield").textContent = d.portfolio_yield_str || "--%";
    const meta = document.getElementById("div-kpi-meta");
    meta.replaceChildren(
      el("strong", { className: "text-warning", text: d.payers_count + " out of " + d.total_holdings }),
      " instruments pay regular dividends. ",
      el("strong", { className: "text-info", text: (d.next_30d_count || 0) + " events" }),
      " scheduled in the next 30 days."
    );
    document.getElementById("div-payers-badge").textContent = (d.payers_count || 0) + " payers";

    const tb = document.getElementById("div-breakdown-body");
    tb.replaceChildren();
    (d.breakdown || []).forEach(function (item) {
      tb.appendChild(
        el("tr", null, [
          el("td", null, [
            el("div", { className: "flex items-center gap-2" }, [
              createLogoImg(item.ticker, "mini-logo", null),
              el("strong", { text: "$" + item.ticker }),
            ]),
          ]),
          el("td", { className: "text-right text-info font-semibold", text: item.port_yield }),
          el("td", { className: "text-right text-warning font-semibold", text: item.comp_yield }),
          el("td", { className: "text-right", text: item.dps }),
        ])
      );
    });

    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const activeDivs = (d.upcoming || []).filter(function (ev) {
      const dt = new Date(ev.date);
      return isNaN(dt.getTime()) || dt >= today;
    });
    document.getElementById("div-upcoming-badge").textContent = activeDivs.length + " events";
    const list = document.getElementById("next-divs-list");
    list.replaceChildren();
    if (activeDivs.length === 0) {
      list.appendChild(el("div", { className: "text-xs text-base-content/60 text-center py-8", text: "No upcoming dividends scheduled." }));
      return;
    }
    activeDivs.forEach(function (ev) {
      const isEx = String(ev.type || "").includes("Ex");
      list.appendChild(
        el("div", { className: "flex items-center justify-between gap-3 rounded-xl bg-base-100/80 border border-base-content/10 px-3 py-2.5" }, [
          el("div", { className: "flex items-center gap-2.5 min-w-0" }, [
            createLogoImg(ev.ticker, "mini-logo", null),
            el("div", { className: "min-w-0" }, [
              el("div", { className: "font-mono-num text-xs font-bold", text: "$" + ev.ticker }),
              el("div", { className: "text-[11px] text-base-content/60", text: ev.date }),
            ]),
          ]),
          el("div", { className: "text-right shrink-0" }, [
            el("span", { className: "badge badge-xs font-bold " + (isEx ? "badge-info badge-soft" : "badge-success badge-soft"), text: ev.type }),
            el("div", { className: "font-mono-num text-xs font-extrabold text-success mt-0.5", text: ev.pay }),
          ]),
        ])
      );
    });
  }

  // ── Drawdowns, Correlation & Stress Tests ────────────────────────────────
  function renderResilience() {
    const ddBody = document.getElementById("drawdowns-table-body");
    ddBody.replaceChildren();
    (DATA.drawdowns || []).forEach(function (d) {
      ddBody.appendChild(
        el("tr", null, [
          el("td", { className: "font-mono-num font-extrabold text-error whitespace-nowrap", text: d.depth }),
          el("td", { className: "text-xs whitespace-nowrap", text: d.start }),
          el("td", { className: "text-xs whitespace-nowrap", text: d.trough }),
          el("td", { className: "text-xs whitespace-nowrap", text: d.end }),
          el("td", { className: "text-xs font-mono-num text-right whitespace-nowrap text-base-content/75", text: d.fall_months || "—" }),
          el("td", { className: "text-xs font-mono-num text-right whitespace-nowrap font-semibold", text: d.months }),
        ])
      );
    });

    const corrData = DATA.correlation || {};
    document.getElementById("corr-avg-badge").textContent = "Avg off-diag: " + Number(corrData.avg_off_diag || 0).toFixed(2);
    const cBody = document.getElementById("correlation-table-body");
    cBody.replaceChildren();
    function corrChip(val) {
      let cls = "corr-chip corr-med";
      let txt = (val >= 0 ? "+" : "") + val.toFixed(2);
      if (val === 1) {
        cls = "corr-chip corr-diag";
        txt = "1.00";
      } else if (val < 0) {
        cls = "corr-chip corr-neg";
      } else if (val < 0.25) {
        cls = "corr-chip corr-low";
      }
      return el("td", null, [el("span", { className: cls, text: txt })]);
    }
    (corrData.rows || []).forEach(function (r) {
      cBody.appendChild(
        el("tr", null, [
          el("td", { className: "text-left font-sans font-semibold text-xs whitespace-nowrap", text: r.cluster }),
          corrChip(Number(r.tech)),
          corrChip(Number(r.pharma)),
          corrChip(Number(r.energy)),
          corrChip(Number(r.consumer)),
          corrChip(Number(r.safe_haven)),
        ])
      );
    });

    const stGrid = document.getElementById("stress-tests-grid");
    stGrid.replaceChildren();
    (DATA.stress_tests || []).forEach(function (st) {
      const badgeTone = st.tone === "success" ? "badge-success" : "badge-info";
      stGrid.appendChild(
        el("div", { className: "card bg-base-100 border border-base-content/10 shadow-lg" }, [
          el("div", { className: "card-body p-5 justify-between gap-3" }, [
            el("div", { className: "space-y-2" }, [
              el("div", { className: "flex items-start justify-between gap-2" }, [
                el("div", null, [
                  el("div", { className: "font-bold text-base", text: st.event }),
                  el("div", { className: "text-xs text-base-content/60", text: st.period }),
                ]),
                el("span", { className: "badge badge-soft font-mono-num font-extrabold py-3 " + badgeTone, text: st.portfolio_ret }),
              ]),
              el("p", { className: "text-xs text-base-content/75 leading-relaxed", text: st.desc }),
            ]),
            el("div", { className: "pt-2 border-t border-base-content/10 text-xs font-mono-num text-base-content/70", text: st.benchmark_note }),
          ]),
        ])
      );
    });
  }

  // ── Simulator & Seasonality ──────────────────────────────────────────────
  function renderSimulator() {
    const p0 = parseFloat(document.getElementById("sim-init").value || "1000");
    const years = parseInt(document.getElementById("sim-years").value || "5", 10);
    const rate = parseFloat(document.getElementById("sim-rate").value || "15.3") / 100;

    document.getElementById("lbl-sim-init").textContent = "$" + p0.toLocaleString("en-US");
    document.getElementById("lbl-sim-years").textContent = years + (years === 1 ? " Year" : " Years");
    document.getElementById("lbl-sim-rate").textContent = (rate * 100).toFixed(1) + "%";

    const labels = ["Start"];
    const baseSeries = [Math.round(p0)];
    const growthSeries = [Math.round(p0)];
    for (let y = 1; y <= years; y++) {
      labels.push("Y" + y);
      baseSeries.push(Math.round(p0));
      growthSeries.push(Math.round(p0 * Math.pow(1 + rate, y)));
    }
    const finalVal = growthSeries[growthSeries.length - 1];
    const gainVal = finalVal - Math.round(p0);
    document.getElementById("sim-invested").textContent = "$" + Math.round(p0).toLocaleString("en-US");
    document.getElementById("sim-final").textContent = "$" + finalVal.toLocaleString("en-US");
    document.getElementById("sim-gain").textContent = "+$" + gainVal.toLocaleString("en-US");

    const canvas = document.getElementById("sim-chart");
    if (!canvas || typeof Chart === "undefined") return;
    destroyChart("sim");
    const c = getChartColors();
    state.charts.sim = new Chart(canvas.getContext("2d"), {
      type: "line",
      data: {
        labels: labels,
        datasets: [
          { label: "Projected Value", data: growthSeries, borderColor: "#10b981", backgroundColor: "rgba(16, 185, 129, 0.16)", fill: true, borderWidth: 2.5, tension: 0.25 },
          { label: "Initial Capital", data: baseSeries, borderColor: "#38bdf8", borderDash: [5, 5], borderWidth: 1.8, tension: 0 },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { labels: { color: c.text } },
          tooltip: { callbacks: { label: function (ctx) { return ctx.dataset.label + ": $" + Number(ctx.raw).toLocaleString("en-US"); } } },
        },
        scales: {
          x: { grid: { color: c.grid }, ticks: { color: c.muted } },
          y: { grid: { color: c.grid }, ticks: { color: c.muted, callback: function (v) { return "$" + (v >= 1000 ? (v / 1000).toFixed(0) + "k" : v); } } },
        },
      },
    });
  }

  function renderSeasonalityChart() {
    const canvas = document.getElementById("seasonality-chart");
    if (!canvas || typeof Chart === "undefined") return;
    destroyChart("seasonality");
    const c = getChartColors();
    const s = DATA.seasonality || {};
    const vals = MONTHS.map(function (m) { return Number(s[m] || 0); });
    state.charts.seasonality = new Chart(canvas.getContext("2d"), {
      type: "bar",
      data: {
        labels: MONTHS,
        datasets: [{
          label: "Avg Return (%)",
          data: vals,
          backgroundColor: vals.map(function (v) { return v >= 0 ? "rgba(16, 185, 129, 0.78)" : "rgba(244, 63, 94, 0.78)"; }),
          borderColor: vals.map(function (v) { return v >= 0 ? "#10b981" : "#f43f5e"; }),
          borderWidth: 1,
          borderRadius: 5,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: function (ctx) { return (ctx.raw >= 0 ? "+" : "") + ctx.raw.toFixed(2) + "%"; } } },
        },
        scales: {
          x: { grid: { color: c.grid }, ticks: { color: c.muted } },
          y: { grid: { color: c.grid }, ticks: { color: c.muted, callback: function (v) { return v + "%"; } } },
        },
      },
    });
  }

  // ── Allocation Doughnuts ─────────────────────────────────────────────────
  function renderDoughnut(id, canvasId, dist) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || typeof Chart === "undefined") return;
    destroyChart(id);
    const c = getChartColors();
    const keys = Object.keys(dist || {});
    state.charts[id] = new Chart(canvas.getContext("2d"), {
      type: "doughnut",
      data: {
        labels: keys.map(function (k) { return k + " (" + Number(dist[k]).toFixed(1) + "%)"; }),
        datasets: [{
          data: keys.map(function (k) { return Number(dist[k]); }),
          backgroundColor: CHART_PALETTE,
          borderWidth: 2,
          borderColor: c.border,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { position: "bottom", labels: { color: c.text, boxWidth: 12, font: { size: 11 } } },
        },
      },
    });
  }

  function renderAllocationCharts() {
    const a = DATA.allocations || {};
    renderDoughnut("geo", "geo-chart", a.geo);
    renderDoughnut("sector", "sector-chart", a.sector);
    renderDoughnut("asset_class", "asset-class-chart", a.asset_class);
    renderDoughnut("currency", "currency-chart", a.currency);
  }

  // ── Holdings Explorer ────────────────────────────────────────────────────
  function renderHoldings() {
    const all = DATA.holdings || [];
    document.getElementById("holdings-count-badge").textContent = all.length + " Active Positions";
    const q = (document.getElementById("holding-search").value || "").toLowerCase().trim();
    const filtered = all.filter(function (h) {
      const hay = [h.name, h.ticker, h.sector, h.geo, h.curr, h.tier].join(" ").toLowerCase();
      if (q && !hay.includes(q)) return false;
      const f = state.holdingFilter;
      if (f === "ALL") return true;
      if (f === "AI & Tech") return /ai|semiconductor|software|cloud|silicon/i.test(h.sector);
      if (f === "Healthcare") return /pharma|bio|medical|health|oncology|glp-1/i.test(h.sector);
      if (f === "Energy") return /energy|nuclear|uranium|utilities|cables|metals|wind|solar/i.test(h.sector);
      if (f === "Europe") return h.geo === "Europe";
      if (f === "Asia") return String(h.geo || "").includes("Asia");
      if (f === "ETF") return h.asset_class === "ETF" || h.asset_class === "Fund / Closed-End" || h.asset_class === "Commodities" || h.asset_class === "Fixed Income";
      return true;
    });

    const grid = document.getElementById("holdings-grid");
    const tableWrap = document.getElementById("holdings-table-wrap");
    const tableBody = document.getElementById("holdings-table-body");
    grid.classList.toggle("hidden", state.holdingView !== "cards");
    tableWrap.classList.toggle("hidden", state.holdingView !== "table");

    grid.replaceChildren();
    tableBody.replaceChildren();

    if (filtered.length === 0) {
      grid.appendChild(el("div", { className: "col-span-full text-center text-sm text-base-content/60 py-10", text: "No holdings match your filter." }));
      tableBody.appendChild(el("tr", null, [el("td", { colspan: "9", className: "text-center py-6 text-base-content/60", text: "No holdings match your filter." })]));
      return;
    }

    filtered.forEach(function (h) {
      grid.appendChild(
        el("div", { className: "card bg-base-100 border border-base-content/10 hover:border-primary/40 transition-colors" }, [
          el("div", { className: "card-body p-4 gap-3 justify-between" }, [
            el("div", { className: "space-y-2" }, [
              el("div", { className: "flex items-center gap-3" }, [
                createLogoImg(h.ticker, "holding-logo", h.emoji || "•"),
                el("div", { className: "min-w-0 flex-1" }, [
                  el("div", { className: "font-bold text-sm truncate", text: h.name }),
                  el("div", { className: "flex items-center gap-2 mt-0.5" }, [
                    el("span", { className: "badge badge-info badge-soft badge-xs font-mono-num font-bold", text: "$" + h.ticker }),
                    el("span", { className: "font-mono-num text-xs font-extrabold text-primary", text: Number(h.weight || 0).toFixed(2) + "%" }),
                  ]),
                ]),
              ]),
              el("p", { className: "text-xs text-base-content/70 leading-relaxed", text: h.desc }),
            ]),
            el("div", { className: "flex flex-wrap gap-1.5" }, [
              el("span", { className: "badge badge-outline badge-xs", text: h.sector }),
              el("span", { className: "badge badge-ghost badge-xs", text: h.geo }),
              el("span", { className: "badge badge-ghost badge-xs font-mono-num", text: h.curr }),
              el("span", { className: "badge badge-warning badge-soft badge-xs", text: h.tier }),
            ]),
          ]),
        ])
      );

      tableBody.appendChild(
        el("tr", null, [
          el("td", { className: "font-mono-num font-bold text-info whitespace-nowrap", text: "$" + h.ticker }),
          el("td", { className: "font-semibold whitespace-nowrap", text: h.name }),
          el("td", { className: "text-right font-mono-num font-bold text-primary whitespace-nowrap", text: Number(h.weight || 0).toFixed(2) + "%" }),
          el("td", { className: "whitespace-nowrap", text: h.asset_class }),
          el("td", { className: "font-mono-num whitespace-nowrap", text: h.curr }),
          el("td", { className: "whitespace-nowrap text-xs", text: h.sector }),
          el("td", { className: "whitespace-nowrap text-xs", text: h.geo }),
          el("td", { className: "whitespace-nowrap" }, [el("span", { className: "badge badge-warning badge-soft badge-xs", text: h.tier })]),
          el("td", { className: "text-xs text-base-content/70 max-w-xs", text: h.desc }),
        ])
      );
    });
  }

  // ── Referrals & Perks Section ────────────────────────────────────────────
  function copyTextSafely(text, btn) {
    const original = btn.textContent;
    function showDone() {
      btn.textContent = "Copied!";
      btn.classList.add("btn-success");
      setTimeout(function () {
        btn.textContent = original;
        btn.classList.remove("btn-success");
      }, 2000);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(showDone).catch(function () {
        fallbackCopy(text, showDone);
      });
    } else {
      fallbackCopy(text, showDone);
    }
  }

  function fallbackCopy(text, done) {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "true");
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try {
      document.execCommand("copy");
      done();
    } catch (_) {
      done();
    } finally {
      document.body.removeChild(ta);
    }
  }

  function renderReferrals() {
    const grid = document.getElementById("referrals-grid");
    grid.replaceChildren();
    (DATA.referrals || []).forEach(function (ref) {
      const borderClass = ref.is_new
        ? "border-info/50 ring-1 ring-info/20"
        : ref.id === "etoro"
        ? "border-success/40"
        : "border-secondary/40";

      const pointsList = el("ul", { className: "space-y-1.5 text-xs text-base-content/75 mt-3" },
        (ref.points || []).map(function (pt) {
          return el("li", { className: "flex items-start gap-2" }, [
            el("span", { className: "text-success font-bold", text: "✓" }),
            el("span", { text: pt }),
          ]);
        })
      );

      const codeBox = ref.code
        ? el("div", { className: "mt-4 rounded-xl bg-base-300/75 border border-dashed border-base-content/25 px-3.5 py-2.5 flex items-center justify-between gap-2" }, [
            el("div", null, [
              el("div", { className: "text-[10px] uppercase tracking-wider text-base-content/55 font-bold", text: "Invite Code" }),
              el("div", { className: "font-mono-num text-base font-extrabold text-info", text: ref.code }),
            ]),
            (function () {
              const btn = el("button", { type: "button", className: "btn btn-xs btn-outline btn-info", text: "Copy" });
              btn.addEventListener("click", function () { copyTextSafely(ref.code, btn); });
              return btn;
            })(),
          ])
        : el("div", { className: "mt-4 rounded-xl bg-base-300/60 border border-base-content/10 px-3.5 py-2.5 flex items-center justify-between gap-2" }, [
            el("div", null, [
              el("div", { className: "text-[10px] uppercase tracking-wider text-base-content/55 font-bold", text: "Program" }),
              el("div", { className: "font-mono-num text-sm font-bold text-success", text: "Direct Partner Link" }),
            ]),
            (function () {
              const btn = el("button", { type: "button", className: "btn btn-xs btn-outline btn-success", text: "Copy URL" });
              btn.addEventListener("click", function () { copyTextSafely(ref.url, btn); });
              return btn;
            })(),
          ]);

      const btnClass = ref.is_new ? "btn-info" : ref.id === "etoro" ? "btn-primary" : "btn-secondary";
      const actionChildren = [
        el("a", {
          href: sanitizeHref(ref.url),
          target: "_blank",
          rel: "noopener noreferrer",
          className: "btn btn-sm w-full " + btnClass,
          text: ref.cta_label + " ↗",
        }),
      ];
      if (ref.secondary_url && ref.secondary_label) {
        actionChildren.push(
          el("a", {
            href: sanitizeHref(ref.secondary_url),
            target: "_blank",
            rel: "noopener noreferrer",
            className: "btn btn-ghost btn-xs w-full",
            text: ref.secondary_label,
          })
        );
      }
      if (ref.id === "pulsar") {
        const detailsBtn = el("button", { type: "button", className: "btn btn-ghost btn-xs w-full text-info", text: "View Cashback Tiers & Break-Even" });
        detailsBtn.addEventListener("click", function () {
          const dlg = document.getElementById("pulsar-modal");
          if (dlg && dlg.showModal) dlg.showModal();
        });
        actionChildren.push(detailsBtn);
      }
      if (ref.id === "nomadz") {
        const detailsBtn = el("button", { type: "button", className: "btn btn-ghost btn-xs w-full", text: "View Full Perks Details" });
        detailsBtn.addEventListener("click", function () {
          const dlg = document.getElementById("nomadz-modal");
          if (dlg && dlg.showModal) dlg.showModal();
        });
        actionChildren.push(detailsBtn);
      }

      grid.appendChild(
        el("div", { className: "card bg-base-200/80 shadow-xl border " + borderClass }, [
          el("div", { className: "card-body p-6 justify-between gap-4" }, [
            el("div", null, [
              el("div", { className: "flex items-center justify-between gap-2 mb-3" }, [
                el("span", { className: "badge font-bold " + (ref.badge_tone || "badge-outline"), text: ref.badge }),
                el("span", { className: "badge badge-ghost badge-sm font-mono-num", text: ref.highlight }),
              ]),
              el("h3", { className: "card-title text-2xl font-extrabold", text: ref.name }),
              el("p", { className: "text-sm font-semibold text-base-content/85 mt-1", text: ref.tagline }),
              el("p", { className: "text-xs text-base-content/65 leading-relaxed mt-2", text: ref.description }),
              pointsList,
            ]),
            el("div", { className: "space-y-3" }, [
              codeBox,
              el("div", { className: "flex flex-col gap-1.5" }, actionChildren),
            ]),
          ]),
        ])
      );
    });

    document.querySelectorAll("button[data-copy-code]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        copyTextSafely(btn.getAttribute("data-copy-code") || "", btn);
      });
    });
  }

  // ── Creator Analytics View (Real Synced Posts Only) ──────────────────────
  function renderAdminDashboard() {
    const ca = DATA.creator_analytics || {};
    const ins = ca.insights || {};
    const posts = ca.posts || [];

    document.getElementById("adm-total-posts").textContent = String(ins.total_posts || posts.length || 0);
    document.getElementById("adm-total-likes").textContent = String(ins.total_likes || 0);
    document.getElementById("adm-total-comments").textContent = String(ins.total_comments || 0);
    document.getElementById("adm-avg-likes").textContent = "Avg: " + (ins.avg_likes || 0) + " / post";
    document.getElementById("adm-avg-comments").textContent = "Avg: " + (ins.avg_comments || 0) + " / post";
    document.getElementById("adm-best-hour").textContent = ins.best_hour || "--";
    document.getElementById("adm-best-day").textContent = "Top day: " + (ins.best_day || "--");

    const topBody = document.getElementById("adm-top-posts-body");
    topBody.replaceChildren();
    const topPosts = (ins.top_posts && ins.top_posts.length ? ins.top_posts : posts).slice(0, 10);
    topPosts.forEach(function (p, idx) {
      const score = (p.likes || 0) * 1.5 + (p.comments || 0) * 3 + (p.shares || 0) * 4;
      const d = new Date(p.published_at || "");
      const dateStr = isNaN(d.getTime()) ? "--" : d.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
      topBody.appendChild(
        el("tr", null, [
          el("td", { className: "font-mono-num font-bold", text: "#" + (idx + 1) }),
          el("td", { className: "text-xs whitespace-nowrap", text: dateStr }),
          el("td", { className: "text-xs font-semibold whitespace-nowrap", text: p.session || "Recap" }),
          el("td", { className: "text-xs max-w-xs truncate", text: p.title || "" }),
          el("td", null, [el("code", { className: "text-[11px] text-info", text: p.image_type || "card" })]),
          el("td", { className: "text-right font-mono-num text-success font-bold", text: String(p.likes || 0) }),
          el("td", { className: "text-right font-mono-num text-warning font-bold", text: String(p.comments || 0) }),
          el("td", { className: "text-right font-mono-num font-extrabold", text: score.toFixed(1) }),
          el("td", null, [
            el("a", {
              href: sanitizeHref(p.url || "https://www.etoro.com/people/AndreaRavalli"),
              target: "_blank",
              rel: "noopener noreferrer",
              className: "link link-info text-xs font-semibold",
              text: "Open ↗",
            }),
          ]),
        ])
      );
    });

    renderAdminPostsTable();
    renderAdminCharts(false);
  }

  function renderAdminPostsTable() {
    const ca = DATA.creator_analytics || {};
    const posts = ca.posts || [];
    const q = (document.getElementById("adm-post-search").value || "").toLowerCase().trim();
    const filtered = posts.filter(function (p) {
      if (!q) return true;
      const hay = [p.title, p.session, p.image_type, (p.tickers || []).join(" ")].join(" ").toLowerCase();
      return hay.includes(q);
    });
    const shown = filtered.slice(0, 120);
    const tbody = document.getElementById("adm-posts-body");
    tbody.replaceChildren();
    shown.forEach(function (p) {
      const d = new Date(p.published_at || "");
      const dateStr = isNaN(d.getTime()) ? "--" : d.toLocaleDateString("en-US");
      const tagsCell = el("td", { className: "whitespace-nowrap" },
        (p.tickers || []).slice(0, 4).map(function (t) {
          return el("span", { className: "badge badge-ghost badge-xs font-mono-num mr-1", text: "$" + t });
        })
      );
      tbody.appendChild(
        el("tr", null, [
          el("td", { className: "text-xs whitespace-nowrap font-mono-num", text: dateStr }),
          el("td", { className: "text-xs whitespace-nowrap", text: p.session || "Recap" }),
          el("td", { className: "text-xs max-w-sm truncate", text: p.title || "" }),
          tagsCell,
          el("td", null, [el("code", { className: "text-[11px] text-info", text: p.image_type || "card" })]),
          el("td", { className: "text-right font-mono-num text-success", text: String(p.likes || 0) }),
          el("td", { className: "text-right font-mono-num text-warning", text: String(p.comments || 0) }),
          el("td", null, [
            el("a", {
              href: sanitizeHref(p.url || "https://www.etoro.com/people/AndreaRavalli"),
              target: "_blank",
              rel: "noopener noreferrer",
              className: "link link-info text-xs",
              text: "Open",
            }),
          ]),
        ])
      );
    });
    document.getElementById("adm-posts-footnote").textContent =
      "Showing " + shown.length + " of " + filtered.length + " matching posts (" + posts.length + " total).";
  }

  function renderAdminCharts(force) {
    if (state.adminChartsReady && !force) return;
    if (typeof Chart === "undefined") return;
    state.adminChartsReady = true;
    const ins = (DATA.creator_analytics && DATA.creator_analytics.insights) || {};
    const c = getChartColors();

    const hourly = ins.hourly || {};
    const hKeys = Object.keys(hourly).sort(function (a, b) { return Number(a) - Number(b); });
    destroyChart("adm_hourly");
    state.charts.adm_hourly = new Chart(document.getElementById("adm-hourly-chart").getContext("2d"), {
      type: "bar",
      data: {
        labels: hKeys.map(function (h) { return h + ":00"; }),
        datasets: [{
          label: "Avg Score",
          data: hKeys.map(function (h) { return Number((hourly[h].eng / Math.max(1, hourly[h].count)).toFixed(2)); }),
          backgroundColor: "rgba(56, 189, 248, 0.72)",
          borderRadius: 4,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: { x: { grid: { color: c.grid }, ticks: { color: c.muted } }, y: { grid: { color: c.grid }, ticks: { color: c.muted } } },
      },
    });

    const weekdays = ins.weekdays || {};
    const wKeys = Object.keys(weekdays);
    destroyChart("adm_weekday");
    state.charts.adm_weekday = new Chart(document.getElementById("adm-weekday-chart").getContext("2d"), {
      type: "bar",
      data: {
        labels: wKeys,
        datasets: [{
          label: "Avg Score",
          data: wKeys.map(function (w) { return Number((weekdays[w].eng / Math.max(1, weekdays[w].count)).toFixed(2)); }),
          backgroundColor: "rgba(139, 92, 246, 0.72)",
          borderRadius: 4,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: { x: { grid: { color: c.grid }, ticks: { color: c.muted } }, y: { grid: { color: c.grid }, ticks: { color: c.muted } } },
      },
    });

    const tags = ins.tag_stats || {};
    const topTags = Object.keys(tags).sort(function (a, b) { return tags[b].eng - tags[a].eng; }).slice(0, 8);
    destroyChart("adm_tag");
    state.charts.adm_tag = new Chart(document.getElementById("adm-tag-chart").getContext("2d"), {
      type: "bar",
      data: {
        labels: topTags.map(function (t) { return "$" + t; }),
        datasets: [{
          label: "Total Score",
          data: topTags.map(function (t) { return tags[t].eng; }),
          backgroundColor: "rgba(16, 185, 129, 0.72)",
          borderRadius: 4,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: { x: { grid: { color: c.grid }, ticks: { color: c.muted } }, y: { grid: { color: c.grid }, ticks: { color: c.muted } } },
      },
    });

    const imgs = ins.image_stats || {};
    const imgKeys = Object.keys(imgs);
    destroyChart("adm_image");
    state.charts.adm_image = new Chart(document.getElementById("adm-image-chart").getContext("2d"), {
      type: "doughnut",
      data: {
        labels: imgKeys,
        datasets: [{
          data: imgKeys.map(function (k) { return imgs[k].count; }),
          backgroundColor: CHART_PALETTE,
          borderWidth: 2,
          borderColor: c.border,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { position: "bottom", labels: { color: c.text, boxWidth: 12, font: { size: 11 } } } },
      },
    });
  }

  // ── Controls Wiring ──────────────────────────────────────────────────────
  function initControls() {
    const gaugeGroup = document.getElementById("gauge-period-controls");
    gaugeGroup.addEventListener("click", function (e) {
      const btn = e.target.closest("button[data-gauge-period]");
      if (!btn) return;
      state.gaugePeriod = btn.getAttribute("data-gauge-period");
      setActiveButton(gaugeGroup, "data-gauge-period", state.gaugePeriod, "btn-primary", "btn-outline");
      renderGauges();
    });

    const perfGroup = document.getElementById("perf-chart-controls");
    perfGroup.addEventListener("click", function (e) {
      const btn = e.target.closest("button[data-perf-mode]");
      if (!btn) return;
      state.perfMode = btn.getAttribute("data-perf-mode");
      setActiveButton(perfGroup, "data-perf-mode", state.perfMode, "btn-primary", "btn-outline");
      renderPerfChart();
    });

    const hViewGroup = document.getElementById("holdings-view-controls");
    hViewGroup.addEventListener("click", function (e) {
      const btn = e.target.closest("button[data-h-view]");
      if (!btn) return;
      state.holdingView = btn.getAttribute("data-h-view");
      setActiveButton(hViewGroup, "data-h-view", state.holdingView, "btn-primary", "btn-outline");
      renderHoldings();
    });

    const hFilterGroup = document.getElementById("holdings-filter-pills");
    hFilterGroup.addEventListener("click", function (e) {
      const btn = e.target.closest("button[data-h-filter]");
      if (!btn) return;
      state.holdingFilter = btn.getAttribute("data-h-filter");
      setActiveButton(hFilterGroup, "data-h-filter", state.holdingFilter, "btn-primary", "btn-outline");
      renderHoldings();
    });

    document.getElementById("holding-search").addEventListener("input", renderHoldings);
    document.getElementById("adm-post-search").addEventListener("input", renderAdminPostsTable);

    ["sim-init", "sim-years", "sim-rate"].forEach(function (id) {
      document.getElementById(id).addEventListener("input", renderSimulator);
    });
  }

  // ── Bootstrap ────────────────────────────────────────────────────────────
  window.addEventListener("DOMContentLoaded", function () {
    const simRate = document.getElementById("sim-rate");
    if (simRate && DATA.hero && DATA.hero.cagr_pct) {
      simRate.value = String(DATA.hero.cagr_pct);
    }
    initTheme();
    initNavigation();
    initControls();
    renderHeroAndProfile();
    renderGauges();
    renderMonthlyMatrix();
    renderBenchmarkCards();
    renderPerfChart();
    renderDividends();
    renderResilience();
    renderSimulator();
    renderSeasonalityChart();
    renderAllocationCharts();
    renderHoldings();
    renderReferrals();
  });
})();
