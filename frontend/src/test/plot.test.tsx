import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { FinancialPlot } from "../components/Plot";

vi.mock("react-plotly.js/factory", () => ({
  default: () => (props: { data: unknown[]; layout: { title: { text: string } } }) => (
    <div
      data-testid="plotly-render"
      data-title={props.layout.title.text}
      data-trace-count={props.data.length}
    />
  ),
}));

vi.mock("plotly.js-basic-dist-min", () => ({
  default: {},
}));

describe("FinancialPlot", () => {
  it("passes the API-derived traces and title to the Plotly renderer", async () => {
    render(
      <FinancialPlot
        data={[
          { type: "scatter", x: ["2024-01-01"], y: [100] },
          { type: "scatter", x: ["2024-01-01"], y: [101] },
        ]}
        title="Portfolio value"
      />,
    );

    const plot = await screen.findByTestId("plotly-render");
    expect(plot).toHaveAttribute("data-title", "Portfolio value");
    expect(plot).toHaveAttribute("data-trace-count", "2");
  });
});
