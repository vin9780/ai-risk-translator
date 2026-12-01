import { useEffect, useState } from "react";
import { getJobs, getRegions } from "../api";
import { fmt } from "../format";
import type { Job, RegionSummary } from "../types";
import RenameJobDialog from "./RenameJobDialog";

const CODE: Record<string, string> = { test_tor: "TOR", test_nyc: "NYC", test_ldn: "LDN", test_tor2: "TOR2" };

/** Landing page: jobs grouped by region (desk). Region totals add up all of a region's jobs and are
 *  calculated by the backend, like every other number here. */
export default function JobList({ onOpen }: { onOpen: (j: Job) => void }) {
  const [jobs, setJobs] = useState<Job[] | null>(null);
  const [regions, setRegions] = useState<RegionSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [renaming, setRenaming] = useState<Job | null>(null);

  const load = () => Promise.all([getJobs(), getRegions()])
    .then(([j, r]) => { setJobs(j); setRegions(r); }).catch((e) => setError(String(e)));
  useEffect(() => {
    load();
    const timer = setInterval(load, 10000);      // breach badges stay current as trades arrive
    return () => clearInterval(timer);
  }, []);

  if (error) return <p className="error">Could not load jobs: {error}. Is FastAPI running on port 8000?</p>;
  if (!jobs || !regions) return <p className="muted">Loading jobs…</p>;

  const trades = jobs.reduce((n, j) => n + j.trade_count, 0);
  const breaches = jobs.reduce((n, j) => n + j.breaches, 0);

  return (
    <div className="jobs-page">
      <div className="jobs-hero">
        <div>
          <h1>Jobs</h1>
          <p className="muted">Pick a regional job to open its risk and PnL. All data is synthetic.</p>
        </div>
        <div className="hero-stats">
          <div><span>Desks</span><b>{regions.length}</b></div>
          <div><span>Jobs</span><b>{jobs.length}</b></div>
          <div><span>Trades</span><b>{trades}</b></div>
          <div><span>Limit breaches</span><b className={breaches ? "neg" : "pos"}>{breaches}</b></div>
        </div>
      </div>

      {regions.map((r) => (
      <section key={r.region} className="region">
        <div className="region-head">
          <h2>{r.region} desk</h2>
          <span className="muted">{r.job_count} job{r.job_count > 1 ? "s" : ""}</span>
          <div className="region-stats">
            <span>DV01 <b className={r.dv01_total < 0 ? "neg" : ""}>{fmt(r.dv01_total, 0)}</b></span>
            <span>PnL today <b className={r.pnl_total < 0 ? "neg" : "pos"}>{fmt(r.pnl_total, 0)}</b></span>
            <span className={`badge ${r.breaches ? "red" : "green"}`}>
              {r.breaches ? `${r.breaches} breach${r.breaches > 1 ? "es" : ""}` : "Within limits"}
            </span>
          </div>
        </div>
      <div className="job-grid">
        {jobs.filter((j) => j.region === r.region).map((j) => (
          <div key={j.id} role="button" tabIndex={0} className={`job-card ${j.breaches ? "breach" : ""}`}
            onClick={() => onOpen(j)} onKeyDown={(e) => { if (e.key === "Enter") onOpen(j); }}>
            <div className="job-top">
              <span className="job-code">{CODE[j.id] ?? j.id}</span>
              <div className="job-name">
                <b>{j.name}</b>
                <span className="muted">{j.region}{j.name !== j.id ? ` · ${j.id}` : ""}</span>
              </div>
              <button className="icon-btn" title="Rename job" aria-label={`Rename ${j.name}`}
                onClick={(e) => { e.stopPropagation(); setRenaming(j); }}>✎</button>
              <span className={`badge ${j.breaches ? "red" : "green"}`}>
                {j.breaches ? `${j.breaches} breach${j.breaches > 1 ? "es" : ""}` : "Within limits"}
              </span>
            </div>


            <div className="job-books">
              {j.books.map((b) => <span key={b} className="book-tag">{b}</span>)}
            </div>

            <div className="job-foot">
              <span className="muted">{j.books.length} books · {j.trade_count} trades</span>
              <span className="open">Open →</span>
            </div>
          </div>
        ))}
      </div>
      </section>
      ))}

      {renaming && (
        <RenameJobDialog job={renaming} onClose={() => setRenaming(null)}
          onSaved={() => { setRenaming(null); load(); }} />
      )}
    </div>
  );
}
