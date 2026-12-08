import { ArrowLeft, Download, RefreshCw } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, ApiError } from "../api/client";
import { useAuth } from "../auth/useAuth";
import { FinancialPlot } from "../components/Plot";
import { MetricCard, PageHeader, Panel, StatusBadge } from "../components/Primitives";
import { EmptyState, ErrorState, LoadingState } from "../components/States";
import { toDrawdownPoints, toMonthlyReturnPoints } from "../lib/charts";
import { rememberBacktest } from "../lib/recent";
import type { Data } from "plotly.js";
import type { BacktestPayload, BacktestRun, ResultRecord } from "../types";

function percent(value: number | null | undefined) {
  return value == null || !Number.isFinite(value) ? "—" : `${(value * 100).toFixed(2)}%`;
}

function ratio(value: number | null | undefined) {
  return value == null || !Number.isFinite(value) ? "—" : value.toFixed(2);
}

function resultCell(value: unknown) {
  if (value == null) return "—";
  if (typeof value === "number") return Number.isFinite(value) ? value.toLocaleString(undefined, { maximumFractionDigits: 4 }) : "—";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  return String(value);
}

function TradeTable({ rows }: { rows: ResultRecord[] }) {
  const columns = rows.length > 0
    ? ["date", "timestamp", "symbol", "side", "quantity", "price", "realized_pnl"].filter((key) => rows.some((row) => key in row))
    : [];
  if (rows.length === 0) {
    return <EmptyState title="No trades recorded" description="This run returned no trade or fill records." />;
  }
  const visible = rows.slice(-100).reverse();
  return (
    <div className="table-scroll">
      <table className="data-table">
        <thead><tr>{columns.map((column) => <th key={column}>{column.replaceAll("_", " ")}</th>)}</tr></thead>
        <tbody>
          {visible.map((row, index) => (
            <tr key={`${String(row.order_id ?? row.trade_id ?? index)}-${index}`}>
              {columns.map((column) => <td key={column}>{resultCell(row[column])}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function BacktestResultsPage() {
  const { runId = "" } = useParams();
  const { user } = useAuth();
  const [run, setRun] = useState<BacktestRun | null>(null);
  const [payload, setPayload] = useState<BacktestPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const poll = async () => {
      try {
        const latest = await api.backtest(runId);
        if (!active) return;
        setRun(latest);
        if (user) rememberBacktest(user.id, latest, `Backtest ${latest.symbols.join(", ")}`);
        if (latest.status === "completed") {
          const result = await api.backtestResults(runId);
          if (active) setPayload(result.results);
        } else if (latest.status === "failed") {
          setError(latest.error_message ?? "The backtest failed.");
        } else {
          timer = setTimeout(() => void poll(), 2000);
        }
      } catch (reason) {
        if (active) {
          setError(reason instanceof ApiError ? reason.message : "Could not retrieve backtest status.");
        }
      } finally {
        if (active) setLoading(false);
      }
    };
    void poll();
    return () => {
      active = false;
      if (timer) clearTimeout(timer);
    };
  }, [runId, user]);

  const drawdown = useMemo(
    () => payload && run ? toDrawdownPoints(payload.equity_curve, run.initial_capital) : [],
    [payload, run],
  );
  const monthlyReturns = useMemo(
    () => payload && run ? toMonthlyReturnPoints(payload.equity_curve, run.initial_capital) : [],
    [payload, run],
  );

  if (!run && loading) return <LoadingState label="Checking backtest status…" />;
  if (!run && error) return <ErrorState message={error} />;
  if (!run) return <EmptyState title="Backtest unavailable" description="The run was not found or is not accessible to this account." />;

  const metrics = payload?.metrics ?? {};
  const equityTraces: Data[] = [
    {
      type: "scatter",
      mode: "lines",
      name: "Strategy",
      x: payload?.equity_curve.map((point) => point.date) ?? [],
      y: payload?.equity_curve.map((point) => point.value) ?? [],
      line: { color: "#77a7ff", width: 2 },
    },
  ];
  if (payload?.benchmark_equity_curve?.length) {
    equityTraces.push({
      type: "scatter",
      mode: "lines",
      name: "Benchmark",
      x: payload.benchmark_equity_curve.map((point) => point.date),
      y: payload.benchmark_equity_curve.map((point) => point.value),
      line: { color: "#7d8ca2", width: 1.5, dash: "dot" },
    });
  }

  return (
    <>
      <PageHeader
        eyebrow="BACKTEST RESULTS"
        title="Simulation report"
        description={`${run.symbols.join(", ")} · ${run.start_date} — ${run.end_date} · Initial capital ${run.initial_capital.toLocaleString()} INR`}
        action={<Link className="button button-secondary" to="/backtests"><ArrowLeft size={15} /> Back to runs</Link>}
      />
      <div className="run-summary-bar">
        <div><span>Run ID</span><strong className="mono">{run.id}</strong></div>
        <div><span>Last updated</span><strong>{new Date(run.updated_at).toLocaleString()}</strong></div>
        <StatusBadge status={run.status} />
        {run.status === "running" || run.status === "queued" ? <span className="refreshing-label"><RefreshCw size={13} className="spin" /> Refreshing status</span> : null}
      </div>

      {error && <ErrorState message={error} />}
      {(run.status === "queued" || run.status === "running") && (
        <div className="job-progress">
          <div className="job-progress-icon"><RefreshCw size={17} className="spin" /></div>
          <div><strong>{run.status === "queued" ? "Waiting for a worker" : "Backtest is running"}</strong><span>Results will appear here when the backend finishes the job.</span></div>
        </div>
      )}
      {run.status === "failed" && (
        <div className="inline-alert"><strong>Backtest failed.</strong> {run.error_message ?? "Check worker logs for details."}</div>
      )}

      {payload && (
        <>
          <section className="metric-grid results-metrics" aria-label="Backtest performance metrics">
            <MetricCard label="CAGR" value={percent(metrics.cagr)} />
            <MetricCard label="Sharpe ratio" value={ratio(metrics.sharpe_ratio)} />
            <MetricCard label="Sortino ratio" value={ratio(metrics.sortino_ratio)} />
            <MetricCard label="Max drawdown" value={percent(metrics.maximum_drawdown)} tone="negative" />
            <MetricCard label="Total return" value={percent(metrics.total_return)} tone={Number(metrics.total_return) >= 0 ? "positive" : "negative"} />
            <MetricCard label="Annualized volatility" value={percent(metrics.annualized_volatility)} />
            <MetricCard label="Trades" value={metrics.number_of_trades == null ? "—" : String(metrics.number_of_trades)} />
            <MetricCard label="Win rate" value={percent(metrics.win_rate)} />
          </section>

          <section className="results-grid">
            <Panel title="Equity curve" description="Portfolio value over time; benchmark shown only when returned by the backend." className="results-wide-panel">
              {payload.equity_curve.length === 0 ? <EmptyState title="No equity observations" description="The backend returned no equity-curve points for this run." /> : <FinancialPlot data={equityTraces} title="Portfolio value (INR)" />}
            </Panel>
            <Panel title="Drawdown" description="Computed from the returned strategy equity curve.">
              <FinancialPlot
                data={[{ type: "scatter", mode: "lines", name: "Drawdown", x: drawdown.map((point) => point.date), y: drawdown.map((point) => point.value), fill: "tozeroy", line: { color: "#e87878", width: 1.5 } }]}
                title="Peak-to-trough drawdown"
                yFormat=".1%"
              />
            </Panel>
            <Panel title="Monthly returns" description="Grouped from daily equity observations returned by the engine.">
              <FinancialPlot
                data={[{ type: "bar", name: "Monthly return", x: monthlyReturns.map((point) => point.month), y: monthlyReturns.map((point) => point.value), marker: { color: monthlyReturns.map((point) => point.value >= 0 ? "#42c79a" : "#e87878") } }]}
                title="Monthly return"
                yFormat=".1%"
              />
            </Panel>
            <Panel title="Trade history" description={`${payload.fills.length || payload.trades.length} records returned by the backend.`} className="results-wide-panel" action={<span className="data-source-tag"><Download size={13} /> Stored result</span>}>
              <TradeTable rows={payload.fills.length > 0 ? payload.fills : payload.trades} />
            </Panel>
          </section>
          {payload.benchmark_metrics && (
            <Panel title="Benchmark comparison" description="Metric values from the backend result payload.">
              <div className="benchmark-metrics">
                {Object.entries(payload.benchmark_metrics).map(([key, value]) => (
                  <div key={key}><span>{key.replaceAll("_", " ")}</span><strong>{key.includes("return") || key.includes("drawdown") || key.includes("volatility") ? percent(value) : ratio(value)}</strong></div>
                ))}
              </div>
            </Panel>
          )}
        </>
      )}
    </>
  );
}
