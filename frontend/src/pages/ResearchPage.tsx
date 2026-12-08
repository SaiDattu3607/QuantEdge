import { lazy, Suspense } from "react";
import { AlertTriangle, Code2, Save, WandSparkles } from "lucide-react";
import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { api, ApiError } from "../api/client";
import { useAuth } from "../auth/useAuth";
import { Field, PageHeader, Panel } from "../components/Primitives";
import { EmptyState, ErrorState, LoadingState } from "../components/States";
import { rememberStrategy, readRecent } from "../lib/recent";
import type { Project, Strategy, StrategyIdentifier, Stock } from "../types";

const Editor = lazy(() => import("@monaco-editor/react"));

const templates: Record<StrategyIdentifier, { label: string; code: string; parameters: string }> = {
  sma_crossover: {
    label: "SMA crossover",
    code: `# Local research draft: SMA crossover\n# This editor is not executed or uploaded to the API.\n\nclass MovingAverageResearch:\n    def initialize(self, context):\n        self.fast_window = 20\n        self.slow_window = 50\n\n    def on_data(self, context, data):\n        # The API currently runs its registered SMA crossover implementation.\n        pass\n`,
    parameters: JSON.stringify({ fast_window: 20, slow_window: 50, position_weight: 0.2 }, null, 2),
  },
  momentum: {
    label: "Momentum",
    code: `# Local research draft: trailing momentum\n# This editor is not executed or uploaded to the API.\n\nclass MomentumResearch:\n    def initialize(self, context):\n        self.lookback = 126\n        self.top_n = 2\n\n    def on_data(self, context, data):\n        # The API currently runs its registered momentum implementation.\n        pass\n`,
    parameters: JSON.stringify({ lookback: 126, top_n: 2, weight_per_asset: 0.2 }, null, 2),
  },
  mean_reversion: {
    label: "Mean reversion",
    code: `# Local research draft: mean reversion\n# This editor is not executed or uploaded to the API.\n\nclass MeanReversionResearch:\n    def initialize(self, context):\n        self.window = 20\n        self.entry_z = 2.0\n        self.exit_z = 0.5\n\n    def on_data(self, context, data):\n        # The API currently runs its registered mean-reversion implementation.\n        pass\n`,
    parameters: JSON.stringify({ window: 20, entry_z: 2, exit_z: 0.5, position_weight: 0.1 }, null, 2),
  },
  pairs_trading: {
    label: "Pairs trading",
    code: `# Local research draft: pairs trading\n# This editor is not executed or uploaded to the API.\n\nclass PairsResearch:\n    def initialize(self, context):\n        # Configure a supported pair and pre-start training window.\n        self.spread_window = 60\n        self.training_lookback = 252\n\n    def on_data(self, context, data):\n        # The API currently runs its registered pairs implementation.\n        pass\n`,
    parameters: "{}",
  },
};

function draftKey(userId: string, identifier: StrategyIdentifier) {
  return `quantedge.${userId}.${identifier}.python-draft`;
}

function readDraft(userId: string | undefined, identifier: StrategyIdentifier) {
  if (userId) {
    const saved = window.localStorage.getItem(draftKey(userId, identifier));
    if (saved) return saved;
  }
  return templates[identifier].code;
}

function parameterDefaults(identifier: StrategyIdentifier, stocks: Stock[]) {
  if (identifier !== "pairs_trading") {
    return templates[identifier].parameters;
  }
  const symbols = stocks.slice(0, 2).map((stock) => stock.symbol);
  return JSON.stringify(
    {
      ...(symbols[0] && { symbol_a: symbols[0] }),
      ...(symbols[1] && { symbol_b: symbols[1] }),
      spread_window: 60,
      training_lookback: 252,
      entry_z: 2,
      exit_z: 0.5,
      gross_weight: 0.2,
      p_value_threshold: 0.05,
      require_cointegration: true,
    },
    null,
    2,
  );
}

