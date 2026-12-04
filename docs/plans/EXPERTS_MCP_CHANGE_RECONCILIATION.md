# Change Reconciliation: Experts MCP read tools

**Feature ref:** EXPERTS-MCP  
**Approved:** 2026-12-04

Adds token-authenticated read-only tools `list_experts`, `search_experts`, and `get_expert`. They wrap the same public rules as the web directory: unlisted experts are absent, email is returned only when sharing is on, list responses are uncapped, and no Karma is awarded.