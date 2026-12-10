import json
import tempfile
import unittest
from pathlib import Path
from bench import TASKS,SUITE,generate,baseline,grade,grade_task,sha,read
from scoring import score_trial,aggregate_trials,paired_summary

def trial():
 return {"suite":SUITE,"trial_id":"example","model_provider":"example","model_revision":"example-revision","harness_revision":"h1","fixture_sha256":"a"*64,"settings_id":"fixed","rubric_rationale":"reviewed","execution_evidence":"local log","tool_log":"local log","arm":"D","task":"volumetrics","repeat":1,"split":"evaluation","retrieval_sources":["petrotechradar"],"retrieval_calls":2,"execution_attempts":1,"input_tokens":1000,"output_tokens":1000,"total_tokens":2000,"wall_seconds":60,"execution_success":True,"rubric":{"method":15,"api":10,"reproducibility":10}}
class BenchmarkTests(unittest.TestCase):
 def test_both_splits_and_baseline(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp); hashes=[]
   for split in ("development","evaluation"):
    fixtures=root/split;outputs=root/(split+"-results")
    generate(split,fixtures);baseline(fixtures,outputs)
    result=grade(fixtures,outputs)
    self.assertEqual(set(result),set(TASKS))
    self.assertTrue(all(r["passed"] and r["scientific_points"]==30 for r in result.values()),result)
    hashes.append(sha(fixtures/"manifest.json"))
    data=read(fixtures/"inputs/facies/input.json")
    self.assertFalse({r["well_id"] for r in data["train"]}&{r["well_id"] for r in data["test"]})
    self.assertTrue(all("facies" not in r for r in data["test"]))
    data=read(fixtures/"inputs/permeability/input.json")
    self.assertFalse({r["well_id"] for r in data["train"]}&{r["well_id"] for r in data["test"]})
    self.assertTrue(all("permeability_md" not in r for r in data["test"]))
   self.assertNotEqual(*hashes)
   (fixtures/"inputs/archie/input.json").write_text("{}")
   with self.assertRaises(ValueError):grade(fixtures,outputs)
 def test_bad_outputs(self):
  for actual in [{"saturation":[True,.5,.7]},{"saturation":["0.3",.5,.7]},{"saturation":[None,.5,.7]},{"saturation":[.3,.5]}]:
   self.assertFalse(grade_task("archie",actual,{"saturation":[.3,.5,.7]})["passed"])
  self.assertFalse(grade_task("permeability",{"permeability_md":[-1,2]},{"permeability_md":[1,2]})["passed"])
  self.assertTrue(grade_task("las",{"gr_api":[None,1.]},{"gr_api":[None,1.]})["passed"])
 def test_score(self):
  g={"scientific_points":30,"output_parseable":True}
  r=score_trial(trial(),g);self.assertEqual(r["status"],"scored");self.assertAlmostEqual(r["score"],98.166667,places=5)
  for changes in [{"arm":"A"},{"total_tokens":13000},{"input_tokens":999},{"wall_seconds":301},{"rubric":{}},{"fixture_sha256":"bad"},{"split":"development"}]:
   self.assertEqual(score_trial({**trial(),**changes},g)["status"],"invalid_trial")
  self.assertEqual(score_trial(trial(),{"scientific_points":0,"output_parseable":False})["status"],"invalid_trial")
  failed=score_trial({**trial(),"execution_success":False},g)
  self.assertEqual(failed["score"],0)
  self.assertEqual(aggregate_trials([r,failed],12)["missing_trials"],10)
 def test_matched_arm_comparison(self):
  records=[]
  for arm,score in zip("ABCD",[70,75,80,90]):
   r=score_trial(trial(),{"scientific_points":30,"output_parseable":True})
   records.append({**r,"arm":arm,"score":score})
  result=paired_summary(records)["cohorts"][0]
  self.assertEqual(result["mean_paired_deltas"],{"d_minus_a":20,"d_minus_b":15,"d_minus_c":10})
  self.assertEqual(paired_summary(records[:3])["cohorts"][0]["complete_pairs"],0)
  with self.assertRaises(ValueError):paired_summary(records+records)
if __name__=="__main__":unittest.main()
