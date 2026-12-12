"""Conservative payload recognition on already redacted text. No execution."""
import ast
import csv
import json
import re
from collections import Counter
from xml.etree import ElementTree

FENCE = re.compile(r"^(`{3,}|~{3,})(.*)$")
DOCUMENTS = {"markdown", "md", "mdx", "toml", "ini", "yaml", "yml", "diff"}
LANGUAGES = set("python py js javascript ts typescript java go rust c cpp c++ c# php html css "
                "sql bash sh shell zsh powershell kotlin ruby swift dart jsx tsx".split())
PROMPT = re.compile(r"^(?:[\w.-]+@[\w.-]+:[^$#\n]{0,260}[$#]|PS [A-Za-z]:\\[^>]*>|\$ )")
COMMAND = re.compile(
    r"^(?:(?:sudo|mkdir|chmod|curl|uvicorn|uvx?|flatpak|ollama|cloudflared|lscpu|"
    r"systemctl|apt(?:-get)?|npm|npx|yarn|docker|pip3?|git|vim|nano|df|du|"
    r"openssl|wget|tar|sed|grep|ln|rm|cd|ls|cat|echo|node|cargo|"
    r"update-desktop-database)(?:\s+[\w./~$<>'`+|\x22-]|$)|free -[hmgt]|"
    r"python(?:3(?:\.\d+)?)?\s+(?:-|[^\s]+\.py\b)|source [^ ]*activate|"
    r"head -|export [\w_]+=|code [~/]|find [~/]|deactivate$|[\w.\\/]+[\\/]activate\b|#!/(?:usr/)?bin/)")
LOG = re.compile(
    r"^(?:T?raceback \(most recent call last\)|File [\"'].+?[\"'], line \d+|"
    r"at [\w.$<>]+\(.+:\d+\)|size mismatch for [\w.]+: copying |"
    r"(?:❌ )?Attempt \d+/\d+ failed\.?$|building '.+' extension|"
    r"\[end of output\]|note: This error originates from a subprocess|"
    r"ERROR: Failed (?:building wheel|to build installable wheels)|Failed to build [\w.-]+$|"
    r"(?:Resolved|Prepared|Installed|Audited|Uninstalled) \d+ packages? in |"
    r"Creating virtual environment at: |Built \S+ @ file:|"
    r"(?:Collecting|Downloading|Using cached) [\w./:+-]+(?:\s|\[|$)|"
    r"Requirement already satisfied: |Installing collected packages: |"
    r"Filesystem\s+Size\s+Used\s+Avail|total\s+used\s+free\s+shared|"
    r"\[?\s*\d+%\s*\]?\s*(?:Building|Linking|[|█#])|[░█▉▊▌#=]{6,}.*(?:\d+%|/\d+)|"
    r"\d+/\d+\s+\[=+|(?:Epoch|Step|Batch) \d+/\d+(?:\s*[-:]?\s*(?:train[ _])?"
    r"(?:loss|accuracy|acc|lr)[ :=\d.,e/+_-]+)*$)", re.I)
LOG_PREFIX = re.compile(r"^(?:\[?\d{4}-\d\d-\d\d[ T][\d:.,Z+-]+\]?\s+)?\[?(?:INFO|DEBUG|TRACE)\]?[ :|-]+")
SIGNAL = re.compile(r"\b(?:I|we|our|my|because|decid\w*|chose|prefer\w*|plan\w*|"
                    r"improv\w*|abandon\w*|conclusion|result|final|best|WER|CER|"
                    r"benchmark|tokens/s|GFLOPS|ms/op|ms/step)\b", re.I)
SQL_START = re.compile(
    r"^(?:q\d+[.)]\s*)?(?:select(?:\s*$|\s+(?:\*|\w+\s*\(|[\w.]+,|"
    r"[\w.]+\s+from\s+[\w.]+(?:\s*;|$)|distinct\s+[\w.]+\s+from))|"
    r"(?:create|drop|alter)\s+(?:table|database|index|view)\s+\w+|"
    r"insert\s+into\s+\w+|update\s+\w+\s+set\s+|delete\s+from\s+\w+)", re.I)
SQL_CONT = re.compile(r"^(?:from |where |(?:left |inner |right |outer )?join |group by |"
                      r"order by |having |limit |offset |case when |when |else ['\"]|"
                      r"end as |values\s*\(|[\w.]+,?$|[\w.]+\s*\(|[);])", re.I)
