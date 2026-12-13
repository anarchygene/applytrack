import { EMBEDDING_DIMENSIONS } from '../../db/schema.js';

/**
 * Turns text into vectors for meaning-based search. Optional: when none is configured, search is
 * keyword-only (constitution VI). Tests use a fake; they never call a real model.
 */
export interface Embedder {
  readonly model: string;
  readonly dimensions: number;
  embed(texts: string[]): Promise<number[][]>;
}

/** Embeds with a local Ollama server (default model: nomic-embed-text, 768 dimensions). */
export class OllamaEmbedder implements Embedder {
  readonly dimensions = EMBEDDING_DIMENSIONS;

  constructor(
    private readonly baseUrl: string,
    readonly model: string,
    private readonly timeoutMs = 5_000,
  ) {}

  async embed(texts: string[]): Promise<number[][]> {
    const response = await fetch(new URL('/api/embed', this.baseUrl), {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ model: this.model, input: texts }),
      signal: AbortSignal.timeout(this.timeoutMs),
    });
    if (!response.ok) throw new Error(`Ollama answered ${response.status}`);
    const body = (await response.json()) as { embeddings?: number[][] };
    const vectors = body.embeddings;
    if (
      !Array.isArray(vectors) ||
      vectors.length !== texts.length ||
      vectors.some((v) => v.length !== this.dimensions)
    ) {
      throw new Error(`Unexpected embedding response (expected ${this.dimensions} dimensions)`);
    }
    return vectors;
  }
}
