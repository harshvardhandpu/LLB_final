import assert from 'node:assert/strict';
import { test } from 'node:test';
import { findSourceMatches } from '../src/sourceEvidence.js';

function passages(source, excerpt) {
  return findSourceMatches(source, excerpt).map(({ start, end }) => source.slice(start, end));
}

test('matches wrapped PDF text without losing line breaks or Unicode', () => {
  const source = '📄 Fees\r\nThe fee is ₹\n\u00a017,250.50 per day.';
  assert.deepEqual(passages(source, 'The fee is ₹ 17,250.50'), ['The fee is ₹\n\u00a017,250.50']);
  assert.deepEqual(passages(source, '📄 Fees'), ['📄 Fees']);
});

test('prefers an ellipsis present in the source before stripping a truncation marker', () => {
  assert.deepEqual(passages('The tenant may… The tenant may pay.', 'The tenant may…'), ['The tenant may…']);
  assert.deepEqual(passages('The tenant may pay.', 'The tenant may…'), ['The tenant may']);
  assert.deepEqual(passages('The tenant may pay.', 'The tenant may...'), ['The tenant may']);
});

test('returns duplicate passages in original source order', () => {
  assert.deepEqual(findSourceMatches('Fee due.\n\nFee due.', 'Fee due.'), [
    { start: 0, end: 8 }, { start: 10, end: 18 },
  ]);
});

test('does not highlight missing evidence, empty input, or a paraphrase', () => {
  for (const excerpt of ['Missing', '…', '', 'The fee was waived.']) {
    assert.deepEqual(findSourceMatches('Missing amounts. The fee is due.', excerpt), []);
  }
});
