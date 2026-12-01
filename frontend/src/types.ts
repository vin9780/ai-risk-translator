// Mirrors the Pydantic models in app/models.py
// Book names come from the backend (e.g. TOR_RATES); each belongs to one job.
export type Book = string;
export type JobId = "test_tor" | "test_nyc" | "test_ldn" | "test_tor2";

export interface Job {
  id: JobId;          // stable key
  name: string;       // display name, renamable
  region: string;
  books: Book[];
  trade_count: number;
  dv01_total: number;
  pnl_total: number;
  breaches: number;
}

export interface Trade {
  trade_id: string;
  book: Book;
  instrument: string;
  notional: number;
  dv01: number;
  currency: "USD" | "CAD";
  source_system: string;
  trader: string;
  counterparty: string;
  pnl: number;
  pnl_new: number;
  pnl_carry: number;
  pnl_market: number;
  pnl_reset: number;
}

export interface RiskSummary {
  book: Book;
  total_dv01: number;
  trade_count: number;
  largest_trade: Trade | null;
  limit: number;
  breach: boolean;
  total_pnl: number;
  pnl_new: number;
  pnl_carry: number;
  pnl_market: number;
  pnl_reset: number;
  over_by: number;
  headroom: number;
}

export interface ExplainResponse {
  book: Book;
  summary: RiskSummary;
  explanation: string;
  key_drivers: string[];
  source: "claude" | "claude_retry" | "fallback";
}

export interface SummaryRow {
  book: string;
  limit: number | null;
  breach: boolean;
  over_by: number;
  headroom: number;
  dv01_usd: number;
  dv01_cad: number;
  dv01_total: number;
  pnl_usd: number;
  pnl_cad: number;
  pnl_total: number;
}

export type PnlDriver = "new" | "carry" | "market" | "reset" | "total";

export interface PnlExplainRow {
  driver: PnlDriver;
  component: string;
  usd: number;
  cad: number;
  total: number;
}

export interface ProductRow {
  product: string;
  trade_count: number;
  dv01_usd: number;
  dv01_cad: number;
  dv01_total: number;
  pnl_usd: number;
  pnl_cad: number;
  pnl_total: number;
}

export interface ProductBreakdown {
  summary: ProductRow;
  trades: Trade[];
}

export interface SummaryResponse {
  rows: SummaryRow[];          // per book (limit status)
  total: SummaryRow;
  by_product: ProductRow[];    // risk matrix rows
  product_total: ProductRow;
  pnl_explain: PnlExplainRow[];
  pnl_explain_total: PnlExplainRow;
}

export interface PnlBreakdown {
  summary: PnlExplainRow;
  trades: Trade[];
}

/** Per-request cost tracking from the backend's audit log. */
export interface Usage {
  request_id: string;
  claude_calls: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cost_usd: number;
  latency_ms: number;
}

/** Shape shared by every AI explanation (risk or PnL). */
export interface AiAnswer {
  usage?: Usage | null;
  explanation: string;
  key_drivers: string[];
  source: "claude" | "claude_retry" | "fallback";
}

export interface PnlExplainResponse extends AiAnswer {
  driver: PnlDriver;
}

export interface ProductExplainResponse extends AiAnswer {
  product: string;
}

export interface JobRenameRecord {
  job: JobId;
  old_name: string;
  new_name: string;
  reason: string;
  forced: boolean;
  at: string;
}

export interface ToolCall {
  name: string;
  input: Record<string, unknown>;
}

export interface PolicySource {
  section_id: string;
  document: string;
  heading: string;
}

export interface AskResponse {
  question: string;
  answer: string;
  sources: PolicySource[];
  tool_calls: ToolCall[];
  options: string[];
  usage?: Usage | null;
  source: "claude" | "claude_retry" | "fallback" | "clarification";
}

export interface AskFocus {
  kind: "book" | "product" | "pnl";
  name: string;
}

/** A region (desk) rolls up all of its jobs; totals come from the backend. */
export interface RegionSummary {
  region: string;
  job_count: number;
  jobs: { job_id: JobId; name: string; dv01_total: number; pnl_total: number; breaches: number; trade_count: number }[];
  dv01_total: number;
  pnl_total: number;
  breaches: number;
  trade_count: number;
}
