import type {
  BacktestRequest,
  BacktestResults,
  BacktestRun,
  MarketBar,
  Portfolio,
  PortfolioRequest,
  Project,
  RiskSummary,
  Stock,
  Strategy,
  TokenResponse,
  User,
} from "../types";

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "/api").replace(/\/$/, "");
let accessToken: string | null = null;
export const SESSION_EXPIRED_EVENT = "quantedge:session-expired";

export class ApiError extends Error {
  readonly status: number;
  readonly code?: string;
  readonly details?: unknown;

  constructor(
    message: string,
    status: number,
    code?: string,
    details?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export function setAccessToken(token: string | null) {
  accessToken = token;
}

export async function request<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const headers = new Headers(options.headers);
  headers.set("Accept", "application/json");
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (accessToken) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });
  const rawBody = await response.text();
  let body: unknown;
  if (rawBody) {
    try {
      body = JSON.parse(rawBody) as unknown;
    } catch {
      if (response.ok) {
        throw new ApiError("The server returned an unreadable response.", response.status);
      }
      body = rawBody;
    }
  }
  if (!response.ok) {
    if (response.status === 401 && accessToken) {
      window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
    }
    const errorBody =
      typeof body === "object" && body !== null && "error" in body
        ? (body as { error?: { code?: string; message?: string; details?: unknown } })
            .error
        : undefined;
    const fallback =
      typeof body === "object" && body !== null && "detail" in body
        ? String((body as { detail: unknown }).detail)
        : `Request failed (${response.status}).`;
    throw new ApiError(
      errorBody?.message ?? fallback,
      response.status,
      errorBody?.code,
      errorBody?.details,
    );
  }
  return body as T;
}

function jsonBody(value: unknown): Pick<RequestInit, "method" | "body"> {
  return { method: "POST", body: JSON.stringify(value) };
}

export const api = {
  register(email: string, password: string) {
    return request<User>("/auth/register", {
      ...jsonBody({ email, password }),
    });
  },
  login(email: string, password: string) {
    return request<TokenResponse>("/auth/login", {
      ...jsonBody({ email, password }),
    });
  },
  me() {
    return request<User>("/auth/me");
  },
  stocks() {
    return request<Stock[]>("/stocks");
  },
  marketData(symbol: string, startDate: string, endDate: string) {
    const query = new URLSearchParams({
      start_date: startDate,
      end_date: endDate,
    });
    return request<MarketBar[]>(
      `/market-data/${encodeURIComponent(symbol)}?${query.toString()}`,
    );
  },
  projects() {
    return request<Project[]>("/projects");
  },
  createProject(payload: { name: string; description: string }) {
    return request<Project>("/projects", jsonBody(payload));
  },
  createStrategy(payload: {
    name: string;
    description: string;
    project_id: string | null;
    identifier: string;
    version: string;
    parameters: Record<string, unknown>;
  }) {
    return request<Strategy>("/strategies", jsonBody(payload));
  },
  strategy(id: string) {
    return request<Strategy>(`/strategies/${encodeURIComponent(id)}`);
  },
  submitBacktest(payload: BacktestRequest) {
    return request<BacktestRun>("/backtests", jsonBody(payload));
  },
  backtest(id: string) {
    return request<BacktestRun>(`/backtests/${encodeURIComponent(id)}`);
  },
  backtestResults(id: string) {
    return request<BacktestResults>(
      `/backtests/${encodeURIComponent(id)}/results`,
    );
  },
  optimizePortfolio(payload: PortfolioRequest) {
    return request<Portfolio>("/portfolios/optimize", jsonBody(payload));
  },
  portfolio(id: string) {
    return request<Portfolio>(`/portfolios/${encodeURIComponent(id)}`);
  },
  risk(id: string, confidence: number) {
    const query = new URLSearchParams({ confidence: String(confidence) });
    return request<RiskSummary>(
      `/risk/${encodeURIComponent(id)}?${query.toString()}`,
    );
  },
};
