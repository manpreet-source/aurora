"""documents: ingestion pipeline (validate, extract, chunk, dedup, classify, embed, store) and search with citations."""

MATURITY = "implemented"  # retrieval quality depends on the embedding provider; the default local-hash is lexical only
