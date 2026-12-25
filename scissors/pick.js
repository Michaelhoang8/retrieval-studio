// What a reader gets for a question, a cut and a word budget. No page code in here.

// Each stretch is [where it starts, how many words, and if the answer's inside, where that starts and ends].
export function hand(stretches, budget) {
  const out = [];
  let left = budget;
  for (const [at, long, from, to] of stretches) {
    if (left <= 0) break;
    const words = Math.min(long, left), has = from !== undefined && to <= words;
    out.push({ at, words, cut: words < long || undefined, answer: has ? [from, to] : null });
    left -= words;
  }
  return out;
}

// How many words had been read by the end of the answer, or nothing if it never turned up.
export function reached(pieces) {
  let read = 0;
  for (const p of pieces) { if (p.answer) return read + p.answer[1]; read += p.words; }
  return null;
}

// The best cut for each budget.
export const best = (results) => results.budgets.map((_, b) => results.cuts.reduce((top, c, i) => (c.found[b] > results.cuts[top].found[b] ? i : top), 0));
