"""consolidation: near-duplicate and heuristic contradiction detection, freshness sweeps, poisoning review, versioning.

Honest limits: duplicates use exact normalised hashes plus cosine over the configured embedding (the default local-hash
embedding is NOT neural); contradictions come from documented lexical rules (negation, numeric mismatch, antonym list),
not semantic understanding. Nothing mutates memory unless a run is started with dry_run=false by a memory manager.
"""

MATURITY = "partial"
