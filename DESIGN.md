# Design Note (Task 4)

## Failure modes in production

1. **LLM misclassification on ambiguous tickets.** A vague ticket ("it broke") can be routed to the wrong team, wasting triage time. *Detect:* the eval harness runs continuously; we log `reasoning`-confidence proxies and track downstream re-assignments by agents as a ground-truth signal. *Mitigate:* route ambiguous cases (low retrieval scores or short bodies) to a human queue instead of auto-routing; the heuristic fallback engine provides an independent second opinion.
2. **Provider instability / model deprecation.** The HF Inference router can 503 while models cold-start, and hosted models get deprecated. *Detect:* retries with exponential backoff plus latency/error-rate metrics per endpoint; health checks surface degradation. *Mitigate:* the client abstracts any OpenAI-compatible gateway, so switching providers is a config change; `ALLOW_LLM_FALLBACK_HEURISTICS` keeps the product functional during outages.
3. **Hallucinated risk flags in TAM briefs.** A fabricated quote in front of a customer would be worse than no brief. *Detect:* every LLM-extracted quote is validated verbatim against source text at generation time — unrepairable quotes are silently dropped, and the eval suite asserts quote integrity across accounts. *Mitigate:* quotes are always shown with their source ticket id so TAMs can verify in one click; account-note signals are produced by deterministic code, never by the model.

## Latency vs quality

Triage makes two LLM calls (classify + draft) plus local BM25 retrieval. The draft call dominates latency. I kept both calls sequential because the draft depends on retrieved KB context — batching them saved ~1s but measurably degraded draft relevance. If latency were a hard constraint I would (a) cache classification embeddings for known-issue patterns to skip the draft call entirely when a high-confidence KB match exists, returning the canonical known-issue response, and (b) stream the draft (already implemented) so perceived latency drops below first-token time.

## Data sensitivity

Tickets and account records contain PII (names, titles, contact details). Mitigations: the system is designed for deployment against internal gateways — `HF_BASE_URL` points to a company-approved endpoint where data never leaves the trust boundary. Before any external API call, payloads are minimised (ticket body truncated, only relevant fields serialised) and names/emails can be redacted via a preprocessing hook. No PII is persisted: caches hold model outputs keyed by content hash in memory only. Secrets are read exclusively from environment variables; `.env.example` documents them without real values, and CI asserts no token is required for the offline path.

## Scaling to 10× volume

The stateless FastAPI service horizontalises trivially behind a load balancer. The first bottleneck is LLM provider throughput: rate limits and cold-start 503s under bursty triage load. Fixes in order: request coalescing via the response cache (identical tickets share results), async batch classification of backlogged tickets at off-peak, and a smaller fine-tuned classifier model for the high-volume classify step, reserving large-model calls for drafting. Second bottleneck: BM25 index rebuilds are currently in-process; at 10× KB size I'd move chunking/retrieval behind a shared service with incremental indexing. Eval runtime also grows — the harness already supports sharding by suite.

*(≈600 words)*
