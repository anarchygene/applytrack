import { EMBEDDING_DIMENSIONS } from '../../src/db/schema.js';
import type { Embedder } from '../../src/modules/search/embedder.js';

/**
 * A deterministic stand-in for a real embedding model. Words in the same concept group map to the
 * same dimension, so "data pipelines" is close to "ETL jobs" while unrelated text is not. Tests
 * must never call a real model (constitution II).
 */
const CONCEPTS: string[][] = [
  ['pipeline', 'pipelines', 'etl', 'ingestion', 'dataflow'],
  ['container', 'containers', 'kubernetes', 'docker', 'orchestration'],
  ['frontend', 'react', 'ui', 'interface'],
];

export class ConceptEmbedder implements Embedder {
  readonly model = 'fake-concept-embedder';
  readonly dimensions = EMBEDDING_DIMENSIONS;
  /** Every text this embedder was asked to embed, in order. */
  readonly seen: string[] = [];
  /** When true, `embed` rejects like an unreachable embedding service. */
  failing = false;

  async embed(texts: string[]): Promise<number[][]> {
    if (this.failing) throw new Error('embedding service down');
    this.seen.push(...texts);
    return texts.map((text) => this.vector(text));
  }

  private vector(text: string): number[] {
    const v = new Array<number>(this.dimensions).fill(0);
    const words = text.toLowerCase().match(/[a-z]+/g) ?? [];
    let hits = 0;
    for (const word of words) {
      const group = CONCEPTS.findIndex((g) => g.includes(word));
      if (group >= 0) {
        v[group] = (v[group] ?? 0) + 1;
        hits += 1;
      }
    }
    // Text with no known concept gets a direction that is orthogonal to every concept.
    if (hits === 0) v[this.dimensions - 1] = 1;
    const norm = Math.sqrt(v.reduce((sum, x) => sum + x * x, 0));
    return v.map((x) => x / norm);
  }
}
