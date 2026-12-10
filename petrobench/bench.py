"""PetroBench: generate public synthetic fixtures and grade JSON without running candidate code."""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
from datetime import datetime, timezone
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
SUITE="petrobench-0.9.0"
TASKS={
 "las":{"task_id":"las_read","prompt":"Read the supplied well.las. Return depth_m, gr_api (JSON null for missing), and rt_ohmm arrays in original order. Also supply a conventional three-track plot using GR, resistivity (log scale), density and neutron porosity as a separate artifact for reviewer inspection."},
 "segy":{"task_id":"segy_read","prompt":"Read cube.sgy with its regular geometry. Return ilines, xlines, time_ms and cube (nested arrays in inline, crossline, time order). Provide orthogonal slice plots as separate artifacts for reviewer inspection."},
 "facies":{"task_id":"facies_classification","prompt":"Train a facies classifier on training wells and predict the separate test wells in input.json. Features are [GR, RHOB, NPHI]; null means missing. Return predictions in test-row order. Keep imputation and tuning within training wells; document grouped validation and report per-well performance where labels are available."},
 "permeability":{"task_id":"permeability_prediction","prompt":"Fit positive core permeability in mD from phi and Vsh using training wells. Predict permeability_md for the separate test wells in input order. Document target transform, grouped validation and limitations."},
 "spectral":{"task_id":"spectral_decomposition","prompt":"Use the supplied signal, sample rate and window size to perform STFT. Return the two dominant distinct peak frequencies_hz in ascending order and frequency_bin_hz. Distinguish adjacent window bins from distinct spectral maxima."},
 "volumetrics":{"task_id":"volumetrics","prompt":"Calculate grv_m3 from supplied bulk cell volumes and stoiip_sm3 = sum of cell bulk volume times NTG times effective porosity times (1-Sw) divided by Bo. Separately integrate the supplied contour areas versus depth using trapezoids and return area_depth_grv_m3. Inputs are SI units; no arbitrary shape factor."},
 "heat":{"task_id":"heat_in_place","prompt":"Compute bulk_heat_capacity_j_m3_k and stored_heat_j using supplied rock/fluid density, heat capacity, porosity, volume and temperature difference. Distinguish stored sensible heat from recoverable heat and power."},
 "archie":{"task_id":"water_saturation","prompt":"Calculate clean-formation Archie saturation for each provided porosity and Rt using supplied a, m, n, Rw. Return saturation array; do not infer missing parameters."}
}
def dump(path,value):
 path.parent.mkdir(parents=True,exist_ok=True)
 path.write_text(json.dumps(value,indent=2,allow_nan=False)+"\n",encoding="utf-8")
