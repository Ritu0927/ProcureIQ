# From a question to a cited passage

[Document processing](../procureiq/documents/) · [Runtime retrieval](../procureiq/copilot/retrieval.py) · [Ranking experiment](../procureiq/experiments/retrieval.py)

PyMuPDF extracts page text. Selective RapidOCR attempts recovery on scans. Of 47 pages marked for OCR, 23 were recovered. Across all extraction paths 55 pages remained without extracted text. A successful extraction can still scramble table columns.

Source units retain version and page references. Chunks point to unit IDs and sections so a response can return to the underlying passage. The frozen corpus has 20,916 chunks. Only 881 are in the focused embedding set. That asymmetry matters when interpreting a lexical versus dense comparison.

1. Filter the catalog by document kind or requested version, project membership for historical requests, retrieval time and available publication date. Policy search uses a separate scope.
2. SQLite FTS5 ranks up to 36 eligible chunks using BM25. The semantic branch forms a 384-dimensional FAISS `IndexFlatIP` from eligible focused vectors. Normalized multilingual-E5-small embeddings use query and passage prefixes through the corrected ONNX encoder.
3. Sum reciprocal ranks with offset 45. Keep up to 24 chunks and map back to units of the same version. Prefer units with query overlap and suppress duplicates. A high rank says nothing by itself about whether a passage documents an observed event.
4. Where enabled, local Ollama can produce a constrained synopsis from excerpts. Verify returned references against supplied evidence. A failed generation can fall back to source text. No suitable evidence means the system should withhold the claim.

## Workspace-specific constraints

[Project findings](../procureiq/api/project_findings.py) use the selected project and up to ten retrieved passages. Qwen selects up to three eligible source sentences. Anticipated risks and observed problems retain separate labels. Exact matching protects wording but cannot disambiguate every table fragment or tense.

[Preventive checks](../procureiq/api/preventive_checks.py) search beyond the proposed package for a historical parallel. Matching discards generic risk vocabulary and requires shared specific terms. Candidate wording is checked against the package and sentence. The extractive fallback is restricted to matching record references. Lexical checks can reject valid synonyms or accept superficial overlap. They do not establish causal validity.

A reviewer should open the cited page, confirm the activity and recording period, then ask whether the same constraint applies locally.
