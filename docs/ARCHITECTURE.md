# Exocortex — Technical Architecture

> **Status:** Architecture baseline documented (2026-12-06). Implementation of databases, RAG, MCP, and LLM extraction has not started yet.
> **Related:** [PROJECT_VISION.md](PROJECT_VISION.md) · [ROADMAP.md](ROADMAP.md) · [INFRASTRUCTURE.md](INFRASTRUCTURE.md) · [DECISIONS.md](DECISIONS.md)

---

## 1. Architectural Overview & Design Constraints

Exocortex is a layered, local-first, provider-independent personal memory infrastructure layer. Its design is shaped by strict practical constraints:
- **Resource-constrained local compute:** Primary development machine has an AMD Ryzen 3 7320U, 8 GB RAM (~6.49 GB usable) with ZRAM on Ubuntu Linux. No heavy local LLMs or bloated infrastructure stacks.
- **Replaceable remote compute:** Available free Linux server sleeps after ~30 min inactivity and has ~8h continuous limits; treat it as disposable runtime, never canonical storage.
- **Provider independence:** Models and AI assistants are swappable clients; personal memory and provenance remain user-owned.
- **Epistemic & security boundaries:** Historical conversations are untrusted data, never instructions. Extracted memories must distinguish explicit user statements, assistant suggestions, inferences, and verified events.
- **Independent, testable layers:** Each layer exposes clean file/data contracts so components can be validated, replaced, or re-run independently.

---

## 2. Ten-Layer Functional Pipeline

Exocortex is organized into ten decoupled functional layers:

1. **Data Acquisition:** Preserve original provider exports and memory snapshots untouched (Layer A).
2. **Provider-Specific Parsing (`ingestion/<provider>/`):** Parse Gemini, ChatGPT, and Claude native structures independently without forcing premature schema unification.
3. **Data Normalization and Validation:** Clean HTML/formatting artifacts, validate record completeness, preserve timestamps/metadata, and generate inspection reports (Layer B).
4. **Intelligent Memory Extraction (`extraction/`):** Deterministic pre-filtering, secret detection/redaction, token estimation, resumable batching, and capable-LLM extraction of candidate memories (Layer C).
5. **Memory Consolidation (`consolidation/`):** Deduplication, temporal ordering, conflict/contradiction detection, epistemic confidence scoring, and generation of consolidated memory (Layer D) plus the compact Core Personalization Profile (Layer E).
6. **Knowledge Base Generation:** Render human-readable Obsidian Markdown notes with YAML frontmatter, Wikilinks, and source citations (Layer F).
7. **Hybrid Retrieval (`retrieval/`):** Rebuildable keyword + semantic retrieval combining lexical search, vector similarity, metadata filters, temporal relevance, source reliability, and optional reranking (Layer G).
8. **MCP and API Integration (`integrations/`):** Controlled, read-first exposure of core profile, search, timelines, and project context to compatible AI clients; later gated write proposals.
9. **Incremental Memory Updates:** Checkpoint-driven ingestion of new exports, Obsidian edits, and supported client captures without duplicate extraction.
10. **Future Graph RAG Capabilities:** Entity and relationship modeling (people, companies, projects, technologies, skills, events, devices, goals, decisions) built on top of reliable consolidated memory and hybrid retrieval.

---

## 3. Seven-Layer Memory Data Model (Layers A–G)

| Layer | Name | Purpose & Characteristics | Mutability / Rebuildability |
|---|---|---|---|
| **A** | **Raw Historical Archive** | Original unmodified exports/snapshots (`Chatgpt/`, `Claude/`, `Gemini/`). | Strictly immutable. |
| **B** | **Normalized Conversations** | Cleaned, structured, provider-specific conversation/activity records with full metadata & attachment refs. | Reproducible from Layer A. |
| **C** | **Extracted Memory Candidates** | LLM-extracted candidate facts, experiences, preferences, goals, decisions, and relationships with source & model provenance. | Unverified candidates; re-runnable. |
| **D** | **Consolidated Personal Memory** | Validated, deduplicated memories with timestamps, confidence, epistemic status, historical status (`active`, `superseded`, `historical`), and links. | Canonical structured memory store. |
| **E** | **Core Personalization Profile** | Compact, high-priority standing context (identity, current goals, tone, teaching style, standing rules) injected at session start. | Curated/derived from Layer D; does not rely solely on RAG. |
| **F** | **Human-Readable Knowledge Base** | Obsidian-compatible Markdown notes (YAML frontmatter, Wikilinks, source references) for browsing, validation, and manual correction. | Human interface synced/generated cleanly with Layer D. |
| **G** | **Retrieval Index** | Keyword (e.g., SQLite FTS5) and semantic vector (e.g., FAISS) indexes over Layers B and D/F. | Fully rebuildable from underlying data. |

