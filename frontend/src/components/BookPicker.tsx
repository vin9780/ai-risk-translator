import { useEffect, useRef, useState } from "react";
import type { Book } from "../types";

/** Multi-select dropdown of books. At least one book always stays selected. */
export default function BookPicker({ all, selected, onChange }: {
  all: Book[];
  selected: Book[];
  onChange: (books: Book[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  // close when clicking outside
  useEffect(() => {
    const close = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  const allOn = selected.length === all.length;
  const toggle = (b: Book) => {
    const next = selected.includes(b) ? selected.filter((x) => x !== b) : [...selected, b];
    if (next.length) onChange(all.filter((x) => next.includes(x)));     // keep the job's order
  };
  const label = allOn ? `All books (${all.length})` : selected.length <= 2 ? selected.join(", ") : `${selected.length} books`;

  return (
    <div className="picker" ref={ref}>
      <span className="picker-label">Books</span>
      <button className="picker-btn" onClick={() => setOpen((o) => !o)}>
        {label} <span className="caret">▾</span>
      </button>
      {open && (
        <div className="picker-menu">
          <label className="picker-item all">
            <input type="checkbox" checked={allOn} onChange={() => onChange(allOn ? [all[0]] : all)} />
            All books
          </label>
          {all.map((b) => (
            <label key={b} className="picker-item">
              <input type="checkbox" checked={selected.includes(b)} onChange={() => toggle(b)} />
              {b}
            </label>
          ))}
        </div>
      )}
    </div>
  );
}
