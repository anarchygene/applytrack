import { describe, expect, it } from 'vitest';
import { CHUNK_MAX_CHARS, chunkText } from '../../src/modules/search/chunker.js';

/** Every chunk must be an exact, bounded slice of the source (FR-019). */
function expectExact(source: string, chunks: ReturnType<typeof chunkText>): void {
  for (const c of chunks) {
    expect(c.end).toBeGreaterThan(c.start);
    expect(c.end - c.start).toBeLessThanOrEqual(CHUNK_MAX_CHARS);
    expect(c.text).toBe(source.slice(c.start, c.end));
    expect(c.text.trim().length).toBeGreaterThan(0);
  }
}

describe('chunkText', () => {
  it('returns no chunks for empty or whitespace-only text', () => {
    expect(chunkText('')).toEqual([]);
    expect(chunkText('   \n\t  ')).toEqual([]);
  });

  it('keeps a short text as one chunk with exact offsets', () => {
    const source = 'Build data pipelines on Kafka.';
    expect(chunkText(source)).toEqual([{ start: 0, end: source.length, text: source }]);
  });

  it('trims surrounding whitespace but keeps offsets pointing at the original text', () => {
    const source = '   Hello world.   ';
    const [chunk] = chunkText(source);
    expect(chunk?.text).toBe('Hello world.');
    expect(source.slice(chunk!.start, chunk!.end)).toBe('Hello world.');
  });

  it('splits on sentence boundaries when the text is longer than one chunk', () => {
    const sentence = 'We are looking for an engineer who enjoys building reliable services. ';
    const source = sentence.repeat(12).trim();
    const chunks = chunkText(source);
    expect(chunks.length).toBeGreaterThan(1);
    expectExact(source, chunks);
    for (const c of chunks) {
      expect(c.text.endsWith('.')).toBe(true);
    }
  });

  it('splits a single sentence longer than the limit at a word boundary', () => {
    const source = Array.from({ length: 120 }, (_, i) => `word${i}`).join(' ');
    const chunks = chunkText(source);
    expect(chunks.length).toBeGreaterThan(1);
    expectExact(source, chunks);
    for (const c of chunks) {
      expect(c.text).toMatch(/^word\d+( word\d+)*$/);
    }
  });

  it('hard-splits a long run with no spaces at the limit', () => {
    const source = 'x'.repeat(CHUNK_MAX_CHARS * 2 + 10);
    const chunks = chunkText(source);
    expect(chunks.map((c) => c.end - c.start)).toEqual([CHUNK_MAX_CHARS, CHUNK_MAX_CHARS, 10]);
    expectExact(source, chunks);
  });

  it('covers a 20,000-character job description with short, ordered, non-overlapping chunks', () => {
    const paragraph =
      'You will design and operate data pipelines. Experience with Kafka, Spark and SQL is a plus! ' +
      'Do you enjoy working with a small team?\n\n';
    const source = paragraph.repeat(Math.ceil(20_000 / paragraph.length)).slice(0, 20_000);
    expect(source).toHaveLength(20_000);
    const chunks = chunkText(source);
    expect(chunks.length).toBeGreaterThan(20_000 / CHUNK_MAX_CHARS - 1);
    expectExact(source, chunks);
    for (let i = 1; i < chunks.length; i++) {
      expect(chunks[i]!.start).toBeGreaterThanOrEqual(chunks[i - 1]!.end);
    }
  });

  it('counts offsets in UTF-16 code units, so text with emoji slices exactly', () => {
    const source = `Ship it 🚀. ${'Great team 🎉 and tooling. '.repeat(30)}`.trim();
    const chunks = chunkText(source);
    expect(chunks.length).toBeGreaterThan(1);
    expectExact(source, chunks);
  });

  it('never splits a surrogate pair at a chunk boundary', () => {
    const source = '🚀'.repeat(400);
    const chunks = chunkText(source);
    expectExact(source, chunks);
    for (const c of chunks) {
      // A lone surrogate would not round-trip through UTF-8.
      expect(Buffer.from(c.text, 'utf8').toString('utf8')).toBe(c.text);
    }
  });
});
