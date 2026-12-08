import { useEffect, useMemo, useState } from "react";
import { api, getStoredAdminToken, setStoredAdminToken } from "./api";
import { KlineChart } from "./components/KlineChart";
import type {
  BriefingSummaryItem,
  DailyBriefing,
  DataStatus,
  EnrichedBar,
  MarketRegimeKind,
  TraderNote,
  TrendSetupKind,
  WatchlistEntry,
  WatchlistStatus,
} from "./types";

const REGIME_META: Record<MarketRegimeKind, { label: string; cls: string }> = {
  OFFENSIVE: { label: "进攻窗口 · OFFENSIVE", cls: "badge-red" },
  ROTATION: { label: "震荡轮动 · ROTATION", cls: "badge-amber" },
  DEFENSIVE: { label: "防守空仓 · DEFENSIVE", cls: "badge-green" },
};

const STATUS_META: Record<WatchlistStatus, { label: string; cls: string }> = {
  TRIGGERED: { label: "突破触发", cls: "badge-red" },
  ACTIVE: { label: "趋势跟踪", cls: "badge-blue" },
  WATCHING: { label: "观察待突破", cls: "badge-amber" },
  DROPPED: { label: "未走出淘汰", cls: "badge-muted" },
  INVALIDATED: { label: "假突破/止损", cls: "badge-green" },
  EXITED: { label: "趋势终结离场", cls: "badge-muted" },
};

const SETUP_LABELS: Record<TrendSetupKind, string> = {
  BREAKOUT_CONFIRMED: "放量突破前高",
  VCP_TIGHT_BASE: "VCP 缩量紧致整理",
  PULLBACK_RETEST: "缩量回踩支撑",
};

