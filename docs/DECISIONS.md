# Exocortex — Architectural Decisions (ADRs)

> **Status:** Initial architectural decisions recorded (2026-12-06).
> **Related:** [PROJECT_VISION.md](PROJECT_VISION.md) · [ARCHITECTURE.md](ARCHITECTURE.md) · [ROADMAP.md](ROADMAP.md) · [INFRASTRUCTURE.md](INFRASTRUCTURE.md)

---

## ADR-001: Provider-Specific Ingestion Before Unified Schema
- **Status:** Accepted
- **Context:** ChatGPT (conversation trees), Gemini (Google Takeout activity logs + multimodal attachments), and Claude (memory/summary archives and exports) use incompatible native schemas.
- **Decision:** Build separate ingestion modules (`ingestion/gemini/`, `ingestion/chatgpt/`, `ingestion/claude/`), validation reports, and provider-specific normalized outputs (Layer B). Introduce a lightweight interoperability adapter later for extraction/retrieval, converging on a unified schema only at extracted/consolidated memory layers (Layers C & D).
- **Rationale:** Prevents loss of provider-specific metadata (branching, attachments, activity controls) and avoids brittle monolithic parsers.

---

## ADR-002: Seven-Layer Memory Architecture (Layers A–G)
- **Status:** Accepted
- **Context:** Mixing raw archives, unverified LLM extractions, consolidated truth, standing persona context, human-edited notes, and search indexes leads to data loss, hallucination creep, and difficult debugging.
- **Decision:** Separate Exocortex into seven distinct layers:
  - **A:** Immutable raw historical archive.
  - **B:** Normalized provider-specific conversations.
  - **C:** Extracted memory candidates (unverified, provenance-tagged).
  - **D:** Consolidated personal memory (validated, deduplicated, temporal).
  - **E:** Compact Core Personalization Profile (high-priority session-start context).
  - **F:** Human-readable Obsidian knowledge base.
  - **G:** Rebuildable retrieval indexes.
- **Rationale:** Ensures auditability, recoverability, clean reprocessing, and prevents RAG-only blind spots for standing communication preferences.

---

## ADR-003: Deterministic Python Processing + Capable LLM Reasoning
- **Status:** Accepted
- **Context:** Local hardware is constrained (Ryzen 3 7320U, ~6.49 GB usable RAM), making large local LLMs impractical, while small ~3B models risk weak reasoning on nuanced life/career context.
- **Decision:** Use deterministic Python for parsing, cleaning, metadata extraction, deduplication, secret redaction, token estimation, resumable batching, and storage. Reserve capable LLMs (via supported, quota-verified interfaces) for semantic classification, extraction, rationale interpretation, conflict analysis, and consolidation—always validating on representative samples before scaling.
- **Rationale:** Maximizes extraction quality, controls token/API cost, and keeps data hygiene deterministic and inspectable.

---

## ADR-004: Local-First, Lightweight Retrieval & Storage Baseline (Preliminary)
- **Status:** Proposed (pending Phase 5 benchmarks)
- **Context:** The system must operate reliably on 8 GB RAM Ubuntu hardware at low cost without cluster overhead.
- **Decision:** Target SQLite + SQLite FTS5 + FAISS + lightweight embeddings (starting candidate: `all-MiniLM-L6-v2`) for initial Hybrid RAG experimentation, deferring heavyweight graph databases until Phase 9 Graph RAG proves a concrete need.
- **Rationale:** Simple, inspectable, file-backed, low-RAM footprint, and completely rebuildable from Layers B and D.

---

## ADR-005: Ephemeral Compute vs. Durable Google Drive Backups
- **Status:** Accepted
- **Context:** The available free Linux server sleeps after ~30 min inactivity, resets/cools down after ~8h, and has ~12 GB usable storage; Oracle Cloud ARM capacity is not yet available. Meanwhile, Google Drive via `rclone` is verified.
- **Decision:** Keep canonical ownership local + backed up off-machine to Google Drive via non-destructive, client-side encrypted `rclone` workflows (no credentials in Git). Treat any free server as replaceable compute only, and do not depend on Oracle Cloud until confirmed.
- **Rationale:** Protects personal memory from hardware failure (like the HP Victus incident) and free-tier discontinuation.

---

## ADR-006: Workspace Structure Adapted to Existing Directories
- **Status:** Accepted (revisable if Ashok prefers splitting code and data)
- **Context:** The active workspace is `/home/nmashokkumar/Workspace/data/`, which already holds `AGENTS.md`, `docs/`, `Chatgpt/`, `Claude/`, and `Gemini/`. Meanwhile, `/home/nmashokkumar/Workspace/Exocortex/Exocortex/` already exists on disk as the Obsidian vault.
- **Decision:** Establish the Exocortex module directories (`config/`, `ingestion/`, `extraction/`, `consolidation/`, `retrieval/`, `integrations/`, `tests/`, `scripts/`), `README.md`, and `.gitignore` inside `/home/nmashokkumar/Workspace/data/`, add `raw/`, `processed/`, `batches/`, `reports/` inside the existing `Chatgpt/`, `Claude/`, and `Gemini/` directories without moving existing raw files, and strictly exclude all private data/secrets in `.gitignore`.
- **Rationale:** Keeps all project artifacts within the active workspace, avoids moving untouched raw datasets, prevents a case-only directory collision with the existing `Workspace/Exocortex/` Obsidian vault, and keeps private data out of Git.

---

## ADR-007: Read-Only First MCP & Epistemic Provenance Guardrails
- **Status:** Accepted
- **Context:** Exposing personal memory via MCP introduces privacy risks and risk of polluting long-term memory with unverified AI hallucinations or prompt-injected historical text.
- **Decision:**
  1. Treat all historical logs/exports strictly as untrusted data.
  2. Require epistemic labels distinguishing explicit user statements, assistant suggestions, inferences, and verified events.
  3. Launch MCP with read-only tools first; gate future write/conflict tools behind validation, provenance, and user approval.
  4. Never expose unauthenticated public endpoints.
- **Rationale:** Preserves trust, accuracy, and security across heterogeneous AI clients.

---

## Open Decisions Requiring Future Evaluation
1. **Multilingual embedding selection** (English + Tamil + mixed text vs. RAM/CPU budget).
2. **Obsidian sync model** (unidirectional export vs. bidirectional sync with `/mnt/Workspace/Exocortex/Exocortex/`).
3. **Supported LLM batch execution channel** (within verified subscription/API limits).
4. **Gemini Takeout multimodal handling** (metadata-only vs. audio/PDF/image extraction).
5. **Memory sensitivity tiers & MCP filtering rules** (handling financial/family/health/relationship notes).
6. **Client-side backup encryption method** (`rclone crypt` vs. `age`/`gpg`).
7. **Long-term code vs. data repository separation** (keeping `.gitignore`-guarded single workspace vs. moving code to a separate repo).
