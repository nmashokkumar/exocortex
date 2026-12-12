# Exocortex — Development Roadmap

> **Status:** Phase 0 (Context, Architecture, Infrastructure, Directory Setup).
> **Rule:** Proceed **one phase and one feature at a time**. Validate each phase with tests and data reports before advancing.
> **Related:** [PROJECT_VISION.md](PROJECT_VISION.md) · [ARCHITECTURE.md](ARCHITECTURE.md) · [INFRASTRUCTURE.md](INFRASTRUCTURE.md) · [DECISIONS.md](DECISIONS.md)

---

## Phase 0 — Project Context and Initial Infrastructure *(Current)*
- **Objective:** Establish project vision, architecture, infrastructure constraints, ADRs, safety boundaries, and directory skeleton without altering original exports.
- **Deliverables:**
  - `docs/PROJECT_VISION.md`, `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`, `docs/INFRASTRUCTURE.md`, `docs/DECISIONS.md`
  - `AGENTS.md`, `README.md`, `.gitignore`
  - Provider data subdirectories (`raw/`, `processed/`, `batches/`, `reports/`) and empty module layout (`config/`, `ingestion/`, `extraction/`, `consolidation/`, `retrieval/`, `integrations/`, `tests/`, `scripts/`).
- **Exit Criteria:** Documentation reviewed and approved; raw exports verified untouched; open decisions logged; ready for git initialization (if desired) and Phase 1 specification.

---

## Phase 1 — Provider-Specific Ingestion and Data Validation
- **Objective:** Deterministically inspect, parse, clean, validate, and normalize available datasets per provider into Layer B without losing provider-specific metadata.
- **Scope:**
  - `ingestion/gemini/`: inspect & parse `My Activity.json` and Google Takeout structure (cataloging attachment references without altering the archive).
  - `ingestion/chatgpt/` & `ingestion/claude/`: parse currently available memory/summary snapshots (and support full conversation exports once added).
  - Generate validation & coverage reports in `<Provider>/reports/`.
- **Exit Criteria:** Automated parser tests pass; deterministic row counts, date ranges, malformed-record checks, and HTML-cleaning validation reports reviewed by Ashok.

---

## Phase 2 — Intelligent Memory Extraction
- **Objective:** Extract Layer C candidate memories from validated Layer B records using token-aware, privacy-screened, resumable batches.
- **Scope:**
  - Deterministic pre-filtering, secret/credential detection & redaction, token estimation, and boundary-preserving batch generation (`<Provider>/batches/`).
  - Prompt/schema design distinguishing user-stated facts, assistant suggestions, inferences, and verified events.
  - Small representative sample extraction & human evaluation before full-corpus batch runs.
- **Exit Criteria:** Sample extraction precision/recall and epistemic tagging validated; provenance (`source_provider`, `source_record_ref`, `timestamp`, `extraction_model`) verified on all candidates.

---

## Phase 3 — Memory Consolidation and Temporal Conflict Resolution
- **Objective:** Transform Layer C candidates into Layer D consolidated personal memory and Layer E Core Personalization Profile.
- **Scope:**
  - Deduplication across providers and sessions.
  - Temporal chaining and non-destructive contradiction resolution (`active`, `superseded`, `historical`, `uncertain`).
  - Generation of compact Layer E Core Profile summarizing identity, communication preferences, teaching style, and active goals.
- **Exit Criteria:** Known historical transitions (e.g., hardware migration, career pivot, Jarvis reflection) are represented chronologically with rationale and without erasing prior context.

---

## Phase 4 — Obsidian Knowledge Base Generation
- **Objective:** Generate and maintain Layer F human-readable Markdown notes with YAML frontmatter, Wikilinks, and evidence citations, integrated cleanly with the existing Obsidian vault.
- **Scope:**
  - Define sync/export contract between Layer D and `/mnt/Workspace/Exocortex/Exocortex/`.
  - Preserve manual human edits/annotations safely without clobbering curated notes.
- **Exit Criteria:** Notes render cleanly in Obsidian with valid frontmatter, clickable Wikilinks, and traceable source references.

---

## Phase 5 — Hybrid Retrieval Development and Evaluation
- **Objective:** Build and benchmark Layer G rebuildable retrieval indexes (SQLite + FTS5 + FAISS).
- **Scope:**
  - Evaluate candidate embedding models (starting with `all-MiniLM-L6-v2` vs. multilingual alternatives for English/Tamil/mixed queries) within local RAM limits.
  - Combine keyword, semantic, metadata, temporal, and reliability signals; test optional reranking.
  - Build a reproducible retrieval evaluation benchmark using realistic personal queries (e.g., career-direction synthesis).
- **Exit Criteria:** Retrieval benchmark meets accuracy/latency/memory targets on the Dell Ubuntu laptop; indexes rebuild cleanly from Layer B/D.

---

## Phase 6 — MCP and Client Integration
- **Objective:** Expose Exocortex safely to compatible AI clients via MCP (and optional local APIs).
- **Scope:**
  - Implement read-only tools first (`get_core_profile`, `search_memory`, `search_conversations`, `get_project_context`, `get_timeline`, `get_memory_by_id`).
  - Verify compatibility individually across ChatGPT, Claude, Gemini, and coding agents.
  - Later add gated, provenance-logged write tools (`propose_memory_update`, `resolve_memory_conflict`).
- **Exit Criteria:** End-to-end query workflow succeeds from a supported client with grounded, personalized responses and read-only safety verified.

---

## Phase 7 — Server Deployment and Backup Automation
- **Objective:** Harden durable off-machine backups to Google Drive via `rclone` and optionally deploy a replaceable remote endpoint.
- **Scope:**
  - Automated non-destructive backup scripts for Layer A raw exports, Obsidian notes, SQLite DB snapshots, and checkpoints, with client-side encryption for sensitive data.
  - Documented full-restore drill for a fresh machine/server.
  - If deploying to the free Linux server (or Oracle ARM if provisioned), enforce authentication, TLS/encryption, and stateless/rebuildable runtime assumptions.
- **Exit Criteria:** Verified backup + restore test on clean directory; zero credentials in source control; remote endpoint authenticated if enabled.

---

## Phase 8 — Incremental Memory Updates
- **Objective:** Transition from one-time historical bootstrap to continuous, checkpointed updates.
- **Scope:**
  - Incremental export ingestion without reprocessing historical records.
  - Ingesting manual Obsidian edits/additions.
  - Capturing new interactions from supported client integrations without assuming universal automatic capture.
- **Exit Criteria:** Adding new conversation data or Obsidian edits updates Layers B–G incrementally with intact history and no duplicate memories.

---

## Phase 9 — Graph RAG Experimentation
- **Objective:** Add relationship-aware multi-hop retrieval after Hybrid RAG is reliable.
- **Scope:**
  - Extract typed entities (People, Companies, Projects, Technologies, Skills, Events, Devices, Goals, Decisions) and directional temporal relationships.
  - Benchmark graph-assisted retrieval against Hybrid RAG baseline on multi-hop questions (without premature heavyweight graph DB infrastructure).
- **Exit Criteria:** Measurable improvement on multi-hop causal/chronological queries while staying within local resource constraints.
