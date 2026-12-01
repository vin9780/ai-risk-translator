import { useState } from "react";
import type { Book, Job, PnlDriver } from "./types";
import JobList from "./components/JobList";
import Home from "./components/Home";
import BookView from "./components/BookView";
import PnlView from "./components/PnlView";
import ProductView from "./components/ProductView";
import UserMenu from "./components/UserMenu";
import { AUTH_ENABLED } from "./auth";

type View =
  | { kind: "jobs" }
  | { kind: "home" }
  | { kind: "book"; book: Book }
  | { kind: "product"; product: string }
  | { kind: "pnl"; driver: PnlDriver };

const TITLE = { jobs: "Jobs", home: "Desk overview", book: "Book breakdown", product: "Risk breakdown", pnl: "PnL breakdown" };

const label = (v: View) =>
  TITLE[v.kind] + (v.kind === "book" ? ` · ${v.book}` : v.kind === "product" ? ` · ${v.product}` : "");

export default function App() {
  // Navigation history: the last entry is the current page, so Back always returns to the previous one.
  const [history, setHistory] = useState<View[]>([{ kind: "jobs" }]);
  const [job, setJob] = useState<Job | null>(null);
  const [books, setBooks] = useState<Book[]>([]);     // books picked in the dropdown; kept while drilling down

  const view = history[history.length - 1];
  const previous = history.length > 1 ? history[history.length - 2] : null;
  const go = (v: View) => setHistory((h) => [...h, v]);
  const back = () => setHistory((h) => (h.length > 1 ? h.slice(0, -1) : h));
  const toJobs = () => setHistory([{ kind: "jobs" }]);
  const openJob = (j: Job) => { setJob(j); setBooks(j.books); go({ kind: "home" }); };

  return (
    <div className="app">
      <header className="topbar">
        <button className="brand" onClick={toJobs}>Traders Dashboard</button>
        <span className="subtitle">
          {job && view.kind !== "jobs" ? `${job.name} · ${job.region} · ` : ""}{label(view)}
        </span>
        {AUTH_ENABLED && <UserMenu />}
      </header>
      <main>
        {previous && (
          <button className="back" onClick={back}>
            ← Back <span className="muted">to {previous.kind === "home" && job ? `${job.name} overview` : label(previous)}</span>
          </button>
        )}
        {view.kind === "jobs" && <JobList onOpen={openJob} />}
        {view.kind === "home" && job && (
          <Home
            job={job}
            books={books}
            onBooksChange={setBooks}
            onSelect={(book) => go({ kind: "book", book })}
            onSelectProduct={(product) => go({ kind: "product", product })}
            onSelectDriver={(driver) => go({ kind: "pnl", driver })}
          />
        )}
        {view.kind === "book" && job && <BookView book={view.book} job={job} />}
        {view.kind === "product" && job && (
          <ProductView product={view.product} job={job} books={books} onSelectBook={(book) => go({ kind: "book", book })} />
        )}
        {view.kind === "pnl" && job && <PnlView driver={view.driver} job={job} books={books} />}
      </main>
    </div>
  );
}
