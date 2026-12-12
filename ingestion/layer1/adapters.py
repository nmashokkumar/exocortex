"""Native export adapters. Only explicit provider links join records."""
import json
import hashlib
import math
from datetime import datetime, timezone
from pathlib import Path

from ingestion.gemini.html_to_md import html_to_markdown
from ingestion.gemini.parser import (
    _classify_subtitle, _extract_activity_and_prompt, _extract_attachments,
    _extract_conversation_reference,
)


def obj(x):
    return x if isinstance(x, dict) else {}


def seq(x):
    return x if isinstance(x, list) else []


def string(x):
    return x if isinstance(x, str) else ""


def scalar(x):
    if isinstance(x, float) and not math.isfinite(x):
        return None
    return x if isinstance(x, (str, int, float)) else None


def conversation(provider, source, cid, title=None, start=None, end=None):
    return dict(provider=provider, source=source, conversation_id=scalar(cid),
                title=scalar(title), created_at=scalar(start), updated_at=scalar(end),
                messages=[], warnings=[] if cid else ["missing_conversation_id"])


def message(c, index, role, mid=None, parent=None, start=None, end=None):
    role = string(role) or None
    m = dict(source_index=index, message_id=scalar(mid), original_role=role,
             role="user" if role == "human" else role, parent_id=scalar(parent),
             created_at=scalar(start), updated_at=scalar(end), text="", attachments=[],
             excluded=[])
    if not role:
        c["warnings"].append(f"missing_role:{index}")
    c["messages"].append(m)
    return m


def exclude(m, category, rule, payload):
    # Store sizes only, including for private reasoning and tool arguments.
    size = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    m["excluded"].append(dict(category=category, rule=rule, chars=size))


def attachment(m, item, field):
    a = obj(item)
    name = string(item) or string(a.get("file_name")) or string(a.get("name"))
    ref = dict(field=field, name=name or None,
               mime=scalar(a.get("mime_type") or a.get("file_type")),
               size=scalar(a.get("file_size")), id=scalar(a.get("file_uuid") or a.get("id")))
    for k in ("caption", "alt_text", "label", "content_type"):
        if string(a.get(k)):
            ref[k] = a[k]
    m["attachments"].append(ref)
    payload = {k: v for k, v in a.items()
               if k.endswith(("_pointer", "_pointers")) or k in ("data", "bytes")}
    if payload:
        exclude(m, "media", "binary_or_pointer", payload)


def parent_first(mapping, warnings):
    """Linear space, iterative even for deep graphs. Keep orphans and cyclic nodes."""
    seen = set()
    indices = {k: i for i, k in enumerate(mapping)}
    for key in mapping:
        path, pending = [], set()
        while key is not None and key not in seen:
            if key in pending or key not in mapping:
                warnings.append("cycle" if key in pending else "orphan")
                break
            pending.add(key)
            path.append(key)
            key = scalar(obj(mapping[key]).get("parent"))
        for key in reversed(path):
            seen.add(key)
            yield indices[key], key, obj(mapping[key])


def chatgpt(row, source):
    r = obj(row)
    c = conversation("chatgpt", source, r.get("conversation_id") or r.get("id"),
                     r.get("title"), r.get("create_time"), r.get("update_time"))
    for key in ("current_node", "is_do_not_remember", "memory_scope", "default_model_slug"):
        c[key] = scalar(r.get(key))
    c["structural_nodes"] = []
    if not isinstance(r.get("mapping"), dict):
        c["warnings"].append("malformed_mapping")
    for i, key, node in parent_first(obj(r.get("mapping")), c["warnings"]):
        if "message" in node and node["message"] is None:
            c["structural_nodes"].append(dict(node_id=key, parent_id=scalar(node.get("parent")),
                                              source_index=i))
            continue
        raw = obj(node.get("message"))
        m = message(c, i, obj(raw.get("author")).get("role"), raw.get("id"),
                    node.get("parent"), raw.get("create_time"), raw.get("update_time"))
        m["node_id"] = key
        content, meta = obj(raw.get("content")), obj(raw.get("metadata"))
        m["model"] = scalar(meta.get("model_slug"))
        kind = m["content_type"] = string(content.get("content_type"))
        for a in seq(meta.get("attachments")):
            attachment(m, a, "metadata.attachments")
        if kind in ("thoughts", "reasoning_recap"):
            exclude(m, "internal", "private_reasoning", content)
            continue
        if m["role"] == "tool" and kind in ("execution_output", "code"):
            exclude(m, "tool", "execution_payload", content)
            continue
        texts = []
        for p in seq(content.get("parts")) or [content]:
            if isinstance(p, str):
                texts.append(p)
            elif isinstance(p, dict):
                if string(p.get("text")):
                    texts.append(p["text"])
                if any(k.endswith(("_pointer", "_pointers")) or k in (
                        "caption", "alt_text", "file_name", "name", "data", "bytes") for k in p):
                    attachment(m, p, "content.parts")
                elif p.get("content_type") == "audio_transcription" and p.get("text") == "":
                    pass
                elif not p.get("text") and p:
                    c["warnings"].append(f"unparsed_part:{i}")
            else:
                c["warnings"].append(f"malformed_part:{i}")
        if not content:
            c["warnings"].append(f"missing_content:{i}")
        m["text"] = "\n".join(texts)
    return c


