import type {
  BriefingSummaryItem,
  DailyBriefing,
  DataStatus,
  EnrichedBar,
  TraderNote,
} from "./types";

async function req<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`HTTP ${res.status}: ${text}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getDataStatus: () => req<DataStatus>("/api/data-status"),
  refreshDataStatus: () =>
    req<{ status: DataStatus; sessions: string[] }>("/api/data-status/refresh", {
      method: "POST",
    }),
  listSessions: () => req<{ sessions: string[] }>("/api/sessions"),
  runSession: (tradeDate: string) =>
    req<DailyBriefing>(`/api/sessions/${tradeDate}/run`, { method: "POST" }),
  runAllSessions: () =>
    req<{ runs: Array<{ trade_date: string }> }>("/api/sessions/run-all", {
      method: "POST",
    }),
  listBriefings: () => req<{ briefings: BriefingSummaryItem[] }>("/api/briefings"),
  getBriefing: (tradeDate: string) =>
    req<DailyBriefing>(`/api/briefings/${tradeDate}`),
  getStockBars: (symbol: string, tradeDate: string) =>
    req<{ symbol: string; name: string; sector_name: string; bars: EnrichedBar[] }>(
      `/api/stocks/${encodeURIComponent(symbol)}/bars?trade_date=${encodeURIComponent(tradeDate)}&limit=55`
    ),
  listNotes: (tradeDate: string) =>
    req<{ notes: TraderNote[] }>(`/api/notes/${tradeDate}`),
  upsertNote: (trade_date: string, symbol: string | null, content: string) =>
    req<TraderNote>("/api/notes", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ trade_date, symbol, content }),
    }),
};
