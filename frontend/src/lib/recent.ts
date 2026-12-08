import type { RecentItem, Strategy, BacktestRun, Portfolio } from "../types";

function storageKey(userId: string) {
  return `quantedge.${userId}.recent`;
}

export function readRecent(userId: string): RecentItem[] {
  const raw = window.localStorage.getItem(storageKey(userId));
  if (!raw) {
    return [];
  }
  try {
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) {
      throw new TypeError("Recent activity storage is not a list.");
    }
    return parsed as RecentItem[];
  } catch (error) {
    console.warn("Could not read locally cached QuantEdge activity.", error);
    return [];
  }
}

export function rememberRecent(userId: string, item: RecentItem) {
  const entries = readRecent(userId).filter(
    (existing) => !(existing.kind === item.kind && existing.id === item.id),
  );
  entries.unshift(item);
  window.localStorage.setItem(storageKey(userId), JSON.stringify(entries.slice(0, 12)));
}

export function rememberStrategy(userId: string, strategy: Strategy) {
  rememberRecent(userId, {
    id: strategy.id,
    kind: "strategy",
    label: strategy.name,
    detail: strategy.versions
      .map((version) => `${version.identifier} · v${version.version}`)
      .join(", "),
    href: "/research",
    updated_at: strategy.created_at,
  });
}

export function rememberBacktest(userId: string, run: BacktestRun, label: string) {
  rememberRecent(userId, {
    id: run.id,
    kind: "backtest",
    label,
    detail: `${run.symbols.join(", ")} · ${run.start_date} — ${run.end_date}`,
    status: run.status,
    href: `/backtests/${run.id}`,
    updated_at: run.updated_at,
  });
}

export function rememberPortfolio(userId: string, portfolio: Portfolio) {
  rememberRecent(userId, {
    id: portfolio.id,
    kind: "portfolio",
    label: portfolio.name,
    detail: `${portfolio.objective.replaceAll("_", " ")} · ${portfolio.symbols.join(", ")}`,
    href: "/risk",
    updated_at: portfolio.created_at,
  });
}
