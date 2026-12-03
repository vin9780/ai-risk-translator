from typing import Literal

from pydantic import BaseModel, Field

# Every job (region) owns four books. Book names are unique across jobs, so a book implies its job.
Book = Literal[
    "TOR_RATES", "TOR_CREDIT", "TOR_FX", "TOR_MMKT",
    "NYC_RATES", "NYC_CREDIT", "NYC_FX", "NYC_MMKT",
    "LDN_RATES", "LDN_CREDIT", "LDN_FX", "LDN_MMKT",
    "TOR2_RATES", "TOR2_CREDIT", "TOR2_FX", "TOR2_MMKT",
]
JobId = Literal["test_tor", "test_nyc", "test_ldn", "test_tor2"]


class Usage(BaseModel):
    """Per-request cost tracking, returned with every AI answer."""
    request_id: str
    claude_calls: int
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float
    latency_ms: int
    models: list[str] = []


class Trade(BaseModel):
    trade_id: str = Field(pattern=r"^T\d{3,6}$")
    book: Book
    instrument: str
    notional: float = Field(gt=0)
    dv01: float
    currency: Literal["USD", "CAD"] = "USD"
    source_system: str = "MUREX"       # front-office system the trade came from
    trader: str = ""
    counterparty: str = ""
    pnl: float = 0.0                   # today's PnL = sum of the four components below
    pnl_new: float = 0.0               # PnL from trades booked today
    pnl_carry: float = 0.0             # carry / theta: value change from time passing
    pnl_market: float = 0.0            # market moves: rates and spreads moving
    pnl_reset: float = 0.0             # rate fixings / resets

class RiskSummary(BaseModel):
    book: Book
    total_dv01: float
    abs_dv01: float = 0.0    # size of the risk, used against the limit - calculated by code
    trade_count: int
    largest_trade: Trade | None
    limit: int
    breach: bool
    total_pnl: float = 0.0   # today's PnL for the book - calculated by code
    pnl_new: float = 0.0     # PnL drivers for the book, each summed by code
    pnl_carry: float = 0.0
    pnl_market: float = 0.0
    pnl_reset: float = 0.0
    over_by: float = 0.0     # how far over the limit (0 if within) - calculated by code
    headroom: float = 0.0    # room left before the limit (0 if breached) - calculated by code
    warning_level: float = 0.0
    warning_status: str = ""  # below warning level / above warning level, below limit / over limit    

class ExplainRequest(BaseModel):
    book: Book

class ExplanationOutput(BaseModel):
    """The JSON shape Claude must return."""
    explanation: str
    key_drivers: list[str] = []


class ExplainResponse(BaseModel):
    book: Book
    summary: RiskSummary
    explanation: str
    key_drivers: list[str] = []
    source: Literal["claude", "claude_retry", "fallback"] = "claude"    
    usage: Usage | None = None


class SummaryRow(BaseModel):
    """One row of the home-page risk matrix: risk and PnL by currency."""
    book: str
    limit: int | None = None
    breach: bool = False
    over_by: float = 0.0               # how far |DV01| is above the limit
    headroom: float = 0.0              # how far |DV01| is below the limit
    dv01_usd: float = 0.0
    dv01_cad: float = 0.0
    dv01_total: float = 0.0
    pnl_usd: float = 0.0
    pnl_cad: float = 0.0
    pnl_total: float = 0.0


PnlDriver = Literal["new", "carry", "market", "reset", "total"]


class PnlExplainRow(BaseModel):
    """One PnL driver (e.g. Carry) split by currency."""
    driver: PnlDriver = "total"
    component: str
    usd: float = 0.0
    cad: float = 0.0
    total: float = 0.0


class ProductRow(BaseModel):
    """One row of the risk matrix grouped by product type (Swap, Bond, CDS ...)."""
    product: str
    trade_count: int
    dv01_usd: float
    dv01_cad: float
    dv01_total: float
    pnl_usd: float
    pnl_cad: float
    pnl_total: float


class ProductBreakdown(BaseModel):
    """Drill-down for one product: its totals and the trades behind it."""
    summary: ProductRow
    trades: list[Trade]


