import { lazy, Suspense } from "react";
import type { Data, Layout } from "plotly.js";
import type { CSSProperties } from "react";

const Plot = lazy(async () => {
  const [{ default: createPlotlyComponent }, { default: plotly }] =
    await Promise.all([
      import("react-plotly.js/factory"),
      import("plotly.js-basic-dist-min"),
    ]);
  return { default: createPlotlyComponent(plotly) };
});
const plotStyle: CSSProperties = { width: "100%", height: "100%" };

export function FinancialPlot({
  data,
  title,
  yFormat,
}: {
  data: Data[];
  title: string;
  yFormat?: string;
}) {
  const layout: Partial<Layout> = {
    title: { text: title, font: { size: 14, color: "#dce5f2" } },
    paper_bgcolor: "rgba(0,0,0,0)",
    plot_bgcolor: "rgba(0,0,0,0)",
    font: { family: "Inter, sans-serif", color: "#8f9db0", size: 11 },
    margin: { t: 42, r: 20, b: 42, l: 54 },
    xaxis: {
      gridcolor: "rgba(141, 160, 185, 0.1)",
      linecolor: "rgba(141, 160, 185, 0.15)",
      tickfont: { color: "#77869b" },
    },
    yaxis: {
      gridcolor: "rgba(141, 160, 185, 0.1)",
      linecolor: "rgba(141, 160, 185, 0.15)",
      tickfont: { color: "#77869b" },
      tickformat: yFormat,
      zerolinecolor: "rgba(141, 160, 185, 0.18)",
    },
    legend: {
      orientation: "h",
      y: -0.22,
      font: { color: "#a9b5c5", size: 10 },
    },
    hovermode: "x unified",
    autosize: true,
  };

  return (
    <div className="plot-container" aria-label={title}>
      <Suspense fallback={<div className="plot-loading" role="status">Loading chart…</div>}>
        <Plot
          data={data}
          layout={layout}
          config={{ displayModeBar: false, responsive: true }}
          style={plotStyle}
          useResizeHandler
        />
      </Suspense>
    </div>
  );
}