---

## 4. Provider-Specific Ingestion & Interoperability Strategy

ChatGPT, Gemini, and Claude exports differ fundamentally (conversation trees vs. flat activity entries vs. curated memory snapshots).

- **Separate ingestion modules:** `ingestion/gemini/`, `ingestion/chatgpt/`, and `ingestion/claude/` maintain independent parsers, validators, schemas, and `processed/`, `batches/`, `reports/` outputs.
- **No premature unified storage schema:** Provider-specific fields, branching structures, activity controls, and attachment metadata must be preserved in Layer B before any cross-provider abstraction is introduced.
- **Deferred lightweight interoperability interface:** Once provider schemas are validated, a thin adapter/view can expose common retrieval and extraction fields without discarding underlying provider records:
  - `source_provider` (`gemini`, `chatgpt`, `claude`, etc.)
  - `source_record_ref` (immutable pointer back to raw/normalized record)
  - `timestamp`
  - `user_message`
  - `assistant_message`
  - `conversation_ref` (when available)
  - `additional_content` (e.g., system notes, Canvas/artifacts, titles)
  - `attachment_refs` (images, audio, PDFs, nested archives)
- **Convergence at Layer C/D:** Extracted and consolidated personal memories share a uniform schema even though raw/normalized conversation archives remain provider-specific.

---

## 5. Extraction & Consolidation Strategy

### Deterministic (Python) vs. Reasoning (Capable LLM) Split

| Deterministic Python (`ingestion/`, `extraction/`, `scripts/`) | Capable LLM (`extraction/`, `consolidation/`) |
|---|---|
| File & archive inspection | Relevance classification (signal vs. noise) |
| Format parsing & HTML/markup cleaning | Nuanced personal memory extraction |
| Metadata & timestamp normalization | Personal context & communication style interpretation |
| Exact/near-duplicate pre-filtering | Decision rationale extraction |
| Token estimation & workload sizing | Conflict & contradiction analysis |
| Resumable boundary-preserving batch creation | Relationship identification |
| Schema & integrity validation | Memory consolidation proposals |
| SQLite / index persistence | |
| Secret detection & redaction before external calls | |

### Quality, Privacy, and Cost Controls
1. **Do not blindly send all raw logs** to external models: filter noise, redact secrets/credentials, and estimate token/cost budgets first.
2. **Avoid unbenchmarked tiny local models:** Do not rely on small ~3B local models as the primary extractor unless benchmarked to meet quality requirements.
3. **Preserve context boundaries:** Batch chunks along coherent turn/conversation boundaries with checkpointing so runs are resumable.
4. **Representative sampling first:** Validate extraction prompts, schemas, and epistemic tagging on small representative samples before scaling to full datasets.
5. **Non-destructive temporal resolution:** A newer fact (e.g., switching from Windows/HP Victus to Ubuntu/Dell) marks prior state as historical/superseded with date bounds rather than deleting history.

---

## 6. Hybrid Retrieval & Future Graph RAG (Preliminary Design)

*Note: Technology choices below are preliminary candidates pending evaluation; none are implemented yet.*

- **Structured & Keyword Store:** SQLite + SQLite FTS5.
- **Vector Index:** FAISS with a lightweight embedding candidate (starting baseline candidate: `all-MiniLM-L6-v2`), explicitly benchmarked against multilingual/code-mixed needs (English + Tamil + Tanglish).
- **Hybrid Ranking Signals:**
  1. Lexical/keyword score (FTS5 / BM25)
  2. Semantic vector similarity
  3. Metadata filters (layer, category, source provider, sensitivity, epistemic status)
  4. Temporal relevance (recency vs. historical lookup)
  5. Source reliability / verification status
  6. Optional lightweight reranking
- **Future Graph RAG (Phase 9):**
  - Target entities: People, Companies, Projects, Technologies, Skills, Events, Devices, Goals, Decisions.
  - Target relationships: e.g., `developed`, `uses`, `motivated_by`, `evolved_into`, `replaced`.
  - Obsidian Wikilinks serve human navigation, not as a substitute for programmatic Graph RAG.
  - Defer heavy graph databases unless a clear retrieval need justifies them.

---

## 7. MCP & Client Integration Architecture (Planned)

- **Planned Read Tools:**
  - `get_core_profile` — returns Layer E standing profile.
  - `search_memory` — hybrid retrieval across Layer D consolidated memories.
  - `search_conversations` — retrieval across Layer B normalized history for deep evidence.
  - `get_project_context` — focused retrieval for a project (e.g., Jarvis, CrispType, Exocortex).
  - `get_timeline` — chronological view of life/career/technical evolution.
  - `get_memory_by_id` — inspect full provenance, evidence refs, and history of a memory item.
