import type { Usage } from "../types";

/** "req 3f2a9c… · 2 calls · $0.00071 · 1.4 s" - the audit record behind this answer. */
export default function UsageLine({ usage }: { usage?: Usage | null }) {
  if (!usage) return null;
  return (
    <span className="usage" title={`${usage.input_tokens} in / ${usage.output_tokens} out tokens, ${usage.cache_read_tokens} from cache`}>
      req {usage.request_id} · {usage.claude_calls} call{usage.claude_calls === 1 ? "" : "s"} · ${usage.cost_usd.toFixed(5)} · {(usage.latency_ms / 1000).toFixed(1)} s
    </span>
  );
}
