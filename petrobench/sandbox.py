"""Local Docker sandbox for untrusted candidate Python. No fallback to host execution."""
import base64
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import uuid

# Runs inside the isolated container, not the host. Output is a bounded data envelope.
WRAPPER=r"""
import base64,json,os,stat,subprocess,sys
from pathlib import Path
os.chdir('/work')
with open('/tmp/candidate.log','wb') as log:
    p=subprocess.run([sys.executable,'/candidate.py'],stdout=log,stderr=log)
def regular(path,limit):
    try:
        st=path.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_size>limit:return None
        return path.read_bytes()
    except OSError:return None
log=regular(Path('/tmp/candidate.log'),65536) or b''
out=regular(Path('/work/output.json'),2000000)
artifacts={}
for f in sorted(Path('/work').glob('*.png'))[:3]:
    if len(f.name)>100:continue
    b=regular(f,1000000)
    if b and b.startswith(b'\x89PNG\r\n\x1a\n'):artifacts[f.name]=base64.b64encode(b).decode()
print(json.dumps({'exit_code':p.returncode,'log':log.decode(errors='replace'),'output':base64.b64encode(out).decode() if out is not None else None,'artifacts':artifacts}))
"""
MAX_ENVELOPE=8_000_000
class DockerSandbox:
 def __init__(self,image):
  # Resolve an operator-provided image to immutable local ID. No pull during a trial.
  r=subprocess.run(["docker","image","inspect","--format","{{.Id}}",image],capture_output=True,text=True,timeout=15,check=True)
  self.image=r.stdout.strip()
  if not re.fullmatch(r"sha256:[a-f0-9]{64}",self.image):raise ValueError("Invalid local Docker image ID")
 def execute(self,code_path,input_dir,output_dir,timeout):
  name="petrobench-"+uuid.uuid4().hex
  input_dir=Path(input_dir).resolve();code_path=Path(code_path).resolve();output_dir=Path(output_dir)
  if not code_path.is_file() or any(p.is_symlink() or not p.is_file() for p in input_dir.iterdir()):raise ValueError("Inputs must be flat regular files")
  # Only candidate source and the current task inputs are mounted. No answers, host environment, credentials, or Docker socket.
  args=["docker","run","--rm","--name",name,"--pull=never","--network=none","--read-only","--cap-drop=ALL","--security-opt=no-new-privileges","--pids-limit=64","--memory=768m","--memory-swap=768m","--cpus=1","--user=65534:65534","--ulimit","fsize=2097152:2097152","--ulimit","nofile=128:128","--log-driver=none","--tmpfs","/work:rw,noexec,nosuid,nodev,size=64m,mode=1777","--tmpfs","/tmp:rw,noexec,nosuid,nodev,size=32m,mode=1777","-e","HOME=/tmp","-e","MPLCONFIGDIR=/tmp/mpl","-e","OPENBLAS_NUM_THREADS=1","-e","OMP_NUM_THREADS=1","-e","PYTHONDONTWRITEBYTECODE=1","--mount",f"type=bind,src={input_dir},dst=/input,readonly","--mount",f"type=bind,src={code_path},dst=/candidate.py,readonly","--entrypoint","python",self.image,"-I","-c",WRAPPER]
  p=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
  chunks=[];size=0;overflow=False
  def drain():
   nonlocal size,overflow
   while True:
    b=p.stdout.read(65536)
    if not b:break
    size+=len(b)
    if size>MAX_ENVELOPE:
     overflow=True;p.kill();break
    chunks.append(b)
  t=threading.Thread(target=drain,daemon=True);t.start()
  try:p.wait(timeout=max(.1,timeout));t.join(2)
  except subprocess.TimeoutExpired:
   p.kill();p.wait();return {"success":False,"reason":"sandbox_timeout","log":""}
  finally:
   subprocess.run(["docker","rm","-f",name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10,check=False)
  if overflow or t.is_alive() or p.returncode!=0:return {"success":False,"reason":"sandbox_failed_or_output_limit","log":""}
  try:
   envelope=json.loads(b"".join(chunks));log=str(envelope.get("log",""))[:65536]
   if envelope.get("exit_code")!=0 or not isinstance(envelope.get("output"),str):return {"success":False,"reason":"candidate_failed_or_no_output","log":log}
   raw=base64.b64decode(envelope["output"],validate=True)
   if len(raw)>2_000_000 or not isinstance(json.loads(raw),dict):raise ValueError("Invalid output")
   output_dir.mkdir(parents=True,exist_ok=True)
   (output_dir/"output.json").write_bytes(raw)
   for n,b in envelope.get("artifacts",{}).items():
    if re.fullmatch(r"[A-Za-z0-9_-]{1,80}\.png",n):
     data=base64.b64decode(b,validate=True)
     if len(data)<=1_000_000 and data.startswith(b"\x89PNG\r\n\x1a\n"):(output_dir/n).write_bytes(data)
   return {"success":True,"reason":"completed","log":log}
  except (ValueError,TypeError,KeyError):return {"success":False,"reason":"invalid_output_envelope","log":""}
