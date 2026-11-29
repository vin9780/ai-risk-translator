// Trader style: thousands separators, negatives in brackets, e.g. (7,947.12)
export function fmt(value: number, decimals = 2): string {
  const s = Math.abs(value).toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
  return value < 0 ? `(${s})` : s;
}

export const FLAGS: Record<string, string> = { USD: "🇺🇸", CAD: "🇨🇦" };
export const withFlag = (ccy: string) => `${FLAGS[ccy] ?? ""} ${ccy}`.trim();