- **Planned Write/Curation Tools (Later, Gated):**
  - `propose_memory_update`
  - `resolve_memory_conflict`
  - Must require schema validation, provenance attachment, and explicit user approval/review workflow.
- **Security Posture:**
  - Local-first; read-only initially.
  - Remote access (if deployed on a server) must enforce authentication and transport encryption; never expose unauthenticated endpoints.
  - Client compatibility (ChatGPT, Claude, Gemini, coding agents) must be verified per client rather than assumed uniform.

---

## 8. Workspace & Directory Layout

Inspecting `/home/nmashokkumar/Workspace` showed that `/home/nmashokkumar/Workspace/Exocortex/Exocortex/` already exists as Ashok's Obsidian vault, and `/home/nmashokkumar/Workspace/data/` is the active workspace containing `AGENTS.md`, `docs/`, `Chatgpt/`, `Claude/`, and `Gemini/`.

To keep all active development inside `/home/nmashokkumar/Workspace/data/` without moving raw exports or colliding with the Obsidian vault directory name:

```text
/home/nmashokkumar/Workspace/data/
├── AGENTS.md
├── README.md
├── .gitignore                 # Excludes all private datasets, intermediates, DBs, secrets
├── docs/
│   ├── PROJECT_VISION.md
│   ├── ARCHITECTURE.md
│   ├── ROADMAP.md
│   ├── INFRASTRUCTURE.md
│   └── DECISIONS.md
├── config/                    # Non-secret configuration templates & schemas
├── ingestion/
│   ├── gemini/
│   ├── chatgpt/
│   └── claude/
├── extraction/
├── consolidation/
├── retrieval/
├── integrations/
├── tests/
├── scripts/
├── Chatgpt/                   # Private data (gitignored) — existing prompt/ untouched
│   ├── prompt/                # Existing curated snapshot & vault zip
│   ├── raw/
│   ├── processed/
│   ├── batches/
│   └── reports/
├── Claude/                    # Private data (gitignored) — existing prompt/ untouched
│   ├── prompt/                # Existing memory & summary zips
│   ├── raw/
│   ├── processed/
│   ├── batches/
│   └── reports/
└── Gemini/                    # Private data (gitignored) — existing convo/ & takeout zip untouched
    ├── convo/                 # Existing My Activity.json
    ├── prompt/                # Currently empty
    ├── takeout-*.zip          # Existing Google Takeout archive
    ├── raw/
    ├── processed/
    ├── batches/
    └── reports/
```

*(Note: If you later decide to split code into a dedicated sibling directory such as `Workspace/exocortex-app/` outside `Workspace/data/`, the modular directory layout makes that move straightforward.)*

---

## 9. Unresolved Architecture Choices Requiring Future Evaluation

1. **Embedding Model & Multilingual Support:** Evaluate whether `all-MiniLM-L6-v2` handles English + Tamil / code-mixed queries adequately, or if a lightweight multilingual model (e.g., `paraphrase-multilingual-MiniLM-L12-v2` or `bge-m3` via API/CPU-viable alternative) is needed within the 6.49 GB usable RAM budget.
2. **Obsidian Sync Direction (Layer D <-> Layer F):** Decide whether Obsidian notes are strictly generated views from SQLite/JSONL, or whether manual edits in `/mnt/Workspace/Exocortex/Exocortex/` are parsed back into Layer D with conflict detection.
3. **LLM Execution Channel for Extraction:** Determine which verified provider interface (e.g., Gemini CLI / API quotas, OpenAI Codex/API, Anthropic API, or semi-automated Antigravity batch review) offers the best cost/quota/privacy fit without violating subscription terms.
4. **Gemini Multimodal Attachments:** Decide how Phase 1/2 handles the 847 `.wav` files, images, PDFs, and nested `.zip` archives inside Gemini Takeout (catalog metadata only in Phase 1 vs. selective transcription/OCR later).
5. **Privacy Sensitivity Tiers & Redaction Policy:** Define explicit sensitivity levels (e.g., public/professional, personal, restricted/financial/relationship/health) and rules for what MCP tools may surface to external assistants.
6. **Client-Side Backup Encryption Tooling:** Choose between `rclone crypt` remote vs. `age`/`gpg` archive encryption before syncing to Google Drive.
7. **Code & Data Separation:** Confirm whether to keep code and gitignored data together in `/home/nmashokkumar/Workspace/data/` or split application code into a separate sibling directory later.