CODE = re.compile(
    r"^(?:from [\w.]+ import [\w*]|import [\w.*]+(?:[,; ]|$)|"
    r"(?:async )?(?:def|function|class|interface|struct|enum|fn|func)\s+\w+\s*[(\x3a<{]|"
    r"(?:for|while|if|elif|except|with|match|case) .+:(?:$| (?:break|continue|return|[\w.]+\())|"
    r"(?:try|else|finally|except):$|(?:raise|del|global) [\w.\[(]|"
    r"@\w+[\w.]*\(|(?:const|var|let|val)\s+[\w$]+(?:\s*[:=]|;)|"
    r"(?:public |private |protected |static |async )*(?:void|int|bool|string|double|float|String|long)\s+\w+\s*[=(;]|"
    r"(?:if|while|for|switch|catch)\s*\(.*\)\s*\{|#include\s*[<\"]|"
    r"(?:console\.log|print|printf|println|assert|super|open|input|range|len|require|torch\.\w+)\s*\(|"
    r"[\w$]+(?:\.\w+)+\(.*(?:[,;)]|\\)$|(?:[\w$]+\.)*[\w$]+\(.*\);$|"
    r"[.#]?[\w-]+\s*\{[\w-]+:[^}]+[;}])")
CONFIG = re.compile(r"(?i)^(?:[\w.-]*_)?(?:model[s]?|model_id|model_name|model_path|"
                    r"num_ctx|num_thread|context_length|temperature|max_tokens|max_turns|"
                    r"max_msgs|batch_size|learning_rate|port|device|backend|host|url|database|"
    r"ollama|version|mode|provider|engine|architecture|precision|quantization|region|"
    r"db_name|db_user|password|api_key|framework|language)\s*[:=]\s*['\"\[\w./-]")
MARKUP = re.compile(r"^<(?:!doctype html|/?(?:html|head|meta|title|style|body|textarea|"
                    r"button|div|pre|script|input|span|link|form|br|section|main)\b)", re.I)
ASSIGN = re.compile(r"^[\w.$\[\], ]{1,90}?\s*[-+*/|]?=(?!=)\s*(.*)")
IMPORT = re.compile(r"^(?:from\s+([\w.]+)\s+import|import\s+([\w., ]+))")
COMMENT = re.compile(r"\s+(?:#|//|--)\s+(.+)$")
TECH = re.compile(r"\b(?:[\w.-]+:\d+(?:\.\d+)?[bm]\b|[\w.-]+\.gguf\b|"
                  r"(?:n_mfcc|input_dim|sr|num_ctx|num_thread|temperature|keep_alive|"
                  r"OLLAMA_KEEP_ALIVE|UV_LINK_MODE)[\"']?\s*[:=]\s*[\"']?[\w.+-]+)", re.I)


def structured(lines):
    """Only remove high-confidence machine layouts. Mixed/config objects survive."""
    found = {}
    decoder = json.JSONDecoder()
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        if s.startswith(("[", "{")) and (len(s) > 500 or s in ("[", "{", "[{")):
            # Limit lookahead to prevent rescanning the entire tail of a broken dump.
            end = i
            length = 0
            while end < min(len(lines), i + 2000) and length < 1_000_000:
                length += len(lines[end])
                end += 1
                if lines[end-1].strip().endswith("]" if s.startswith("[") else "}"):
                    break
            candidate = "".join(lines[i:end]).strip()
            try:
                data = decoder.decode(candidate)
            except (ValueError, RecursionError):
                data = None
            if isinstance(data, list) and len(candidate) >= 500:
                diagnostics = all(isinstance(x, dict) and {"severity", "message", "resource",
                                  "startLineNumber"} <= x.keys() for x in data) and data
                numeric = len(data) >= 100 and all(type(x) in (int, float) for x in data)
                if diagnostics or numeric:
                    note = ""
                    if diagnostics:
                        messages = dict.fromkeys(string for x in data
                                                 if isinstance((string := x["message"]), str))
                        note = "Diagnostics — " + " / ".join(messages)
                    for j in range(i, end):
                        found[j] = ("structured", "diagnostic_json" if diagnostics else "numeric_json",
                                    note if j == i else "")
                    i = end
                    continue
        if s.startswith("<") and len(s) > 600 and "<!" not in s and s.count("</") >= 20:
            try:
                root = ElementTree.fromstring(s)
                if all(re.fullmatch(r"[\d.,\s+-]*", v) for v in root.itertext()) and all(
                        not x.attrib for x in root.iter()):
                    found[i] = ("structured", "numeric_xml", "")
            except (ElementTree.ParseError, ValueError):
                pass
        if re.fullmatch(r"[\d.,+\- ]+", s) and s.count(",") >= 2:
            j = i
            while j < len(lines) and re.fullmatch(r"[\d.,+\- ]+", lines[j].strip()):
                if lines[j].count(",") != s.count(","):
                    break
                j += 1
            if j-i >= 12 and all(len(row) > 2 for row in csv.reader(lines[i:j])):
                for n in range(i, j):
                    found[n] = ("structured", "numeric_csv", "")
            i = j
            continue
        i += 1
    return found