export function ResearchPage() {
  const { user } = useAuth();
  const [projects, setProjects] = useState<Project[]>([]);
  const [stocks, setStocks] = useState<Stock[]>([]);
  const [strategies, setStrategies] = useState<Strategy[]>([]);
  const [selectedStrategy, setSelectedStrategy] = useState<Strategy | null>(null);
  const [identifier, setIdentifier] = useState<StrategyIdentifier>("momentum");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [projectId, setProjectId] = useState("");
  const [version, setVersion] = useState("1.0");
  const [parameters, setParameters] = useState(templates.momentum.parameters);
  const [code, setCode] = useState(() => readDraft(user?.id, identifier));
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const loadWorkspace = useCallback(async () => {
    if (!user) return;
    try {
      const [projectList, stockList] = await Promise.all([api.projects(), api.stocks()]);
      setProjects(projectList);
      setStocks(stockList);
      const knownIds = readRecent(user.id)
        .filter((item) => item.kind === "strategy")
        .map((item) => item.id);
      const loaded = await Promise.allSettled(knownIds.map((id) => api.strategy(id)));
      const items = loaded.flatMap((result) =>
        result.status === "fulfilled" ? [result.value] : [],
      );
      setStrategies(items);
      if (items.length > 0) setSelectedStrategy(items[0]);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Could not load the research workspace.");
    } finally {
      setLoading(false);
    }
  }, [user]);

  useEffect(() => {
    void loadWorkspace();
  }, [loadWorkspace]);

  useEffect(() => {
    if (!user || !code) return;
    window.localStorage.setItem(draftKey(user.id, identifier), code);
  }, [code, identifier, user]);

  function retryWorkspace() {
    setLoading(true);
    setError("");
    void loadWorkspace();
  }

  const parameterHint = useMemo(
    () => identifier === "pairs_trading"
      ? "Pairs trading requires symbol_a and symbol_b from the supported stock catalog."
      : "JSON parameters are passed to the registered backend strategy.",
    [identifier],
  );

  async function handleRegister(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setNotice("");
    let parsedParameters: Record<string, unknown>;
    try {
      const parsed: unknown = JSON.parse(parameters);
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        throw new TypeError("Parameters must be a JSON object.");
      }
      parsedParameters = parsed as Record<string, unknown>;
    } catch {
      setError("Enter valid JSON object parameters for the built-in strategy.");
      return;
    }

    setSaving(true);
    try {
      const strategy = await api.createStrategy({
        name: name.trim(),
        description: description.trim(),
        project_id: projectId || null,
        identifier,
        version: version.trim(),
        parameters: parsedParameters,
      });
      if (user) rememberStrategy(user.id, strategy);
      setStrategies((current) => [strategy, ...current.filter((item) => item.id !== strategy.id)]);
      setSelectedStrategy(strategy);
      setNotice("Built-in strategy registered with the backend. The editor draft remains local to this browser.");
      setName("");
      setDescription("");
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Could not register this strategy.");
    } finally {
      setSaving(false);
    }
  }

  if (loading) return <LoadingState label="Loading research workspace…" />;

  return (
    <>
      <PageHeader
        eyebrow="RESEARCH LAB"
        title="Develop and organize strategy research"
        description="Keep editable Python notes beside a backend-registered strategy configuration."
        action={<span className="draft-saved"><Save size={14} /> Draft autosaves locally</span>}
      />
      {error && <ErrorState message={error} onRetry={retryWorkspace} />}
      {notice && <div className="success-alert" role="status">{notice}</div>}
      <div className="research-layout">
        <div className="research-main">
          <Panel
            title="Python research editor"
            description="Local draft only · syntax highlighting is enabled; code execution is not."
            action={<span className="language-chip">PYTHON</span>}
            className="editor-panel"
          >
            <div className="editor-note">
              <AlertTriangle size={16} />
              <span>The current backend does not save or execute user Python source. This editor draft is stored only in this browser; backtests use registered built-in strategies.</span>
            </div>
            <div className="monaco-wrap">
              <Suspense fallback={<div className="editor-loading" role="status">Loading Python editor…</div>}>
                <Editor
                  height="360px"
                  language="python"
                  theme="vs-dark"
                  value={code}
                  onChange={(value) => setCode(value ?? "")}
                  options={{
                    minimap: { enabled: false },
                    fontSize: 13,
                    lineNumbersMinChars: 3,
                    scrollBeyondLastLine: false,
                    padding: { top: 16 },
                    wordWrap: "on",
                    automaticLayout: true,
                    readOnly: false,
                  }}
                />
              </Suspense>
            </div>
          </Panel>

          <Panel
            title="Register a backend strategy"
            description="This creates a strategy record and initial version using a trusted built-in implementation."
            action={<span className="api-backed-tag"><span /> API-backed</span>}
          >
            <form className="strategy-form" onSubmit={handleRegister}>
              <div className="form-grid two-col">
                <Field label="Strategy name">
                  <input maxLength={120} onChange={(event) => setName(event.target.value)} placeholder="e.g. 6-month momentum" required value={name} />
                </Field>
                <Field label="Built-in model">
                  <select
                    onChange={(event) => {
                      const next = event.target.value as StrategyIdentifier;
                      setIdentifier(next);
                      setParameters(parameterDefaults(next, stocks));
                      setCode(readDraft(user?.id, next));
                    }}
                    value={identifier}
                  >
                    {Object.entries(templates).map(([id, template]) => <option key={id} value={id}>{template.label}</option>)}
                  </select>
                </Field>
                <Field label="Initial version">
                  <input maxLength={64} onChange={(event) => setVersion(event.target.value)} required value={version} />
                </Field>
                <Field label="Project">
                  <select onChange={(event) => setProjectId(event.target.value)} value={projectId}>
                    <option value="">No project</option>
                    {projects.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}
                  </select>
                </Field>
              </div>
              <Field label="Description">
                <input maxLength={2000} onChange={(event) => setDescription(event.target.value)} placeholder="Purpose, universe, and research notes" value={description} />
              </Field>
              <Field label="Built-in parameters (JSON)" hint={parameterHint}>
                <textarea className="json-input" onChange={(event) => setParameters(event.target.value)} rows={8} spellCheck={false} value={parameters} />
              </Field>
              <div className="form-actions form-actions-end">
                <button className="button button-primary" disabled={saving} type="submit">
                  <WandSparkles size={15} /> {saving ? "Registering…" : "Register built-in strategy"}
                </button>
              </div>
            </form>
          </Panel>
        </div>

        <aside className="research-aside">
          <Panel title="Strategy library" description="Strategies created by this browser session.">
            {strategies.length === 0 ? (
              <EmptyState title="No strategies saved" description="Register a built-in configuration to make it available for a backtest." />
            ) : (
              <div className="strategy-list">
                {strategies.map((strategy) => (
                  <button
                    className={`strategy-item ${selectedStrategy?.id === strategy.id ? "is-selected" : ""}`}
                    key={strategy.id}
                    onClick={() => setSelectedStrategy(strategy)}
                    type="button"
                  >
                    <span className="strategy-glyph"><Code2 size={16} /></span>
                    <span><strong>{strategy.name}</strong><small>{strategy.versions.length} version{strategy.versions.length === 1 ? "" : "s"}</small></span>
                  </button>
                ))}
              </div>
            )}
            {strategies.length > 0 && (
              <p className="activity-note">The API has no strategy collection endpoint; only strategies saved in this browser are listed.</p>
            )}
          </Panel>
          <Panel title="Version history" description="Versions returned by the backend.">
            {!selectedStrategy ? (
              <EmptyState title="Select a strategy" description="Version metadata will appear here after you register or select a strategy." />
            ) : (
              <div className="version-history">
                <div className="selected-strategy-title"><strong>{selectedStrategy.name}</strong><small>{selectedStrategy.description || "No description"}</small></div>
                {selectedStrategy.versions.map((item) => (
                  <article className="version-entry" key={item.id}>
                    <span className="version-mark">v{item.version}</span>
                    <span><strong>{item.identifier.replaceAll("_", " ")}</strong><small>{new Date(item.created_at).toLocaleString()}</small></span>
                  </article>
                ))}
              </div>
            )}
          </Panel>
        </aside>
      </div>
    </>
  );
}