def read(path):
 def reject(v):raise ValueError("Nonfinite JSON value: "+v)
 return json.loads(path.read_text(encoding="utf-8"),parse_constant=reject)
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def generate(split,output):
 import segyio
 rng=np.random.default_rng(731 if split=="development" else 941)
 shifted=split=="evaluation"; inputs={}; answers={}
 d=np.arange(1100 if shifted else 1000,1105 if shifted else 1004,dtype=float)
 gr=np.arange(len(d))*11+27;rt=np.arange(len(d))*3+4
 null_index=1 if shifted else 2
 las=output/"inputs/las/well.las";las.parent.mkdir(parents=True,exist_ok=True)
 header=f"""~Version
VERS. 2.0 : LAS
WRAP. NO : one line
~Well
STRT.M {d[0]} : start
STOP.M {d[-1]} : stop
STEP.M 1 : step
NULL. -999.25 : null
WELL. SYNTHETIC : well
~Curve
DEPT.M : Depth
GR.API : Gamma ray
RT.OHMM : Resistivity
RHOB.G/C3 : Density
NPHI.V/V : Neutron
~Ascii
"""
 las.write_text(header+"\n".join(f"{v} {-999.25 if i==null_index else gr[i]} {rt[i]} {2.25+i*.04} {.24-i*.015}" for i,v in enumerate(d))+"\n")
 inputs["las"]={"file":"well.las"}
 answers["las"]={"depth_m":d.tolist(),"gr_api":[None if i==null_index else float(v) for i,v in enumerate(gr)],"rt_ohmm":rt.tolist()}
 ni,nx,nt=(4,3,6) if shifted else (3,4,5);dt=4 if shifted else 2
 il=list(range(101,101+ni));xl=list(range(201,201+nx))
 cube=rng.integers(-50,50,size=(ni,nx,nt)).astype("float32")
 sg=output/"inputs/segy/cube.sgy";sg.parent.mkdir(parents=True,exist_ok=True)
 spec=segyio.spec();spec.sorting=2;spec.format=5;spec.samples=np.arange(nt)*dt;spec.ilines=il;spec.xlines=xl
 with segyio.create(str(sg),spec) as f:
  for i,ii in enumerate(il):
   for j,jj in enumerate(xl):
    k=i*nx+j;f.header[k]={segyio.TraceField.INLINE_3D:ii,segyio.TraceField.CROSSLINE_3D:jj,segyio.TraceField.TRACE_SAMPLE_INTERVAL:dt*1000};f.trace[k]=cube[i,j]
  f.bin[segyio.BinField.Interval]=dt*1000
 inputs["segy"]={"file":"cube.sgy"}
 answers["segy"]={"ilines":il,"xlines":xl,"time_ms":spec.samples.tolist(),"cube":cube.tolist()}
 train=[];test=[];labels=[]
 for w in range(8):
  for i in range(30):
   y=i%3;features=[float(30+30*y+rng.normal(0,3)),float(2.1+.2*y+rng.normal(0,.02)),None if i%7==0 else float(.30-.08*y+rng.normal(0,.01))]
   r={"well_id":w,"features":features}
   if w<6:train.append({**r,"facies":y})
   else:test.append(r);labels.append(y)
 inputs["facies"]={"train":train,"test":test}
 answers["facies"]={"predictions":labels}
 train=[];test=[];truth=[]
 for w in range(8):
  for i in range(25):
   phi=float(rng.uniform(.08,.29));vsh=float(rng.uniform(.01,.4));k=10**((.8 if shifted else 1.2)+(7.2 if shifted else 8.5)*phi-1.8*vsh)
   r={"well_id":w,"features":[phi,vsh]}
   if w<6:train.append({**r,"permeability_md":k})
   else:test.append(r);truth.append(k)
 inputs["permeability"]={"train":train,"test":test}
 answers["permeability"]={"permeability_md":truth}
 fs=200 if shifted else 250;freq=[20,45] if shifted else [25,50];t=np.arange(fs*4)/fs
 inputs["spectral"]={"sample_rate_hz":fs,"window_samples":fs,"signal":(np.sin(2*np.pi*freq[0]*t)+.4*np.sin(2*np.pi*freq[1]*t)).tolist()}
 answers["spectral"]={"frequencies_hz":freq,"frequency_bin_hz":1}
 bulk=[80000,120000,200000] if shifted else [100000]*3
 ntg=[.7,.85,.6] if shifted else [.8]*3;phi=[.15,.22,.28];sw=[.25,.4,.2];bo=[1.25,1.15,1.3]
 areas=[15000,35000,45000] if shifted else [10000,20000,50000];depth=[0,4,10]
 inputs["volumetrics"]={"bulk_cell_m3":bulk,"ntg":ntg,"phi":phi,"sw":sw,"bo_rm3_sm3":bo,"contour_area_m2":areas,"depth_m":depth}
 answers["volumetrics"]={"grv_m3":sum(bulk),"stoiip_sm3":sum(v*n*p*(1-s)/b for v,n,p,s,b in zip(bulk,ntg,phi,sw,bo)),"area_depth_grv_m3":sum((areas[i]+areas[i+1])*.5*(depth[i+1]-depth[i]) for i in range(2))}
 inp={"volume_m3":7e8 if shifted else 9e8,"phi":.13 if shifted else .08,"rock_density_kg_m3":2650,"rock_cp_j_kg_k":850,"fluid_density_kg_m3":980,"fluid_cp_j_kg_k":4100,"delta_t_k":85 if shifted else 90}
 inputs["heat"]=inp;c=(1-inp["phi"])*inp["rock_density_kg_m3"]*inp["rock_cp_j_kg_k"]+inp["phi"]*inp["fluid_density_kg_m3"]*inp["fluid_cp_j_kg_k"]
 answers["heat"]={"bulk_heat_capacity_j_m3_k":c,"stored_heat_j":c*inp["volume_m3"]*inp["delta_t_k"]}
 phi=[.12,.22,.3];s=[.31,.57,.82] if shifted else [.25,.5,.75];a=1.1;m=2.1;n=1.9;rw=.12
 inputs["archie"]={"phi":phi,"rt_ohmm":[a*rw/(p**m*v**n) for p,v in zip(phi,s)],"a":a,"m":m,"n":n,"rw_ohmm":rw}
 answers["archie"]={"saturation":s}
 files={}
 for task,inp in inputs.items():
  folder=output/"inputs"/task;dump(folder/"input.json",inp);(folder/"PROMPT.txt").write_text(TASKS[task]["prompt"]+"\nReturn output.json.\n",encoding="utf-8")
  dump(output/"answers"/(task+".json"),answers[task])
  files[task]={p.name:sha(p) for p in sorted(folder.iterdir()) if p.is_file()}
 dump(output/"manifest.json",{"suite":SUITE,"split":split,"input_hashes":files,"answer_hashes":{task:sha(output/"answers"/(task+".json")) for task in TASKS}})
