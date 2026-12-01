import { useEffect, useMemo, useState } from "react";
import { AgGridReact } from "ag-grid-react";
import type { ColDef } from "ag-grid-community";
import { explainProduct, getProductBreakdown, getSummary } from "../api";
import { fmt, withFlag } from "../format";
import type { Book, Job, ProductBreakdown, SummaryRow, Trade } from "../types";
import AiPanel from "./AiPanel";
import AskPanel from "./AskPanel";

const signed = { neg: (p: { value: number }) => p.value < 0, pos: (p: { value: number }) => p.value > 0 };

/** Drill-down for one product row: its trades across the selected books, largest DV01 first. */
export default function ProductView({ product, job, books, onSelectBook }: {
  product: string; job: Job; books: Book[]; onSelectBook: (b: Book) => void;
}) {
  const [data, setData] = useState<ProductBreakdown | null>(null);
  const [limits, setLimits] = useState<SummaryRow[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getProductBreakdown(product, job.id, books).then(setData).catch((e) => setError(String(e)));
    getSummary(job.id, books).then((r) => setLimits(r.rows)).catch((e) => setError(String(e)));
  }, [product, job.id, books.join(",")]);

  const columns = useMemo((): ColDef<Trade>[] => [
    { field: "trade_id", headerName: "Trade", width: 95, pinned: "left" },
    { field: "book", headerName: "Book", width: 125 },
    { field: "trader", headerName: "Trader", width: 115 },
    { field: "counterparty", headerName: "Counterparty", width: 165 },
    { field: "instrument", headerName: "Instrument", width: 140 },
    { field: "source_system", headerName: "Source", width: 105 },
    { field: "currency", headerName: "Ccy", width: 95, valueFormatter: (p) => (p.value ? withFlag(p.value) : "") },
    { field: "notional", headerName: "Notional", type: "rightAligned", width: 130, valueFormatter: (p) => (p.value == null ? "" : fmt(p.value, 0)) },
    { field: "dv01", headerName: "DV01", type: "rightAligned", width: 115, cellClass: "strong",
      valueFormatter: (p) => fmt(p.value), cellClassRules: signed },
    { field: "pnl", headerName: "PnL", type: "rightAligned", flex: 1, minWidth: 110,
      valueFormatter: (p) => fmt(p.value), cellClassRules: signed },
  ], []);

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Loading {product}…</p>;
  const s = data.summary;
  const totalRow = [{ trade_id: "TOTAL", book: `${s.trade_count} trades`, dv01: s.dv01_total, pnl: s.pnl_total } as Trade];

  return (
    <div className="book-view">
      <div className="strip">
        <div><span>Product</span><b>{s.product}</b></div>
        <div><span>DV01 {withFlag("USD")}</span><b className={s.dv01_usd < 0 ? "neg" : ""}>{fmt(s.dv01_usd)}</b></div>
        <div><span>DV01 {withFlag("CAD")}</span><b className={s.dv01_cad < 0 ? "neg" : ""}>{fmt(s.dv01_cad)}</b></div>
        <div><span>DV01 total</span><b className={s.dv01_total < 0 ? "neg" : ""}>{fmt(s.dv01_total)}</b></div>
        <div><span>PnL today</span><b className={s.pnl_total < 0 ? "neg" : "pos"}>{fmt(s.pnl_total)}</b></div>
        <div><span>Books</span><b>{books.length === job.books.length ? "All" : books.join(", ")}</b></div>
      </div>
      {limits.length > 0 && (
        <section className="limit-table">
          <div className="section-head">
            <h2>Book limits · DV01</h2>
            <span className="muted">Limits apply per book. Click a book for its trades and AI explanation.</span>
          </div>
          <div className="limit-rows">
            {limits.map((r) => (
              <button key={r.book} className={`limit-row ${r.breach ? "breach" : ""}`} onClick={() => onSelectBook(r.book)}>
                <b>{r.book}</b>
                <div className="limit-nums">
                <span><small>DV01</small><em className={r.dv01_total < 0 ? "neg" : ""}>{fmt(r.dv01_total)}</em></span>
                <span><small>Limit</small><em>{fmt(r.limit ?? 0, 0)}</em></span>
                <span><small>{r.breach ? "Over by" : "Headroom"}</small>
                  <em className={r.breach ? "neg" : "pos"}>{fmt(r.breach ? r.over_by : r.headroom)}</em></span>
                </div>
                <span className={`badge ${r.breach ? "red" : "green"}`}>{r.breach ? "BREACH" : "Within"}</span>
              </button>
            ))}
          </div>
        </section>
      )}

      <div className="stack">
        <section className="grid-wrap ag-theme-quartz-dark">
          <AgGridReact<Trade> rowData={data.trades} columnDefs={columns} pinnedBottomRowData={totalRow} />
        </section>
        <AiPanel
          resetKey={`${product}|${books.join(",")}`}
          onExplain={() => explainProduct(product, job.id, books)}
          hint={`Click Explain for a plain-English summary of ${product} risk: which books and trades drive it. Every figure is checked against the risk engine.`}
        />
        <AskPanel job={job} focus={{ kind: "product", name: product }} books={books} trades={data.trades} />
      </div>
    </div>
  );
}