def is_code(s, context):
    if (CONFIG.match(s) and "(" not in s) or re.match(r"^[A-Z_]+,\s*[A-Z_]+\s*=", s):
        return False
    if s.startswith(("import ", "from ")):
        return bool(re.fullmatch(
            r"(?:from [\w.]+ )?import [\w.*]+(?: as \w+)?(?:,\s*[\w.*]+(?: as \w+)?)*;?", s)
            or re.match(r"import .+ from ['\"]", s))
    if re.match(r"^raise [\w.]+(?:Error|Exception)\(", s):
        return True  # A traceback often clips the call before its closing parenthesis.
    if re.match(r"^(?:raise|global|del|if|while|with|for)\s+", s) and not s.endswith("{"):
        # English clauses beginning with Python keywords are common in plans.
        if len(s) > 4096:
            return False
        try:
            ast.parse(s + ("\n    pass" if s.endswith(":") else ""))
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            return False
    if CODE.match(s):
        return True
    assignment = ASSIGN.match(s)
    if assignment and re.fullmatch(r"[\w.$\[\]]+(?:,\s*\w+)*", s[:s.index("=")].strip(" +-*/|")):
        rhs = assignment[1]
        if context or re.search(r"\w[.]\w+\(|\w+\(.*\)|=>|^\w+ \| \w+$|^[tf]?['\"]SELECT ", rhs, re.I):
            return True
    if not context:
        return False
    if re.fullmatch(r"(?:[\]\[(){};,]+|\.{3}|break|continue|pass|[\w.]+:\s*(?:str|int|bool|float))", s):
        return True
    if s.startswith("return {") and s.endswith(","):
        return True
    if re.match(r"^(?:[\w.$]+\(.*(?:[),;{]|=>|; break)$|[\"'][^\"']+[\"']:\s|[\"'].*[\"'],$|"
                r"(?:return|yield)\s+.+|(?:try|else)\s*\{|}catch\(|[\w-]+:\s*[^;]{1,60};$)", s):
        try:
            if s.startswith(("return ", "yield ")):
                if len(s) > 4096:
                    return False
                ast.parse(s)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            return False
        return True
    return False


def hints(s, rule):
    """Retain short technical labels, never executable snippets."""
    out = []
    imp = IMPORT.match(s)
    if imp:
        for part in (imp[1] or imp[2]).split(","):
            if part.strip():
                out.append(part.strip().split()[0])
    if rule == "shell":
        pkg = re.search(r"(?:^|\s)(?:pip3? install|uv add|npm install|ollama pull)\s+(.+)", s)
        if pkg:
            for word in pkg[1].split():
                if word.startswith(("#", "&", "|", ";", "--index")):
                    break
                if re.fullmatch(r"[\w.]+(?:[-:=+][\w.:=+-]+)?", word):
                    out.append(word)
        out.extend(re.findall(r"(?:--python |python (?:pin|upgrade) |python@)(\d+\.\d+)", s))
    for token in TECH.findall(s):
        value = token.replace('"', "").replace("'", "")
        if "=" not in value or re.search(r"=\s*\d|^[A-Z_]+=", value):
            out.append(value)
    db = re.match(r"CREATE DATABASE (\w+)", s, re.I)
    if db:
        out.append(db[1])
    return out


