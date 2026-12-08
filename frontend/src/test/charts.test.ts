import { describe, expect, it } from "vitest";
import { toDrawdownPoints, toMonthlyReturnPoints } from "../lib/charts";

describe("backtest chart data", () => {
  it("derives peak-to-trough drawdown from returned equity observations", () => {
    const result = toDrawdownPoints([
      { date: "2024-01-01", value: 90 },
      { date: "2024-01-02", value: 110 },
      { date: "2024-01-03", value: 99 },
    ], 100);
    expect(result.map((point) => point.date)).toEqual([
      "2024-01-01",
      "2024-01-02",
      "2024-01-03",
    ]);
    expect(result[0].value).toBeCloseTo(-0.1);
    expect(result[1].value).toBe(0);
    expect(result[2].value).toBeCloseTo(-0.1);
  });

  it("groups actual equity observations into calendar-month returns", () => {
    const result = toMonthlyReturnPoints([
      { date: "2024-01-02", value: 102 },
      { date: "2024-01-31", value: 110 },
      { date: "2024-02-01", value: 99 },
      { date: "2024-02-29", value: 121 },
    ], 100);
    expect(result.map((point) => point.month)).toEqual(["2024-01", "2024-02"]);
    expect(result.map((point) => point.value)).toEqual([
      expect.closeTo(0.1),
      expect.closeTo(0.1),
    ]);
  });
});
