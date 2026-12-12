"""Synthetic data only. The separate pilot evaluates actual sanitized conversations."""
import json
import tempfile
import unittest
from pathlib import Path

from ingestion.layer1.__main__ import run
from ingestion.layer1.adapters import chatgpt, claude, gemini
from ingestion.layer1.engine import clean
from ingestion.layer1.filtering import filter_text


def one(text):
    return claude({"uuid": "unit", "chat_messages": [{"sender": "human", "text": text}]}, {})


def result(text):
    return filter_text(text)[0]


class PayloadTests(unittest.TestCase):
    def test_multiple_and_broken_fences(self):
        s = ("My plan\n```python\nimport numpy as np\n# I chose CPU to save money\n"
             "print(1)\n```\nNext step\n~~~js\nconst x = 3;\nMy goal is unchanged.")
        out = result(s)
        for phrase in ("My plan", "numpy", "CPU to save money", "Next step", "My goal"):
            self.assertIn(phrase, out)
        self.assertNotIn("print(1)", out)
        self.assertNotIn("const x", out)

    def test_unfenced(self):
        out = result("I changed course.\ndef f(x):\n    return x+1\nI picked Go.")
        self.assertEqual(out, "I changed course.\nI picked Go.")

    def test_prose_inside_code(self):
        s = "```python\nprint(1)\nThis is why I stopped.\nreturn to college next year\n```"
        self.assertIn("This is why I stopped.\nreturn to college next year", result(s))

    def test_ordinary_language(self):
        for s in ("Select the best approach for me.", "git is my preferred tool.",
                  "import data from Excel", "I lost 12 kg in 2024.", "class was difficult",
                  "I use SQL because it is simple.", "Rust vs Python", "Python is helpful.",
                  "FROM qwen2.5-coder:7b", "PARAMETER num_ctx 6144", "Explain Pydantic.",
                  "Why does foo() return False?", "My plan = learn SQL", "free time is scarce",
                  "raise money for my project", "global demand is high", "if you have questions:",
                  "cat food costs more", "echo chamber", "if I had money:"):
            with self.subTest(s=s):
                self.assertEqual(result(s), s)

    def test_markdown(self):
        s = "```markdown\n# Plan\n- Apply\n| DB | SQLite |\n|--|--|\n```\nதமிழ் 🚀\n\n"
        self.assertEqual(result(s), s)

    def test_logs_and_metrics(self):
        self.assertEqual(result("    raise RuntimeError('bad'.format("), "")
        s = ("Epoch 1/3 loss=0.4\nEpoch 2/3 loss=0.3\nEpoch 3/3 WER improved to 7%\n"
             "INFO retrying 1\nINFO retrying 2\nINFO retrying 3\nINFO I abandoned the model\n"
             "File \"app.py\", line 42\nRuntimeError: wrong shape\n"
             "2025-01-15 19:00:04 INFO We chose CPU because of cost.")
        out = result(s)
        for label in ("WER improved", "I abandoned", "wrong shape", "We chose"):
            self.assertIn(label, out)
        self.assertNotIn("retrying", out)
        self.assertNotIn("Epoch 1", out)
        self.assertNotIn("app.py", out)

    def test_sql(self):
        out = result("SELECT city, count(*)\nFROM orders\nGROUP BY city;\nI failed the test.")
        self.assertIn("SQL", out)
        self.assertNotIn("orders", out)
        self.assertIn("I failed", out)

    def test_json(self):
        s = json.dumps({"decision": {"quote": 'I chose "local"', "values": list(range(300))}})
        self.assertEqual(result(s), s)
        self.assertEqual(result(json.dumps(list(range(200)))), "")
        self.assertEqual(result('{"broken": "Keep me"'), '{"broken": "Keep me"')

    def test_html_and_css(self):
        s = "<!DOCTYPE html>\n<style>\nbody{color:red;}\n</style>\n<div>We ship in June</div>"
        self.assertIn("We ship in June", result(s))
        self.assertNotIn("color:red", result(s))

    def test_csv_xml(self):
        self.assertEqual(result("1,2,3\n"*25), "")
        self.assertEqual(result("<rows>"+"<i>123456</i>"*80+"</rows>"), "")
        self.assertEqual(result("month,reason,cost\nMay,I quit,10"), "month,reason,cost\nMay,I quit,10")

    def test_repeated_natural_text(self):
        s = "Remember my goals.\n"*12
        self.assertEqual(result(s), s)

    def test_nested_diagnostic_followed_by_decision(self):
        diagnostics = [{"resource": "file", "severity": 4, "message": "missing module",
                        "code": {"target": {"path": "a"*150}}, "startLineNumber": i}
                       for i in range(3)]
        out = result(json.dumps(diagnostics, indent=2)+"\nI chose a different model.")
        self.assertNotIn("startLineNumber", out)
        self.assertIn("missing module", out)
        self.assertIn("I chose a different model.", out)

    def test_config_and_hardware_after_shell(self):
        for s in ("CPU(s): 4", "warning: indexes will not persist; configure them",
                  'DB_USER = "local"', 'MODEL, MAX_MSGS = "coder", 12', 'mode = "offline"',
                  "I chose to keep the project offline.", "head to the office next week"):
            with self.subTest(s=s):
                self.assertIn(s, result("df -h /\n"+s))

    def test_prompt_with_decision(self):
        s = "user@box:~$ test failed so I decided to switch to CPU."
        self.assertEqual(result(s), s)

    def test_comment_and_incomplete_code(self):
        out = result("§§§py\ndef run():\n    print(4)  # stay offline for privacy\n"
                     "I stopped because of the heat.")
        self.assertIn("stay offline for privacy", out)
        self.assertIn("I stopped because of the heat.", out)

    def test_typescript_and_shell(self):
        s = "§§§ts\nconst enabled: boolean = true;\nconsole.log(enabled);\n§§§\nchmod +x file.sh"
        self.assertNotIn("enabled", result(s))
        self.assertNotIn("chmod", result(s))

    def test_large_unicode(self):
        s = ("I prefer offline workflows. தமிழ் 💡\n"*6000)+"end"
        self.assertEqual(clean(one(s))[0]["messages"][0]["text"], s)

    def test_binary(self):
        s = "I use CPU.\ndata:image/png;base64,"+"A"*8000+"\nDone."
        c, a = clean(one(s))
        self.assertNotIn("A"*100, str((c, a)))
        self.assertIn("Done.", c["messages"][0]["text"])
        self.assertEqual(a["counts"]["binary"], 1)


