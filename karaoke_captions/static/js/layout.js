// Mirrors karaoke_captions/core/layout.py so the preview groups words exactly
// like the exported subtitles. Keep the two in sync.

const SENTENCE_END = [".", "?", "!", "…"];
const TRAILING_QUOTES = /["'”’)\]]+$/;
const EMPHASIS_STOPWORDS = new Set([
  "a", "an", "the", "and", "or", "but", "of", "to", "in", "on", "at", "for", "from",
  "with", "by", "as", "is", "are", "was", "were", "be", "been", "am", "do", "does",
  "did", "have", "has", "had", "i", "you", "he", "she", "we", "they", "it", "my",
  "your", "his", "her", "our", "their", "this", "that", "these", "those", "me", "him",
  "them", "so", "if", "then", "than", "too", "very", "just", "not", "no", "yes",
  "oh", "uh", "um", "like", "about",
  "aur", "hai", "ho", "kya", "ke", "ki", "ka", "ko", "se", "mein", "main", "ye",
  "yeh", "woh", "wo", "nahi", "nahin", "toh", "to", "bhi", "ek", "ya", "par",
]);

export function endsSentence(text) {
  const t = text.replace(TRAILING_QUOTES, "");
  return SENTENCE_END.some((p) => t.endsWith(p));
}

function bare(text) {
  return text.toLowerCase().replace(/^[\s.,!?;:'"“”‘’…\-—–]+|[\s.,!?;:'"“”‘’…\-—–]+$/g, "");
}

export function isStopword(text) {
  const b = bare(text);
  return !b || EMPHASIS_STOPWORDS.has(b) || b.length <= 1;
}

/** Mark impact words for emphasis captions. Mutates words. Returns whether anything changed. */
export function autoEmphasize(words, { force = false } = {}) {
  if (!words.length) return false;
  if (!force && words.some((w) => w.emphasis)) return false;

  const candidates = words.map((w, i) => (isStopword(w.text) ? -1 : i)).filter((i) => i >= 0);
  let chosen = new Set();
  if (!candidates.length) {
    for (let i = 0; i < words.length; i++) if (i % 2 === 1) chosen.add(i);
    if (!chosen.size) chosen.add(words.length - 1);
  } else if (candidates.length > Math.max(1, words.length * 0.55)) {
    const ranked = [...candidates].sort((a, b) => bare(words[b].text).length - bare(words[a].text).length);
    chosen = new Set(ranked.slice(0, Math.max(1, Math.ceil(words.length / 2))));
  } else {
    chosen = new Set(candidates);
  }

  let changed = false;
  words.forEach((w, i) => {
    const want = chosen.has(i);
    if (!!w.emphasis !== want) {
      if (want) w.emphasis = true;
      else delete w.emphasis;
      changed = true;
    }
  });
  return changed;
}

/**
 * Split a timed phrase into vertical rows for stacked emphasis.
 * `words` is the slice for one phrase. Returns arrays of word objects.
 */
export function packStackRows(words, style) {
  if (!words.length) return [];
  if (!style.stack_layout) return [words.slice()];

  const maxPer = Math.max(1, style.stack_words || 1);
  const hero = !!style.stack_hero;
  const rows = [];
  let current = [];
  for (const word of words) {
    if (hero && word.emphasis) {
      if (current.length) {
        rows.push(current);
        current = [];
      }
      rows.push([word]);
      continue;
    }
    current.push(word);
    if (current.length >= maxPer) {
      rows.push(current);
      current = [];
    }
  }
  if (current.length) rows.push(current);
  return rows;
}

/** Returns [{start, end, from, to}] where from/to are word indexes (inclusive). */
export function buildLines(words, style) {
  const groups = [];
  let current = [];
  const chars = (idxs) => idxs.reduce((n, i, k) => n + words[i].text.length + (k ? 1 : 0), 0);

  for (let i = 0; i < words.length; i++) {
    const word = words[i];
    if (!word.text.trim()) continue;
    if (current.length && style.max_chars > 0 && chars(current) + 1 + word.text.length > style.max_chars) {
      groups.push(current);
      current = [];
    }
    current.push(i);
    const next = words[i + 1];
    const brk =
      current.length >= style.max_words ||
      word.break_after ||
      (style.sentence_break && endsSentence(word.text)) ||
      (next && style.pause_break > 0 && next.start - word.end >= style.pause_break);
    if (brk) {
      groups.push(current);
      current = [];
    }
  }
  if (current.length) groups.push(current);

  return groups.map((g, idx) => {
    const last = words[g[g.length - 1]];
    let end = last.end;
    if (style.line_hold > 0) {
      end += style.line_hold;
      const next = groups[idx + 1];
      if (next) end = Math.min(end, words[next[0]].start);
    }
    return { start: words[g[0]].start, end: Math.max(end, last.end), from: g[0], to: g[g.length - 1] };
  });
}

/** Index of the line visible at time t, or -1. */
export function lineAt(lines, t) {
  let lo = 0, hi = lines.length - 1, found = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (lines[mid].start <= t) { found = mid; lo = mid + 1; } else hi = mid - 1;
  }
  if (found >= 0 && t < lines[found].end) return found;
  return -1;
}

/** Index of the line whose time span is closest to t (for editor following). */
export function nearestLine(lines, t) {
  let lo = 0, hi = lines.length - 1, found = 0;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (lines[mid].start <= t) { found = mid; lo = mid + 1; } else hi = mid - 1;
  }
  return lines.length ? found : -1;
}

/** Active word index within a visible line: the last word that has started. */
export function activeWord(words, line, t) {
  let active = line.from;
  for (let i = line.from; i <= line.to; i++) {
    if (words[i].start <= t) active = i;
    else break;
  }
  return active;
}
