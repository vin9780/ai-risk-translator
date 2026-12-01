import { useEffect, useMemo, useState } from "react";
import { AgGridReact } from "ag-grid-react";
import type { ColDef } from "ag-grid-community";
import { explain, getRisk, getTrades } from "../api";
import { fmt, withFlag } from "../format";
import type { Book, Job, RiskSummary, Trade } from "../types";
import AiPanel from "./AiPanel";
import AskPanel from "./AskPanel";

// One PnL driver column: red brackets for losses, green for gains.
function pnlCol(field: "pnl" | "pnl_new" | "pnl_carry" | "pnl_market" | "pnl_reset", headerName: string): ColDef<Trade> {
  return {
    field, headerName, type: "rightAligned", width: 105,
    valueFormatter: (p) => (p.value == null ? "" : fmt(p.value)),
    cellClassRules: { neg: (p) => p.value < 0, pos: (p) => p.value > 0 },
  };
}

export default function BookView({ book, job }: { book: Book; job: Job }) {
  const [trades, setTrades] = useState<Trade[]>([]);
  const [risk, setRisk] = useState<RiskSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([getTrades(book), getRisk(book)])
      .then(([t, r]) => { setTrades(t); setRisk(r); })
      .catch((e) => setError(String(e)));
  }, [book]);

  const columns = useMemo((): ColDef<Trade>[] => [
    { field: "trade_id", headerName: "Trade", width: 95, pinned: "left" },
    { field: "source_system", headerName: "Source", width: 105 },
    { field: "trader", headerName: "Trader", width: 115 },
    { field: "counterparty", headerName: "Counterparty", width: 165 },
    { field: "instrument", headerName: "Instrument", width: 130 },
    { field: "currency", headerName: "Ccy", width: 95, valueFormatter: (p) => (p.value ? withFlag(p.value) : "") },
    { field: "notional", headerName: "Notional", type: "rightAligned", width: 130, valueFormatter: (p) => (p.value == null ? "" : fmt(p.value, 0)) },
    {
      field: "dv01", headerName: "DV01", type: "rightAligned", width: 120, sort: "asc",
      valueFormatter: (p) => fmt(p.value),
      cellClassRules: { neg: (p) => p.value < 0 },
    },
    pnlCol("pnl", "PnL"),
  ], []);

  // Totals come from the backend (risk.total_dv01 / risk.total_pnl) - the UI never sums numbers itself.
  const totalRow = risk
    ? [{
        trade_id: "TOTAL", source_system: `${risk.trade_count} trades`, dv01: risk.total_dv01,
        pnl: risk.total_pnl,
      } as Trade]
    : [];

  return (
    <div className="book-view">

      {risk && (
        <div className={`strip ${risk.breach ? "breach" : ""}`}>
          <div><span>Total DV01</span><b className={risk.total_dv01 < 0 ? "neg" : ""}>{fmt(risk.total_dv01)}</b></div>
          <div><span>Limit</span><b>{fmt(risk.limit, 0)}</b></div>
          <div><span>{risk.breach ? "Over by" : "Headroom"}</span><b>{fmt(risk.breach ? risk.over_by : risk.headroom)}</b></div>
          <div><span>PnL today</span><b className={risk.total_pnl < 0 ? "neg" : "pos"}>{fmt(risk.total_pnl)}</b></div>
          <div><span>Status</span><b className={risk.breach ? "neg" : "pos"}>{risk.breach ? "BREACH" : "Within limit"}</b></div>
        </div>
      )}

      <div className="stack">
        <section className="grid-wrap ag-theme-quartz-dark">
          <AgGridReact<Trade> rowData={trades} columnDefs={columns} pinnedBottomRowData={totalRow} />
        </section>

        <AiPanel
          resetKey={book}
          onExplain={() => explain(book)}
          hint="Click Explain for a plain-English summary. Numbers come from the risk engine; Claude only explains them."
        />
        <AskPanel job={job} focus={{ kind: "book", name: book }} books={[book]} trades={trades} />
      </div>
    </div>
  );
}
