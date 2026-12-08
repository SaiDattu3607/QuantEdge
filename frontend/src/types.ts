export interface User {
  id: string;
  email: string;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
}

export interface Project {
  id: string;
  name: string;
  description: string | null;
  created_at: string;
}

export interface Stock {
  symbol: string;
  name: string;
  exchange: string;
  available_data: boolean;
}

export interface MarketBar {
  date: string;
  symbol: string;
  open: number;
  high: number;
  low: number;
  close: number;
  adjusted_close: number;
  volume: number;
}

export type StrategyIdentifier =
  | "sma_crossover"
  | "momentum"
  | "mean_reversion"
  | "pairs_trading";

export interface StrategyVersion {
  id: string;
  version: string;
  identifier: StrategyIdentifier;
  parameters: Record<string, unknown>;
  created_at: string;
}

export interface Strategy {
  id: string;
  project_id: string | null;
  name: string;
  description: string | null;
  created_at: string;
  versions: StrategyVersion[];
}

export type BacktestStatus = "queued" | "running" | "completed" | "failed";

export interface BacktestRun {
  id: string;
  strategy_version_id: string;
  symbols: string[];
  start_date: string;
  end_date: string;
  initial_capital: number;
  status: BacktestStatus;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface BacktestRequest {
  strategy_version_id: string;
  symbols: string[];
  start_date: string;
  end_date: string;
  initial_capital: number;
  brokerage_rate: number;
  transaction_cost_rate: number;
  slippage_rate: number;
  max_position_fraction: number;
}

export interface EquityPoint {
  date: string;
  value: number;
}

export type ResultRecord = Record<string, string | number | boolean | null>;

export interface BacktestPayload {
  equity_curve: EquityPoint[];
  benchmark_equity_curve: EquityPoint[] | null;
  portfolio_history: ResultRecord[];
  fills: ResultRecord[];
  trades: ResultRecord[];
  metrics: Record<string, number | null>;
  benchmark_metrics: Record<string, number | null> | null;
}

export interface BacktestResults {
  run_id: string;
  status: BacktestStatus;
  results: BacktestPayload | null;
}

export interface PortfolioHolding {
  symbol: string;
  weight: number;
  allocation: number;
}

export interface Portfolio {
  id: string;
  name: string;
  symbols: string[];
  start_date: string;
  end_date: string;
  investment_capital: number;
  objective: "minimum_variance" | "maximum_sharpe";
  expected_return: number;
  volatility: number;
  sharpe_ratio: number | null;
  holdings: PortfolioHolding[];
  created_at: string;
}

export interface PortfolioRequest {
  name: string;
  symbols: string[];
  start_date: string;
  end_date: string;
  investment_capital: number;
  objective: "minimum_variance" | "maximum_sharpe";
  min_weight: number;
  max_weight: number;
  risk_free_rate: number;
  periods_per_year: number;
}

export interface RiskSummary {
  portfolio_id: string;
  confidence: number;
  historical_var: number;
  historical_expected_shortfall: number;
  parametric_var: number;
  parametric_expected_shortfall: number;
  maximum_drawdown: number;
  annualized_volatility: number;
  downside_deviation: number;
}

export interface RecentItem {
  id: string;
  kind: "strategy" | "backtest" | "portfolio";
  label: string;
  detail: string;
  status?: string;
  href: string;
  updated_at: string;
}
