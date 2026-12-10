"""Run reference workflows and publish a report only after all acceptance checks pass."""
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
from datetime import datetime, timezone
import reference_workflows as wf

ROOT=Path(__file__).resolve().parents[1]
SPECS=[
 ("las_triple_combo",["las_read","triple_combo"],"LAS reading and triple-combo plotting",["lasio","matplotlib","numpy"],"Four synthetic depth samples; one missing GR; correct density/neutron values; PNG produced.","Synthetic LAS only; no real-world LAS dialect or plotting-layout validation."),
 ("segy_slices",["segy_read","segy_geometry_qc","seismic_3d_view"],"SEG-Y regular cube and orthogonal slice QC",["segyio","matplotlib","numpy"],"Exact 3x4x5 cube round trip, geometry and time coordinates; PNG produced.","Regular synthetic cube only; not interactive 3D visualization, irregular geometry or field validation."),
 ("facies_classification",["facies_classification"],"Well-grouped facies classification",["scikit-learn","numpy"],"Six synthetic wells, three classes, disjoint groups, fold-local imputation; macro F1 >= 0.95.","Deliberately separable synthetic classes; no estimate of real-data prediction quality."),
 ("permeability_regression",["permeability_prediction"],"Core-calibrated log-target permeability regression",["scikit-learn","numpy"],"Six synthetic wells, disjoint groups, exact noiseless law; log10 RMSE < 1e-10.","Synthetic noiseless relationship; does not establish field generalization or bias correction."),
 ("spectral_decomposition",["spectral_decomposition"],"STFT spectral decomposition baseline",["scipy","numpy"],"Recover exact 25 and 50 Hz peaks with 1 Hz frequency bins.","Stationary bin-centered tones; no thin-bed, nonstationary, CWT or seismic RGB validation."),
 ("volumetrics",["volumetrics"],"Hydrocarbon volumetrics reference",["numpy"],"GRV 400000 m3; matching area-depth integration; STOIIP 40000 sm3.","Synthetic simple geometry and constant properties; no contacts, uncertainty or reserves certification."),
 ("heat_in_place",["heat_in_place"],"Geothermal sensible heat in place",[],"Bulk heat capacity 2526000 J/m3/K; stored heat 252.6 PJ.","Stored sensible heat only; not recoverable resource, production or net power."),
 ("water_saturation",["water_saturation"],"Archie water saturation reference",["numpy"],"Recover Sw 0.25, 0.50, 0.75 within 1e-12 absolute tolerance.","Clean formation reference with known inputs; no shale or uncertain exponent calibration.")
]
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def run(args):
    if sys.flags.optimize:
        raise RuntimeError("Acceptance assertions must be enabled")
    args.output.mkdir(parents=True,exist_ok=True)
    revision=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
    if not re.fullmatch(r"[0-9a-f]{40}",revision):
        raise RuntimeError("Invalid source revision")
    source_paths=["solutions/reference_workflows.py","solutions/run_validation.py","solutions/requirements.txt"]
    # A dirty source tree must never be attributed to a clean commit.
    if subprocess.check_output(["git","status","--porcelain","--",*source_paths],cwd=ROOT,text=True).strip():
        raise RuntimeError("Commit all reference workflow sources before validation")
    hashes={p:digest(ROOT/p) for p in source_paths}
    pins={}
    for line in (ROOT/"solutions/requirements.txt").read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            name,version=line.strip().split("==")
            installed=importlib.metadata.version(name)
            if installed!=version:raise RuntimeError(f"{name}: expected {version}, found {installed}")
            pins[name]=version
    if sys.version_info[:2]!=(3,11):
        raise RuntimeError("Reference environment requires Python 3.11")
    records=[]
    for identifier,task_ids,title,dependencies,acceptance,limitations in SPECS:
        if args.only and identifier!=args.only:continue
        dest=args.output/identifier;dest.mkdir(exist_ok=True)
        metrics=getattr(wf,identifier)(dest)
        print(identifier,json.dumps(metrics),flush=True)
        records.append({"id":identifier,"task_ids":task_ids,"title":title,"dependencies":{n:pins[n] for n in dependencies},
            "acceptance_criteria":acceptance,"limitations":limitations,"metrics":metrics,
            "evidence_status":"synthetic_execution_verified","dataset":"generated_synthetic_fixture",
            "source_revision":revision,"source_file":"solutions/reference_workflows.py",
            "source_sha256":hashes["solutions/reference_workflows.py"],"runner_sha256":hashes["solutions/run_validation.py"],
            "requirements_sha256":hashes["solutions/requirements.txt"],"artifacts":sorted(p.name for p in dest.iterdir() if p.is_file())})
    if args.report:
        if args.only or len(records)!=len(SPECS):raise RuntimeError("Publication requires all workflows")
        run_id=os.environ.get("GITHUB_RUN_ID","")
        if os.environ.get("GITHUB_ACTIONS")!="true" or not run_id.isdigit() or os.environ.get("GITHUB_REPOSITORY")!="santoshdhubia/PetroTechRadar":
            raise RuntimeError("Public evidence report must be produced by the repository CI workflow")
        report={"schema_version":1,"generated_at":datetime.now(timezone.utc).isoformat(),"source_revision":revision,
                "repository":"santoshdhubia/PetroTechRadar","ci_run_id":run_id,"python":platform.python_version(),
                "platform":platform.platform(),"environment_dependencies":pins,"workflow_count":len(records),"workflows":records}
        args.report.parent.mkdir(parents=True,exist_ok=True)
        args.report.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf-8")
if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=Path,default=ROOT/"solution_outputs")
    parser.add_argument("--only",choices=[r[0] for r in SPECS])
    parser.add_argument("--report",type=Path)
    run(parser.parse_args())