class AdapterTests(unittest.TestCase):
    def test_tree(self):
        def node(parent, role):
            return {"parent": parent, "message": {"author": {"role": role},
                    "content": {"parts": ["text"]}}}
        c = chatgpt({"id": "C", "current_node": "b", "mapping": {
            "a": node("u", "assistant"), "u": node("root", "user"),
            "b": node("u", "assistant"), "root": {"message": None}}}, {})
        self.assertEqual([m["node_id"] for m in c["messages"]], ["u", "a", "b"])
        self.assertEqual(c["current_node"], "b")
        self.assertEqual(c["messages"][2]["parent_id"], "u")
        self.assertEqual(len(c["structural_nodes"]), 1)

    def test_cycle_orphan(self):
        c = chatgpt({"mapping": {"a": {"parent": "a"}, "b": {"parent": "unknown"}}}, {})
        self.assertIn("cycle", c["warnings"])
        self.assertIn("orphan", c["warnings"])
        self.assertEqual(len(c["messages"]), 2)

    def test_media(self):
        m = {"author": {"role": "user"}, "content": {"parts": [
            {"asset_pointer": "hidden_pointer", "caption": "My first prototype"}]},
             "metadata": {"attachments": [{"name": "mock.png"}]}}
        c, a = clean(chatgpt({"mapping": {"n": {"message": m}}}, {}))
        self.assertNotIn("hidden_pointer", str((c, a)))
        self.assertIn("My first prototype", str(c))
        self.assertIn("mock.png", str(c))
        self.assertEqual(c["messages"][0]["status"], "attachment_only")

    def test_claude_blocks(self):
        r = {"uuid": "x", "chat_messages": [{"sender": "human", "text": "duplicate",
             "parent_message_uuid": "root", "content": [{"type": "text", "text": "keep"},
             {"type": "thinking", "text": "hidden"}, {"type": "tool_use", "input": "payload"}],
             "attachments": [{"file_name": "plan.md", "extracted_content": "Plan\nprint(2)"}]}]}
        c, a = clean(claude(r, {}))
        self.assertNotIn("duplicate", str(c))
        self.assertNotIn("hidden", str((c, a)))
        self.assertEqual(c["messages"][0]["text"], "keep")
        self.assertEqual(c["messages"][0]["role"], "user")
        self.assertEqual(c["messages"][0]["parent_id"], "root")
        self.assertEqual(a["counts"]["tool"], 1)
        self.assertNotIn("print(2)", str(c))

    def test_gemini(self):
        def event(day):
            return {"title": f"Prompted day {day}", "time": f"2025-01-0{day}T00:00:00Z",
                    "details": [{"url": "https://gemini.google.com/app/1234567890abcdef"}],
                    "safeHtmlItem": [{"html": "<p>Hi</p>"}]}
        rows = list(gemini([event(2), {}, event(1), None], {}))
        self.assertEqual(len(rows), 3)
        self.assertEqual([m["source_index"] for m in rows[0]["messages"]], [2, 2, 0, 0])
        self.assertEqual(rows[0]["messages"][1]["text"], "Hi")
        self.assertIsNone(rows[1]["conversation_id"])
        self.assertIsNone(rows[0]["messages"][0]["message_id"])

    def test_empty_malformed(self):
        for c in [chatgpt(None, {}), claude({"chat_messages": []}, {})]:
            self.assertEqual(clean(c)[0]["status"], "empty")
        c = claude({"chat_messages": [None, {}, {"sender": [], "content": [None]}]}, {})
        self.assertEqual(len(clean(c)[0]["messages"]), 3)
        self.assertTrue(c["warnings"])

    def test_secret_fields(self):
        fake = "Zed" + "8341" + "!Test"
        for s in ["password="+fake, 'password="two words '+fake+'"',
                  "Authorization: Bearer "+fake, "APP_API_KEY="+fake,
                  '{"token":"'+fake+'"}', "my password is "+fake]:
            r = one(s + "\nMy 2027 savings goal is ₹500000.")
            r["title"] = "password="+fake
            c, a = clean(r)
            self.assertNotIn(fake, str((c, a)))
            self.assertIn("₹500000", str(c))
            self.assertTrue(a["redactions"])

    def test_unknown_encoded(self):
        c, a = clean(one("password%3D" + "FakeExample4321!" + " longer text"*60))
        self.assertNotIn("FakeExample", str((c, a)))
        self.assertEqual(c["status"], "quarantined")

    def test_escaped_secret_and_title(self):
        s = json.dumps({"payload": json.dumps({"password": "synthetic-value-234"})})
        c, a = clean(one(s))
        self.assertNotIn("synthetic-value-234", str((c, a)))
        self.assertEqual(c["status"], "quarantined")

    def test_split_secret(self):
        r = claude({"chat_messages": [
            {"sender": "human", "text": "My password is"},
            {"sender": "assistant", "text": "Do not send secrets."},
            {"sender": "human", "text": "Synthetic-1234!"}]}, {})
        self.assertNotIn("Synthetic-1234!", str(clean(r)))

    def test_no_cross_line_redaction(self):
        r = one("if value != API_KEY:\n    raise RuntimeError('bad')\nI stopped here.")
        out, audit = clean(r)
        self.assertIn("I stopped here.", str(out))
        self.assertNotIn("RuntimeError", str(out))

    def test_restart_dry_run_and_immutability(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d)/"native.json"
            out = Path(d)/"out"
            src.write_text('[null,{"uuid":"demo","chat_messages":[]}]')
            before = src.read_bytes()
            self.assertEqual(run(out, provider="claude", source=src, dry=True), 2)
            self.assertFalse(out.exists())
            run(out, provider="claude", source=src)
            self.assertRaises(FileExistsError, run, out, provider="claude", source=src)
            self.assertEqual(before, src.read_bytes())
            self.assertTrue((out/"complete.json").exists())

    def test_bold_markdown_key_label_preserved(self):
        r = one("1. **Generate your API Token:** In settings\n2. **Grok API key:** put it in env.")
        c, a = clean(r)
        self.assertIn("**Generate your API Token:**", c["messages"][0]["text"])
        self.assertIn("**Grok API key:**", c["messages"][0]["text"])
        self.assertEqual(a["redactions"], [])

    def test_all_empty_messages_status_is_empty(self):
        r = claude({"uuid": "empty_turns", "chat_messages": [
            {"sender": "human", "text": "", "content": [{"type": "text", "text": ""}]},
            {"sender": "assistant", "text": "", "content": [{"type": "text", "text": ""}]},
        ]}, {})
        c, _ = clean(r)
        self.assertEqual(c["warnings"], [])
        self.assertEqual(c["status"], "empty")

    def test_empty_audio_transcription_part_no_warning(self):
        r = chatgpt({"id": "audio_empty", "mapping": {
            "n": {"parent": None, "message": {
                "author": {"role": "user"},
                "content": {"content_type": "multimodal_text", "parts": [
                    {"content_type": "audio_transcription", "decoding_id": "x", "direction": "in", "text": ""},
                    "Hello",
                ]},
            }},
        }}, {})
        self.assertEqual(r["warnings"], [])
        self.assertEqual(r["messages"][0]["text"], "Hello")

    def test_batch_checkpoint_resume_and_retry(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            src1 = Path(d) / "part1.json"
            src2 = Path(d) / "part2.json"
            out = Path(d) / "out"
            src1.write_text(json.dumps([
                {"uuid": "c0", "chat_messages": [{"sender": "human", "text": "Hello 0"}]},
                {"uuid": "c1", "chat_messages": [{"sender": "human", "text": "Hello 1"}]},
                {"uuid": "c2", "chat_messages": [{"sender": "human", "text": "Hello 2"}]},
            ]))
            src2.write_text(json.dumps([
                {"uuid": "c3", "chat_messages": [{"sender": "human", "text": "Hello 3"}]},
            ]))

            real_clean = clean
            call_count = {"n": 0}
            def flaky_clean(row):
                call_count["n"] += 1
                if row.get("conversation_id") == "c1":
                    raise ValueError("transient_error")
                return real_clean(row)

            # First run: c1 fails after max_retries=1, other records complete in batches of 2
            with mock.patch("ingestion.layer1.runner.clean", side_effect=flaky_clean):
                with self.assertRaises(RuntimeError):
                    run(out, provider="claude", source=[src1, src2], batch_size=2, max_retries=1)

            self.assertFalse((out / "complete.json").exists())
            ckpt = json.loads((out / "checkpoint.json").read_bytes())
            self.assertEqual(ckpt["providers"]["claude"]["completed"], [0, 2, 3])
            self.assertIn("1", ckpt["providers"]["claude"]["failed"])
            self.assertEqual(ckpt["providers"]["claude"]["failed"]["1"]["attempts"], 2)

            # Second run with --resume: only c1 is retried; c0, c2, c3 are skipped
            seen_ids = []
            def track_clean(row):
                seen_ids.append(row.get("conversation_id"))
                return real_clean(row)

            with mock.patch("ingestion.layer1.runner.clean", side_effect=track_clean):
                total = run(out, provider="claude", source=[src1, src2], batch_size=2, resume=True, max_retries=1)

            self.assertEqual(total, 4)
            self.assertEqual(seen_ids, ["c1"])
            self.assertTrue((out / "complete.json").exists())
            self.assertEqual(json.loads((out / "complete.json").read_bytes()), {"records": 4})

            # Refuses resume if source file changes
            src2.write_text(json.dumps([{"uuid": "c3_changed", "chat_messages": []}]))
            self.assertRaises(ValueError, run, out, provider="claude", source=[src1, src2], resume=True)
