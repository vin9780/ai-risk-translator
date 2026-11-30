import { useEffect, useState } from "react";
import RichText from "./RichText";
import UsageLine from "./UsageLine";
import type { AiAnswer } from "../types";

const SOURCE_LABEL: Record<AiAnswer["source"], string> = {
  claude: "Claude", claude_retry: "Claude (retried)", fallback: "Fallback template",
};

/** Explain button + answer. The caller decides which endpoint to call; numbers always come from the backend. */
export default function AiPanel({ onExplain, hint, resetKey }: {
  onExplain: () => Promise<AiAnswer>;
  hint: string;
  resetKey: string;          // clears the old answer when the page changes (new book / driver)
}) {
  const [answer, setAnswer] = useState<AiAnswer | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { setAnswer(null); setError(null); }, [resetKey]);

  async function run() {
    setLoading(true); setError(null);
    try { setAnswer(await onExplain()); }
    catch (e) { setError(String(e)); }
    finally { setLoading(false); }
  }

  return (
    <aside className="ai-panel">
      <div className="ai-head">
        <h3>AI explanation</h3>
        <button className="primary" onClick={run} disabled={loading}>{loading ? "Explaining…" : "Explain"}</button>
      </div>
      {error && <p className="error">{error}</p>}
      {!answer && !loading && <p className="muted">{hint}</p>}
      {answer && (
        <>
          <div className="explanation"><RichText text={answer.explanation} /></div>
          {answer.key_drivers.length > 0 && (
            <ul className="drivers">{answer.key_drivers.map((d) => <li key={d}>{d}</li>)}</ul>
          )}
          <span className={`badge ${answer.source === "fallback" ? "amber" : "green"}`}>Source: {SOURCE_LABEL[answer.source]}</span>
          <UsageLine usage={answer.usage} />
        </>
      )}
    </aside>
  );
}
