"use strict";

export function pieces(text, ranges) {
  const points = Array.from(text);
  const ordered = [...ranges].sort(
    (a, b) => a.start - b.start || a.end - b.end,
  );
  let cursor = 0;
  const output = [];
  for (const range of ordered) {
    if (
      !Number.isInteger(range.start) ||
      !Number.isInteger(range.end) ||
      range.start < cursor ||
      range.end <= range.start ||
      range.end > points.length
    ) {
      throw new Error("Invalid source highlight offsets");
    }
    if (range.start > cursor)
      output.push({
        text: points.slice(cursor, range.start).join(""),
        marked: false,
      });
    output.push({
      text: points.slice(range.start, range.end).join(""),
      marked: true,
    });
    cursor = range.end;
  }
  if (cursor < points.length)
    output.push({ text: points.slice(cursor).join(""), marked: false });
  return output;
}

export function rankLabel(rank) {
  return rank === null ? "absent" : String(rank);
}

export function signed(value, digits = 3) {
  return (value > 0 ? "+" : "") + value.toFixed(digits);
}
