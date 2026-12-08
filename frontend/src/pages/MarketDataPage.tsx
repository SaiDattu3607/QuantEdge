import { Download, Search, SlidersHorizontal } from "lucide-react";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { api, ApiError } from "../api/client";
import { EmptyState, ErrorState, LoadingState } from "../components/States";
import { Field, PageHeader, Panel } from "../components/Primitives";
import { FinancialPlot } from "../components/Plot";
import type { Data } from "plotly.js";
import type { MarketBar, Stock } from "../types";

function isoDaysAgo(days: number) {
  const date = new Date();
  date.setDate(date.getDate() - days);
  return date.toISOString().slice(0, 10);
}

export function MarketDataPage() {
  const [stocks, setStocks] = useState<Stock[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [startDate, setStartDate] = useState(() => isoDaysAgo(365));
  const [endDate, setEndDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [search, setSearch] = useState("");
  const [bars, setBars] = useState<MarketBar[]>([]);
  const [loadingStocks, setLoadingStocks] = useState(true);
  const [loadingData, setLoadingData] = useState(false);
  const [error, setError] = useState("");
  const [partialErrors, setPartialErrors] = useState<string[]>([]);

  useEffect(() => {
    let active = true;
    api.stocks()
      .then((items) => {
        if (!active) return;
        setStocks(items);
        const firstAvailable = items.find((item) => item.available_data) ?? items[0];
        if (firstAvailable) setSelected([firstAvailable.symbol]);
      })
      .catch((reason) => {
        if (active) setError(reason instanceof ApiError ? reason.message : "Could not load the stock catalog.");
      })
      .finally(() => {
        if (active) setLoadingStocks(false);
      });
    return () => { active = false; };
  }, []);

  const filteredStocks = useMemo(() => {
    const term = search.trim().toLowerCase();
    return stocks.filter((stock) =>
      !term || `${stock.symbol} ${stock.name}`.toLowerCase().includes(term),
    );
  }, [search, stocks]);

  async function loadHistory(event?: FormEvent<HTMLFormElement>) {
    event?.preventDefault();
    if (selected.length === 0) {
      setError("Select at least one instrument.");
      return;
    }
    if (startDate > endDate) {
      setError("Start date must be on or before end date.");
      return;
    }
    setLoadingData(true);
    setError("");
    setPartialErrors([]);
    const settled = await Promise.allSettled(
      selected.map(async (symbol) => ({
        symbol,
        rows: await api.marketData(symbol, startDate, endDate),
      })),
    );
    const successful: MarketBar[] = [];
    const failed: string[] = [];
    for (let index = 0; index < settled.length; index += 1) {
      const result = settled[index];
      if (result.status === "fulfilled") {
        successful.push(...result.value.rows);
      } else {
        const reason = result.reason;
        failed.push(
          `${selected[index]}: ${reason instanceof ApiError ? reason.message : "Request failed"}`,
        );
      }
    }
    setBars(successful.sort((left, right) => left.date.localeCompare(right.date)));
    setPartialErrors(failed);
    if (successful.length === 0 && failed.length > 0) setError(failed.join(" · "));
    setLoadingData(false);
  }

  function toggleSymbol(symbol: string) {
    setSelected((current) =>
      current.includes(symbol)
        ? current.filter((value) => value !== symbol)
        : current.length < 5
          ? [...current, symbol]
          : current,
    );
  }

  const traces: Data[] = selected.flatMap((symbol): Data[] => {
    const series = bars.filter((bar) => bar.symbol === symbol);
    if (series.length === 0) return [];
    const trace: Data = {
      type: "scatter",
      mode: "lines",
      name: symbol,
      x: series.map((bar) => bar.date),
      y: series.map((bar) => bar.adjusted_close),
      line: { width: 1.8 },
      hovertemplate: "%{x|%d %b %Y}<br>₹%{y:,.2f}<extra>%{fullData.name}</extra>",
    };
    return [trace];
  });

  const tableRows = [...bars].sort((left, right) => right.date.localeCompare(left.date)).slice(0, 200);

  return (
    <>
      <PageHeader
        eyebrow="MARKET DATA"
        title="Historical market data"
        description="Inspect daily OHLCV observations served by your configured QuantEdge data store."
      />
      {loadingStocks ? <LoadingState label="Loading instrument catalog…" /> : (
        <div className="market-layout">
          <Panel title="Data selection" description="Choose up to five instruments and an inclusive date range." className="market-controls">
            <form className="stack-form" onSubmit={loadHistory}>
              <Field label="Search instruments">
                <span className="input-with-icon">
                  <Search size={15} aria-hidden="true" />
                  <input onChange={(event) => setSearch(event.target.value)} placeholder="Symbol or company" value={search} />
                </span>
              </Field>
              <div className="symbol-picker">
                {filteredStocks.map((stock) => (
                  <label className="symbol-option" key={stock.symbol}>
                    <input checked={selected.includes(stock.symbol)} onChange={() => toggleSymbol(stock.symbol)} type="checkbox" />
                    <span className="symbol-option-text"><strong>{stock.symbol.replace(".NS", "")}</strong><small>{stock.name}</small></span>
                    <span className={`mini-data-dot ${stock.available_data ? "is-ready" : ""}`} title={stock.available_data ? "Historical data available" : "No local historical data"} />
                  </label>
                ))}
                {filteredStocks.length === 0 && <p className="subtle-copy">No instruments match this search.</p>}
              </div>
              <div className="form-grid two-col">
                <Field label="Start date">
                  <input max={endDate} onChange={(event) => setStartDate(event.target.value)} required type="date" value={startDate} />
                </Field>
                <Field label="End date">
                  <input min={startDate} onChange={(event) => setEndDate(event.target.value)} required type="date" value={endDate} />
                </Field>
              </div>
              {error && <div className="inline-alert" role="alert">{error}</div>}
              <button className="button button-primary full-width" disabled={loadingData || selected.length === 0} type="submit">
                {loadingData ? "Loading observations…" : <><SlidersHorizontal size={15} /> Load market history</>}
              </button>
            </form>
            <div className="market-note">
              <strong>Price convention</strong>
              <span>The chart uses adjusted close; the table keeps raw OHLCV and adjusted close separate.</span>
            </div>
          </Panel>

          <div className="market-results">
            {loadingData ? <LoadingState label="Requesting historical observations…" /> : error && bars.length === 0 ? (
              <ErrorState message={error} onRetry={() => void loadHistory()} />
            ) : bars.length === 0 ? (
              <Panel className="market-empty">
                <EmptyState title="Select a date range to begin" description="Historical observations are loaded from the backend; no example prices are shown." />
              </Panel>
            ) : (
              <>
                <Panel title="Adjusted closing prices" description={`${bars.length.toLocaleString()} observations · ${selected.join(", ")}`} className="chart-panel">
                  <FinancialPlot data={traces} title="Adjusted close (INR)" />
                </Panel>
                {partialErrors.length > 0 && <div className="inline-alert" role="status">{partialErrors.join(" · ")}</div>}
                <Panel title="Daily OHLCV" description={`Showing the latest ${Math.min(tableRows.length, 200)} rows from the selected symbols.`} action={<span className="data-source-tag"><Download size={13} /> Backend data</span>}>
                  <div className="table-scroll">
                    <table className="data-table">
                      <thead><tr><th>Date</th><th>Symbol</th><th>Open</th><th>High</th><th>Low</th><th>Close</th><th>Adjusted close</th><th>Volume</th></tr></thead>
                      <tbody>
                        {tableRows.map((bar) => (
                          <tr key={`${bar.symbol}-${bar.date}`}>
                            <td>{bar.date}</td><td className="table-symbol">{bar.symbol}</td>
                            <td>{bar.open.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</td>
                            <td>{bar.high.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</td>
                            <td>{bar.low.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</td>
                            <td>{bar.close.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</td>
                            <td>{bar.adjusted_close.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</td>
                            <td>{bar.volume.toLocaleString()}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </Panel>
              </>
            )}
          </div>
        </div>
      )}
    </>
  );
}
