import { useState } from "react";
import { ask } from "../api";
import type { AskResponse, Job } from "../types";

const SOURCE_LABEL = { claude: "Claude", claude_retry: "Claude (retried)", fallback: "Fallback" };

/** Free-form question box. Claude chooses which tools to call; every figure in the answer is checked. */
export default function AskPanel({ job }: { job: Job }) {
  const examples = [
    `Which ${job.region} book is closest to its limit?`,
    "What drove carry PnL today?",
    `Why is ${job.books[2]} where it is today?`,
  ];
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<AskResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(q = question) {
    if (q.trim().length < 3) return;
    setQuestion(q); setLoading(true); setError(null); setAnswer(null);
    try { setAnswer(await ask(q.trim(), job.id)); }
    catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setLoading(false); }
  }

  return (
    <section className="ask">
      <form className="ask-bar" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <span className="ask-icon">✦</span>
        <input value={question} maxLength={500} placeholder={`Ask about ${job.name}'s risk or PnL…`}
          onChange={(e) => setQuestion(e.target.value)} />
        <button className="primary" disabled={loading || question.trim().length < 3}>{loading ? "Thinking…" : "Ask"}</button>
      </form>

      {!answer && !loading && !error && (
        <div className="ask-examples">
          {examples.map((q) => <button key={q} className="chip" onClick={() => submit(q)}>{q}</button>)}
        </div>
      )}
      {error && <p className="error">{error}</p>}
      {answer && (
        <div className="ask-answer">
          <p className="explanation">{answer.answer}</p>
          <div className="ask-meta">
            <span className={`badge ${answer.source === "fallback" ? "amber" : "green"}`}>Source: {SOURCE_LABEL[answer.source]}</span>
            {answer.tool_calls.length > 0 && <span className="muted">Data used:</span>}
            {answer.tool_calls.map((c, i) => (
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
