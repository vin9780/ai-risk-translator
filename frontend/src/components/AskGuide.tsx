import type { Job } from "../types";

/** "What can I ask?" - questions a non-technical user can click, grouped by what they want to know.
 *  Every question here is covered by a tool and by the eval suite. */
export function guideFor(job: Job): { title: string; questions: string[] }[] {
  const r = job.region;
  return [
    { title: "Are we safe?", questions: [
      `What needs my attention today in ${r}?`,
      "Is any desk over its limit right now?",
      `Which ${r} book is closest to its limit?`,
      "Are we above any warning levels?",
    ] },
    { title: "Did we make or lose money?", questions: [
      `How much did the ${r} desk make or lose today, and why?`,
      "Which desk made the most money today?",
      "What were our 5 biggest losing trades today?",
      "What drove today's losses: market moves or new trades?",
    ] },
    { title: "What changed?", questions: [
      `Why did ${r}'s risk change since yesterday's close?`,
      "Which new trades moved our risk the most?",
      `What happens to ${r} if interest rates rise by 0.25%?`,
    ] },
    { title: "Who and what?", questions: [
      "What did A. Patel trade today?",
      "How much business do we have with Northbridge Bank?",
      "Which trades came from Murex today?",
    ] },
    { title: "What are the rules?", questions: [
      "A book is over its limit. What do I have to do, and by when?",
      "Can we raise a limit for a few days?",
      "What does DV01 mean, in simple words?",
    ] },
  ];
}

export default function AskGuide({ job, onPick, onClose }: { job: Job; onPick: (q: string) => void; onClose: () => void }) {
  return (
    <div className="guide">
      <div className="guide-head">
        <b>What can I ask?</b>
        <span className="muted">Click a question, or type your own in plain words.</span>
        <button className="ghost small" onClick={onClose}>Close</button>
      </div>
      <div className="guide-groups">
        {guideFor(job).map((g) => (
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
