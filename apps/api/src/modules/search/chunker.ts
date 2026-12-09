/** Longest passage a search result may carry (FR-018, FR-019). */
export const CHUNK_MAX_CHARS = 300;

export interface Chunk {
  /** Inclusive offset into the source, in UTF-16 code units (what `String#slice` uses). */
  start: number;
  /** Exclusive offset. */
  end: number;
  /** Exactly `source.slice(start, end)`. */
  text: string;
}

/** A sentence end (including closing quotes or brackets) or a blank line, plus trailing spaces. */
const BOUNDARY = /(?:[.!?]+["')\]]*(?=\s|$)|\n[ \t]*\n)\s*/g;
const WHITESPACE = /\s/;

/** Spans that cover the whole text, each ending at a boundary. */
function units(text: string): Array<[number, number]> {
  const spans: Array<[number, number]> = [];
  let last = 0;
  for (const match of text.matchAll(BOUNDARY)) {
    const end = match.index + match[0].length;
    spans.push([last, end]);
    last = end;
  }
  if (last < text.length) spans.push([last, text.length]);
  return spans;
}

/** Narrows [start, end) to its non-whitespace content, or returns null if there is none. */
function trimSpan(text: string, start: number, end: number): [number, number] | null {
  let s = start;
  let e = end;
  while (s < e && WHITESPACE.test(text[s]!)) s++;
  while (e > s && WHITESPACE.test(text[e - 1]!)) e--;
  return s < e ? [s, e] : null;
}

/** Splits one over-long sentence at word boundaries (hard-splitting only if it has none). */
function splitLong(text: string, start: number, end: number): Chunk[] {
  const out: Chunk[] = [];
  let pos = start;
  while (pos < end) {
    let cut = Math.min(pos + CHUNK_MAX_CHARS, end);
    if (cut < end) {
      let space = cut;
      while (space > pos && !WHITESPACE.test(text[space]!)) space--;
      if (space > pos) {
        cut = space;
      } else {
        const code = text.charCodeAt(cut - 1);
        // Never cut between the two halves of a surrogate pair (emoji and the like).
        if (code >= 0xd800 && code <= 0xdbff) cut -= 1;
      }
    }
    const span = trimSpan(text, pos, cut);
    if (span) out.push({ start: span[0], end: span[1], text: text.slice(span[0], span[1]) });
    pos = cut;
  }
  return out;
}

/**
 * Cuts text into passages of at most {@link CHUNK_MAX_CHARS} characters, preferring sentence
 * boundaries. Every chunk is an exact, trimmed slice of the source, in order and non-overlapping.
 */
export function chunkText(text: string): Chunk[] {
  const chunks: Chunk[] = [];
  let current: [number, number] | null = null;
  const flush = () => {
    if (current) {
      chunks.push({ start: current[0], end: current[1], text: text.slice(current[0], current[1]) });
      current = null;
    }
  };

  for (const [s, e] of units(text)) {
    const span = trimSpan(text, s, e);
    if (!span) continue;
    const [ts, te] = span;
    if (te - ts > CHUNK_MAX_CHARS) {
      flush();
      chunks.push(...splitLong(text, ts, te));
    } else if (current && te - current[0] <= CHUNK_MAX_CHARS) {
      current[1] = te;
    } else {
      flush();
      current = [ts, te];
    }
  }
  flush();
  return chunks;
}
