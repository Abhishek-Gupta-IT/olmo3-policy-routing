"""Exercise the DGX launcher offline. No model or Ollama connection is used."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import unittest
import dgx
import experiment as exp
import pilot

class Replication(unittest.TestCase):
    def setUp(self):
        self.order = dgx.validate()
        self.n = 0
        self.version = dgx.TARGET
        self.digest = "offline-test-only"
        self.halt_at = -1
        self.change = False
        self.gpu = 100
        self.prompts = {v:k for k,v in exp.prompts().items()}
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.start_patch(dgx, "ROOT", self.root)
        self.start_patch(dgx, "machine", lambda label: {"node":label,"gpu":"simulation"})
        self.start_patch(exp, "api", self.fake)
        self.start_patch(exp, "device", exp.device)
        self.log = StringIO()
        out = redirect_stdout(self.log)
        out.__enter__()
        self.addCleanup(out.__exit__,None,None,None)

    def start_patch(self, module, name, value):
        obj = patch.object(module, name, value)
        obj.start()
        self.addCleanup(obj.stop)

    def fake(self, endpoint, payload=None):
        if endpoint == "version":
            return {"version": self.version}
        if endpoint in ("tags","ps"):
            return {"models":[{"name": exp.MODEL, "digest": self.digest, "size_vram": self.gpu,
                                "context_length":4096}]}
        self.assertEqual(endpoint,"chat")
        self.assertEqual(payload["options"],dict(temperature=0, seed=42,num_ctx=4096,num_predict=512))
        self.assertEqual(payload["format"],pilot.SCHEMA)
        self.assertEqual(len(payload["messages"]),1)
        question = payload["messages"][0]["content"]
        if question in self.prompts:
            arm, ident = self.prompts[question]
            self.assertEqual([arm,ident], self.order[self.n])
            if self.n == self.halt_at:
                raise RuntimeError("test interrupt")
            self.n += 1
            answer = pilot.reference(dgx.CASES[ident],arm)
            if self.change and (arm,ident) == ("history","c028"):
                answer["step"] = "late"
            if self.change and (arm,ident) == ("policy","c002"):
                answer["if_paper"] = "routine"
        else:
            self.assertEqual(question,pilot.prompts("A","2025-07-01",44,"unknown","history"))
            answer = pilot.reference(dgx.CASES["c028"],"policy")
        return {"message":{"content":json.dumps(dict(answer, explanation="Test fixture"))},
                "done":True, "done_reason":"stop"}

    def test_resume_report_and_compare(self):
        self.halt_at = 13
        with self.assertRaisesRegex(RuntimeError,"test interrupt"):
            dgx.execute("test1",self.order,None,False)
        self.assertEqual(len(list((self.root/"runs/test1/raw").glob("*.json"))),13)
        self.halt_at = -1
        first = dgx.execute("test1",self.order,None,False)
        self.assertEqual(self.n,216)
        dgx.execute("test1",self.order,None,False)
        self.assertEqual(self.n,216)
        self.assertTrue((self.root/"runs/test1/comparison.html").is_file())
        _,data = dgx.load_archive(first,self.order)
        for counts in dgx.evaluate(data)[0].values():
            self.assertEqual(counts,[72,72,0,36,6,6,0,0])
        self.n = 0
        self.change = True
        second = dgx.execute("test2",self.order,first,False)
        _,data = dgx.load_archive(second,self.order)
        scores,_ = dgx.evaluate(data)
        self.assertEqual(scores["history"],[71,71,1,36,5,6,0,0])
        self.assertEqual(scores["policy"],[71,72,0,36,6,6,1,0])
        f = self.root/"changes.csv"
        dgx.summarize([first,second],self.order,f)
        lines = f.read_text().splitlines()
        self.assertEqual(len(lines),3)
        self.assertIn("c002",lines[1])
        self.assertIn("c028",lines[2])
        data["policy","c001"]["response"]["done_reason"] = "length"
        self.assertEqual(dgx.evaluate(data)[0]["policy"],[70,71,0,36,6,6,1,1])
        self.digest = "different"
        with self.assertRaisesRegex(ValueError,"digest differs"):
            dgx.execute("test3",self.order,first,False)

    def test_preflight_guards(self):
        self.version = "other"
        with self.assertRaisesRegex(ValueError,"expected"):
            dgx.execute("wrong-version",self.order,None,False)
        self.version = dgx.TARGET
        self.gpu = 0
        with self.assertRaisesRegex(ValueError,"GPU memory"):
            dgx.execute("no-gpu",self.order,None,False)
        self.assertEqual(self.n,0)

if __name__ == "__main__":
    unittest.main(verbosity=2)
