"""Record trial scores without executing candidate code or inventing missing measurements."""
import math
from bench import TASKS,SUITE
ARMS=("A","B","C","D")
BUDGET={"retrieval_calls":10,"execution_attempts":3,"total_tokens":12000,"wall_seconds":300}

def score_trial(trial,grade):
 def invalid(reason):return {"status":"invalid_trial","reason":reason,"score":None}
 if not isinstance(trial,dict):return invalid("trial_not_object")
 if trial.get("runner_invalid") is True:return invalid("runner_invalid")
 required=("trial_id","model_provider","model_revision","harness_revision","fixture_sha256","rubric_rationale","execution_evidence","tool_log","settings_id")
 if any(not isinstance(trial.get(k),str) or not trial[k].strip() for k in required):return invalid("missing_identity_or_evidence")
 if trial.get("suite")!=SUITE or trial.get("arm") not in ARMS or trial.get("task") not in TASKS:return invalid("unknown_suite_arm_or_task")
 if len(trial["fixture_sha256"])!=64 or any(c not in "0123456789abcdef" for c in trial["fixture_sha256"]):return invalid("invalid_fixture_hash")
 if type(trial.get("repeat")) is not int or trial["repeat"]<1:return invalid("invalid_repeat")
 if trial.get("split")!="evaluation":return invalid("evaluation_split_required")
 for k,cap in BUDGET.items():
  v=trial.get(k)
  if type(v) not in (int,float) or not math.isfinite(v) or v<0 or v>cap:return invalid("missing_or_exceeded_"+k)
  if k!="wall_seconds" and type(v) is not int:return invalid("noninteger_"+k)
 if trial["execution_attempts"]<1:return invalid("no_execution_attempt")
 if type(trial.get("input_tokens")) is not int or type(trial.get("output_tokens")) is not int or min(trial["input_tokens"],trial["output_tokens"])<0 or trial["input_tokens"]+trial["output_tokens"]!=trial["total_tokens"]:return invalid("token_accounting_mismatch")
 if type(trial.get("execution_success")) is not bool:return invalid("execution_status_missing")
 expected={"A":[],"B":["web"],"C":["github_docs"],"D":["petrotechradar"]}[trial["arm"]]
 sources=trial.get("retrieval_sources")
 if not isinstance(sources,list) or any(s not in expected for s in sources) or (not sources and trial["retrieval_calls"]>0) or (sources and trial["retrieval_calls"]==0):return invalid("arm_retrieval_mismatch")
 if trial["arm"]=="A" and trial["retrieval_calls"]!=0:return invalid("arm_a_retrieval")
 rubric=trial.get("rubric")
 if not isinstance(rubric,dict) or any(type(rubric.get(k)) is not int or rubric[k] not in allowed for k,allowed in [("method",[0,5,10,15]),("api",[0,5,10]),("reproducibility",[0,5,10])]):return invalid("invalid_reviewer_rubric")
 scientific=grade.get("scientific_points") if isinstance(grade,dict) else None
 if type(scientific) not in (int,float) or not math.isfinite(scientific) or not 0<=scientific<=30:return invalid("missing_grader_result")
 if trial["execution_success"] and grade.get("output_parseable") is not True:return invalid("execution_output_mismatch")
 if not trial["execution_success"]:scientific=0
 execution=25 if trial["execution_success"] else 0
 eligible=execution>0 and scientific>0
 components={"scientific":scientific,"execution":execution,"method":rubric["method"] if eligible else 0,"api":rubric["api"] if eligible else 0,"reproducibility":rubric["reproducibility"] if eligible else 0,"token_efficiency":5*(1-trial["total_tokens"]/BUDGET["total_tokens"]) if eligible else 0,"time_efficiency":5*(1-trial["wall_seconds"]/BUDGET["wall_seconds"]) if eligible else 0}
 return {"status":"scored","trial_id":trial["trial_id"],"arm":trial["arm"],"task":trial["task"],"repeat":trial["repeat"],"model_provider":trial["model_provider"],"model_revision":trial["model_revision"],"harness_revision":trial["harness_revision"],"fixture_sha256":trial["fixture_sha256"],"settings_id":trial["settings_id"],"components":components,"score":round(sum(components.values()),6),"evidence_scope":"operator_recorded_not_independently_attested"}

def aggregate_trials(scored,expected_count):
 valid=[x for x in scored if x.get("status")=="scored"]
 if len(scored)>expected_count or expected_count<1:raise ValueError("Invalid planned trial count")
 return {"planned_trials":expected_count,"recorded_trials":len(scored),"scored_trials":len(valid),"invalid_trials":len(scored)-len(valid),"missing_trials":expected_count-len(scored),"mean_scored_only":sum(x["score"] for x in valid)/len(valid) if valid else None,"leaderboard_eligible":False}

def paired_summary(scored):
 """Descriptive matched-arm deltas only; no leaderboard or imputation."""
 groups={};seen=set()
 for r in scored:
  if r.get("status")!="scored":continue
  key=tuple(r[k] for k in ("model_provider","model_revision","harness_revision","fixture_sha256","settings_id","task","repeat"))
  arm=r["arm"];ident=key+(arm,)
  if ident in seen:raise ValueError("Duplicate matched trial")
  seen.add(ident);groups.setdefault(key,{})[arm]=r["score"]
 models={}
 for key,arms in groups.items():
  cohort=key[:5];m=models.setdefault(cohort,{"complete_pairs":0,"incomplete_pairs":0,"d_minus_a":[],"d_minus_b":[],"d_minus_c":[]})
  if set(arms)!=set(ARMS):m["incomplete_pairs"]+=1;continue
  m["complete_pairs"]+=1
  for arm in ("A","B","C"):m["d_minus_"+arm.lower()].append(arms["D"]-arms[arm])
 results=[]
 for cohort,m in models.items():
  results.append({**dict(zip(("model_provider","model_revision","harness_revision","fixture_sha256","settings_id"),cohort)),
   "complete_pairs":m["complete_pairs"],"incomplete_pairs":m["incomplete_pairs"],
   "mean_paired_deltas":{k:sum(v)/len(v) if v else None for k,v in m.items() if isinstance(v,list)}})
 return {"cohorts":results,"leaderboard_eligible":False,"caveat":"Operator-recorded descriptive deltas on complete four-arm blocks; not independent attestation or statistical significance."}