export function App() {
  const [sessions, setSessions] = useState<string[]>([]);
  const [dataStatus, setDataStatus] = useState<DataStatus | null>(null);
  const [readOnlyProtected, setReadOnlyProtected] = useState<boolean>(false);
  const [adminUnlocked, setAdminUnlocked] = useState<boolean>(() => Boolean(getStoredAdminToken()));
  const [briefingsList, setBriefingsList] = useState<BriefingSummaryItem[]>([]);
  const [selectedDate, setSelectedDate] = useState<string>("");
  const [briefing, setBriefing] = useState<DailyBriefing | null>(null);
  const [poolTab, setPoolTab] = useState<"active" | "archived">("active");
  const [selectedSymbol, setSelectedSymbol] = useState<string | null>(null);
  const [bars, setBars] = useState<EnrichedBar[]>([]);
  const [notes, setNotes] = useState<TraderNote[]>([]);
  const [marketNoteDraft, setMarketNoteDraft] = useState<string>("");
  const [stockNoteDraft, setStockNoteDraft] = useState<string>("");
  const [busy, setBusy] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const canWrite = !readOnlyProtected || adminUnlocked;

  const loadMeta = async () => {
    const [sessRes, listRes, statusRes, authRes] = await Promise.all([
      api.listSessions(),
      api.listBriefings(),
      api.getDataStatus().catch(() => null),
      api.getAuthMode().catch(() => ({ read_only_protected: false })),
    ]);
    setSessions(sessRes.sessions);
    setBriefingsList(listRes.briefings);
    setReadOnlyProtected(authRes.read_only_protected);
    if (statusRes) {
      setDataStatus(statusRes);
    }
    return {
      sessions: sessRes.sessions,
      briefings: listRes.briefings,
      readOnlyProtected: authRes.read_only_protected,
    };
  };

  const loadBriefingForDate = async (tradeDate: string) => {
    setError(null);
    try {
      const [b, nRes] = await Promise.all([
        api.getBriefing(tradeDate),
        api.listNotes(tradeDate),
      ]);
      setBriefing(b);
      setNotes(nRes.notes);
      const mNote = nRes.notes.find((n) => n.symbol === null);
      setMarketNoteDraft(mNote?.content ?? "");
      const nextTab = b.active_watchlist.length > 0 ? "active" : "archived";
      setPoolTab(nextTab);
      const defaultEntry =
        nextTab === "active"
          ? b.active_watchlist[0] ?? null
          : b.archived_entries[0] ?? null;
      setSelectedSymbol(defaultEntry?.symbol ?? null);
    } catch {
      setBriefing(null);
      setNotes([]);
      setSelectedSymbol(null);
    }
  };

  useEffect(() => {
    (async () => {
      setBusy(true);
      try {
        const meta = await loadMeta();
        const writable = !meta.readOnlyProtected || Boolean(getStoredAdminToken());
        if (meta.briefings.length === 0 && meta.sessions.length > 0 && writable) {
          const latestDate = meta.sessions[meta.sessions.length - 1];
          setSelectedDate(latestDate);
          await api.runSession(latestDate);
          await loadMeta();
          await loadBriefingForDate(latestDate);
        } else if (meta.sessions.length > 0) {
          const latest = meta.briefings[0]?.trade_date ?? meta.sessions[meta.sessions.length - 1];
          setSelectedDate(latest);
          await loadBriefingForDate(latest);
        }
      } catch (e) {
        setError(e instanceof Error ? e.message : "加载失败");
      } finally {
        setBusy(false);
      }
    })();
  }, []);

  const displayedPool: WatchlistEntry[] = useMemo(() => {
    if (!briefing) return [];
    return poolTab === "active" ? briefing.active_watchlist : briefing.archived_entries;
  }, [briefing, poolTab]);

  const selectedEntry: WatchlistEntry | null = useMemo(() => {
    if (!briefing || !selectedSymbol) return null;
    return (
      briefing.active_watchlist.find((e) => e.symbol === selectedSymbol) ??
      briefing.archived_entries.find((e) => e.symbol === selectedSymbol) ??
      null
    );
  }, [briefing, selectedSymbol]);

  useEffect(() => {
    if (!selectedSymbol || !selectedDate) {
      setBars([]);
      return;
    }
    api
      .getStockBars(selectedSymbol, selectedDate)
      .then((res) => setBars(res.bars))
      .catch(() => setBars([]));
  }, [selectedSymbol, selectedDate]);

  useEffect(() => {
    if (!selectedSymbol) {
      setStockNoteDraft("");
      return;
    }
    const existing = notes.find((n) => n.symbol === selectedSymbol);
    setStockNoteDraft(existing?.content ?? "");
  }, [selectedSymbol, selectedDate]);

  const handleSelectDate = async (d: string) => {
    setSelectedDate(d);
    await loadBriefingForDate(d);
  };

  const handleAdminToggle = () => {
    if (adminUnlocked) {
      setStoredAdminToken("");
      setAdminUnlocked(false);
      setToast("已切换回公开只读模式");
      return;
    }
    const token = window.prompt("输入管理员口令（TREND_DESK_ADMIN_TOKEN）以解锁重算与写手记：");
    if (token && token.trim()) {
      setStoredAdminToken(token.trim());
      setAdminUnlocked(true);
      setToast("管理员模式已解锁");
    }
  };

  const handleCheckUpdate = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.refreshDataStatus();
      setDataStatus(res.status);
      if (res.sessions.length > 0) {
        setSessions(res.sessions);
        const latest = res.sessions[res.sessions.length - 1];
        if (latest !== selectedDate) {
          setSelectedDate(latest);
          await loadBriefingForDate(latest);
        }
      }
      setToast(res.status.message);
    } catch (e) {
      setError(e instanceof Error ? e.message : "检查更新失败");
    } finally {
      setBusy(false);
    }
  };

  const handleRunSession = async () => {
    if (!selectedDate) return;
    setBusy(true);
    setError(null);
    try {
      await api.runSession(selectedDate);
      await loadMeta();
      await loadBriefingForDate(selectedDate);
      setToast(`已完成 ${selectedDate} 盘后分析并落库`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "运行失败");
    } finally {
      setBusy(false);
    }
  };

  const handleRunAll = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.runAllSessions();
      const meta = await loadMeta();
      const target = selectedDate || meta.sessions[meta.sessions.length - 1];
      setSelectedDate(target);
      await loadBriefingForDate(target);
      setToast(`已按时间顺序推演全部 ${meta.sessions.length} 个交易日`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "推演失败");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveNote = async (symbol: string | null, content: string) => {
    if (!selectedDate) return;
    try {
      await api.upsertNote(selectedDate, symbol, content);
      const nRes = await api.listNotes(selectedDate);
      setNotes(nRes.notes);
      setToast(symbol ? `已保存 ${symbol} 交易手记` : "已保存当日大盘复盘手记");
    } catch (e) {
      setError(e instanceof Error ? e.message : "保存手记失败");
    }
  };

  const regimeByDate = useMemo(() => {
    const m = new Map<string, BriefingSummaryItem>();
    briefingsList.forEach((b) => m.set(b.trade_date, b));
    return m;
  }, [briefingsList]);

  return (
    <div className="desk-shell">
      <header className="topbar">
        <div className="brand">
          <span className="brand-dot" />
          <div>
            <h1>A-Share Trend Desk</h1>
            <p>A 股盘后趋势突破交易台 · 大盘定仓位 → 主线板块 → 结构突破 → 动态淘汰</p>
          </div>
        </div>
        <div className="topbar-actions">
          {dataStatus && (
            <span
              className={`badge ${
                !dataStatus.reachable
                  ? "badge-red"
                  : dataStatus.is_stale
                    ? "badge-amber"
                    : "badge-green"
              }`}
              title={dataStatus.message}
            >
              {dataStatus.is_stale ? "⚠ " : "● "}
              {dataStatus.message}
            </span>
          )}
          {canWrite && (
            <>
              <button className="btn-secondary" disabled={busy} onClick={handleCheckUpdate}>
                检查更新
              </button>
              <button className="btn-secondary" disabled={busy} onClick={handleRunSession}>
                重算当日 ({selectedDate || "--"})
              </button>
              <button className="btn-primary" disabled={busy} onClick={handleRunAll}>
                {busy ? "计算中..." : "全周期推演"}
              </button>
            </>
          )}
          {readOnlyProtected && (
            <button className="btn-secondary" onClick={handleAdminToggle}>
              {adminUnlocked ? "锁定只读" : "管理员"}
            </button>
          )}
        </div>
      </header>

      {/* Historical Session Timeline */}
      <section className="timeline-bar" aria-label="历史复盘时间轴">
        <span className="timeline-title">复盘时间轴</span>
        <div className="timeline-pills">
          {sessions.map((d) => {
            const summary = regimeByDate.get(d);
            const active = d === selectedDate;
            return (
              <button
                key={d}
                className={`date-pill ${active ? "active" : ""}`}
                onClick={() => handleSelectDate(d)}
              >
                <span className="date-str">{d}</span>
                {summary && (
                  <span className={`mini-dot ${summary.regime.toLowerCase()}`}>
                    {summary.regime === "OFFENSIVE"
                      ? "进攻"
                      : summary.regime === "ROTATION"
                        ? "轮动"
                        : "防守"}
                    ·{summary.active_count}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      </section>

      {error && <div className="alert-error">{error}</div>}
      {toast && (
        <div className="alert-toast" onClick={() => setToast(null)}>
          {toast}
        </div>
      )}

      {!briefing ? (
        <div className="panel empty-panel">
          {busy
            ? `正在拉取并分析 ${selectedDate || "最新交易日"} 盘后数据，请稍候...`
            : `暂无 ${selectedDate} 的盘后报告，点击右上角「重算当日」按需生成。`}
        </div>
      ) : (
        <main className="desk-grid">
          {/* Row 1: Market Regime & Sector Radar */}
          <section className="panel regime-panel">
            <div className="panel-head">
              <h2>1. 盘后大盘定性与仓位纪律</h2>
              <span className={`badge ${REGIME_META[briefing.market_regime.regime].cls}`}>
                {REGIME_META[briefing.market_regime.regime].label}
              </span>
            </div>

            <div className="kpi-row">
              <div className="kpi-box">
                <span className="kpi-label">环境综合分</span>
                <strong className="kpi-value">{briefing.market_regime.score}</strong>
              </div>
              <div className="kpi-box">
                <span className="kpi-label">总仓位上限</span>
                <strong className="kpi-value">
                  {briefing.market_regime.max_total_exposure_pct}%
                </strong>
              </div>
              <div className="kpi-box">
                <span className="kpi-label">单票上限</span>
                <strong className="kpi-value">
                  {briefing.market_regime.max_single_position_pct}%
                </strong>
              </div>
              <div className="kpi-box">
                <span className="kpi-label">活跃 / 本日淘汰</span>
                <strong className="kpi-value">
                  {briefing.active_watchlist.length} / {briefing.archived_entries.length}
                </strong>
              </div>
            </div>

            <pre className="trader-memo">{briefing.trader_memo}</pre>

            <div className="sub-title">今日操作纪律</div>
            <ul className="discipline-list">
              {briefing.market_regime.discipline_rules.map((r, i) => (
                <li key={i}>{r}</li>
              ))}
            </ul>

            <div className="sub-title">大盘量化证据链</div>
            <div className="evidence-grid">
              {briefing.market_regime.evidence.map((ev, i) => (
                <div key={i} className="evidence-card">
                  <div className="ev-label">{ev.label}</div>
                  <div className="ev-val">{ev.value}</div>
                  <div className="ev-note">{ev.interpretation}</div>
                </div>
              ))}
            </div>
          </section>

          <section className="panel sector-panel">
            <div className="panel-head">
              <h2>2. 主线板块雷达</h2>
              <span className="hint-text">
                锁定主线 {briefing.leading_sectors.length} 个
              </span>
            </div>

            <div className="sector-list">
              {briefing.all_sectors.map((sec) => (
                <div
                  key={sec.sector_code}
                  className={`sector-card ${sec.is_leading ? "leading" : ""}`}
                >
                  <div className="sector-top">
                    <div>
                      <strong>{sec.sector_name}</strong>
                      <span className="code-muted"> {sec.sector_code}</span>
                    </div>
                    <div className="sector-badges">
                      {sec.is_leading && <span className="badge badge-red">主线共识</span>}
                      <span className="score-pill">评分 {sec.score}</span>
                    </div>
                  </div>
                  <div className="sector-metrics">
                    <span>RPS: <b>{sec.rps_20d}</b></span>
                    <span>20日动量: <b className={sec.momentum_20d_pct >= 0 ? "up" : "down"}>{sec.momentum_20d_pct >= 0 ? "+" : ""}{sec.momentum_20d_pct}%</b></span>
                    <span>量比(5/20): <b>{sec.volume_ratio_5d_vs_20d}x</b></span>
                    <span>站上MA20: <b>{sec.pct_above_ma20}%</b></span>
                  </div>
                  <div className="rps-bar-track">
                    <div className="rps-bar-fill" style={{ width: `${Math.min(100, sec.score)}%` }} />
                  </div>
                </div>
              ))}
            </div>

            {/* Market-level Trader Note */}
            <div className="note-box">
              <div className="sub-title">当日盘后手记（持久化留档）</div>
              <textarea
                rows={3}
                value={marketNoteDraft}
                readOnly={!canWrite}
                onChange={(e) => setMarketNoteDraft(e.target.value)}
                placeholder={canWrite ? "记录你对今日盘面节奏、主线切换或情绪拐点的复盘判断..." : "暂无当日复盘手记"}
              />
              {canWrite && (
                <button
                  className="btn-secondary small"
                  onClick={() => handleSaveNote(null, marketNoteDraft)}
                >
                  保存当日复盘手记
                </button>
              )}
            </div>
          </section>

          {/* Row 2: Watchlist Funnel + Selected Stock Trade Plan & K-line */}
          <section className="panel watchlist-panel">
            <div className="panel-head">
              <h2>3. 动态备选股票池</h2>
              <div className="tab-group">
                <button
                  className={poolTab === "active" ? "tab active" : "tab"}
                  onClick={() => {
                    setPoolTab("active");
                    setSelectedSymbol(briefing.active_watchlist[0]?.symbol ?? null);
                  }}
                >
                  活跃池 ({briefing.active_watchlist.length})
                </button>
                <button
                  className={poolTab === "archived" ? "tab active" : "tab"}
                  onClick={() => {
                    setPoolTab("archived");
                    setSelectedSymbol(briefing.archived_entries[0]?.symbol ?? null);
                  }}
                >
                  本日淘汰/离场 ({briefing.archived_entries.length})
                </button>
              </div>
            </div>

            {displayedPool.length === 0 ? (
              <div className="empty-hint">
                {poolTab === "active"
                  ? "当前无符合纪律的活跃标的（防守期空仓等待或全部已淘汰）。"
                  : "今日无淘汰或止损离场标的。"}
              </div>
            ) : (
              <div className="stock-list">
                {displayedPool.map((item) => (
                  <button
                    key={item.symbol}
                    className={`stock-row ${selectedSymbol === item.symbol ? "selected" : ""}`}
                    onClick={() => setSelectedSymbol(item.symbol)}
                  >
                    <div className="stock-row-head">
                      <div>
                        <strong>{item.name}</strong>
                        <span className="code-muted"> {item.symbol}</span>
                      </div>
                      <span className={`badge ${STATUS_META[item.status].cls}`}>
                        {STATUS_META[item.status].label}
                      </span>
                    </div>
                    <div className="stock-row-meta">
                      <span>{item.sector_name}</span>
                      <span>收 {item.close_price.toFixed(2)}</span>
                      <span>RPS {item.rps_20d}</span>
                      <span>建议仓位 ≤{item.trade_plan.suggested_position_pct}%</span>
                    </div>
                    <div className="stock-row-reason">{item.status_reason}</div>
                  </button>
                ))}
              </div>
            )}

            {briefing.transitions.length > 0 && (
              <div className="transitions-box">
                <div className="sub-title">本日池内状态变更日志</div>
                <ul>
                  {briefing.transitions.map((t, i) => (
                    <li key={i}>
                      <b>{t.name}</b> ({t.from_status ?? "NEW"} → <b>{t.to_status}</b>)：{t.reason}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </section>

          <section className="panel plan-panel">
            <div className="panel-head">
              <h2>4. 交易计划与量价证据</h2>
              {selectedEntry && (
                <span className={`badge ${STATUS_META[selectedEntry.status].cls}`}>
                  {SETUP_LABELS[selectedEntry.trade_plan.setup_kind] ?? selectedEntry.trade_plan.setup_kind}
                </span>
              )}
            </div>

            {!selectedEntry ? (
              <div className="empty-hint">从左侧选择一只标的查看 K 线价位与完整交易计划。</div>
            ) : (
              <>
                <div className="stock-title-bar">
                  <div>
                    <h3>
                      {selectedEntry.name} <span>{selectedEntry.symbol}</span>
                    </h3>
                    <p>
                      所属主线：{selectedEntry.sector_name} · 入池日 {selectedEntry.entered_date} · 状态说明：{selectedEntry.status_reason}
                    </p>
                  </div>
                </div>

                <KlineChart
                  bars={bars}
                  pivotPrice={selectedEntry.trade_plan.pivot_price}
                  stopLoss={selectedEntry.trade_plan.stop_loss}
                />

                <div className="plan-kpi-grid">
                  <div className="kpi-box">
                    <span className="kpi-label">入场 Pivot 价</span>
                    <strong className="kpi-value">{selectedEntry.trade_plan.pivot_price.toFixed(2)}</strong>
                  </div>
                  <div className="kpi-box">
                    <span className="kpi-label">硬止损位</span>
                    <strong className="kpi-value down">{selectedEntry.trade_plan.stop_loss.toFixed(2)}</strong>
                  </div>
                  <div className="kpi-box">
                    <span className="kpi-label">单笔风险幅度</span>
                    <strong className="kpi-value">{selectedEntry.trade_plan.risk_pct.toFixed(2)}%</strong>
                  </div>
                  <div className="kpi-box">
                    <span className="kpi-label">建议仓位上限</span>
                    <strong className="kpi-value up">{selectedEntry.trade_plan.suggested_position_pct}%</strong>
                  </div>
                </div>

                <div className="plan-section">
                  <div className="sub-title">入场触发与移动止盈</div>
                  <p><b>触发条件：</b>{selectedEntry.trade_plan.entry_trigger}</p>
                  <p><b>移动止盈：</b>{selectedEntry.trade_plan.trailing_exit_rule}</p>
                </div>

                <div className="plan-section">
                  <div className="sub-title">失效与放弃纪律</div>
                  <ul className="discipline-list">
                    {selectedEntry.trade_plan.invalidation_conditions.map((c, i) => (
                      <li key={i}>{c}</li>
                    ))}
                  </ul>
                </div>

                <div className="plan-section">
                  <div className="sub-title">原始量价证据</div>
                  <div className="evidence-grid">
                    {selectedEntry.trade_plan.evidence.map((ev, i) => (
                      <div key={i} className="evidence-card">
                        <div className="ev-label">{ev.label}</div>
                        <div className="ev-val">{ev.value}</div>
                        <div className="ev-note">{ev.interpretation}</div>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="note-box">
                  <div className="sub-title">个股跟踪手记 ({selectedEntry.symbol})</div>
                  <textarea
                    rows={2}
                    value={stockNoteDraft}
                    readOnly={!canWrite}
                    onChange={(e) => setStockNoteDraft(e.target.value)}
                    placeholder={canWrite ? "记录这只票的盘口感受、催化剂或次日竞价观察要点..." : "暂无个股手记"}
                  />
                  {canWrite && (
                    <button
                      className="btn-secondary small"
                      onClick={() => handleSaveNote(selectedEntry.symbol, stockNoteDraft)}
                    >
                      保存个股手记
                    </button>
                  )}
                </div>
              </>
            )}
          </section>
        </main>
      )}
    </div>
  );
}
