import assert from "node:assert/strict";
import test from "node:test";
import { pieces, rankLabel, signed } from "../web/view.js";

test("code-point highlighting preserves astral text and untrusted HTML literally", () => {
  const text = "🚀 café <script>alert(1)</script>";
  const output = pieces(text, [{ start: 2, end: 6 }]);
  assert.deepEqual(output, [
    { text: "🚀 ", marked: false },
    { text: "café", marked: true },
    { text: " <script>alert(1)</script>", marked: false },
  ]);
  assert.equal(output.map((row) => row.text).join(""), text);
});
test("overlapping, reversed and out-of-range source offsets reject", () => {
  for (const ranges of [
    [{ start: -1, end: 2 }],
    [{ start: 0, end: 10 }],
    [{ start: 2, end: 1 }],
    [
      { start: 0, end: 2 },
      { start: 1, end: 3 },
    ],
    [{ start: 0.1, end: 2 }],
  ]) {
    assert.throws(() => pieces("abc", ranges));
  }
});
test("rank labels expose candidate truncation and contribution sign", () => {
  assert.equal(rankLabel(null), "absent");
  assert.equal(rankLabel(12), "12");
  assert.equal(signed(0.2), "+0.200");
  assert.equal(signed(-0.2), "-0.200");
});
