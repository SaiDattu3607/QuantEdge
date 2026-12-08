import { ArrowRight, BarChart3, CandlestickChart, FlaskConical, LockKeyhole, Mail, ShieldCheck } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { ApiError } from "../api/client";
import { useAuth } from "../auth/useAuth";

export function AuthPage({ mode }: { mode: "login" | "register" }) {
  const { login, register, loading, user } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const isRegister = mode === "register";

  if (!loading && user) {
    return <Navigate to="/" replace />;
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      if (isRegister) {
        await register(email, password);
      } else {
        await login(email, password);
      }
      navigate("/", { replace: true });
    } catch (reason) {
      setError(
        reason instanceof ApiError
          ? reason.message
          : "Could not connect to QuantEdge. Check the API connection and try again.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="auth-page">
      <section className="auth-visual">
        <div className="auth-brand">
          <span className="brand-mark">Q</span>
          <strong>QuantEdge</strong>
        </div>
        <div className="auth-visual-content">
          <span className="eyebrow">QUANTITATIVE RESEARCH WORKSPACE</span>
          <h1>Research with clarity. Build with conviction.</h1>
          <p>
            A disciplined workspace for market data, strategy research, and
            reproducible backtesting.
          </p>
          <div className="auth-visual-card">
            <div className="visual-card-head"><span>One connected workflow</span><span className="visual-live"><i /> API-backed</span></div>
            <div className="auth-workflow">
              <div><span className="auth-workflow-icon"><CandlestickChart size={17} /></span><span><strong>Explore historical data</strong><small>Work with your configured market-data store</small></span><b>01</b></div>
              <div><span className="auth-workflow-icon"><FlaskConical size={17} /></span><span><strong>Organize strategy research</strong><small>Keep assumptions and versions traceable</small></span><b>02</b></div>
              <div><span className="auth-workflow-icon"><ShieldCheck size={17} /></span><span><strong>Review measured outcomes</strong><small>Inspect backtests and portfolio risk</small></span><b>03</b></div>
            </div>
            <div className="visual-card-foot"><span>Historical estimates</span><span>Reproducible experiments</span><span>Risk-aware workflows</span></div>
          </div>
        </div>
        <div className="auth-visual-footer">
          <span>Built for systematic thinking</span>
          <span>Historical analysis · Reproducible research</span>
        </div>
      </section>

      <section className="auth-form-side">
        <div className="auth-form-wrap">
          <div className="auth-mobile-brand"><span className="brand-mark">Q</span><strong>QuantEdge</strong></div>
          <span className="eyebrow">{isRegister ? "CREATE YOUR ACCOUNT" : "WELCOME BACK"}</span>
          <h2>{isRegister ? "Start your research" : "Sign in to your workspace"}</h2>
          <p className="auth-subtitle">
            {isRegister
              ? "Create an account to organize projects and backtests."
              : "Enter your credentials to continue to QuantEdge."}
          </p>
          <form className="auth-form" onSubmit={handleSubmit}>
            <label className="field">
              <span className="field-label">Email address</span>
              <span className="input-with-icon">
                <Mail size={16} aria-hidden="true" />
                <input
                  autoComplete="email"
                  name="email"
                  onChange={(event) => setEmail(event.target.value)}
                  placeholder="name@company.com"
                  required
                  type="email"
                  value={email}
                />
              </span>
            </label>
            <label className="field">
              <span className="field-label">Password</span>
              <span className="input-with-icon">
                <LockKeyhole size={16} aria-hidden="true" />
                <input
                  autoComplete={isRegister ? "new-password" : "current-password"}
                  minLength={isRegister ? 12 : 1}
                  name="password"
                  onChange={(event) => setPassword(event.target.value)}
                  placeholder={isRegister ? "At least 12 characters" : "Enter your password"}
                  required
                  type="password"
                  value={password}
                />
              </span>
              {isRegister && <span className="field-hint">Use at least 12 characters.</span>}
            </label>
            {error && <div className="inline-alert" role="alert">{error}</div>}
            <button className="button button-primary auth-submit" disabled={submitting} type="submit">
              {submitting ? "Please wait…" : isRegister ? "Create account" : "Sign in"}
              {!submitting && <ArrowRight size={16} />}
            </button>
          </form>
          <div className="auth-switch">
            {isRegister ? "Already have an account?" : "New to QuantEdge?"}{" "}
            <Link to={isRegister ? "/login" : "/register"}>
              {isRegister ? "Sign in" : "Create an account"}
            </Link>
          </div>
          <div className="auth-security">
            <BarChart3 size={15} />
            <span>Secure access to your private research workspace</span>
          </div>
        </div>
        <div className="auth-legal">QuantEdge · Research tools for informed decisions</div>
      </section>
    </main>
  );
}