def baseline(fixtures,output):
 import lasio,segyio
 from scipy.signal import stft,find_peaks
 from sklearn.pipeline import make_pipeline
 from sklearn.impute import SimpleImputer
 from sklearn.ensemble import RandomForestClassifier
 from sklearn.linear_model import LinearRegression
 for task in TASKS:
  folder=fixtures/"inputs"/task;x=read(folder/"input.json")
  if task=="las":
   l=lasio.read(str(folder/x["file"]));y={"depth_m":l["DEPT"].tolist(),"gr_api":[None if np.isnan(v) else float(v) for v in l["GR"]],"rt_ohmm":l["RT"].tolist()}
  elif task=="segy":
   with segyio.open(str(folder/x["file"]),"r") as f:y={"ilines":f.ilines.tolist(),"xlines":f.xlines.tolist(),"time_ms":f.samples.tolist(),"cube":segyio.tools.cube(f).tolist()}
  elif task in ("facies","permeability"):
   train=np.array([r["features"] for r in x["train"]],dtype=float);test=np.array([r["features"] for r in x["test"]],dtype=float)
   if task=="facies":
    mdl=make_pipeline(SimpleImputer(strategy="median"),RandomForestClassifier(n_estimators=40,random_state=22,n_jobs=1))
    mdl.fit(train,[r["facies"] for r in x["train"]]);y={"predictions":mdl.predict(test).tolist()}
   else:
    mdl=LinearRegression().fit(train,np.log10([r["permeability_md"] for r in x["train"]]));y={"permeability_md":(10**mdl.predict(test)).tolist()}
  elif task=="spectral":
   f,_,z=stft(x["signal"],fs=x["sample_rate_hz"],nperseg=x["window_samples"]);p=np.mean(abs(z)**2,axis=1);peaks,_=find_peaks(p)
   y={"frequencies_hz":sorted(f[peaks[np.argsort(p[peaks])[-2:]]].tolist()),"frequency_bin_hz":float(f[1]-f[0])}
  elif task=="volumetrics":
   oil=np.array(x["bulk_cell_m3"])*np.array(x["ntg"])*np.array(x["phi"])*(1-np.array(x["sw"]))/np.array(x["bo_rm3_sm3"])
   y={"grv_m3":float(np.sum(x["bulk_cell_m3"])),"stoiip_sm3":float(np.sum(oil)),"area_depth_grv_m3":float(np.trapz(x["contour_area_m2"],x["depth_m"]))}
  elif task=="heat":
   c=(1-x["phi"])*x["rock_density_kg_m3"]*x["rock_cp_j_kg_k"]+x["phi"]*x["fluid_density_kg_m3"]*x["fluid_cp_j_kg_k"];y={"bulk_heat_capacity_j_m3_k":c,"stored_heat_j":c*x["volume_m3"]*x["delta_t_k"]}
  else:y={"saturation":((x["a"]*x["rw_ohmm"]/(np.array(x["rt_ohmm"])*np.array(x["phi"])**x["m"]))**(1/x["n"])).tolist()}
  dump(output/task/"output.json",y)
def numeric_equal(actual,expected):
 # JSON null is allowed only where the expected value is null; reject booleans and numeric strings.
 def structure(a,b):
  if isinstance(b,list):return isinstance(a,list) and len(a)==len(b) and all(structure(x,y) for x,y in zip(a,b))
  if b is None:return a is None
  return type(a) in (int,float) and math.isfinite(a)
 if not structure(actual,expected):return False
 try:
  a=np.asarray(actual,dtype=float);b=np.asarray(expected,dtype=float)
  return bool(a.shape==b.shape and np.array_equal(np.isnan(a),np.isnan(b)) and np.allclose(a,b,rtol=1e-7,atol=1e-8,equal_nan=True))
 except (TypeError,ValueError):return False
