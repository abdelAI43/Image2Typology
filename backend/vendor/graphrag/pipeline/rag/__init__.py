"""Physical Graph RAG — store, retrieve, and explain typology graphs.

store     : load the corpus, build a Kuzu graph database, fetch graphs/analytics.
retrieval : deterministic envelope matching (typology + size -> best-fit graph).
explain   : optional LLM narration of a retrieval result (never picks the graph).
"""
