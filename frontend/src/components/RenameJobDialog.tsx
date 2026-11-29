import { useEffect, useState } from "react";
import { getRenameHistory, renameJob } from "../api";
import type { Job, JobRenameRecord } from "../types";

/** Rename a job. A reason is required; "Force save" saves without one and is flagged in the audit trail. */
export default function RenameJobDialog({ job, onClose, onSaved }: {
  job: Job;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [name, setName] = useState(job.name);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [needReason, setNeedReason] = useState(false);
  const [saving, setSaving] = useState(false);
  const [history, setHistory] = useState<JobRenameRecord[]>([]);

  useEffect(() => { getRenameHistory(job.id).then(setHistory).catch(() => setHistory([])); }, [job.id]);
  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [onClose]);

  async function save(force: boolean) {
    setError(null);
    if (!force && !reason.trim()) {            // ask for the reason before anything is sent
      setNeedReason(true);
      setError("Please give a reason for the rename, or use Force save.");
      return;
    }
    setSaving(true);
    try { await renameJob(job.id, name.trim(), reason.trim(), force); onSaved(); }
    catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setSaving(false); }
  }

  const unchanged = name.trim() === job.name;

  return (
    <div className="modal-backdrop" onMouseDown={onClose}>
      <div className="modal" role="dialog" aria-modal="true" onMouseDown={(e) => e.stopPropagation()}>
        <h3>Rename job</h3>
        <p className="muted">Job ID <code>{job.id}</code> stays the same; only the display name changes.</p>

        <label className="field">
          <span>New name</span>
          <input autoFocus value={name} maxLength={40} onChange={(e) => setName(e.target.value)} />
        </label>

        <label className={`field ${needReason && !reason.trim() ? "invalid" : ""}`}>
          <span>Reason for the change <em>(required)</em></span>
          <textarea rows={3} maxLength={300} value={reason} placeholder="e.g. Desk reorganisation, new naming standard"
            onChange={(e) => { setReason(e.target.value); setError(null); }} />
        </label>

        {error && <p className="error">{error}</p>}

        <div className="modal-actions">
          <button className="ghost" onClick={onClose}>Cancel</button>
          <div className="spacer" />
          {needReason && !reason.trim() && (
            <button className="warn" disabled={saving || unchanged} onClick={() => save(true)}
              title="Saves without a reason. The change is flagged as forced in the audit trail.">
              Force save
            </button>
          )}
          <button className="primary" disabled={saving || unchanged} onClick={() => save(false)}>
            {saving ? "Saving…" : "Save"}
          </button>
        </div>

        {history.length > 0 && (
          <div className="audit">
            <span className="muted">Recent changes</span>
            {history.slice(0, 3).map((h) => (
              <div key={h.at + h.new_name} className="audit-row">
                <span>{h.old_name} → <b>{h.new_name}</b></span>
                <span className="muted">{h.forced ? "Forced, no reason" : h.reason} · {new Date(h.at).toLocaleString()}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