def claude(row, source):
    r = obj(row)
    c = conversation("claude", source, r.get("uuid"), r.get("name"),
                     r.get("created_at"), r.get("updated_at"))
    if not isinstance(r.get("chat_messages"), list):
        c["warnings"].append("malformed_messages")
    for i, raw in enumerate(seq(r.get("chat_messages"))):
        a = obj(raw)
        m = message(c, i, a.get("sender"), a.get("uuid"), a.get("parent_message_uuid"),
                    a.get("created_at"), a.get("updated_at"))
        blocks, texts = seq(a.get("content")), []
        for block in blocks:
            b = obj(block)
            kind = string(b.get("type"))
            if kind in ("thinking", "redacted_thinking", "injected_prompt_block"):
                exclude(m, "internal", kind, b)
            elif kind in ("tool_result", "tool_use"):
                exclude(m, "tool", kind, b)
            elif kind in ("image", "document", "audio"):
                attachment(m, b, "content")
                if b.get("source"):
                    exclude(m, "media", "embedded_source", b["source"])
            elif kind == "text" or string(b.get("text")) or isinstance(block, str):
                txt = string(b.get("text")) or (block if isinstance(block, str) else "")
                if txt:
                    texts.append(txt)
            else:
                c["warnings"].append(f"unparsed_block:{i}")
        if not texts and not m["excluded"] and isinstance(a.get("text"), str):
            texts.append(a["text"])
        elif not blocks and isinstance(a.get("content"), str):
            texts.append(a["content"])
        elif not blocks and not a.get("attachments") and not a.get("files"):
            c["warnings"].append(f"missing_content:{i}")
        for field in ("attachments", "files"):
            for item in seq(a.get(field)):
                attachment(m, item, field)
                doc = string(obj(item).get("extracted_content"))
                if doc:
                    m["attachments"][-1]["extracted_text"] = doc
        m["text"] = "\n\n".join(texts)
    return c


def activity_time(pair):
    i, r = pair
    try:
        dt = datetime.fromisoformat(string(obj(r).get("time")).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            raise ValueError
        return (0, dt.astimezone(timezone.utc), i)
    except (ValueError, OverflowError):
        return (1, None, i)


def gemini(records, source):
    groups = {}
    for i, event in enumerate(records):
        ref, _ = _extract_conversation_reference(obj(event).get("details"))
        key = ref["thread_id"] if ref else i
        groups.setdefault(key, []).append((i, event))
    for key, group in groups.items():
        c = conversation("gemini", source, key if isinstance(key, str) else None)
        c["activity_indices"] = [i for i, _ in group]
        for i, raw in sorted(group, key=activity_time):
            r = obj(raw)
            if activity_time((i, raw))[0]:
                c["warnings"].append(f"invalid_activity_time:{i}")
            title = string(r.get("title"))
            if not title:
                c["warnings"].append(f"missing_activity_title:{i}")
            verb, prompt, _ = _extract_activity_and_prompt(title, "Prompted", "Live")
            m = message(c, i, "user" if prompt is not None else "activity", start=r.get("time"))
            m["activity"] = verb
            m["text"] = prompt if prompt is not None else title
            ref, multi = _extract_conversation_reference(r.get("details"))
            if multi:
                m["other_threads"] = [x["thread_id"] for x in ref["additional_threads"]]
                c["warnings"].append(f"multiple_references:{i}")
            refs = []
            m["annotations"] = []
            for sub in seq(r.get("subtitles")):
                entry, att = _classify_subtitle(obj(sub), verb)
                if att:
                    refs.append(att)
                if entry["text"]:
                    m["annotations"].append(dict(kind=entry["kind"], text=entry["text"]))
            for f in _extract_attachments(dict(r, attachedFiles=seq(r.get("attachedFiles"))), refs):
                name = f["reference"].split("?")[0].rsplit("/", 1)[-1]
                attachment(m, dict(name=name, label=f.get("label")), f["source_field"])
            if r.get("safeHtmlItem"):
                reply = message(c, i, "assistant", start=r.get("time"))
                fragments = []
                for part in seq(r["safeHtmlItem"]):
                    html = string(obj(part).get("html"))
                    if not html:
                        c["warnings"].append(f"invalid_html:{i}")
                        continue
                    try:
                        fragments.append(html_to_markdown(html))
                    except (ValueError, AssertionError, RecursionError):
                        c["warnings"].append(f"html_fallback:{i}")
                        fragments.append(html)
                reply["text"] = "\n\n".join(fragments)
        yield c


def ingest(provider, path, indices=None):
    """Read one native array or selected sanitized wrappers. Never scan a directory."""
    if provider not in ("gemini", "claude", "chatgpt"):
        raise ValueError("Unknown provider")
    raw = Path(path).read_bytes()
    base = dict(file=Path(path).name, sha256=hashlib.sha256(raw).hexdigest())
    payload = json.loads(raw)
    del raw
    adapter = {"chatgpt": chatgpt, "claude": claude}.get(provider)
    if indices is None:
        if not isinstance(payload, list):
            raise ValueError("Expected a native JSON array")
        if provider == "gemini":
            yield from gemini(payload, base)
        else:
            for i, row in enumerate(payload):
                yield adapter(row, dict(base, record_index=i))
        return
    for i in indices:
        s = payload["samples"][i]
        if s.get("layer_e_passed") is not True:
            raise ValueError("Sample is not cleared")
        src = dict(base, sample_index=i)
        if provider == "gemini":
            rows = list(gemini(s["records"], src))
            if len(rows) != 1 or rows[0]["conversation_id"] != s["thread_id"]:
                raise ValueError("Ambiguous Gemini sample")
            yield rows[0]
        else:
            yield adapter(s["conversation"], src)
