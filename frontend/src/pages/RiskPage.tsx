import { ShieldAlert } from "lucide-react";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { api, ApiError } from "../api/client";
import { useAuth } from "../auth/useAuth";
import { Field, MetricCard, PageHeader, Panel } from "../components/Primitives";
import { EmptyState, ErrorState, LoadingState } from "../components/States";
import { readRecent } from "../lib/recent";
import type { Portfolio, RiskSummary } from "../types";

function percentage(value: number) {
  return Number.isFinite(value) ? `${(value * 100).toFixed(2)}%` : "—";
}

export function RiskPage() {
  const { user } = useAuth();
  const [searchParams] = useSearchParams();
  const initialPortfolioId = searchParams.get("portfolioId") ?? "";
  const [portfolios, setPortfolios] = useState<Portfolio[]>([]);
  const [portfolioId, setPortfolioId] = useState(initialPortfolioId);
  const [confidence, setConfidence] = useState("0.95");
  const [risk, setRisk] = useState<RiskSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [calculating, setCalculating] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!user) return;
    let active = true;
    const ids = readRecent(user.id).filter((item) => item.kind === "portfolio").map((item) => item.id);
    Promise.allSettled(ids.map((id) => api.portfolio(id)))
      .then((results) => {
        if (!active) return;
        const loaded = results.flatMap((result) => result.status === "fulfilled" ? [result.value] : []);
        if (ids.length > 0 && loaded.length === 0) {
          setError("Could not retrieve saved portfolios from the API.");
        }
        setPortfolios(loaded);
        if (!initialPortfolioId && loaded.length > 0) {
          setPortfolioId((current) => current || loaded[0].id);
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => { active = false; };
  }, [initialPortfolioId, user]);

  const selectedPortfolio = useMemo(
    () => portfolios.find((portfolio) => portfolio.id === portfolioId),
    [portfolioId, portfolios],
  );

  async function loadRisk(event?: FormEvent<HTMLFormElement>) {
    event?.preventDefault();
    setError("");
    if (!portfolioId) {
      setError("Select a saved portfolio first.");
      return;
    }
    setCalculating(true);
    try {
      setRisk(await api.risk(portfolioId, Number(confidence)));
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Could not calculate portfolio risk.");
    } finally {
      setCalculating(false);
    }
  }

  if (loading) return <LoadingState label="Loading saved portfolios…" />;

  return (
    <>
      <PageHeader
        eyebrow="RISK ANALYTICS"
        title="Understand portfolio risk"
        description="Risk measures are calculated by the backend from saved portfolio weights and historical observations."
      />
      {error && <ErrorState message={error} />}
      <div className="risk-page-grid">
        <Panel title="Risk configuration" description="Choose a portfolio and confidence level.">
          {portfolios.length === 0 ? (
            <EmptyState title="No saved portfolio found" description="Optimize and save a portfolio first; this API does not expose a portfolio collection endpoint." />
          ) : (
            <form className="stack-form" onSubmit={loadRisk}>
              <Field label="Saved portfolio">
                <select onChange={(event) => { setPortfolioId(event.target.value); setRisk(null); }} value={portfolioId}>
                  <option value="">Select a portfolio</option>
                  {portfolios.map((portfolio) => <option key={portfolio.id} value={portfolio.id}>{portfolio.name} · {portfolio.symbols.join(", ")}</option>)}
                </select>
              </Field>
              <Field label="Confidence level">
                <select onChange={(event) => setConfidence(event.target.value)} value={confidence}>
                  <option value="0.90">90%</option>
                  <option value="0.95">95%</option>
                  <option value="0.99">99%</option>
                </select>
              </Field>
              <button className="button button-primary full-width" disabled={calculating || !portfolioId} type="submit">
                <ShieldAlert size={15} /> {calculating ? "Calculating risk…" : "Calculate risk"}
              </button>
            </form>
          )}
        </Panel>

        <div className="risk-results">
          {!risk ? (
            <Panel className="risk-empty">
              <EmptyState title="Risk report not generated" description="Run risk analysis to request VaR, expected shortfall, volatility, drawdown, and downside deviation." />
            </Panel>
          ) : (
            <>
              <div className="risk-report-heading">
                <div><span className="eyebrow">PORTFOLIO RISK REPORT</span><h2>{selectedPortfolio?.name ?? "Selected portfolio"}</h2><p>{Math.round(risk.confidence * 100)}% confidence · {selectedPortfolio?.symbols.join(", ")}</p></div>
              </div>
              <section className="metric-grid risk-metric-grid">
                <MetricCard label="Historical VaR" value={percentage(risk.historical_var)} detail={`${Math.round(risk.confidence * 100)}% confidence`} tone="negative" />
                <MetricCard label="Historical CVaR" value={percentage(risk.historical_expected_shortfall)} detail="Expected shortfall" tone="negative" />
                <MetricCard label="Parametric VaR" value={percentage(risk.parametric_var)} detail="Normal-return assumption" />
                <MetricCard label="Parametric CVaR" value={percentage(risk.parametric_expected_shortfall)} detail="Expected shortfall" />
                <MetricCard label="Annualized volatility" value={percentage(risk.annualized_volatility)} />
                <MetricCard label="Maximum drawdown" value={percentage(risk.maximum_drawdown)} tone="negative" />
                <MetricCard label="Downside deviation" value={percentage(risk.downside_deviation)} />
              </section>
              <Panel title="Model availability" description="Metrics not returned by the current backend are intentionally left unreported.">
                <div className="availability-list">
                  <div><span className="availability-check">✓</span><span><strong>Historical and parametric VaR / expected shortfall</strong><small>Calculated from selected portfolio historical returns.</small></span><span className="feature-available">Available</span></div>
                  <div><span className="availability-check">✓</span><span><strong>Volatility, drawdown, downside deviation</strong><small>Values returned by the portfolio risk endpoint.</small></span><span className="feature-available">Available</span></div>
                  <div><span className="availability-pending">—</span><span><strong>Beta and risk comparisons</strong><small>The current risk response does not include these measures.</small></span><span className="feature-pending">Not exposed</span></div>
                </div>
              </Panel>
            </>
          )}
        </div>
      </div>
    </>
  );
}
