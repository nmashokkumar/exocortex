"""Unit tests for Kaggle Layer 2 relevance classification & checkpointing."""
import json
import tempfile
import unittest
from pathlib import Path
import zipfile

from ingestion.layer2.kaggle_layer2 import (
    chunk_messages,
    classify_record,
    merge_section_decisions,
    run_layer2,
)


class Layer2KaggleTests(unittest.TestCase):
    def test_merge_section_decisions_conservative(self):
        self.assertEqual(merge_section_decisions(["SKIP", "RESTRICTED", "KEEP"]), "RESTRICTED")
        self.assertEqual(merge_section_decisions(["SKIP", "KEEP", "REVIEW"]), "KEEP")
        self.assertEqual(merge_section_decisions(["SKIP", "REVIEW"]), "REVIEW")
        self.assertEqual(merge_section_decisions(["SKIP", "SKIP"]), "SKIP")

    def test_chunk_messages_overlap(self):
        msgs = [
            {"message_id": f"m{i}", "role": "user", "text": "word " * 120}
            for i in range(6)
        ]
        sections = chunk_messages(msgs, max_section_tokens=300)
        self.assertGreater(len(sections), 1)
        # 1-message overlap between consecutive sections
        self.assertEqual(sections[0][-1]["message_id"], sections[1][0]["message_id"])

    def test_quarantined_and_empty_skipped_without_llm(self):
        called = {"n": 0}
        def fake_llm(ep, md, pl, ctx):
            called["n"] += 1
            return {"decision": "KEEP"}, 0.1

        for status in ("quarantined", "empty"):
            res = classify_record(
                {"provider": "chatgpt", "conversation_id": "x", "status": status, "messages": []},
                source_path="outputs/chatgpt/chatgpt/000097.json",
                llm_fn=fake_llm,
            )
            self.assertEqual(res["decision"], "SKIP")
        self.assertEqual(called["n"], 0)

    def test_invalid_llm_response_falls_back_to_review(self):
        def bad_llm(ep, md, pl, ctx):
            raise ValueError("bad json")

        res = classify_record(
            {
                "provider": "claude",
                "conversation_id": "c1",
                "status": "kept",
                "messages": [{"message_id": "m0", "role": "user", "text": "My laptop has 8GB RAM"}],
            },
            source_path="outputs/claude/claude/000000.json",
            max_retries=1,
            llm_fn=bad_llm,
        )
        self.assertEqual(res["decision"], "REVIEW")
        self.assertFalse(res["schema_valid"])

    def test_zip_input_checkpoint_and_resume(self):
        with tempfile.TemporaryDirectory() as d:
            zp = Path(d) / "layer1.zip"
            out = Path(d) / "out"
            with zipfile.ZipFile(zp, "w") as zf:
                for i in range(4):
                    rec = {
                        "provider": "claude",
                        "conversation_id": f"c{i}",
                        "title": f"Chat {i}",
                        "status": "kept",
                        "messages": [{"message_id": f"m{i}", "role": "user", "text": f"My goal {i}"}],
                    }
                    zf.writestr(f"outputs/claude/claude/{i:06d}.json", json.dumps(rec))
                    zf.writestr(f"outputs/claude/claude/{i:06d}.audit.json", json.dumps({"status": "kept"}))
                zf.writestr("outputs/claude/complete.json", json.dumps({"records": 4}))

            calls = []
            def fake_llm(ep, md, pl, ctx):
                calls.append(pl["conversation_id"])
                dec = "KEEP" if pl["conversation_id"] != "c3" else "SKIP"
                return {
                    "decision": dec,
                    "relevance_category": "project" if dec == "KEEP" else "generic_qa",
                    "relevant_message_ids": [pl["messages"][0]["message_id"]] if dec == "KEEP" else [],
                    "rationale": "test",
                    "flags": [],
                }, 0.05

            s1 = run_layer2(zp, out, limit=2, checkpoint_every=1, resume=False, llm_fn=fake_llm)
            self.assertEqual(s1["total_classified"], 2)
            self.assertEqual(calls, ["c0", "c1"])

            s2 = run_layer2(zp, out, limit=0, checkpoint_every=2, resume=True, llm_fn=fake_llm)
            self.assertEqual(s2["total_classified"], 4)
            self.assertEqual(calls, ["c0", "c1", "c2", "c3"])
            self.assertEqual(s2["decisions"], {"KEEP": 3, "SKIP": 1})
            self.assertTrue((out / "keep.json").is_file())
            self.assertTrue((out / "skip.json").is_file())
            self.assertTrue((out / "layer2_summary.json").is_file())


if __name__ == "__main__":
    unittest.main()
