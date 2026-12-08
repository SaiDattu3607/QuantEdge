import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { ApiError, SESSION_EXPIRED_EVENT } from "../api/client";

const mocks = vi.hoisted(() => ({
  api: {
    login: vi.fn(),
    register: vi.fn(),
    me: vi.fn(),
    projects: vi.fn(),
    stocks: vi.fn(),
    createProject: vi.fn(),
    createStrategy: vi.fn(),
    strategy: vi.fn(),
    submitBacktest: vi.fn(),
    backtest: vi.fn(),
    backtestResults: vi.fn(),
  },
  setAccessToken: vi.fn(),
  SESSION_EXPIRED_EVENT: "quantedge:session-expired",
}));

vi.mock("../api/client", () => ({
  api: mocks.api,
  setAccessToken: mocks.setAccessToken,
  SESSION_EXPIRED_EVENT: mocks.SESSION_EXPIRED_EVENT,
  ApiError: class MockApiError extends Error {
    status = 400;
    code = "api_error";
  },
}));

vi.mock("react-plotly.js/factory", () => ({
  default: () => () => null,
}));

vi.mock("plotly.js-basic-dist-min", () => ({
  default: {},
}));

const testUser = {
  id: "user-1",
  email: "researcher@example.com",
  created_at: "2026-01-01T00:00:00Z",
};

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

async function signIn(user = userEvent.setup()) {
  mocks.api.login.mockResolvedValue({
    access_token: "test-token",
    token_type: "bearer",
    expires_in: 1800,
  });
  mocks.api.me.mockResolvedValue(testUser);
  mocks.api.projects.mockResolvedValue([]);
  mocks.api.stocks.mockResolvedValue([]);
  mocks.api.backtest.mockResolvedValue(null);
  renderAt("/login");
  await user.type(screen.getByLabelText("Email address"), testUser.email);
  await user.type(screen.getByLabelText(/Password/), "a-secure-password");
  await user.click(screen.getByRole("button", { name: /sign in/i }));
  await screen.findByRole("heading", { name: /good research starts with a clear view/i });
  return user;
}

