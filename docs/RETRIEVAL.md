# Evidence retrieval

## Production path

`formats.extract` emits page, sheet/row, paragraph, table or line locators. Spreadsheet rows carry headers and saved values. `chunks` packs adjacent fragments into about 3,800 characters without crossing files. Native parsing errors are indexed, allowing targeted recovery. Large PDFs can be cropped and rendered on demand. Rendering is not OCR.

Evidence stores text in a SQLite chunks table and a parallel FTS5 table keyed by the same row ID. Lexical search quotes up to 32 unique terms and uses OR with ascending FTS rank. The fallback builds postings in Python. Its contribution for term t in document d is

`log(1+(N−df+0.5)/(df+0.5)) × 2.2 f / (f+1.2(0.25+0.75 L/meanL))`

where N counts indexed chunks, df counts matching chunks, f is term frequency and L is chunk token count. It tokenizes both identifiers and their parts. Ties use the insertion key. The MCP catalog has a separate BM25 index.

## What the graph adds

```mermaid
flowchart LR
  Q[Query CH-04] --> D[Current register]
  D -->|requires, scope CH-04| A[Quantity annex]
  A -->|references| B[Loading table]
  D -->|supersedes| O[Older revision]
  E[Entity V-402] -->|component| R[Requirement]
  R -->|source| A
  E -->|deliverable| S[schedule.csv]
```

The model can call `evidence_search` with mode lexical, current or graph. A blank query browses inventory. Current removes sources explicitly marked superseded or excluded from the first page. Graph builds a bounded adjacency list from recorded links. It follows requires, depends_on and references forward, and supersedes and amends toward the newer source. Traversal checks a complete scope tag or a global scope, tracks visited nodes, stops after two hops or 12 visible sources, and returns up to eight snippets. Results include a via path, revision, chunk ID, locator and text. These enter the worker context through normal function results. Additional lexical pages remain available. If the authority ledger is disabled or no relevant metadata exists, search retains lexical behavior. A scoped amendment alone never discards the older document.

`EvidenceGraph.impact` follows explicit component-to-requirement, source and output associations. `conflicts` flags unequal exact thresholds on the same component/property/scope/unit among active records. The acceptance gate abstains on unresolved conflicts. It does not infer equivalence across unit systems, compare inequalities or extract a graph from arbitrary prose. A badly scoped amendment, incomplete ledger or wrong status can mislead the worker.

## Experiment

The 40 held-out tasks have one section per source. Each project includes archived, excluded and other-circuit distractors. The query is a single tag, and attachments deliberately lack that tag. Document IDs are deduplicated in rank order. The benchmark supplies status and links as observable metadata to isolate traversal. Dropping outgoing requires edges from the register tests extraction sensitivity. See the [source-level report](../evaluation/results/retrieval/report.md) for time and allocation measurements.

A lexical index can retrieve the register, while the graph recovers unmentioned required documents. Current-only reranking can improve the first hit without fixing recall. This constructed advantage provides no evidence that a language model will recover those links from a drawing. Measure extraction on separately labeled project files before extending deployment. Dense retrieval, learned rerankers and community summaries were deferred. The tested problem is explicit identifier linkage, and the serve image has a small memory budget with no embedding endpoint. A future semantic test needs vocabulary-mismatch queries and frozen offline weights, plus an index-time and RSS comparison.
