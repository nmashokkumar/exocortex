<div align="center">
  <img src="assets/exocortex-logo.png" alt="Exocortex Logo" width="160" />
  <h1>Exocortex</h1>
  <p><strong>Model-Agnostic Personal AI Memory Infrastructure</strong></p>
  <p>
    Consolidate fragmented AI conversations from <strong>ChatGPT</strong>, <strong>Claude</strong>, and <strong>Gemini</strong> into a local, human-readable Obsidian knowledge graph accessible to any AI agent via MCP.
  </p>
</div>

---

## The Problem: Context Loss, Vendor Lock-in & Privacy

When you work across multiple AI assistants and coding agents, **context is everything**.

- **Knowledge Fragmentation & Context Loss:** You discuss architecture in Claude, debug code in ChatGPT, and brainstorm ideas in Gemini. When you switch providers or start a new agent session, the new assistant knows nothing about your past decisions, preferences, or project history.
- **Vendor Dependency:** Your long-term memory is trapped inside proprietary cloud silos. Switching models means starting from zero.
- **Privacy & Security Risks:** Storing sensitive personal context, project rationale, and credentials-adjacent discussions exclusively in third-party clouds increases exposure and removes your ownership over your own data.

**Exocortex solves this** by decoupling your personal memory from any single AI provider. It ingests your exported conversation history locally, distills durable knowledge, and exposes it to any compatible AI agent through an open, local-first **Obsidian + MCP** layer.

> [!NOTE]
> **Supported Providers:** Exocortex currently supports official exports from **ChatGPT**, **Claude**, and **Gemini** only. Support for additional providers and formats will be added in future releases.

---

## Architecture Overview

Exocortex separates deterministic data engineering from LLM-based reasoning and agentic memory evaluation:

```mermaid
flowchart LR
    A["Exports: ChatGPT · Claude · Gemini"] --> B["Layer 1: Ingestion & Filtering (Python)"]
    B --> C["Layer 2: Memory Extraction (LLM Notebook)"]
    C --> D["Layer 3: Agent Evaluation & Long-Term Memory"]
    D --> E["Obsidian Vault (Markdown + Graph)"]
    E --> F["MCP Server (Any AI Agent)"]
```

- **Layer 1 — Deterministic Ingestion (`ingestion/layer1/`):** Parses provider-specific exports, normalizes schemas, filters low-signal noise, redacts secrets, and reconstructs chronological threads.
- **Layer 2 — Memory Processing (`notebooks/exocortex_layer2_kaggle.ipynb`):** Uses batched LLM calls to extract structured memories (`mem`), entity relationships (`rel`), retrieval candidates (`rag`), and provenance (`src`).
- **Layer 3 — Agent Evaluation & Long-Term Memory:** Requires an AI agent to evaluate Layer 2 candidates, resolve conflicts or duplicates, and write verified long-term memory into your local **Obsidian** vault.

---

## Official Data Export Steps

Before running Layer 1, export your conversation history using each provider's official export flow:

1. **ChatGPT (OpenAI):**
   - Go to **Settings → Data Controls → Export Data → Export**.
   - Download the `.zip` archive from the email link sent by OpenAI (contains `conversations.json`).
2. **Claude (Anthropic):**
   - Go to **Settings → Privacy → Export Data**.
   - Download the `.zip` archive from the email link sent by Anthropic (contains `conversations.json`).
3. **Gemini (Google Takeout):**
   - Go to [Google Takeout](https://takeout.google.com/).
   - Deselect all, then select **Gemini** (or **My Activity → Gemini Apps** in JSON format).
   - Export and download the `.zip` archive.

> [!IMPORTANT]
> Never commit raw exports (`Chatgpt/`, `Claude/`, `Gemini/`), local databases, or `.env` files to Git. They are excluded by `.gitignore`.

---

## End-to-End Dummy Walkthrough

Below is a small, synthetic example showing how a single conversation flows through all three layers.

### 1. Raw Gemini Export (Dummy Input)

```json
{
  "header": "Gemini Apps",
  "title": "Prompted: Which database should I use for local vector search?",
  "time": "2026-10-15T09:30:00Z",
  "safeHtmlItem": [
    {
      "html": "<p>I am building a local-first memory app on a 6GB RAM laptop. Should I use FAISS or a heavy cloud DB?</p>"
    }
  ]
}
```

### 2. After Layer 1 (Normalized & Filtered)

Layer 1 strips HTML, normalizes timestamps/provider metadata, and groups turns into a clean thread:

```json
{
  "thread_id": "gemini_20261015_001",
  "provider": "gemini",
  "timestamp": "2026-10-15T09:30:00Z",
  "turns": [
    {
      "role": "user",
      "text": "I am building a local-first memory app on a 6GB RAM laptop. Should I use FAISS or a heavy cloud DB?"
    }
  ],
  "filter_status": "retained"
}
```

### 3. Layer 2 Result (LLM Extraction)

Layer 2 distills durable facts, relationships, and provenance without losing source traceability:

```json
{
  "mem": [
    {
      "type": "constraint",
      "fact": "User is building a local-first memory app targeting a 6GB RAM laptop."
    }
  ],
  "rel": [
    {
      "source": "Exocortex",
      "relation": "TARGET_HARDWARE",
      "target": "6GB_RAM_Laptop"
    }
  ],
  "src": {
    "provider": "gemini",
    "thread_id": "gemini_20261015_001"
  }
}
```

### 4. After Layer 3 (Obsidian Long-Term Memory)

An agent evaluates the Layer 2 output and writes a clean, linked Markdown note into the Obsidian vault:

```markdown
---
type: project-constraint
source: gemini_20261015_001
status: verified
---

# Hardware Constraints — Exocortex

- Target environment: **6GB RAM laptop** (local-first, low-footprint).
- Related: [[Exocortex]] · [[Local_Vector_Search]]
```

---

## Knowledge Graph Preview

Once Layer 3 populates your Obsidian vault, your projects, tools, and decisions form an interconnected knowledge graph:

<div align="center">
  <img src="assets/obsidian-graph.png" alt="Exocortex Obsidian Knowledge Graph" width="720" />
</div>

---

## Repository Structure

```text
exocortex/
├── assets/
│   ├── exocortex-logo.png
│   └── obsidian-graph.png
├── docs/
│   ├── ARCHITECTURE.md
│   ├── DECISIONS.md
│   ├── PROJECT_STATUS.md
│   ├── PROJECT_VISION.md
│   └── ROADMAP.md
├── ingestion/
│   └── layer1/                        # Layer 1 Python ingestion, filtering & runner
├── notebooks/
│   └── exocortex_layer2_kaggle.ipynb  # Layer 2 LLM extraction notebook
└── tests/
    ├── test_layer1.py
    └── test_layer2_kaggle.py
```

---

## Running Tests

```bash
pytest tests/test_layer1.py tests/test_layer2_kaggle.py
```
