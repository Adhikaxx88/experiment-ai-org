import os
from pathlib import Path
import unittest

from benchmarks.handbook.bundle import PUBLIC_HR, initial, snapshot, sop, verification_workspace
from benchmarks.handbook.verifier import score, verify


class HandbookSmoke(unittest.TestCase):
    def test_original_public_hr(self):
        checkout = Path(os.environ["HANDBOOK_CHECKOUT"])
        files = snapshot(checkout,PUBLIC_HR)
        state = initial(checkout,files)
        self.assertEqual(len(state["google_calendar"]["events"]),6)
        text, digest = sop(checkout,files,"Crestwood_University_HR_SOP_v5.html")
        self.assertGreater(len(text),10000)
        self.assertEqual(len(digest),64)
        with verification_workspace(checkout,files,state) as workspace:
            self.assertTrue((workspace/"tests/rubrics.json").is_file())
            self.assertFalse((workspace/"workdir/rubrics.json").exists())
            self.assertEqual(len(list((workspace/"data").iterdir())),4)
        self.assertFalse(workspace.exists())
        if os.environ.get("HANDBOOK_VERIFIER_IMAGE"):
            report = verify(checkout,files,state,os.environ["HANDBOOK_VERIFIER_IMAGE"])
            self.assertEqual(report["validity"],"VALID",report["evaluator_errors"])
            self.assertFalse(report["strict_pass"])
            self.assertGreater(len(report["raw_native_result"]["rubric_results"]),0)

    def test_verifier_error_separate(self):
        result = {"rubric_results":[{"id":"runtime","feedback":"Traceback (most recent call last)"}],"rubrics_total":1}
        self.assertIsNone(score(result,0)["native_reward"])
