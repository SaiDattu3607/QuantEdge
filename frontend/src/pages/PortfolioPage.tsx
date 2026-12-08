import { ArrowRight, PieChart, SlidersHorizontal } from "lucide-react";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import type { Data } from "plotly.js";
import { api, ApiError } from "../api/client";
import { useAuth } from "../auth/useAuth";
import { FinancialPlot } from "../components/Plot";
import { Field, MetricCard, PageHeader, Panel } from "../components/Primitives";
import { EmptyState, ErrorState, LoadingState } from "../components/States";
import { rememberPortfolio } from "../lib/recent";
import type { Portfolio, Stock } from "../types";

function isoDaysAgo(days: number) {
  const date = new Date();
  date.setDate(date.getDate() - days);
  return date.toISOString().slice(0, 10);
}

export function PortfolioPage() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [stocks, setStocks] = useState<Stock[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [startDate, setStartDate] = useState(() => isoDaysAgo(365 * 3));
  const [endDate, setEndDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [name, setName] = useState("Research portfolio");
  const [capital, setCapital] = useState("100000");
  const [objective, setObjective] = useState<"minimum_variance" | "maximum_sharpe">("maximum_sharpe");
  const [minWeight, setMinWeight] = useState("0");
  const [maxWeight, setMaxWeight] = useState("1");
  const [riskFreeRate, setRiskFreeRate] = useState("0");
  const [portfolio, setPortfolio] = useState<Portfolio | null>(null);
  const [loading, setLoading] = useState(true);
  const [optimizing, setOptimizing] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    api.stocks()
      .then((items) => {
        if (!active) return;
        setStocks(items);
        const available = items.filter((item) => item.available_data);
        setSelected(available.slice(0, 3).map((item) => item.symbol));
      })
      .catch((reason) => {
        if (active) setError(reason instanceof ApiError ? reason.message : "Could not load instrument catalog.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => { active = false; };
  }, []);

  function toggleSymbol(symbol: string) {
    setSelected((current) =>
      current.includes(symbol)
        ? current.filter((value) => value !== symbol)
        : current.length < 20 ? [...current, symbol] : current,
    );
  }

  async function optimize(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    if (selected.length < 2) {
      setError("Select at least two instruments to estimate a covariance matrix.");
      return;
    }
    if (startDate > endDate) {
      setError("Start date must be on or before end date.");
      return;
    }
    setOptimizing(true);
    try {
      const result = await api.optimizePortfolio({
        name: name.trim(),
        symbols: selected,
        start_date: startDate,
        end_date: endDate,
        investment_capital: Number(capital),
        objective,
        min_weight: Number(minWeight),
        max_weight: Number(maxWeight),
        risk_free_rate: Number(riskFreeRate),
        periods_per_year: 252,
      });
      setPortfolio(result);
      if (user) rememberPortfolio(user.id, result);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Portfolio optimization failed.");
    } finally {
      setOptimizing(false);
    }
  }

  const allocationTrace = useMemo<Data[]>(() => portfolio ? [{
    type: "pie",
    labels: portfolio.holdings.map((holding) => holding.symbol),
    values: portfolio.holdings.map((holding) => holding.weight),
    hole: 0.64,
    textinfo: "label+percent",
    textposition: "outside",
    marker: { colors: ["#6e9eff", "#46c49a", "#e7ae65", "#a38be8", "#e17b85"] },
    hovertemplate: "%{label}<br>Weight %{percent}<extra></extra>",
  }] : [], [portfolio]);

  if (loading) return <LoadingState label="Loading available instruments…" />;

  return (
    <>
      <PageHeader
        eyebrow="PORTFOLIO LAB"
        title="Construct a portfolio from historical data"
        description="Optimize long-only allocations using the backend's historical return and covariance estimates."
      />
      {error && <ErrorState message={error} />}
      <div className="portfolio-layout">
        <Panel title="Optimization inputs" description="Constraints apply to each asset; the solver validates feasibility." className="portfolio-controls">
          <form className="stack-form" onSubmit={optimize}>
            <Field label="Portfolio name">
              <input maxLength={120} onChange={(event) => setName(event.target.value)} required value={name} />
            </Field>
            <Field label="Instrument universe" hint="Choose at least two; allocation is computed from available processed history.">
              <div className="symbol-grid portfolio-symbol-grid">
                {stocks.map((stock) => (
                  <label className="symbol-check" key={stock.symbol}>
                    <input checked={selected.includes(stock.symbol)} onChange={() => toggleSymbol(stock.symbol)} type="checkbox" />
                    <span>{stock.symbol.replace(".NS", "")}</span>
                    {!stock.available_data && <small>No data</small>}
                  </label>
                ))}
              </div>
            </Field>
            <div className="form-grid two-col">
              <Field label="Start date">
                <input max={endDate} onChange={(event) => setStartDate(event.target.value)} required type="date" value={startDate} />
              </Field>
              <Field label="End date">
                <input min={startDate} onChange={(event) => setEndDate(event.target.value)} required type="date" value={endDate} />
              </Field>
            </div>
            <Field label="Investment capital (INR)">
              <input min="1" onChange={(event) => setCapital(event.target.value)} required step="any" type="number" value={capital} />
            </Field>
            <Field label="Optimization objective">
              <select onChange={(event) => setObjective(event.target.value as typeof objective)} value={objective}>
                <option value="maximum_sharpe">Maximum Sharpe ratio</option>
                <option value="minimum_variance">Minimum variance</option>
              </select>
            </Field>
            <div className="form-grid two-col">
              <Field label="Minimum asset weight" hint="Fraction from 0 to 1">
                <input max="1" min="0" onChange={(event) => setMinWeight(event.target.value)} required step="any" type="number" value={minWeight} />
              </Field>
              <Field label="Maximum asset weight" hint="Fraction from 0 to 1">
                <input max="1" min="0" onChange={(event) => setMaxWeight(event.target.value)} required step="any" type="number" value={maxWeight} />
              </Field>
            </div>
            {objective === "maximum_sharpe" && (
              <Field label="Risk-free rate (annual)">
                <input min="-0.99" onChange={(event) => setRiskFreeRate(event.target.value)} required step="any" type="number" value={riskFreeRate} />
              </Field>
            )}
            <button className="button button-primary full-width" disabled={optimizing} type="submit">
              <SlidersHorizontal size={15} /> {optimizing ? "Optimizing…" : "Optimize portfolio"}
            </button>
          </form>
        </Panel>

        <div className="portfolio-results">
          {!portfolio ? (
            <Panel className="portfolio-empty">
              <EmptyState
                title="Your allocation will appear here"
                description="Submit an optimization request to calculate weights and risk estimates from backend market data."
                action={<span className="api-backed-tag"><span /> No sample results</span>}
              />
            </Panel>
          ) : (
            <>
              <section className="metric-grid portfolio-metrics">
                <MetricCard label="Expected annual return" value={`${(portfolio.expected_return * 100).toFixed(2)}%`} />
                <MetricCard label="Estimated volatility" value={`${(portfolio.volatility * 100).toFixed(2)}%`} />
                <MetricCard label="Sharpe ratio" value={portfolio.sharpe_ratio == null ? "—" : portfolio.sharpe_ratio.toFixed(2)} />
                <MetricCard label="Assets allocated" value={String(portfolio.holdings.length)} detail={`${portfolio.investment_capital.toLocaleString()} INR capital`} />
              </section>
              <Panel title="Optimized allocation" description={`Saved portfolio · ${portfolio.objective.replaceAll("_", " ")}`} action={<button className="button button-secondary button-small" onClick={() => navigate(`/risk?portfolioId=${encodeURIComponent(portfolio.id)}`)} type="button">View risk <ArrowRight size={14} /></button>}>
                <div className="allocation-layout">
                  <div className="allocation-chart"><FinancialPlot data={allocationTrace} title="Portfolio weights" /></div>
                  <div className="allocation-list">
                    {portfolio.holdings.map((holding) => (
                      <div className="allocation-row" key={holding.symbol}>
                        <span className="allocation-symbol">{holding.symbol}</span>
                        <strong>{(holding.weight * 100).toFixed(2)}%</strong>
                        <small>{holding.allocation.toLocaleString(undefined, { style: "currency", currency: "INR", maximumFractionDigits: 0 })}</small>
                      </div>
                    ))}
                  </div>
                </div>
              </Panel>
              <Panel title="Efficient frontier" description="Frontier generation is not exposed by the current portfolio API.">
                <EmptyState
                  title="Frontier endpoint not available"
                  description="The backend currently returns a single minimum-variance or maximum-Sharpe allocation. This view does not fabricate a curve."
                  action={<span className="api-backed-tag"><span /> Waiting for backend support</span>}
                />
              </Panel>
            </>
          )}
          {portfolio && (
            <div className="portfolio-note"><PieChart size={15} /> Allocation weights and estimates above are returned by the portfolio API and reflect the selected historical date range.</div>
          )}
        </div>
      </div>
    </>
  );
}
