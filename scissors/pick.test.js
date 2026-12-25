import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { best, hand, reached } from './pick.js';

const results = JSON.parse(readFileSync(new URL('results.json', import.meta.url)));

test('reading stops at the limit, and an answer past it doesn’t count', () => {
  const pile = [[0, 60], [60, 60, 50, 52]];
  assert.deepEqual(hand(pile, 100).map((p) => p.words), [60, 40]);
  assert.equal(reached(hand(pile, 100)), null);
  assert.equal(reached(hand(pile, 200)), 112);
});

test('small pieces win when time is short and paragraphs win when it isn’t', () => {
  assert.deepEqual(best(results).map((i) => results.cuts[i].name), ['One sentence', 'Two sentences', 'A paragraph', 'A paragraph', 'A paragraph', 'A paragraph']);
});

test('more reading never finds less', () => {
  for (const c of results.cuts) for (let i = 1; i < c.found.length; i++) assert.ok(c.found[i] >= c.found[i - 1], c.name);
});
