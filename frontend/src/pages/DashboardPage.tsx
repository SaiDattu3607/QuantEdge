import { ArrowRight, BriefcaseBusiness, Database, FolderPlus, FlaskConical, Plus, RefreshCw } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../api/client";
import { useAuth } from "../auth/useAuth";
import { EmptyState, ErrorState, LoadingState } from "../components/States";
import { Field, MetricCard, PageHeader, Panel, StatusBadge } from "../components/Primitives";
import { readRecent } from "../lib/recent";
import type { Project, RecentItem, Stock } from "../types";

export function DashboardPage() {
  const { user } = useAuth();
  const [projects, setProjects] = useState<Project[]>([]);
  const [stocks, setStocks] = useState<Stock[]>([]);
  const [recent, setRecent] = useState<RecentItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [showProjectForm, setShowProjectForm] = useState(false);
  const [projectName, setProjectName] = useState("");
  const [projectDescription, setProjectDescription] = useState("");
  const [savingProject, setSavingProject] = useState(false);

  const loadDashboard = useCallback(async () => {
    if (!user) return;
    try {
      const [projectList, stockList] = await Promise.all([api.projects(), api.stocks()]);
      setProjects(projectList);
      setStocks(stockList);
      const cachedActivity = readRecent(user.id);
      const refreshed = await Promise.all(
        cachedActivity.map(async (item) => {
          if (item.kind !== "backtest") return item;
          try {
            const run = await api.backtest(item.id);
            return { ...item, status: run.status, updated_at: run.updated_at };
          } catch {
            return item;
          }
        }),
      );
      setRecent(refreshed);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Could not load workspace data.");
    } finally {
      setLoading(false);
    }
  }, [user]);

  useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  function refreshDashboard() {
    setError("");
    setLoading(true);
    void loadDashboard();
  }

  async function createProject(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSavingProject(true);
    setError("");
    try {
      const project = await api.createProject({
        name: projectName.trim(),
        description: projectDescription.trim(),
      });
      setProjects((current) => [project, ...current]);
      setProjectName("");
      setProjectDescription("");
      setShowProjectForm(false);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Could not create this project.");
    } finally {
      setSavingProject(false);
    }
  }

  const availableCount = stocks.filter((stock) => stock.available_data).length;

  return (
    <>
      <PageHeader
        eyebrow="RESEARCH OVERVIEW"
        title="Good research starts with a clear view."
        description="Your projects, datasets, and latest work in one place."
        action={
          <button className="button button-secondary" onClick={refreshDashboard} type="button">
            <RefreshCw size={15} /> Refresh
          </button>
        }
      />
      {error && <ErrorState message={error} onRetry={refreshDashboard} />}
      {loading ? (
        <LoadingState label="Loading your workspace…" />
      ) : (
        <>
          <section className="metric-grid dashboard-metrics" aria-label="Workspace summary">
            <MetricCard label="Research projects" value={String(projects.length)} detail="Created in your account" />
            <MetricCard label="Supported instruments" value={String(stocks.length)} detail="NSE symbols in the catalog" />
            <MetricCard label="Datasets available" value={String(availableCount)} detail="With local historical data" />
            <MetricCard label="Recent work" value={String(recent.length)} detail="Saved in this browser" />
          </section>

          <section className="dashboard-grid">
            <Panel
              title="Research projects"
              description="Organize strategies and experiments by project."
              action={
                <button
                  className="button button-small button-secondary"
                  onClick={() => setShowProjectForm((value) => !value)}
                  type="button"
                >
                  <Plus size={14} /> New project
                </button>
              }
              className="projects-panel"
            >
              {showProjectForm && (
                <form className="project-create-form" onSubmit={createProject}>
                  <Field label="Project name">
                    <input
                      autoFocus
                      maxLength={120}
                      onChange={(event) => setProjectName(event.target.value)}
                      placeholder="e.g. Long-only momentum study"
                      required
                      value={projectName}
                    />
                  </Field>
                  <Field label="Description" hint="Optional">
                    <input
                      maxLength={2000}
                      onChange={(event) => setProjectDescription(event.target.value)}
                      placeholder="What are you investigating?"
                      value={projectDescription}
                    />
                  </Field>
                  <div className="form-actions">
                    <button className="button button-primary button-small" disabled={savingProject} type="submit">
                      {savingProject ? "Creating…" : "Create project"}
                    </button>
                    <button className="button button-quiet button-small" onClick={() => setShowProjectForm(false)} type="button">
                      Cancel
                    </button>
                  </div>
                </form>
              )}
              {projects.length === 0 ? (
                <EmptyState
                  title="No projects yet"
                  description="Create a project to give your research a home."
                  action={
                    <button className="button button-primary button-small" onClick={() => setShowProjectForm(true)} type="button">
                      <FolderPlus size={15} /> Create first project
                    </button>
                  }
                />
              ) : (
                <div className="project-list">
                  {projects.map((project) => (
                    <article className="project-row" key={project.id}>
                      <span className="project-icon"><BriefcaseBusiness size={17} /></span>
                      <span className="project-copy">
                        <strong>{project.name}</strong>
                        <small>{project.description || "No description"} · Created {new Date(project.created_at).toLocaleDateString()}</small>
                      </span>
                      <Link aria-label={`Open research for ${project.name}`} className="icon-button" to="/research">
                        <ArrowRight size={16} />
                      </Link>
                    </article>
                  ))}
                </div>
              )}
            </Panel>

            <Panel title="Recent activity" description="Recent API-backed items known to this browser.">
              {recent.length === 0 ? (
                <EmptyState
                  title="Your research starts here"
                  description="Create a strategy or run a backtest to see it in your recent activity."
                  action={<Link className="button button-secondary button-small" to="/research"><FlaskConical size={15} /> Open research lab</Link>}
                />
              ) : (
                <div className="activity-list">
                  {recent.slice(0, 7).map((item) => (
                    <Link className="activity-row" key={`${item.kind}-${item.id}`} to={item.href}>
                      <span className={`activity-kind activity-${item.kind}`}>
                        {item.kind === "backtest" ? <Database size={16} /> : item.kind === "portfolio" ? <BriefcaseBusiness size={16} /> : <FlaskConical size={16} />}
                      </span>
                      <span className="activity-copy">
                        <strong>{item.label}</strong>
                        <small>{item.detail}</small>
                      </span>
                      {item.status ? <StatusBadge status={item.status} /> : <span className="activity-date">{new Date(item.updated_at).toLocaleDateString()}</span>}
                    </Link>
                  ))}
                </div>
              )}
              <div className="activity-note">
                The current API has no collection endpoint for backtests, strategies, or portfolios; recent items are shown from API responses saved in this browser.
              </div>
            </Panel>

            <Panel title="Market data" description="Historical data availability from the backend catalog." className="data-panel">
              {stocks.length === 0 ? (
                <EmptyState title="No instruments returned" description="Check the backend instrument catalog." />
              ) : (
                <div className="instrument-list">
                  {stocks.map((stock) => (
                    <div className="instrument-row" key={stock.symbol}>
                      <span className="instrument-symbol">{stock.symbol.replace(".NS", "")}</span>
                      <span className="instrument-name">{stock.name}</span>
                      <span className={`availability ${stock.available_data ? "available" : ""}`}>
                        <i /> {stock.available_data ? "Data ready" : "No local data"}
                      </span>
                    </div>
                  ))}
                </div>
              )}
              <Link className="text-link" to="/market-data">Explore historical data <ArrowRight size={14} /></Link>
            </Panel>

            <Panel title="Research workflow" description="Move from data exploration to a reproducible experiment." className="workflow-panel">
              <div className="workflow-steps">
                <Link to="/market-data"><span>01</span><strong>Explore data</strong><small>Review daily OHLCV history</small><ArrowRight size={15} /></Link>
                <Link to="/research"><span>02</span><strong>Configure a strategy</strong><small>Choose a registered built-in model</small><ArrowRight size={15} /></Link>
                <Link to="/backtests"><span>03</span><strong>Run a backtest</strong><small>Queue a reproducible simulation</small><ArrowRight size={15} /></Link>
              </div>
            </Panel>
          </section>
        </>
      )}
    </>
  );
}
