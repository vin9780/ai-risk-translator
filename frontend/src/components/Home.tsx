import { useEffect, useMemo, useState } from "react";
import { AgGridReact } from "ag-grid-react";
import type { ColDef } from "ag-grid-community";
import { getSummary } from "../api";
import { fmt, withFlag } from "../format";
import type { Book, Job, PnlDriver, PnlExplainRow, ProductRow, SummaryResponse } from "../types";
import AskPanel from "./AskPanel";
import BookPicker from "./BookPicker";

// A signed number column: red brackets for negatives, green for positives.
function num<T>(field: keyof T & string, headerName: string): ColDef<T> {
  return {
    field: field as unknown as ColDef<T>["field"], headerName, type: "rightAligned", flex: 1, minWidth: 100,
    valueFormatter: (p) => fmt(p.value as number, 0),
    cellClassRules: { neg: (p) => (p.value as number) < 0, pos: (p) => (p.value as number) > 0 },
  };
}

export default function Home({ job, books, onBooksChange, onSelect, onSelectProduct, onSelectDriver }: {
  job: Job;
  books: Book[];
  onBooksChange: (b: Book[]) => void;
  onSelect: (b: Book) => void;
  onSelectProduct: (p: string) => void;
  onSelectDriver: (d: PnlDriver) => void;
}) {
  const [data, setData] = useState<SummaryResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Re-fetch whenever the job or the book selection changes; the backend does every sum.
  const key = books.join(",");
  const [updated, setUpdated] = useState<Date | null>(null);
  // Live view: re-fetch every 5 seconds so trades arriving through Kafka show up without a page reload.
  useEffect(() => {
    const load = () => getSummary(job.id, books)
      .then((d) => { setData(d); setUpdated(new Date()); setError(null); })
      .catch((e) => setError(String(e)));
    load();
    const timer = setInterval(load, 5000);
    return () => clearInterval(timer);
  }, [job.id, key]);

  const riskColumns = useMemo((): ColDef<ProductRow>[] => [
    { field: "product", headerName: "Product", flex: 1.3, minWidth: 130, cellClass: "book-cell" },
    { field: "trade_count", headerName: "Trades", width: 85, type: "rightAligned" },
    num<ProductRow>("dv01_usd", withFlag("USD")),
    num<ProductRow>("dv01_cad", withFlag("CAD")),
    num<ProductRow>("dv01_total", "Total"),
  ], []);

  const pnlColumns = useMemo((): ColDef<PnlExplainRow>[] => [
    { field: "component", headerName: "Driver", flex: 1.3, minWidth: 130, cellClass: "book-cell" },
    num<PnlExplainRow>("usd", withFlag("USD")),
    num<PnlExplainRow>("cad", withFlag("CAD")),
    num<PnlExplainRow>("total", "Total"),
  ], []);

  if (error && !data) return <p className="error">Could not load the summary: {error}. Is FastAPI running on port 8000?</p>;
  if (!data) return <p className="muted">Loading risk summary…</p>;

  return (
    <>
    <div className="toolbar">
      <div>
        <h2>{job.name} <span className="muted">· {job.region}</span></h2>
        <span className="muted">Showing {books.length === job.books.length ? "all books" : books.join(", ")}</span>
        {error && data && <span className="error" style={{ marginLeft: 12 }}>Refresh failed, showing last data</span>}
        {updated && !error && <span className="live"><span className="live-dot" /> Live · updated {updated.toLocaleTimeString()}</span>}
      </div>
      <BookPicker all={job.books} selected={books} onChange={onBooksChange} />
    </div>
    <AskPanel job={job} />
    <div className="home-panels">
      <section className="panel">
        <div className="section-head">
          <h2>Risk by product · DV01</h2>
          <span className="muted">Click a product to see its trades</span>
        </div>
        <div className="ag-theme-quartz-dark summary-grid">
          <AgGridReact<ProductRow>
            rowData={data.by_product}
            columnDefs={riskColumns}
            pinnedBottomRowData={[data.product_total]}
            rowClass="clickable"
            onRowClicked={(e) => { if (e.data && e.rowPinned !== "bottom") onSelectProduct(e.data.product); }}
            domLayout="autoHeight"
          />
        </div>
      </section>

      <section className="panel">
        <div className="section-head">
          <h2>PnL explain · today</h2>
          <span className="muted">Click a driver to see the trades behind it</span>
        </div>
        <div className="ag-theme-quartz-dark summary-grid">
          <AgGridReact<PnlExplainRow>
            rowData={data.pnl_explain}
            columnDefs={pnlColumns}
            pinnedBottomRowData={[data.pnl_explain_total]}
            rowClass="clickable"
            onRowClicked={(e) => { if (e.data) onSelectDriver(e.data.driver); }}
            domLayout="autoHeight"
          />
        </div>
      </section>
    </div>
    </>
  );
}
