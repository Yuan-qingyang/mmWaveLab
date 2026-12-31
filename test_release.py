import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import contextlib
import io
import numpy as np
from mmwavelab.batch import main
from mmwavelab.imports import Profile
from mmwavelab.workflows import load_workflow, save_workflow, parse


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.out = self.root / "out"

    def test_legacy(self):
        state = load_workflow(Path(__file__).parent / "examples/phase_difference.json")
        state.pop("positions")
        file = self.root / "template.json"
        save_workflow(file, {"state": state, "name": "example"})
        self.assertEqual(parse(load_workflow(file), 20)[1], state["pins"])
        old = file.read_bytes()
        with self.assertRaises(ValueError):
            save_workflow(file, {"bad": float("nan")})
        self.assertEqual(old, file.read_bytes())
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["--demo", "--workflow", str(file), "--out", str(self.out)]), 0)
        text = (self.out / "0001.md").read_text(encoding="utf8")
        self.assertIn("12/12", text)
        self.assertNotIn(str(self.root), text)
        with self.assertRaises(FileExistsError):
            main(["--demo", "--out", str(self.out)])

    def test_batch_failure_isolated(self):
        file = self.root / "private.npy"
        np.save(file, np.sin(np.arange(600) * 0.1))
        profile = self.root / "profile.json"
        Profile().save(profile)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(
                main(["missing.npy", str(file), "--profile", str(profile), "--out", str(self.out)]), 1
            )
        text = (self.out / "0002.csv").read_text(encoding="utf-8-sig")
        self.assertNotIn("private", text)
        self.assertNotIn("demo", text)
        self.assertIn("none", text)