def filter_text(text):
    lines = text.splitlines(keepends=True)
    seen, counts = set(), Counter(x.strip() for x in lines)
    machine = structured(lines)
    edits, fences, stack = {}, [], None
    sql = desktop = continued = False
    recent = 0
    log_counts = Counter(re.sub(r"\d+", "#", LOG_PREFIX.sub("", x.strip())) for x in lines
                         if LOG_PREFIX.match(x.strip()))
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s:
            continue
        boundary = FENCE.match(s)
        if boundary:
            mark, info = boundary.groups()
            if not stack:
                lang = info.strip().lower().split()
                stack = (mark, lang[0] if lang else "", i)
                recent = 0
                continue
            if mark[0] == stack[0][0] and len(mark) >= len(stack[0]) and not info.strip():
                fences.append((*stack, i))
                stack = None
                recent = 0
                sql = desktop = continued = False
                continue
        lang = stack[1] if stack else ""
        if lang in DOCUMENTS:
            continue
        if i in machine:
            edits[i] = machine[i]
            continue
        if s.startswith(("# ", "// ", "-- ", "|", "> ", "- ", "* ")):
            continue
        comment = COMMENT.search(s)
        code = s[:comment.start()].rstrip() if comment else s
        note = comment[1] if comment else ""
        category, rule = "code", ""
        context = lang in LANGUAGES or recent > 0
        if (not context and re.match(r"^(?:cat|echo|node|free|head|cargo|tar|vim|nano)\b", code)
                and not re.search(r"[/\\.'\"$~><|=-]|Modelfile\b", code)):
            continue
        # A command or log prefix may be followed by a human decision on
        # the very same line. Prefer a residual command to losing that clause.
        if re.search(r"\b(?:I|we)\s+(?:chose|decided|want|need|will|prefer|switched|"
                     r"abandoned|plan|failed|stopped|learned|measured)\b|"
                     r"\b(?:WER|CER)\s*(?:improved|dropped|fell|[:=]\s*\d)", code, re.I):
            continue
        if SQL_START.match(code) or (sql and SQL_CONT.match(code) and not SIGNAL.search(code)):
            rule = "sql"
            sql = not code.endswith(";")
        else:
            sql = False
        if not rule:
            if s == "[Desktop Entry]" or (desktop and re.match(
                    r"^(?:Name|Comment|Exec|Icon|Terminal|Type|Categories|StartupWMClass)=", s)):
                desktop = True
                rule = "desktop_entry"
            elif code == "EOF" and (stack or recent or desktop):
                desktop = False
                rule = "shell"
            elif (PROMPT.match(code) or (COMMAND.match(code) and
                  not re.match(r"^\S+\s+(?:is|was|will|should|helps|has|allows|can|means|for)\b", code)
                  and not (SIGNAL.search(code) and not context and "<<" not in code)) or
                  (continued and code.startswith(("~/", "/", "-H ", "-d ", "--")))):
                rule = "shell"
            elif LOG.match(s) and not SIGNAL.search(s):
                category, rule = "log", "trace_build_progress"
            elif counts[s] > 1 and (re.fullmatch(r"[🎙️🔍 ]*(?:Speak now|Verifying voice)\.{3}", s)
                                    or (s in seen and re.match(r"^[^a-zA-Z]*[\w ]+ error:", s, re.I))):
                category, rule = "log", "repeated_status"
            elif LOG_PREFIX.match(s) and not SIGNAL.search(s) and log_counts[
                    re.sub(r"\d+", "#", LOG_PREFIX.sub("", s))] >= 3:
                category, rule = "log", "repeated_log"
            elif MARKUP.match(s):
                visible = re.sub(r"<[^>]+>", " ", s).strip()
                if "<" not in visible:
                    rule = "markup"
                    note = visible
            elif is_code(code, context):
                rule = "syntax"
        seen.add(s)
        continued = rule == "shell" and code.endswith("\\")
        recent = 2 if rule and category == "code" else max(0, recent-1)
        if rule:
            edits[i] = (category, rule, note)
    if stack:
        fences.append((*stack, len(lines)))
    if not edits:
        return text, []
    labels = {}
    for mark, lang, a, b in fences:
        if any(i in edits for i in range(a+1, b)):
            if lang in LANGUAGES:
                labels[a] = "SQL" if lang == "sql" else lang
            if not lang or lang in LANGUAGES or lang in ("json", "text", "plaintext", "console"):
                edits[a] = ("format", "edited_fence", "")
                if b < len(lines):
                    edits[b] = ("format", "edited_fence", "")
    output, events, used = [], [], set()
    for i, line in enumerate(lines):
        if i not in edits:
            output.append(line)
            continue
        category, rule, note = edits[i]
        pieces = [labels[i]] if i in labels else []
        if category == "code":
            pieces.extend(hints(line.strip(), rule))
            if rule == "sql":
                pieces.append("SQL")
        fresh = [v for v in dict.fromkeys(pieces) if v not in used]
        used.update(fresh)
        replacement = ("[omitted · " + ", ".join(fresh) + "]" if fresh else "")
        if note:
            replacement += (" " if replacement else "") + note
        if replacement:
            replacement += "\n" if line.endswith(("\n", "\r")) else ""
            output.append(replacement)
        if not events or events[-1]["rule"] != rule or events[-1]["last"] != i:
            events.append(dict(category=category, rule=rule, first=i+1, last=i+1,
                               chars=0, replacement_chars=0))
        e = events[-1]
        e["last"] = i+1
        e["chars"] += len(line)
        e["replacement_chars"] += len(replacement)
    return "".join(output), events
