import type { EquityPoint } from "../types";

export interface DrawdownPoint {
  date: string;
  value: number;
}

export interface MonthlyReturnPoint {
  month: string;
  value: number;
}

export function toDrawdownPoints(
  points: EquityPoint[],
  initialCapital = 0,
): DrawdownPoint[] {
  let peak = Math.max(0, initialCapital);
  return [...points]
    .sort((left, right) => left.date.localeCompare(right.date))
    .flatMap((point) => {
      if (!Number.isFinite(point.value) || point.value <= 0) {
        return [];
      }
      peak = Math.max(peak, point.value);
      return [{ date: point.date, value: point.value / peak - 1 }];
    });
}

export function toMonthlyReturnPoints(
  points: EquityPoint[],
  initialCapital: number,
): MonthlyReturnPoint[] {
  const ordered = [...points]
    .filter((point) => Number.isFinite(point.value) && point.value > 0)
    .sort((left, right) => left.date.localeCompare(right.date));
  const monthlyCloses = new Map<string, number>();
  for (const point of ordered) {
    monthlyCloses.set(point.date.slice(0, 7), point.value);
  }

  let previousClose = initialCapital;
  return [...monthlyCloses.entries()].map(([month, close]) => {
    const value = close / previousClose - 1;
    previousClose = close;
    return { month, value };
  });
}
