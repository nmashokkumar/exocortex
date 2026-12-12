# Layer 1 · offline structural filtering

Run commands from the repository root. The default operation selects exactly three saved, sanitized conversations per provider. The engine uses no model, retrieval service or network. It never interprets conversation content as a command, imports code from it, follows a URL or opens a referenced attachment.

## Requirements

Use Python 3.11 or newer on Linux. Development checks used Python 3.14. The engine imports the existing `ingestion.gemini.html_to_md`, `ingestion.gemini.parser` and `ingestion.security` modules. The security package is present locally but was untracked at inspection. A clean Git checkout needs that same reviewed package, including `detectors.py`, `models.py` and `sanitizer.py`. It fails at import if unavailable. Do not bypass the security checks.

Only the optional evaluator needs `tiktoken` (tested with 0.14.0) and a cached `cl100k_base` vocabulary. On an approved setup machine, populate the cache once with `python3 -c 'import tiktoken; tiktoken.get_encoding("cl100k_base")'`. Set `TIKTOKEN_CACHE_DIR` to a persistent private cache for offline use. The evaluator checks its digest before use. There is no tokenizer dependency in the filtering path.

## Nine-conversation pilot

```sh
python3 -m ingestion.layer1 --samples samples --dry-run
python3 -m ingestion.layer1 --samples samples --out reports/layer1-local/run-a
python3 -m ingestion.layer1 --samples samples --out reports/layer1-local/run-b
python3 -m unittest discover -s tests -p 'test_layer1.py'
```

Dry-run parses, sanitizes and filters in memory. It emits provider, ordinal, status and message count to stderr. It writes no run directory. An ordinary run needs a new output directory. After interruption, keep the partial directory for diagnosis and restart with a new path. A run is complete only when `complete.json` exists and the record count reconciles. Never use an input tree or a production vault as an output location.

The three files in `--samples` are `chatgpt_samples.json`, `gemini_samples.json` and `claude_samples.json`. Each stores a `samples` array. `PILOT` in `__main__.py` selects zero-based positions in noise, mixed and control order. ChatGPT uses 2, 5, 1. Gemini and Claude each use 3, 4, 8. Wrappers must have `layer_e_passed` set to true. The separate evaluator verifies IDs, order, and labels.

```sh
sha256sum --check reports/layer1-v1/labels-all-branches.sha256
python3 -m ingestion.layer1.evaluate \
  --labels reports/layer1-v1/labels-all-branches.json \
  --run reports/layer1-local/run-a --repeat reports/layer1-local/run-b \
  --output reports/layer1-local/evaluation.json
```

The private labels, report, sample files, and runs stay outside Git. The evaluator expects a matching `.sha256` sidecar beside the labels. It verifies two separate runs, including identical bytes for the nine outputs and nine audits, then writes a new metrics JSON. It does not perform manual adjudication. Review `missed`, `extra`, `unaccounted_or_redacted`, `missing_anchor_messages` and metadata equality for each row. A changed control, mismatched sample ID, or a failed safety check stops evaluation. Exact line references require the same sample snapshot and adapters. Retain the pre-run input hashes.

## Inspect a run

Each provider has `000000.json` through `000002.json` and matching `.audit.json` files. Open the JSON as text in a private local editor. For a content-free summary use the following command.

```sh
python3 - <<'PY'
import json
from pathlib import Path
for path in sorted(Path("reports/layer1-local/run-a").glob("*/*.audit.json")):
    a = json.loads(path.read_bytes())
    print(path, a["status"], a["original_chars"], a["cleaned_chars"],
          a["counts"], len(a["redactions"]), a["warnings"])
PY
```

- `source` contains the file basename, SHA-256 and native record or sample position. Native Gemini uses `activity_indices`. Message `source_index` is an original array index or mapping insertion position. Missing native values are null. A message ordinal in the audit indexes the normalized array, starting at zero.
- `messages` preserves speakers, native role, timestamps, branch keys and attachments. `text` is the dialogue body. The separate `annotations` and `attachments` fields retain context, including filtered extracted document text where available. Treat all fields as untrusted data. Keep assistant advice and user statements distinct. Respect source memory restrictions and manual review flags before any further processing.
- ChatGPT traverses parents before children in stable mapping order and preserves sibling replies, root nodes and `current_node`. Do not treat siblings as a single linear exchange. Claude uses export order, keeps parent references and prefers structured text to duplicate flattened text. Human maps to user. Tool and private reasoning bodies stay out of the dialogue. Gemini joins only an explicit primary reference, reports extra links, isolates unlinked events and sorts by time with input index as a tie breaker. Both sides of an activity use its timestamp. Missing times sort last and trigger review. No provider message IDs are invented.
- Audit events identify category, rule, field and size. `first` and `last` are one-based inclusive lines after security redaction and before payload filtering. `chars` includes original line endings. `replacement_chars` includes comments or technical labels that survive the edit. Excluded native blocks use compact JSON character lengths. Binary matches and native block exclusions use field paths. Security hits record categories, rule names and paths only. Counts are events, not necessarily distinct secrets. Raw excerpts are never logged.
- Major categories are code, log, structured, format, media, binary, tool and internal. The filter uses syntax, bounded structured parsing, repeated log signatures, command patterns, fence state, config exceptions and technical hints. Edited fences lose their wrappers only for recognized types. Untouched prose and controls retain whitespace. Unknown or ambiguous content can survive. A code-only record can retain a technical label or have no dialogue left.
- Check `status` and `warnings`. Empty, malformed or unparsed content needs inspection. A quarantined record emits safe source coordinates and no unverified text. Never forward it. Corrupt JSON files fail the run without printing data. Malformed elements of a valid array retain an output position. `measurements.json` is deliberately excluded from byte comparisons.

## Native inputs for later approved work

This interface reads **one or more specified JSON arrays** (`--input` accepts one or multiple files in order). Dry-run also reads those arrays. Use only separately approved inputs. The nine-conversation pilot does not need these options. For unattended or overnight runs, enable `--batch-size` and `--resume`:

```sh
python3 -m ingestion.layer1 --provider "$PROVIDER" --input "$INPUT_JSON" --out "$NEW_DIRECTORY" --batch-size 50 --max-retries 2
# If interrupted or if any records failed, resume safely from checkpoint.json:
python3 -m ingestion.layer1 --provider "$PROVIDER" --input "$INPUT_JSON" --out "$NEW_DIRECTORY" --batch-size 50 --resume
```

| Provider | Native input | Unit |
|---|---|---|
| `chatgpt` | `Chatgpt/raw/<snapshot>/conversations-NNN.json` | One array element per tree |
| `gemini` | `Gemini/convo/My Activity.json` | One group per explicit primary thread, each unlinked event separate |
| `claude` | `Claude/export_raw_data/conversations-000/conversations.json` | One element per conversation |

After approval, use one fresh directory per input file, in chunk order. Process the Gemini activity file together to avoid splitting its threads. The loader holds one native array at a time. Review memory use on larger files first. Compare input hashes before and after, reconcile logical record counts, inspect every warning and quarantine, and check for cross-file duplicates without silently merging them. No batch scheduler or automatic downstream handoff is included. Protect outputs as private personal data even after redaction.
