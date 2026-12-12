"""Redact at the normalized boundary and verify every outgoing field."""
import re
import warnings as runtime_warnings
from collections import Counter
from copy import deepcopy

from ingestion.security.detectors import (
    is_split_credential_lead, is_standalone_split_secret, scan_and_redact_text,
)
from ingestion.security.sanitizer import verify_sanitized_record
from .filtering import filter_text

# Bound long uninterrupted input before applying the legacy URL regex. Never
# report such input, even in exceptions. Allow long ordinary Unicode paragraphs.
BLOB = re.compile(r"(?:data:[\w./+-]+;base64,[\w+/=]+|(?:\\x[\da-fA-F]{2}){16,}|"
                  r"[A-Za-z0-9+/_.=-]{512,}|(?:^[A-Za-z0-9+/]{64,76}={0,2}\r?\n){4,})", re.M)
KEY = (r"(?<![\w-])(?:[\w-]+[_-])?(?:password|passcode|passwd|pwd|token|"
       r"api[_ -]?key|client_secret|secret_key|secret|access[_ -]?token|"
       r"authorization|cookie|sessionid)\b[\"']?[ \t]*(?:[:=]| is\b)[ \t]*")
QUOTED = re.compile("(" + KEY + r")([\"'])(?:\\.|(?!\2)[^\r\n\\])*\2", re.I)
ASSIGNED = re.compile("(" + KEY + r"(?:Bearer[ \t]+|Basic[ \t]+)?)(?!\*+(?:\s|$)|[\"'[\s]|str\s*=|=)([^\s,;\"'{}&]+)", re.I)
ESCAPED_KEY = re.compile(r'(?i)\b(?:password|api[_-]?key|token|secret|access_token)\\+"\s*:\s*\\+"')
PRIVATE = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)")
HEADER = re.compile(r"(?im)^(\s*(?:set-cookie|cookie|authorization|proxy-authorization):\s*)[^\r\n]+")
REDACTED = "[REDACTED]"


def clean(record):
    c = deepcopy(record)
    events, redactions = [], []
    warnings = c["warnings"]
    blocked = False

    def redact(value, path):
        nonlocal blocked
        if isinstance(value, list):
            return [redact(v, f"{path}.{i}") for i, v in enumerate(value)]
        if isinstance(value, dict):
            return {k: redact(v, f"{path}.{k}") for k, v in value.items()}
        if not isinstance(value, str) or not value:
            return value

        def replace(rule, prefix=False):
            def sub(match):
                redactions.append(dict(field=path, rule=rule, category="credential"))
                return (match[1] if prefix else "") + REDACTED
            return sub

        def blob(match):
            events.append(dict(field=path, rule="opaque_run", category="binary",
                               chars=len(match[0]), replacement_chars=len("[payload omitted]")))
            return "[payload omitted]"

        if ESCAPED_KEY.search(value):
            blocked = True
            redactions.append(dict(field=path, rule="escaped_credentials", category="credential"))
            return REDACTED
        value = PRIVATE.sub(replace("private_key"), value)
        value = HEADER.sub(replace("auth_header", True), value)
        value = QUOTED.sub(replace("quoted_key", True), value)
        value = ASSIGNED.sub(replace("assigned_key", True), value)
        value = BLOB.sub(blob, value)
        # The legacy backslash decoder can emit warnings with source fragments.
        with runtime_warnings.catch_warnings():
            runtime_warnings.simplefilter("ignore", SyntaxWarning)
            runtime_warnings.simplefilter("ignore", DeprecationWarning)
            result, hits = scan_and_redact_text(value)
        for cat, rule, encoded in hits:
            redactions.append(dict(field=path, category=cat, rule=rule))
            if encoded:
                # An encoded match can refer to an entire decoded field.
                # Never assume that offsets in decoded text map to source bytes.
                blocked = True
        return result

    messages = c["messages"]
    before = sum(len(m["text"]) for m in messages)
    pending = False
    for index, m in enumerate(messages):
        for e in m.pop("excluded"):
            events.append(dict(message=index, field=f"messages.{index}", **e))
        if m["role"] == "user":
            if pending and is_standalone_split_secret(m["text"]):
                m["text"] = REDACTED
                redactions.append(dict(field=f"messages.{index}.text", category="credential",
                                       rule="split_secret"))
            pending = is_split_credential_lead(m["text"])
    c = redact(c, "record")

    def apply(item, key, path):
        out, changes = filter_text(item[key])
        item[key] = out
        for event in changes:
            events.append(dict(message=i, field=path, **event))
        return bool(changes)

    for i, m in enumerate(c["messages"]):
        changed = apply(m, "text", f"messages.{i}.text")
        for group, key in (("attachments", "extracted_text"), ("annotations", "text")):
            for j, a in enumerate(m.get(group, [])):
                if key in a:
                    changed |= apply(a, key, f"messages.{i}.{group}.{j}.{key}")
        if not m["text"].strip():
            m["status"] = "attachment_only" if m["attachments"] else (
                "payload_only" if changed or messages[i]["text"] or
                any(e.get("message") == i for e in events) else "empty")
        else:
            m["status"] = "filtered" if changed or m["text"] != record["messages"][i]["text"] else "kept"
    if not c["messages"]:
        warnings.append("no_messages")
    c["warnings"] = warnings
    all_empty = not c["messages"] or (
        all(m["status"] == "empty" for m in c["messages"]) and not warnings and not events and not redactions
    )
    c["status"] = ("empty" if all_empty else
                   "review" if warnings else "filtered" if events or redactions else "kept")
    if blocked or not verify_sanitized_record(c).passed:
        # Keep only safe ordinals. No title, file names, IDs or excerpts from
        # an unverified record are allowed into a fallback.
        c = dict(provider=record["provider"], status="quarantined", conversation_id=None,
                 source={k: v for k, v in record["source"].items()
                         if isinstance(v, int) or (k == "sha256" and re.fullmatch("[a-f0-9]{64}", v))},
                 messages=[], warnings=["verification_failed"])
        if "activity_indices" in record:
            c["activity_indices"] = record["activity_indices"]
    audit = dict(provider=c["provider"], conversation_id=c["conversation_id"],
                 source=c["source"], status=c["status"], warnings=c["warnings"],
                 original_chars=before, cleaned_chars=sum(len(m["text"]) for m in c["messages"]),
                 counts=dict(Counter(e["category"] for e in events)),
                 events=events, redactions=redactions)
    if not verify_sanitized_record(audit).passed:
        raise ValueError("Unsafe audit")
    return c, audit
