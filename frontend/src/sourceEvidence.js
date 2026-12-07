// Use only wording found in the extracted document. Keep offsets into the
// original string so the reader can show its actual spacing and punctuation.
export function findSourceMatches(source, excerpt) {
  const query = excerpt?.trim().replace(/\s+/gu, ' ');
  if (!source || !query || query.toLowerCase() === 'missing') return [];

  const offsets = [];
  let searchable = '';
  for (const part of source.matchAll(/\s+|\S/gu)) {
    const token = part[0];
    if (/^\s/u.test(token)) {
      searchable += ' ';
      offsets.push(part.index);
    } else {
      searchable += token;
      for (let index = 0; index < token.length; index++) {
        offsets.push(part.index + index);
      }
    }
  }

  function locate(phrase) {
    if (!phrase) return [];
    const matches = [];
    for (let index = searchable.indexOf(phrase); index !== -1; index = searchable.indexOf(phrase, index + 1)) {
      matches.push({ start: offsets[index], end: offsets[index + phrase.length - 1] + 1 });
    }
    return matches;
  }

  const exact = locate(query);
  if (exact.length) return exact;
  return locate(query.replace(/(?:…|\.{3})$/u, '').trimEnd());
}
