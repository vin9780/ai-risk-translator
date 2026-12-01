import { useEffect, useMemo, useState } from "react";
import { AgGridReact } from "ag-grid-react";
import type { ColDef } from "ag-grid-community";
import { explainPnl, getPnlBreakdown } from "../api";
import { fmt, withFlag } from "../format";
import type { Book, Job, PnlBreakdown, PnlDriver, Trade } from "../types";
import AiPanel from "./AiPanel";
import AskPanel from "./AskPanel";

const FIELD: Record<PnlDriver, keyof Trade> = {
  new: "pnl_new", carry: "pnl_carry", market: "pnl_market", reset: "pnl_reset", total: "pnl",
};

const signed = { neg: (p: { value: number }) => p.value < 0, pos: (p: { value: number }) => p.value > 0 };

export default function PnlView({ driver, job, books }: {
  driver: PnlDriver; job: Job; books: Book[];
}) {
  const [data, setData] = useState<PnlBreakdown | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getPnlBreakdown(driver, job.id, books).then(setData).catch((e) => setError(String(e)));
  }, [driver, job.id, books.join(",")]);

  const columns = useMemo((): ColDef<Trade>[] => [
    { field: "trade_id", headerName: "Trade", width: 95 },
    { field: "book", headerName: "Book", width: 125 },
    { field: "trader", headerName: "Trader", width: 120 },
    { field: "instrument", headerName: "Instrument", width: 135 },
    { field: "source_system", headerName: "Source", width: 105 },
    { field: "currency", headerName: "Ccy", width: 95, valueFormatter: (p) => (p.value ? withFlag(p.value) : "") },
    {
      field: FIELD[driver] as ColDef<Trade>["field"], headerName: data?.summary.component ?? "PnL",
      type: "rightAligned", flex: 1, minWidth: 140, cellClass: "strong",
      valueFormatter: (p) => fmt(p.value as number), cellClassRules: signed,
    },
    ...(driver === "total" ? [] : [{
      field: "pnl" as const, headerName: "Trade PnL (total)", type: "rightAligned", flex: 1, minWidth: 140,
      valueFormatter: (p: { value: number }) => fmt(p.value), cellClassRules: signed,
    }]),
  ], [driver, data]);

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Loading PnL breakdown…</p>;
  const s = data.summary;

  return (
    <div className="book-view">
      <div className="strip">
        <div><span>Driver</span><b>{s.component}</b></div>
        <div><span>{withFlag("USD")}</span><b className={s.usd < 0 ? "neg" : "pos"}>{fmt(s.usd)}</b></div>
        <div><span>{withFlag("CAD")}</span><b className={s.cad < 0 ? "neg" : "pos"}>{fmt(s.cad)}</b></div>
        <div><span>Total</span><b className={s.total < 0 ? "neg" : "pos"}>{fmt(s.total)}</b></div>
        <div><span>Trades</span><b>{data.trades.length}</b></div>
        <div><span>Books</span><b>{books.length === job.books.length ? "All" : books.join(", ")}</b></div>
      </div>
      <p className="muted" style={{ marginBottom: 10 }}>Trades that contributed to {s.component.toLowerCase()}, largest impact first.</p>
      <div className="stack">
        <section className="grid-wrap ag-theme-quartz-dark">
          <AgGridReact<Trade> rowData={data.trades} columnDefs={columns} />
        </section>
        <AiPanel
          resetKey={`${driver}|${books.join(",")}`}
          onExplain={() => explainPnl(driver, job.id, books)}
          hint={`Click Explain for a plain-English summary of ${s.component.toLowerCase()}: which books and trades drove it. Every figure is checked against the PnL engine.`}
        />
        <AskPanel job={job} focus={{ kind: "pnl", name: driver }} books={books} trades={data.trades} />
      </div>
    </div>
  );
}
