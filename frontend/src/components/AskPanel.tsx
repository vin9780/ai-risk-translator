import { useState } from "react";
import { ask } from "../api";
import AskGuide from "./AskGuide";
import RichText from "./RichText";
import UsageLine from "./UsageLine";
import type { AskFocus, AskResponse, Book, Job, Trade } from "../types";

const SOURCE_LABEL = { claude: "Claude", claude_retry: "Claude (retried)", fallback: "Fallback", clarification: "Needs detail" };

/** Free-form question box. Claude chooses which tools to call; every figure in the answer is checked. */
export default function AskPanel({ job, focus, books = [], trades = [] }:
  { job: Job; focus?: AskFocus; books?: Book[]; trades?: Trade[] }) {
  const [showGuide, setShowGuide] = useState(false);
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<AskResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [asked, setAsked] = useState("");          // the original question, kept while Claude asks for detail

  async function submit(q = question) {
    if (q.trim().length < 3) return;
    setQuestion(q); setLoading(true); setError(null); setAnswer(null);
    try { const r = await ask(q.trim(), job.id, focus, books); setAnswer(r); setAsked(q.trim()); }
    catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setLoading(false); }
  }

  return (
    <section className="ask">
      <form className="ask-bar" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <span className="ask-icon">✦</span>
        <input value={question} maxLength={500} placeholder={focus ? `Ask about this ${focus.kind === "pnl" ? "PnL driver" : focus.kind} (${focus.name})…` : `Ask about ${job.name}'s risk or PnL…`}
          onChange={(e) => setQuestion(e.target.value)} />
        <button className="primary" disabled={loading || question.trim().length < 3}>{loading ? "Thinking…" : "Ask"}</button>
        <button type="button" className="link-btn" onClick={() => setShowGuide((v) => !v)}>What can I ask?</button>
      </form>

      {showGuide && (
        <AskGuide job={job} focus={focus} trades={trades} onClose={() => setShowGuide(false)} onPick={(q) => { setShowGuide(false); submit(q); }} />
      )}
      {error && <p className="error">{error}</p>}
      {answer && (
        <div className="ask-answer">
          <div className="explanation"><RichText text={answer.answer} /></div>
          {answer.source === "clarification" && (
            <div className="ask-examples">
              {answer.options.map((o) => (
                <button key={o} className="chip option" onClick={() => submit(`${asked} (${o})`)}>{o}</button>
              ))}
            </div>
          )}
          {answer.sources.length > 0 && (
            <div className="ask-sources">
              <span className="muted">Policy sources</span>
              {answer.sources.map((s) => (
                <div key={s.section_id} className="source-row">
                  <code>{s.section_id}</code> <span>{s.document}</span> <span className="muted">· {s.heading}</span>
                </div>
              ))}
            </div>
          )}
          <div className="ask-meta">
            <span className={`badge ${answer.source === "fallback" ? "amber" : answer.source === "clarification" ? "blue" : "green"}`}>Source: {SOURCE_LABEL[answer.source]}</span>
          <UsageLine usage={answer.usage} />
            {answer.tool_calls.length > 0 && <span className="muted">Data used:</span>}
            {answer.tool_calls.filter((c) => c.name !== "ask_user").map((c, i) => (
              <code key={i} className="tool-chip" title={JSON.stringify(c.input)}>
                {c.name}({Object.values(c.input).join(", ")})
              </code>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