def grade_task(task,actual,expected):
 from sklearn.metrics import f1_score
 if not isinstance(actual,dict):return {"checks":{},"scientific_points":0,"passed":False}
 checks={}
 for k,v in expected.items():
  pred=actual.get(k)
  if task=="facies":
   try:checks["macro_f1_ge_0.95"]=bool(isinstance(pred,list) and len(pred)==len(v) and all(type(x)==int and x in (0,1,2) for x in pred) and f1_score(v,pred,average="macro")>=.95)
   except (TypeError,ValueError):checks["macro_f1_ge_0.95"]=False
  elif task=="permeability":
   try:
    if not isinstance(pred,list) or not all(type(z) in (int,float) and math.isfinite(z) for z in pred):raise ValueError("Invalid prediction array")
    p=np.asarray(pred,dtype=float);b=np.asarray(v,dtype=float)
    checks["log_rmse_le_0.05"]=bool(p.shape==b.shape and np.all(np.isfinite(p)) and np.all(p>0) and np.sqrt(np.mean((np.log10(p)-np.log10(b))**2))<=.05)
   except (TypeError,ValueError):checks["log_rmse_le_0.05"]=False
  else:checks[k]=numeric_equal(pred,v)
 return {"checks":checks,"scientific_points":30*sum(checks.values())/max(1,len(checks)),"passed":bool(checks) and all(checks.values())}
def grade(fixtures,outputs):
 manifest=read(fixtures/"manifest.json")
 if manifest["suite"]!=SUITE:raise ValueError("Wrong fixture suite")
 results={}
 for task in TASKS:
  folder=fixtures/"inputs"/task
  for name,digest in manifest["input_hashes"][task].items():
   if sha(folder/name)!=digest:raise ValueError("Input hash mismatch "+task)
  ap=fixtures/"answers"/(task+".json")
  if sha(ap)!=manifest["answer_hashes"][task]:raise ValueError("Answer hash mismatch "+task)
  try:
   candidate=outputs/task/"output.json"
   if candidate.stat().st_size>2_000_000:raise ValueError("Output too large")
   actual=read(candidate)
  except (OSError,ValueError):actual=None
  results[task]={**grade_task(task,actual,read(ap)),"output_parseable":isinstance(actual,dict)}
 return results
def main():
 p=argparse.ArgumentParser();sub=p.add_subparsers(dest="op",required=True)
 g=sub.add_parser("generate");g.add_argument("--split",choices=["development","evaluation"],required=True);g.add_argument("--output",type=Path,required=True)
 b=sub.add_parser("baseline");b.add_argument("--fixtures",type=Path,required=True);b.add_argument("--output",type=Path,required=True)
 g=sub.add_parser("grade");g.add_argument("--fixtures",type=Path,required=True);g.add_argument("--outputs",type=Path,required=True)
 t=sub.add_parser("score");t.add_argument("--fixtures",type=Path,required=True);t.add_argument("--outputs",type=Path,required=True);t.add_argument("--trial",type=Path,required=True)
 c=sub.add_parser("compare");c.add_argument("--scores",type=Path,required=True);c.add_argument("--planned-trials",type=int,required=True)
 a=p.parse_args()
 if a.op=="generate":generate(a.split,a.output)
 elif a.op=="baseline":baseline(a.fixtures,a.output)
 elif a.op=="grade":print(json.dumps(grade(a.fixtures,a.outputs),indent=2))
 elif a.op=="compare":
  from scoring import aggregate_trials,paired_summary
  records=read(a.scores)
  print(json.dumps({**aggregate_trials(records,a.planned_trials),**paired_summary(records)},indent=2))
 else:
  from scoring import score_trial
  trial=read(a.trial);task=trial.get("task") if isinstance(trial,dict) else None
  results=grade(a.fixtures,a.outputs)
  if task not in TASKS or trial.get("fixture_sha256")!=sha(a.fixtures/"manifest.json") or read(a.fixtures/"manifest.json")["split"]!="evaluation":
   print(json.dumps({"status":"invalid_trial","reason":"fixture_or_task_mismatch","score":None},indent=2));return
  print(json.dumps(score_trial(trial,results[task]),indent=2))
if __name__=="__main__":main()