describe("QuantEdge application workflows", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    window.sessionStorage.clear();
    window.localStorage.clear();
  });

  it("registers an account through the API and starts a session", async () => {
    const user = userEvent.setup();
    mocks.api.register.mockResolvedValue(testUser);
    mocks.api.login.mockResolvedValue({
      access_token: "test-token",
      token_type: "bearer",
      expires_in: 1800,
    });
    mocks.api.me.mockResolvedValue(testUser);
    mocks.api.projects.mockResolvedValue([]);
    mocks.api.stocks.mockResolvedValue([]);

    renderAt("/register");
    await user.type(screen.getByLabelText("Email address"), testUser.email);
    await user.type(screen.getByLabelText(/Password/), "a-secure-password");
    await user.click(screen.getByRole("button", { name: /create account/i }));

    expect(mocks.api.register).toHaveBeenCalledWith(testUser.email, "a-secure-password");
    expect(mocks.api.login).toHaveBeenCalledWith(testUser.email, "a-secure-password");
    expect(await screen.findByRole("heading", { name: /good research starts/i })).toBeVisible();
  });

  it("shows a sign-in error instead of hiding a rejected API response", async () => {
    const user = userEvent.setup();
    mocks.api.login.mockRejectedValue(new ApiError("Invalid email or password.", 401));
    renderAt("/login");
    await user.type(screen.getByLabelText("Email address"), testUser.email);
    await user.type(screen.getByLabelText("Password"), "wrong-password");
    await user.click(screen.getByRole("button", { name: /sign in/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid email or password.");
  });

  it("keeps a saved session when session verification fails transiently", async () => {
    window.sessionStorage.setItem("quantedge.access-token", "saved-token");
    mocks.api.me.mockRejectedValue(new Error("network unavailable"));
    renderAt("/");

    expect(await screen.findByRole("heading", { name: "Session verification unavailable" })).toBeVisible();
    expect(window.sessionStorage.getItem("quantedge.access-token")).toBe("saved-token");
  });

  it("clears protected UI state when an authenticated request reports an expired token", async () => {
    window.sessionStorage.setItem("quantedge.access-token", "expired-token");
    mocks.api.me.mockResolvedValue(testUser);
    mocks.api.projects.mockResolvedValue([]);
    mocks.api.stocks.mockResolvedValue([]);
    renderAt("/");
    await screen.findByRole("heading", { name: /good research starts/i });

    window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));

    expect(await screen.findByRole("heading", { name: /sign in to your workspace/i })).toBeVisible();
    expect(window.sessionStorage.getItem("quantedge.access-token")).toBeNull();
  });

  it("navigates to market data after authentication", async () => {
    const user = await signIn();
    await user.click(screen.getByRole("link", { name: /market data/i }));
    expect(await screen.findByRole("heading", { name: "Historical market data" })).toBeVisible();
    expect(mocks.api.stocks).toHaveBeenCalled();
  });

  it("creates a project from the dashboard form using the API response", async () => {
    const user = await signIn();
    await screen.findByRole("button", { name: /new project/i });
    mocks.api.createProject.mockResolvedValue({
      id: "project-1",
      name: "Volatility research",
      description: "Test description",
      created_at: "2026-01-01T00:00:00Z",
    });
    await user.click(screen.getByRole("button", { name: /new project/i }));
    await user.type(screen.getByLabelText("Project name"), "Volatility research");
    await user.type(screen.getByLabelText(/Description/), "Test description");
    await user.click(screen.getByRole("button", { name: /create project/i }));

    await waitFor(() => expect(mocks.api.createProject).toHaveBeenCalledWith({
      name: "Volatility research",
      description: "Test description",
    }));
    expect(await screen.findByText("Volatility research")).toBeVisible();
  });

  it("submits a backtest and displays its API-backed result", async () => {
    const user = await signIn();
    const strategy = {
      id: "strategy-1",
      project_id: null,
      name: "Momentum study",
      description: null,
      created_at: "2026-01-01T00:00:00Z",
      versions: [{
        id: "version-1",
        version: "1.0",
        identifier: "momentum",
        parameters: { lookback: 20, top_n: 1, weight_per_asset: 0.2 },
        created_at: "2026-01-01T00:00:00Z",
      }],
    };
    window.localStorage.setItem("quantedge.user-1.recent", JSON.stringify([{
      id: strategy.id,
      kind: "strategy",
      label: strategy.name,
      detail: "momentum · v1.0",
      href: "/research",
      updated_at: strategy.created_at,
    }]));
    mocks.api.strategy.mockResolvedValue(strategy);
    mocks.api.stocks.mockResolvedValue([{
      symbol: "RELIANCE.NS",
      name: "Reliance Industries",
      exchange: "NSE",
      available_data: true,
    }]);
    const completedRun = {
      id: "run-1",
      strategy_version_id: "version-1",
      symbols: ["RELIANCE.NS"],
      start_date: "2024-01-01",
      end_date: "2024-12-31",
      initial_capital: 100000,
      status: "completed",
      error_message: null,
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
    };
    mocks.api.submitBacktest.mockResolvedValue(completedRun);
    mocks.api.backtest.mockResolvedValue(completedRun);
    mocks.api.backtestResults.mockResolvedValue({
      run_id: "run-1",
      status: "completed",
      results: {
        equity_curve: [
          { date: "2024-01-01", value: 100000 },
          { date: "2024-12-31", value: 110000 },
        ],
        benchmark_equity_curve: null,
        portfolio_history: [],
        fills: [],
        trades: [],
        metrics: {
          cagr: 0.1,
          sharpe_ratio: 1.2,
          sortino_ratio: 1.4,
          maximum_drawdown: -0.05,
          total_return: 0.1,
          annualized_volatility: 0.12,
          number_of_trades: 2,
          win_rate: 0.5,
        },
        benchmark_metrics: null,
      },
    });

    await user.click(screen.getByRole("link", { name: /backtesting/i }));
    await screen.findByRole("heading", { name: "Configure a reproducible backtest" });
    await user.click(screen.getByRole("button", { name: /run backtest/i }));

    expect(await screen.findByRole("heading", { name: "Simulation report" })).toBeVisible();
    expect(mocks.api.submitBacktest).toHaveBeenCalledWith(expect.objectContaining({
      strategy_version_id: "version-1",
      symbols: ["RELIANCE.NS"],
      initial_capital: 100000,
    }));
    expect((await screen.findAllByText("10.00%")).length).toBeGreaterThan(0);
  });
});
