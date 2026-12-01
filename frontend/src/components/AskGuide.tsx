import type { AskFocus, Job, Trade } from "../types";

type Group = { title: string; questions: string[] };

/** Most frequent value of a field in the trades on screen, so example questions use real names from this page. */
function top(trades: Trade[], field: "trader" | "counterparty"): string | undefined {
  const counts = new Map<string, number>();
  trades.forEach((t) => t[field] && counts.set(t[field], (counts.get(t[field]) ?? 0) + 1));
  return [...counts.entries()].sort((a, b) => b[1] - a[1])[0]?.[0];
}

/** "What can I ask?" - questions that fit the page you're on.
 *  Job page: desk-level questions (are we safe, money, what changed, rules).
 *  Breakdown page (book / product / PnL driver): questions about that slice and the people and counterparties in it. */
export function guideFor(job: Job, focus?: AskFocus, trades: Trade[] = []): Group[] {
  const r = job.region;
  if (!focus) {
    return [
      { title: "Are we safe?", questions: [
        `What needs my attention today in ${r}?`,
        `Is any ${r} book over its limit right now?`,
        `Which ${r} book is closest to its limit?`,
        "Are we above any warning levels?",
      ] },
      { title: "Did we make or lose money?", questions: [
        `How much did the ${r} desk make or lose today, and why?`,
        "What were our 5 biggest losing trades today?",
        "What drove today's losses: market moves or new trades?",
      ] },
      { title: "What changed?", questions: [
        `Why did ${r}'s risk change since yesterday's close?`,
        "Which new trades moved our risk the most?",
        `What happens to ${r} if interest rates rise by 0.25%?`,
      ] },
      { title: "What are the rules?", questions: [
        "A book is over its limit. What do I have to do, and by when?",
        "What does DV01 mean, in simple words?",
      ] },
    ];
  }

  const name = focus.name;
  const trader = top(trades, "trader");
  const cp = top(trades, "counterparty");
  const people: string[] = [];
  if (trader) people.push(`What did ${trader} trade today, and how much did they make or lose?`);
  if (cp) people.push(`How much business do we have with ${cp}?`);
  people.push("Which trader has the biggest risk here?");

  if (focus.kind === "book") {
    return [
      { title: `This book (${name})`, questions: [
        `Is ${name} over its limit, and by how much?`,
        `Which trades in ${name} carry the most risk?`,
        `How much did ${name} make or lose today, and why?`,
        `Why did ${name}'s risk change since yesterday's close?`,
      ] },
      { title: "Who's in it?", questions: people },
      { title: "What are the rules?", questions: [
        `Can we raise ${name}'s limit for a few days?`,
        `${name} is over its limit. What do I have to do, and by when?`,
      ] },
    ];
  }
  if (focus.kind === "product") {
    return [
      { title: `This product (${name})`, questions: [
        `Which ${name} trades carry the most risk?`,
        `How much did ${name} make or lose today?`,
        `Which book holds the most ${name} risk?`,
      ] },
      { title: "Who's in it?", questions: people },
    ];
  }
  return [
    { title: `This driver (${name})`, questions: [
      `What does ${name} mean, in simple words?`,
      `Which trades drove ${name} today?`,
      `Which book was hit hardest by ${name}?`,
    ] },
    { title: "Who's in it?", questions: people },
  ];
}

export default function AskGuide({ job, focus, trades, onPick, onClose }:
  { job: Job; focus?: AskFocus; trades?: Trade[]; onPick: (q: string) => void; onClose: () => void }) {
  return (
    <div className="guide">
      <div className="guide-head">
        <b>What can I ask?</b>
        <span className="muted">Click a question, or type your own in plain words.</span>
        <button className="ghost small" onClick={onClose}>Close</button>
      </div>
      <div className="guide-groups">
        {guideFor(job, focus, trades).map((g) => (
          <div key={g.title} className="guide-group">
            <h4>{g.title}</h4>
            {g.questions.map((q) => (
              <button key={q} className="guide-q" onClick={() => onPick(q)}>{q}</button>
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}
