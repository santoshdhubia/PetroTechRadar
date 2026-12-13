"""Read-only live MCP smoke test. No model provider calls or deployment."""
import json
import os
from pathlib import Path
from adapters import request,MCPAdapter
BASE="https://petrotechradar-mcp.petrotechradar.workers.dev"
checks=[]
def call(client,name,args):
 r=client.rpc("tools/call",{"name":name,"arguments":args},20)
 if r.get("isError"):raise ValueError("MCP tool error")
 return json.loads(next(c["text"] for c in r["content"] if c.get("type")=="text"))
def check(name,fn):
 try:
  result=fn();checks.append({"test":name,**result})
 except Exception as e:checks.append({"test":name,"status":"error","error":str(e)[:250]})
def main():
 health={}
 try:
  health,_=request(BASE+"/health",timeout=15)
  print("HEALTH",json.dumps(health),flush=True)
  client=MCPAdapter({"url":BASE+"/mcp"})
  init=client.rpc("initialize",{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"PetroBenchSmoke","version":"0.9.1"}},20)
  client.headers["MCP-Protocol-Version"]=init["protocolVersion"]
  client.rpc("notifications/initialized",{},20,True)
  tools=client.rpc("tools/list",{},20)
  names={x["name"] for x in tools["tools"]}
  print("TOOLS",json.dumps(sorted(names)),flush=True)
  def run(name,args,extract):
   if name not in names:return {"status":"unavailable"}
   return extract(call(client,name,args))
  q="predict permeability from wireline logs calibrated to core plug measurements, petrophysics regression"
  def rank():
   a=call(client,"recommend_repositories",{"task":q,"limit":5})
   b=call(client,"recommend_workflow_v2",{"task":q})
   direct=[(x.get("repository"),x.get("recommendation_score")) for x in a.get("repositories",[])]
   workflow=[(x.get("repository"),x.get("recommendation_score")) for x in b.get("reusable_solutions",[])]
   k=min(len(direct),len(workflow))
   return {"status":"pass" if k and direct[:k]==workflow[:k] else "fail","direct":direct,"workflow":workflow,"compared":k}
  check("ranking_consistency",rank)
  def facies():
   a="well-log facies classification from GR, ILD_log10, DeltaPHI, PHIND, PE, NM_M, RELPOS features, 9 classes, multi-well, leakage-safe well-based CV"
   b=a+", missing PE, model comparison, confusion matrix and per-well predicted-vs-actual visualization"
   results=[]
   for query in [a,b]:
    r=call(client,"recommend_repositories",{"task":query,"limit":5})
    results.append([x.get("repository") for x in r.get("repositories",[])])
   return {"status":"observed","raw":results[0],"descriptive":results[1],"top_overlap":bool(results[0] and results[1] and results[0][0]==results[1][0])}
  check("facies_paraphrase",facies)
  check("task_lookup",lambda:run("get_task_knowledge",{"task_id":"facies_classification"},lambda r:{"status":r.get("status"),"task":r.get("task",{}).get("id")}))
  check("reference_lookup",lambda:run("list_validated_workflows",{"task_id":"facies_classification"},lambda r:{"status":r.get("status"),"ids":[x.get("id") for x in r.get("workflows",[])]}))
  check("api_coverage",lambda:run("get_api_index_coverage",{},lambda r:{"status":"observed","indexed":r.get("indexed_repository_count"),"pinned":r.get("pinned_repository_count")}))
  check("benchmark_lookup",lambda:run("get_benchmark_results",{},lambda r:{"status":r.get("status"),"model_trials":(r.get("report") or {}).get("model_trials_completed")}))
 except Exception as e:
  checks.append({"test":"live_connection","status":"error","error":str(e)[:250]})
 report={"health":health,"checks":checks,"scope":"read_only_live_mcp_smoke_no_model_trials"}
 print("SMOKE",json.dumps(report),flush=True)
 Path(os.environ.get("RUNNER_TEMP","."),"live_mcp_smoke.json").write_text(json.dumps(report,indent=2))
if __name__=="__main__":main()
