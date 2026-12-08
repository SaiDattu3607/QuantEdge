import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider } from "./auth/AuthProvider";
import { useAuth } from "./auth/useAuth";
import { AppShell } from "./components/AppShell";
import { ErrorState, LoadingState } from "./components/States";
import { AuthPage } from "./pages/AuthPage";

const DashboardPage = lazy(() =>
  import("./pages/DashboardPage").then((module) => ({ default: module.DashboardPage })),
);
const MarketDataPage = lazy(() =>
  import("./pages/MarketDataPage").then((module) => ({ default: module.MarketDataPage })),
);
const ResearchPage = lazy(() =>
  import("./pages/ResearchPage").then((module) => ({ default: module.ResearchPage })),
);
const BacktestPage = lazy(() =>
  import("./pages/BacktestPage").then((module) => ({ default: module.BacktestPage })),
);
const BacktestResultsPage = lazy(() =>
  import("./pages/BacktestResultsPage").then((module) => ({ default: module.BacktestResultsPage })),
);
const PortfolioPage = lazy(() =>
  import("./pages/PortfolioPage").then((module) => ({ default: module.PortfolioPage })),
);
const RiskPage = lazy(() =>
  import("./pages/RiskPage").then((module) => ({ default: module.RiskPage })),
);
const PaperTradingPage = lazy(() =>
  import("./pages/PaperTradingPage").then((module) => ({ default: module.PaperTradingPage })),
);

function ProtectedRoutes() {
  const { loading, user, sessionError, retrySession, logout } = useAuth();

  if (loading) {
    return <LoadingState label="Restoring your QuantEdge session…" />;
  }
  if (sessionError) {
    return (
      <main className="session-recovery">
        <div>
          <span className="brand-mark">Q</span>
          <h1>Session verification unavailable</h1>
          <ErrorState message={sessionError} onRetry={retrySession} />
          <button className="button button-quiet" onClick={logout} type="button">
            Sign out
          </button>
        </div>
      </main>
    );
  }
  if (!user) {
    return <Navigate to="/login" replace />;
  }

  return (
    <Suspense fallback={<LoadingState label="Opening workspace…" />}>
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<DashboardPage />} />
        <Route path="market-data" element={<MarketDataPage />} />
        <Route path="research" element={<ResearchPage />} />
        <Route path="backtests" element={<BacktestPage />} />
        <Route path="backtests/:runId" element={<BacktestResultsPage />} />
        <Route path="portfolios" element={<PortfolioPage />} />
        <Route path="risk" element={<RiskPage />} />
        <Route path="paper-trading" element={<PaperTradingPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
    </Suspense>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <Routes>
        <Route path="/login" element={<AuthPage mode="login" />} />
        <Route path="/register" element={<AuthPage mode="register" />} />
        <Route path="/*" element={<ProtectedRoutes />} />
      </Routes>
    </AuthProvider>
  );
}
