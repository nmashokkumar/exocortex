"""Evaluate saved outputs against frozen human labels, without running the filter."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import tempfile

from ingestion.security.sanitizer import verify_sanitized_record
from .adapters import ingest


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes())


def tokenizer():
    """Never let tiktoken fetch its vocabulary during evaluation."""
    import tiktoken
    directory = os.getenv("TIKTOKEN_CACHE_DIR", os.getenv("DATA_GYM_CACHE_DIR",
                          os.path.join(tempfile.gettempdir(), "data-gym-cache")))
    file = Path(directory)/"9b5ad71b2ce5302211f9c61530b329a4922fc6a4"
    expected = "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7"
    require(file.is_file() and hashlib.sha256(file.read_bytes()).hexdigest() == expected,
            "Provide a previously populated cl100k_base cache")
    return tiktoken.get_encoding("cl100k_base")


def spans(spec):
    points = set()
    for item in spec.split(",") if spec else ():
        a, _, b = item.partition("-")
        points.update(range(int(a), int(b or a)+1))
    return points


def sizes(row, enc):
    texts = [m["text"] for m in row["messages"]]
    return dict(chars=sum(map(len, texts)), words=sum(len(t.split()) for t in texts),
                tokens=sum(len(enc.encode_ordinary(t)) for t in texts))


def metadata(row):
    return ({k: v for k, v in row.items() if k not in ("messages", "status")},
            [{k: v for k, v in m.items() if k not in ("text", "excluded", "status")}
             for m in row["messages"]])


def evaluate(label, before, after, audit, timing, enc):
    require(before["conversation_id"] == label["id"] == after["conversation_id"]
            == audit["conversation_id"], "ID differs from label")
    require(verify_sanitized_record(after).passed and verify_sanitized_record(audit).passed,
            "Security verification failed")
    require(before["source"] == audit["source"] == after["source"], "Source mismatch")
    fields = Counter()
    edits = {}
    for event in audit["events"]:
        fields[event["category"]] += event["chars"]
        if "first" not in event:
            continue
        i = event["message"]
        require(event["field"] == f"messages.{i}.text", "Review non-dialogue edits separately")
        for n in range(event["first"], event["last"]+1):
            require((i, n) not in edits, "Overlapping edit ranges")
            edits[i, n] = event["category"]
    require(Counter(e["category"] for e in audit["events"]) == audit["counts"],
            "Audit does not reconcile")
    protected = correct = code_runs = fenced_code = 0
    noise, removed, lost, changed = set(), set(), [], []
    for i, (m, cleaned) in enumerate(zip(before["messages"], after["messages"], strict=True)):
        text, out = m["text"], cleaned["text"]
        if label["case"] == "control":
            require(out == text, "Control changed")
        for anchor in label["keep"].get(str(i), []):
            require(anchor in text, "Invalid protected label")
            protected += 1
            if anchor in out:
                correct += 1
            else:
                lost.append(i)
        lines = text.splitlines()
        for n in spans(label["noise"].get(str(i), "")):
            require(1 <= n <= len(lines), "Label outside source")
            if lines[n-1].strip():
                noise.add((i, n))
        # Check the actual remaining lines independently of the event log.
        # Match in order, skipping generated markers and retained inline comments.
        output = out.splitlines()
        cursor = 0
        previous = ""
        in_fence = code_here = False
        for n, line in enumerate(lines, 1):
            if not line.strip():
                continue
            category = edits.get((i, n))
            if line.strip().startswith(("```", "~~~")):
                if in_fence and code_here:
                    fenced_code += 1
                in_fence, code_here = not in_fence, False
            if category == "code":
                code_runs += previous != "code"
                code_here = True
            previous = category
            if category:
                if category != "format":
                    removed.add((i, n))
                continue
            try:
                cursor = output.index(line, cursor)+1
            except ValueError:
                changed.append([i, n])
        require(all(1 <= n <= len(lines) for j, n in edits if j == i),
                "Event outside source")
    require(sum(map(len, label["keep"].values())) == protected, "Missing protected message")
    require(all(int(k) < len(before["messages"]) for k in label["noise"]), "Missing labelled message")
    require(len(after["messages"]) == len(before["messages"]), "Message count changed")
    old, new = sizes(before, enc), sizes(after, enc)
    require((old["chars"], new["chars"]) == (audit["original_chars"], audit["cleaned_chars"]),
            "Character count mismatch")
    tp = len(removed & noise)
    return dict(provider=label["provider"], id=label["id"], case=label["case"],
                sample_index=label["index"], why=label["why"], status=after["status"],
                messages=len(after["messages"]), metadata_equal=metadata(before) == metadata(after),
                before=old, after=new, protected=protected, retained=correct,
                missing_anchor_messages=lost, unaccounted_or_redacted=changed,
                hits=tp, labelled=len(noise), removed=len(removed),
                missed=sorted(noise-removed), extra=sorted(removed-noise),
                events=audit["counts"], event_chars=dict(fields), code_runs=code_runs,
                fenced_code=fenced_code, redaction_events=len(audit["redactions"]),
                elapsed_ns=timing["elapsed_ns"], peak_kib=timing["peak_kib"])


def aggregate(rows):
    result = {k: sum(r[k] for r in rows) for k in (
        "messages", "hits", "labelled", "removed", "retained", "protected", "elapsed_ns",
        "code_runs", "fenced_code", "redaction_events")}
    result["records"] = len(rows)
    for stage in ("before", "after"):
        result[stage] = {k: sum(r[stage][k] for r in rows) for k in ("chars", "words", "tokens")}
    result["peak_kib"] = max(r["peak_kib"] for r in rows)
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--samples", type=Path, default=Path("samples"))
    ap.add_argument("--labels", type=Path, required=True)
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--repeat", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    require(a.run.resolve() != a.repeat.resolve(), "Repeat must be a separate run")
    labels = read(a.labels)
    digest = hashlib.sha256(a.labels.read_bytes()).hexdigest()
    require(digest == a.labels.with_suffix(".sha256").read_text().split()[0], "Label hash changed")
    require(len({r["id"] for r in labels}) == len(labels) == 9, "Need nine unique labels")
    providers = ("chatgpt", "gemini", "claude")
    expected = {Path(p)/f"{n:06d}{suffix}.json" for p in providers for n in range(3)
                for suffix in ("", ".audit")}
    for directory in (a.run, a.repeat):
        require(read(directory/"complete.json") == {"records": 9}, "Incomplete run")
        require({p.relative_to(directory) for p in directory.glob("*/*.json")} == expected,
                "Wrong set of outputs")
    for path in expected:
        require((a.run/path).read_bytes() == (a.repeat/path).read_bytes(), "Non-deterministic output")
    times = {(t["provider"], t["ordinal"]): t for t in read(a.run/"measurements.json")}
    enc = tokenizer()
    rows = []
    for p in providers:
        selected = [r for r in labels if r["provider"] == p]
        require([r["case"] for r in selected] == ["noise", "mixed", "control"], "Wrong strata")
        records = ingest(p, a.samples/(p+"_samples.json"), [r["index"] for r in selected])
        for j, (label, original) in enumerate(zip(selected, records, strict=True)):
            prefix = a.run/p/f"{j:06d}"
            rows.append(evaluate(label, original, read(prefix.with_suffix(".json")),
                                 read(prefix.with_suffix(".audit.json")), times[p, j], enc))
    metrics = dict(tokenizer=enc.name, labels_sha256=digest, identical_files=len(expected),
                   rows=rows, providers={p: aggregate([r for r in rows if r["provider"] == p])
                                         for p in providers}, overall=aggregate(rows))
    require(verify_sanitized_record(metrics).passed, "Review metrics for secrets")
    with a.output.open("x", encoding="utf-8") as f:
        json.dump(metrics, f, ensure_ascii=False, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