class SummaryResponse(BaseModel):
    rows: list[SummaryRow]                 # per book: used for the limit status chips
    total: SummaryRow
    by_product: list[ProductRow] = []      # main risk matrix rows
    product_total: ProductRow | None = None
    pnl_explain: list[PnlExplainRow] = []
    pnl_explain_total: PnlExplainRow | None = None


class PnlBreakdown(BaseModel):
    """Drill-down for one PnL driver: the trades behind it and its totals by currency."""
    summary: PnlExplainRow
    trades: list[Trade]


class PnlContributor(BaseModel):
    trade_id: str
    book: str
    trader: str
    instrument: str
    currency: str
    value: float          # this trade's contribution to the driver


class BookContribution(BaseModel):
    book: str
    value: float


class PnlContext(BaseModel):
    """Everything Claude may use to explain one PnL driver - all calculated by code."""
    driver: PnlDriver
    component: str
    usd: float
    cad: float
    total: float
    trade_count: int
    gains_count: int
    losses_count: int
    by_book: list[BookContribution]
    top_contributors: list[PnlContributor]


class PnlExplainRequest(BaseModel):
    driver: PnlDriver
    job: JobId = "test_tor"
    books: list[Book] = []           # empty = every book in the job


class Job(BaseModel):
    """One entry on the landing page, with headline numbers calculated by code."""
    id: JobId                        # stable key, never changes
    name: str                        # display name traders can rename
    region: str
    books: list[Book]
    trade_count: int
    dv01_total: float
    pnl_total: float
    breaches: int


class PnlExplainResponse(BaseModel):
    driver: PnlDriver
    explanation: str
    key_drivers: list[str] = []
    source: Literal["claude", "claude_retry", "fallback"] = "claude"
    usage: Usage | None = None


class ProductContext(BaseModel):
    """Everything Claude may use to explain one product's risk - all calculated by code."""
    product: str
    dv01_usd: float
    dv01_cad: float
    dv01_total: float
    pnl_total: float
    trade_count: int
    by_book: list[BookContribution]           # DV01 per selected book
    top_contributors: list[PnlContributor]    # value = trade DV01


class ProductExplainRequest(BaseModel):
    product: str
    job: JobId = "test_tor"
    books: list[Book] = []


class ProductExplainResponse(BaseModel):
    product: str
    explanation: str
    key_drivers: list[str] = []
    source: Literal["claude", "claude_retry", "fallback"] = "claude"
    usage: Usage | None = None


class JobRenameRequest(BaseModel):
    name: str = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9 _-]+$")
    reason: str = Field("", max_length=300)
    force: bool = False              # save without a reason (recorded as forced in the audit trail)


class JobRenameRecord(BaseModel):
    """Audit trail entry: every rename is kept, including forced ones."""
    job: JobId
    old_name: str
    new_name: str
    reason: str
    forced: bool
    at: str                          # UTC timestamp, ISO 8601


class AskFocus(BaseModel):
    """What the trader is looking at when they ask - lets 'this book' or 'why is it so large' make sense."""
    kind: Literal["book", "product", "pnl"]
    name: str = Field(min_length=1, max_length=40)


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    job_id: JobId | None = None          # the job the trader is looking at, as context
    focus: AskFocus | None = None        # the breakdown page they're on, if any
    books: list[Book] = []               # books picked in the dropdown


class ToolCall(BaseModel):
    name: str
    input: dict


class PolicySource(BaseModel):
    section_id: str
    document: str
    heading: str


class AskResponse(BaseModel):
    question: str
    answer: str
    sources: list[PolicySource] = []     # policy sections the answer cites
    tool_calls: list[ToolCall] = []      # which tools Claude used, shown in the UI for transparency
    options: list[str] = []              # set when Claude asks a clarifying question instead of answering
    usage: Usage | None = None
    source: Literal["claude", "claude_retry", "fallback", "clarification"] = "claude"


class SnapshotRequest(BaseModel):
    label: str = Field(min_length=2, max_length=40)


class RegionJob(BaseModel):
    job_id: str
    name: str
    dv01_total: float
    pnl_total: float
    breaches: int
    trade_count: int


class RegionSummary(BaseModel):
    """A region (desk) rolls up every job in it. Totals are added up by code; limits stay per book,
    so a region has a breach count but no limit of its own."""
    region: str
    job_count: int
    jobs: list[RegionJob]
    dv01_total: float
    pnl_total: float
    breaches: int
    trade_count: int
