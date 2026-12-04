import { accessToken, sessionExpired } from "./auth";
import { CLOSED_MESSAGE } from "./hours";
import type { AskFocus, AskResponse, Book, ExplainResponse, Job, JobId, JobRenameRecord, PnlBreakdown, PnlDriver, PnlExplainResponse, ProductBreakdown, ProductExplainResponse, RiskSummary, SummaryResponse, Trade, RegionSummary } from "./types";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const token = await accessToken();
  const headers = new Headers(init?.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const res = await fetch(`/api${path}`, { ...init, headers });
  if ([502, 503, 504].includes(res.status)) {
    // The load balancer answers 503 while the containers are stopped outside opening hours.
    throw new Error(CLOSED_MESSAGE);
  }
  if (res.status === 401) {
    sessionExpired();                                   // send the user back to sign in
    throw new Error("Your session has expired. Please sign in again.");
  }
  if (!res.ok) {
    // Show FastAPI's message ("A reason is required...") instead of just the status code.
    const body = await res.json().catch(() => null);
    const detail = typeof body?.detail === "string" ? body.detail
      : Array.isArray(body?.detail) ? body.detail.map((d: { msg: string }) => d.msg).join("; ") : res.statusText;
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

// ?job=test_tor&books=TOR_RATES&books=TOR_FX  (no books = all books in the job)
const scope = (job: JobId, books: Book[]) =>
  new URLSearchParams([["job", job], ...books.map((b) => ["books", b])]).toString();

export interface DemoStatus { daily_limit: number; used_today: number; left_today: number; expires: string | null; expired: boolean }
export interface Me { username: string; groups: string[]; auth_enabled: boolean; demo: DemoStatus | null }
export const getMe = () => request<Me>("/me");

/** Public (no token): instant demo account; Cognito emails a temporary password. */
export async function demoSignup(email: string): Promise<string> {
  const res = await fetch("/api/demo-signup", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email }),
  });
  if ([502, 503, 504].includes(res.status)) throw new Error(CLOSED_MESSAGE);
  const body = await res.json().catch(() => null);
  if (!res.ok) throw new Error(typeof body?.detail === "string" ? body.detail : "Something went wrong. Try again.");
  return body.message as string;
}

export const getJobs = () => request<Job[]>("/jobs");
export const getRegions = () => request<RegionSummary[]>("/regions");

export const getSummary = (job: JobId, books: Book[]) => request<SummaryResponse>(`/summary?${scope(job, books)}`);

export const getRisk = (book: Book) => request<RiskSummary>(`/risk/${book}`);

export const getTrades = (book: Book) => request<Trade[]>(`/trades?book=${book}&limit=100`);

export const explain = (book: Book) =>
  request<ExplainResponse>("/explain", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ book }),
  });

export const getPnlBreakdown = (driver: PnlDriver, job: JobId, books: Book[]) =>
  request<PnlBreakdown>(`/pnl/${driver}?${scope(job, books)}`);

export const explainPnl = (driver: PnlDriver, job: JobId, books: Book[]) =>
  request<PnlExplainResponse>("/explain/pnl", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ driver, job, books }),
  });

export const getProductBreakdown = (product: string, job: JobId, books: Book[]) =>
  request<ProductBreakdown>(`/product/${encodeURIComponent(product)}?${scope(job, books)}`);

export const explainProduct = (product: string, job: JobId, books: Book[]) =>
  request<ProductExplainResponse>("/explain/product", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ product, job, books }),
  });

export const renameJob = (id: JobId, name: string, reason: string, force = false) =>
  request<JobRenameRecord>(`/jobs/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, reason, force }),
  });

export const getRenameHistory = (id: JobId) => request<JobRenameRecord[]>(`/jobs/${id}/renames`);

export const ask = (question: string, job: JobId, focus?: AskFocus, books: Book[] = []) =>
  request<AskResponse>("/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, job_id: job, focus, books }),
  });
