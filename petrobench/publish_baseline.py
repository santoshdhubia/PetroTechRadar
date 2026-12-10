"""Publish only a trusted reference baseline, never invented model trial results."""
import argparse
import hashlib
import os
import platform
import re
import subprocess
from datetime import datetime,timezone
from pathlib import Path
import tempfile
from bench import SUITE,TASKS,generate,baseline,grade,dump,sha,ROOT
from scoring import BUDGET,ARMS

def main():
 p=argparse.ArgumentParser();p.add_argument("--report",type=Path,required=True);a=p.parse_args()
 run=os.environ.get("GITHUB_RUN_ID","")
 if os.environ.get("GITHUB_ACTIONS")!="true" or os.environ.get("GITHUB_REPOSITORY")!="santoshdhubia/PetroTechRadar" or not run.isdigit():raise RuntimeError("Publication requires repository CI")
 rev=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
 if not re.fullmatch("[0-9a-f]{40}",rev):raise RuntimeError("Invalid source revision")
 if subprocess.check_output(["git","status","--porcelain","--","petrobench","solutions/requirements.txt"],cwd=ROOT,text=True).strip():raise RuntimeError("Dirty benchmark source")
 reports={}
 with tempfile.TemporaryDirectory() as tmp:
  root=Path(tmp)
  for split in ("development","evaluation"):
   fixtures=root/split;out=root/(split+"-outputs")
   generate(split,fixtures);baseline(fixtures,out);results=grade(fixtures,out)
   if not all(r["passed"] for r in results.values()):raise RuntimeError("Baseline acceptance failed: "+str(results))
   reports[split]={"fixture_sha256":sha(fixtures/"manifest.json"),"passed_tasks":sum(r["passed"] for r in results.values()),"tasks":results}
   print(split,reports[split]["passed_tasks"],"/",len(TASKS),flush=True)
 dump(a.report,{"schema_version":1,"suite":SUITE,"repository":"santoshdhubia/PetroTechRadar","source_revision":rev,"ci_run_id":run,"generated_at":datetime.now(timezone.utc).isoformat(),"python":platform.python_version(),"task_count":len(TASKS),"tasks":TASKS,"arms":list(ARMS),"budgets":BUDGET,"reference_baseline":reports,"model_trials_completed":0,"model_results":[],"leaderboard_status":"not_run","evidence_scope":"reference_baseline_only"})
if __name__=="__main__":main()
