import {
  Activity,
  BarChart3,
  CandlestickChart,
  FlaskConical,
  LayoutDashboard,
  LogOut,
  Menu,
  ShieldCheck,
  X,
} from "lucide-react";
import { useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../auth/useAuth";

const navigation = [
  { to: "/", label: "Overview", icon: LayoutDashboard, end: true },
  { to: "/market-data", label: "Market data", icon: CandlestickChart },
  { to: "/research", label: "Research lab", icon: FlaskConical },
  { to: "/backtests", label: "Backtesting", icon: Activity },
  { to: "/portfolios", label: "Portfolio lab", icon: BarChart3 },
  { to: "/risk", label: "Risk analytics", icon: ShieldCheck },
  { to: "/paper-trading", label: "Paper trading", icon: BarChart3 },
];

export function AppShell() {
  const { user, logout } = useAuth();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const location = useLocation();
  const active = navigation.find(
    (item) => item.to === location.pathname || location.pathname.startsWith(`${item.to}/`),
  );
  const pageTitle = active?.label ?? "Backtest results";

  return (
    <div className="app-shell">
      <div className={`sidebar-backdrop ${sidebarOpen ? "is-visible" : ""}`} onClick={() => setSidebarOpen(false)} />
      <aside className={`sidebar ${sidebarOpen ? "sidebar-open" : ""}`}>
        <div className="brand-lockup">
          <div className="brand-mark">Q</div>
          <div className="brand-name">
            <strong>QuantEdge</strong>
            <span>RESEARCH PLATFORM</span>
          </div>
          <button
            aria-label="Close navigation"
            className="icon-button mobile-close"
            onClick={() => setSidebarOpen(false)}
            type="button"
          >
            <X size={18} />
          </button>
        </div>

        <div className="workspace-switcher">
          <span className="workspace-mark">Q</span>
          <span>
            <strong>Personal workspace</strong>
            <small>Research environment</small>
          </span>
          <span className="workspace-caret">⌄</span>
        </div>

        <nav className="primary-nav" aria-label="Main navigation">
          <span className="nav-section-label">WORKSPACE</span>
          {navigation.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) => `nav-link ${isActive ? "nav-link-active" : ""}`}
              onClick={() => setSidebarOpen(false)}
            >
              <Icon size={17} strokeWidth={1.8} />
              <span>{label}</span>
              {label === "Paper trading" && <span className="nav-soon">API pending</span>}
            </NavLink>
          ))}
        </nav>

        <div className="sidebar-bottom">
          <div className="data-status">
            <span className="online-indicator" />
            <span>
              <strong>Data workspace</strong>
              <small>API-backed research</small>
            </span>
          </div>
          <div className="user-card">
            <div className="avatar">{user?.email.slice(0, 1).toUpperCase() ?? "U"}</div>
            <div className="user-meta">
              <strong>{user?.email ?? "QuantEdge user"}</strong>
              <small>Research account</small>
            </div>
            <button
              aria-label="Sign out"
              className="icon-button"
              onClick={logout}
              title="Sign out"
              type="button"
            >
              <LogOut size={16} />
            </button>
          </div>
        </div>
      </aside>

      <main className="main-column">
        <header className="topbar">
          <div className="topbar-left">
            <button
              aria-label="Open navigation"
              className="icon-button mobile-menu"
              onClick={() => setSidebarOpen(true)}
              type="button"
            >
              <Menu size={19} />
            </button>
            <div className="breadcrumbs">
              <span>Workspace</span>
              <span className="breadcrumb-divider">/</span>
              <strong>{pageTitle}</strong>
            </div>
          </div>
          <div className="topbar-right">
            <span className="market-clock">
              <span className="online-indicator" /> Historical market data
            </span>
            <div className="topbar-avatar">{user?.email.slice(0, 1).toUpperCase() ?? "U"}</div>
          </div>
        </header>
        <div className="content-wrap">
          <Outlet />
          <footer className="app-footer">
            <span>QuantEdge Research</span>
            <span>Historical estimates are not investment advice.</span>
          </footer>
        </div>
      </main>
    </div>
  );
}
