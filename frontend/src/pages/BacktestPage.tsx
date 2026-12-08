import { ArrowRight, Play, Settings2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, ApiError } from "../api/client";
import { useAuth } from "../auth/useAuth";
import { Field, PageHeader, Panel } from "../components/Primitives";
import { EmptyState, ErrorState, LoadingState } from "../components/States";
import { rememberBacktest, readRecent } from "../lib/recent";
import type { RecentItem, Stock, Strategy } from "../types";

function defaultStartDate() {
  const date = new Date();
  date.setFullYear(date.getFullYear() - 3);
  return date.toISOString().slice(0, 10);
}

export function BacktestPage() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [strategies, setStrategies] = useState<Strategy[]>([]);
  const [selectedVersionId, setSelectedVersionId] = useState("");
  const [stocks, setStocks] = useState<Stock[]>([]);
  const [selectedSymbols, setSelectedSymbols] = useState<string[]>([]);
  const [startDate, setStartDate] = useState(() => defaultStartDate());
  const [endDate, setEndDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [initialCapital, setInitialCapital] = useState("100000");
  const [brokerage, setBrokerage] = useState("0");
  const [transactionCost, setTransactionCost] = useState("0");
  const [slippage, setSlippage] = useState("0");
  const [maxPosition, setMaxPosition] = useState("0.25");
  const [recentRuns, setRecentRuns] = useState<RecentItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  const loadOptions = useCallback(async () => {
    if (!user) return;
    try {
      const recent = readRecent(user.id);
      setRecentRuns(recent.filter((item) => item.kind === "backtest"));
      const strategyIds = recent.filter((item) => item.kind === "strategy").map((item) => item.id);
      const [stockList, loadedStrategies] = await Promise.all([
        api.stocks(),
        Promise.allSettled(strategyIds.map((id) => api.strategy(id))),
      ]);
      const strategyList = loadedStrategies.flatMap((item) =>
        item.status === "fulfilled" ? [item.value] : [],
      );
      setStocks(stockList);
      setStrategies(strategyList);
      if (strategyList.length > 0) setSelectedVersionId(strategyList[0].versions[0]?.id ?? "");
      const available = stockList.filter((item) => item.available_data);
      if (available.length > 0) setSelectedSymbols([available[0].symbol]);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Could not load backtest options.");
    } finally {
      setLoading(false);
    }
  }, [user]);

  useEffect(() => {
    void loadOptions();
  }, [loadOptions]);

  function retryOptions() {
    setLoading(true);
    setError("");
    void loadOptions();
  }

  useEffect(() => {
    if (!user) return;
    let active = true;
    const stored = readRecent(user.id).filter((item) => item.kind === "backtest");
    const refreshStatuses = async () => {
      const refreshed = await Promise.all(stored.map(async (item) => {
        try {
          const run = await api.backtest(item.id);
          rememberBacktest(user.id, run, item.label);
          return { ...item, status: run.status, updated_at: run.updated_at };
        } catch {
          return item;
        }
      }));
      if (active) setRecentRuns(refreshed.filter((item) => item.kind === "backtest"));
    };
    void refreshStatuses();
    return () => { active = false; };
  }, [user]);

  const versions = useMemo(
    () => strategies.flatMap((strategy) =>
      strategy.versions.map((version) => ({
        id: version.id,
        label: `${strategy.name} · v${version.version} · ${version.identifier.replaceAll("_", " ")}`,
      })),
    ),
    [strategies],
  );

  function toggleSymbol(symbol: string) {
    setSelectedSymbols((current) =>
      current.includes(symbol)
        ? current.filter((value) => value !== symbol)
        : current.length < 20 ? [...current, symbol] : current,
    );
  }

  async function submitBacktest(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    if (!selectedVersionId) {
      setError("Create or select a registered strategy version in the Research Lab first.");
      return;
    }
    if (selectedSymbols.length === 0) {
      setError("Select at least one instrument.");
      return;
    }
    if (startDate > endDate) {
      setError("Start date must be on or before end date.");
      return;
    }
    setSubmitting(true);
    try {
      const run = await api.submitBacktest({
        strategy_version_id: selectedVersionId,
        symbols: selectedSymbols,
        start_date: startDate,
        end_date: endDate,
        initial_capital: Number(initialCapital),
        brokerage_rate: Number(brokerage),
        transaction_cost_rate: Number(transactionCost),
        slippage_rate: Number(slippage),
        max_position_fraction: Number(maxPosition),
      });
      const strategyName = strategies.find((strategy) =>
        strategy.versions.some((version) => version.id === selectedVersionId),
      )?.name ?? "Backtest";
      if (user) rememberBacktest(user.id, run, strategyName);
      navigate(`/backtests/${run.id}`);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Could not queue the backtest.");
    } finally {
      setSubmitting(false);
    }
  }

  if (loading) return <LoadingState label="Loading backtest configuration…" />;

  return (
    <>
      <PageHeader
        eyebrow="BACKTESTING LAB"
        title="Configure a reproducible backtest"
        description="Submit a strategy version and historical universe to the asynchronous engine."
      />
      {error && <ErrorState message={error} onRetry={retryOptions} />}
      <div className="backtest-layout">
        <Panel title="Simulation setup" description="The run is queued and executed by the backend worker." className="backtest-config-panel">
          {versions.length === 0 ? (
            <EmptyState
              title="Register a strategy first"
              description="Backtests can only use built-in strategy versions registered through the Research Lab."
              action={<Link className="button button-primary button-small" to="/research">Open Research Lab <ArrowRight size={14} /></Link>}
            />
          ) : (
            <form className="stack-form" onSubmit={submitBacktest}>
              <Field label="Strategy version">
                <select onChange={(event) => setSelectedVersionId(event.target.value)} required value={selectedVersionId}>
                  {versions.map((version) => <option key={version.id} value={version.id}>{version.label}</option>)}
                </select>
              </Field>
              <div className="date-range-heading"><span>Historical period</span><span>Inclusive dates</span></div>
              <div className="form-grid two-col">
                <Field label="Start date">
                  <input max={endDate} onChange={(event) => setStartDate(event.target.value)} required type="date" value={startDate} />
                </Field>
                <Field label="End date">
                  <input min={startDate} onChange={(event) => setEndDate(event.target.value)} required type="date" value={endDate} />
                </Field>
              </div>
              <Field label="Instrument universe" hint="Select up to 20 supported NSE instruments.">
                <div className="selected-symbols">
                  {selectedSymbols.map((symbol) => <span className="symbol-chip" key={symbol}>{symbol}<button aria-label={`Remove ${symbol}`} onClick={() => toggleSymbol(symbol)} type="button">×</button></span>)}
                  {selectedSymbols.length === 0 && <span className="subtle-copy">Choose one or more symbols below.</span>}
                </div>
                <div className="symbol-grid">
                  {stocks.map((stock) => (
                    <label className="symbol-check" key={stock.symbol}>
                      <input checked={selectedSymbols.includes(stock.symbol)} onChange={() => toggleSymbol(stock.symbol)} type="checkbox" />
                      <span>{stock.symbol.replace(".NS", "")}</span>
                      {!stock.available_data && <small>No data</small>}
                    </label>
                  ))}
                </div>
              </Field>
              <Field label="Initial capital (INR)">
                <input min="1" onChange={(event) => setInitialCapital(event.target.value)} required step="any" type="number" value={initialCapital} />
              </Field>
              <details className="advanced-config">
                <summary><Settings2 size={15} /> Execution and transaction assumptions</summary>
                <div className="form-grid two-col advanced-fields">
                  <Field label="Brokerage rate" hint="Rate per trade, decimal form">
                    <input min="0" onChange={(event) => setBrokerage(event.target.value)} step="any" type="number" value={brokerage} />
                  </Field>
                  <Field label="Other transaction cost" hint="Rate per trade, decimal form">
                    <input min="0" onChange={(event) => setTransactionCost(event.target.value)} step="any" type="number" value={transactionCost} />
                  </Field>
                  <Field label="Slippage rate">
                    <input max="0.99" min="0" onChange={(event) => setSlippage(event.target.value)} step="any" type="number" value={slippage} />
                  </Field>
                  <Field label="Max position fraction">
                    <input max="1" min="0.001" onChange={(event) => setMaxPosition(event.target.value)} step="any" type="number" value={maxPosition} />
                  </Field>
                </div>
                <p className="field-hint">Market orders generated after the close are filled no earlier than the next represented session open, according to the existing engine.</p>
              </details>
              <button className="button button-primary full-width" disabled={submitting} type="submit">
                <Play size={15} /> {submitting ? "Queueing backtest…" : "Run backtest"}
              </button>
            </form>
          )}
        </Panel>

        <Panel title="Recent runs" description="Runs saved in this browser; status is refreshed from the API.">
          {recentRuns.length === 0 ? (
            <EmptyState title="No recent runs" description="A run you submit will appear here with its live status." />
          ) : (
            <div className="recent-run-list">
              {recentRuns.map((item) => (
                <Link className="recent-run-row" key={item.id} to={item.href}>
                  <span className="run-status-mark"><span /></span>
                  <span className="activity-copy"><strong>{item.label}</strong><small>{item.detail}</small></span>
                  <span className={`status-badge status-${(item.status ?? "queued").replaceAll("_", "-")}`}><span className="status-dot" />{item.status ?? "queued"}</span>
                </Link>
              ))}
            </div>
          )}
          <div className="activity-note">The API does not expose a backtest-list endpoint, so only runs initiated in this browser are discoverable here.</div>
        </Panel>
      </div>
    </>
  );
}
