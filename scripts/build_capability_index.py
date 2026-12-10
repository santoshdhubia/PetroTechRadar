#!/usr/bin/env python3
"""Build a quality-ranked public API/capability index for PetroTechRadar."""
from __future__ import annotations
import ast, json, os, re, time, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; OUT_DIR=ROOT/'docs'/'data'; SHARD_DIR=OUT_DIR/'functions'
TOKEN=os.getenv('GITHUB_TOKEN',''); MODE=os.getenv('CAPABILITY_MODE','test')
LEGACY_PER_REPO=int(os.getenv('LEGACY_FUNCTIONS_PER_REPO','300')); MAX_INDEXED_APIS=int(os.getenv('MAX_INDEXED_APIS','2000')); SEARCH_TERM_LIMIT=int(os.getenv('SEARCH_TERM_LIMIT','80'))
INDEX_SCHEMA=2
BATCH_SIZE=max(1,min(24,int(os.getenv('CAPABILITY_BATCH_SIZE','8'))))
MAX_FILES=max(10,min(100,int(os.getenv('CAPABILITY_MAX_FILES','60'))))
PRIORITY_REPOS=['kinverarity1/lasio','agilescientific/welly','trhallam/segysak','JintaoLee-Roger/cigvis','toddheitmann/PetroPy','devitocodes/devito','ar4/deepwave','DivyyaM/AI-BasedPermeability-Prediction']
TEST_REPOS=['equinor/segyio','trhallam/segysak','PyLops/pylops','simpeg/simpeg','devitocodes/devito','ar4/deepwave','OPM/opm-simulators','OPM/ResInsight','GEOS-DEV/GEOS','equinor/xtgeo']
MAJOR_ORGS={'Equinor','OPM','NVIDIA','GEOS Consortium','SimPEG','PyLops','GemPy','pyGIMLi','Loop3D','Devito','OpendTect','SEG-Y'}
CAPABILITY_TERMS={
'SEG-Y I/O':['seg-y','segy','trace header','binary header'],'seismic processing':['seismic processing','filtering','stacking','migration'],
'inversion':['inversion','inverse problem','adjoint','gradient based'],'FWI':['full waveform inversion','fwi'],'wave simulation':['wave equation','wave propagation','acoustic','elastic wave'],
'reservoir simulation':['reservoir simulation','black oil','compositional','flow simulator'],'geomechanics':['geomechanics','poroelastic','rock mechanics'],
'geological modelling':['geological model','structural model','implicit modelling'],'grids and surfaces':['grid model','surface model','corner point grid','mesh'],
'well data':['well log','well data','trajectory','well path'],'visualization':['visualization','3d viewer','interactive viewer'],'data assimilation':['data assimilation','ensemble smoother','history matching']}
ROLE_RULES={
 'segy_io':['seg-y i/o'],'seismic_processing':['seismic processing'],'inversion_engine':['inversion'],
 'fwi_engine':['fwi'],'wave_propagation':['wave simulation'],'reservoir_simulation':['reservoir simulation'],
 'geomechanics':['geomechanics'],'geological_modelling':['geological modelling'],'grid_surface_io':['grids and surfaces'],
 'well_data_io':['well data'],'visualization':['visualization'],'data_assimilation':['data assimilation']}
NOT_BEST_FOR_BY_ROLE={
 'segy_io':['interactive_3d_visualization'],'wave_propagation':['general_well_log_io'],
 'reservoir_simulation':['lightweight_segy_qc'],'visualization':['low_level_file_parsing'],
 'geological_modelling':['segy_header_inspection'],'data_assimilation':['basic_file_io']}
def infer_roles(primary,secondary):
 caps={str(x).lower() for x in (list(primary)+list(secondary))}; roles=[]
 for role,wanted in ROLE_RULES.items():
  if caps.intersection({str(x).lower() for x in wanted}):roles.append(role)
 return roles
def infer_not_best_for(roles):
 out=[]
 for role in roles:
  for item in NOT_BEST_FOR_BY_ROLE.get(role,[]):
   if item not in out:out.append(item)
 return out
GENERIC={'keys','values','items','update','close','flush','reload','sort','copy','get','set','read','write','run','main','size','begin','end'}
SEARCH_STOP=GENERIC|{'self','cls','none','true','false','return','returns','value','values','data','file','from','into','using','with','this','that','class','function','method','object','array','list','string','int','float','bool','const','public','private','src','python','include'}
def shard_name(repo):return repo.lower().replace('/','__')+'.json'
def repo_search_terms(repo_row):
 text=' '.join([repo_row.get('repository',''),repo_row.get('description') or '',repo_row.get('language') or '',*repo_row.get('primary_capabilities',[]),*repo_row.get('secondary_capabilities',[])])
 counts={}
 def add(v,w=1):
  for t in re.split(r'[^a-z0-9+#.-]+',str(v).lower()):
   if len(t)>2 and t not in SEARCH_STOP:counts[t]=counts.get(t,0)+w
 add(text,4)
 for f in repo_row.get('functions',[]):
  add(f.get('name',''),3);add(f.get('description',''),1);add(f.get('source_file',''),1)
 return [k for k,_ in sorted(counts.items(),key=lambda kv:(-kv[1],kv[0]))[:SEARCH_TERM_LIMIT]]
def api(url):
 h={'Accept':'application/vnd.github+json','User-Agent':'PetroTechRadar-CapabilityIndexer/0.3'}
 if TOKEN:h['Authorization']=f'Bearer {TOKEN}'
 with urllib.request.urlopen(urllib.request.Request(url,headers=h),timeout=30) as r:return json.loads(r.read().decode())
def raw(url):
 with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'PetroTechRadar-CapabilityIndexer/0.3'}),timeout=30) as r:return r.read().decode('utf-8',errors='replace')
def meta(repo):return api(f'https://api.github.com/repos/{repo}')
def resolve_revision(repo,branch):
 d=api(f"https://api.github.com/repos/{repo}/commits/{urllib.parse.quote(branch,safe='')}")
 sha=d.get('sha','')
 if not re.fullmatch(r'[0-9a-f]{40}',sha):raise ValueError('Missing valid upstream commit SHA')
 return sha
def tree(repo,revision):
 d=api(f"https://api.github.com/repos/{repo}/git/trees/{revision}?recursive=1")
 if d.get('truncated'):raise ValueError('Upstream tree truncated; refusing incomplete refresh')
 return d.get('tree',[])
def pinned_raw(repo,revision,path):
 return raw(f"https://raw.githubusercontent.com/{repo}/{revision}/{urllib.parse.quote(path,safe='/')}")
def readme(repo,revision,tr):
 paths=[x['path'] for x in tr if x.get('type')=='blob' and '/' not in x['path'] and x['path'].lower().startswith('readme') and x.get('size',0)<=300000]
 return pinned_raw(repo,revision,sorted(paths)[0]) if paths else ''
def modname(p):
 s=p.replace('/','.')
 for x in ('src.','python.'): s=s[len(x):] if s.startswith(x) else s
 return re.sub(r'\.(py|pyi)$','',s).replace('.__init__','')
def sig(n):
 # AST unparsing preserves positional-only, keyword-only, defaults and annotations.
 return f"{n.name}({ast.unparse(n.args)})"+(f" -> {ast.unparse(n.returns)}" if n.returns is not None else '')
def ent(name,kind,signature,desc,path,exported=False,node=None):
 result={'name':name,'kind':kind,'signature':signature,'description':desc.strip()[:500],'source_file':path,'exported':exported}
 if node is not None:result.update(source_line_start=node.lineno,source_line_end=node.end_lineno)
 return result
def py_extract(path,src):
 try:t=ast.parse(src)
 except SyntaxError:return []
 m=modname(path); out=[]; exports=set()
 # __all__ and import/re-export names make package APIs visible even when implementation lives deeper.
 for n in t.body:
  if isinstance(n,ast.Assign) and any(isinstance(x,ast.Name) and x.id=='__all__' for x in n.targets):
   if isinstance(n.value,(ast.List,ast.Tuple,ast.Set)):
    exports.update(x.value for x in n.value.elts if isinstance(x,ast.Constant) and isinstance(x.value,str))
  if path.endswith('__init__.py') and isinstance(n,(ast.ImportFrom,ast.Import)):
   for a in n.names:
    if not a.name.startswith('_'): exports.add(a.asname or a.name.rsplit('.',1)[-1])
 for n in t.body:
  if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and not n.name.startswith('_'):
   d=ast.get_docstring(n) or ''; out.append(ent(f'{m}.{n.name}' if m else n.name,'function',sig(n),d.split('\n\n')[0],path,n.name in exports or path.endswith('__init__.py'),n))
  elif isinstance(n,ast.ClassDef) and not n.name.startswith('_'):
   d=ast.get_docstring(n) or ''; cn=f'{m}.{n.name}' if m else n.name; out.append(ent(cn,'class',n.name,d.split('\n\n')[0],path,n.name in exports or path.endswith('__init__.py'),n))
   for c in n.body:
    if isinstance(c,(ast.FunctionDef,ast.AsyncFunctionDef)) and not c.name.startswith('_'):
     d=ast.get_docstring(c) or ''; out.append(ent(f'{cn}.{c.name}','method',sig(c),d.split('\n\n')[0],path,False,c))
 return out
def cpp_extract(path,src):
 out=[]
 # Capture declarations and inline definitions from public/include/API headers, including templates and qualifiers.
 rx=re.compile(r'^[ \t]*(?:template\s*<[^;{}]+>\s*)?(?:inline\s+|static\s+|virtual\s+|constexpr\s+|explicit\s+|friend\s+)*[\w:<>,*&\s]+?\s+([A-Za-z_]\w*)\s*\(([^;{}()]*(?:\([^)]*\)[^;{}()]*)*)\)\s*(?:const\s*)?(?:noexcept(?:\([^)]*\))?\s*)?(?:override\s*)?(?:;|\{)',re.M)
 for name,args in rx.findall(src):
  if name.startswith('_') or name in {'if','for','while','switch','return'}:continue
  out.append(ent(name,'function/declaration',f"{name}({re.sub(r'\s+',' ',args).strip()})",'',path,True))
 # Public class/struct types are useful callable/API anchors in C++ projects.
 for kind,name in re.findall(r'\b(class|struct)\s+(?:\w+\s+)*([A-Za-z_]\w*)\s*(?::[^\{]+)?\{',src):
  if not name.startswith('_'):out.append(ent(name,kind,name,'',path,True))
 return out[:500]
def other_extract(path,src):
 out=[]
 if path.endswith('.java'):
  for n,a in re.findall(r'public\s+(?:static\s+)?(?:final\s+)?[\w<>\[\], ?]+\s+([A-Za-z_]\w*)\s*\(([^)]*)\)',src):out.append(ent(n,'method',f'{n}({a})','',path,True))
 else:
  for n,a in re.findall(r'export\s+(?:async\s+)?(?:function|class)\s+([A-Za-z_]\w*)\s*(?:\(([^)]*)\))?',src):out.append(ent(n,'export',f'{n}({a})' if a else n,'',path,True))
 return out[:400]
def classify(f,rlow):
 d=f.get('description',''); short=f['name'].rsplit('.',1)[-1]; p=f['source_file'].lower(); score=0; ev=[]
 if d:score+=3;ev.append('documentation')
 if len(d)>=40:score+=1
 if f.get('exported'):score+=5;ev.append('package/public export')
 if len(short)>=4 and re.search(rf'(?<!\w){re.escape(short.lower())}(?!\w)',rlow):score+=4;ev.append('mentioned in README')
 if '/include/' in p or p.startswith('include/'):score+=3;ev.append('public header')
 if 'internal use' in d.lower() or '/internal/' in p or '/detail/' in p or any(part.startswith('_') and part!='__init__.py' for part in p.split('/')):score-=5;ev.append('internal hint')
 if short.lower() in GENERIC and not d and not f.get('exported'):score-=3
 return ('primary_public' if score>=7 else 'documented_public' if score>=3 else 'internal_or_low_value',score,ev)
def caps(desc,r):
 dl=(desc or '').lower(); rl=r.lower(); pri=[];sec=[];scores={}
 for cap,terms in CAPABILITY_TERMS.items():
  dh=sum(t in dl for t in terms); rh=sum(rl.count(t) for t in terms); sc=dh*5+min(rh,5)
  if sc:scores[cap]=sc
  if dh or rh>=2:pri.append(cap)
  elif rh==1:sec.append(cap)
 return pri,sec,scores
def candidates(t):
 fs=[x['path'] for x in t if x.get('type')=='blob' and x.get('size',0)<=300000]; sel=[]
 for p in fs:
  l=p.lower(); b=l.rsplit('/',1)[-1]
  if any(x in '/'+l for x in ('/test/','/tests/','/examples/','/vendor/','/third_party/','/build/','/docs/','/.github/')):continue
  if p.endswith(('.py','.pyi')):
   # Include package entrypoints plus likely public operator/API modules; fixes libraries such as PyLops.
   if '__init__.py' in l or '/api' in l or '/io' in l or '/tools' in l or '/core' in l or '/operators/' in l or '/optimization/' in l or '/basicoperators/' in l or l.count('/')<=4:sel.append(p)
  elif p.endswith(('.h','.hpp','.hh')) and ('include/' in l or '/api' in l or l.count('/')<=4):sel.append(p)
  elif p.endswith('.java') and ('src/main/' in l or l.count('/')<=4):sel.append(p)
  elif p.endswith(('.ts','.tsx','.js')) and 'src/' in l and ('index.' in b or 'api' in l):sel.append(p)
 # Higher allowance, but final ranking/caps keep output bounded.
 return sorted(sel,key=lambda p:(0 if p.endswith('__init__.py') else 1 if p.endswith(('.py','.pyi')) else 2,p.count('/'),p))[:MAX_FILES]
def index(repo,previous=None):
 print('Indexing',repo,flush=True)
 m=meta(repo)
 if m.get('private') or m.get('archived'):raise ValueError('Repository is private or archived')
 branch=m.get('default_branch','main'); revision=resolve_revision(repo,branch)
 if previous and previous.get('upstream_revision')==revision and previous.get('index_schema')==INDEX_SCHEMA and previous.get('refresh_status')=='indexed' and previous.get('scan_file_limit')==MAX_FILES:
  return previous
 tr=tree(repo,revision); rd=readme(repo,revision,tr); rl=rd.lower(); funcs=[]; skipped=[]; paths=candidates(tr)
 blobs={x['path']:x.get('sha') for x in tr if x.get('type')=='blob'}
 for p in paths:
  try:source=pinned_raw(repo,revision,p)
  except Exception as e:skipped.append({'path':p,'error':str(e)[:300]});continue
  extracted=py_extract(p,source) if p.endswith(('.py','.pyi')) else cpp_extract(p,source) if p.endswith(('.h','.hpp','.hh')) else other_extract(p,source)
  for f in extracted:
   f.update(upstream_revision=revision,source_blob_sha=blobs.get(p),source_url=f"https://github.com/{repo}/blob/{revision}/{urllib.parse.quote(p,safe='/')}",extraction_method='python_ast' if p.endswith(('.py','.pyi')) else 'heuristic_regex',execution_verified=False)
  funcs+=extracted; time.sleep(.015)
 if skipped:raise ValueError(f"{len(skipped)} of {len(paths)} selected files could not be read; preserving previous index")
 dd={}
 for f in funcs:
  k=(f['name'],f.get('signature',''),f['source_file'])
  if k not in dd or (not dd[k].get('description') and f.get('description')):dd[k]=f
 counts={'primary_public':0,'documented_public':0,'internal_or_low_value':0}; usable=[]
 for f in dd.values():
  lev,sc,ev=classify(f,rl); f['api_level']=lev;f['quality_score']=sc;f['evidence']=ev;f.pop('exported',None);counts[lev]+=1
  if lev!='internal_or_low_value':usable.append(f)
 usable.sort(key=lambda x:(-x['quality_score'],0 if x.get('description') else 1,x['name'],x['source_file']))
 usable=usable[:MAX_INDEXED_APIS]
 if not usable:raise ValueError('No usable API symbols extracted within current scan budget')
 pri,sec,cs=caps(m.get('description') or '',rd[:150000]); roles=infer_roles(pri,sec)
 licence=(m.get('license') or {}).get('spdx_id')
 if licence in ('NOASSERTION','OTHER'):licence=None
 return {'repository':repo,'url':m.get('html_url'),'language':m.get('language'),'description':m.get('description'),'default_branch':branch,
 'index_schema':INDEX_SCHEMA,'upstream_revision':revision,'indexed_at':datetime.now(timezone.utc).isoformat(),'refresh_status':'indexed',
 'repository_license_spdx':licence,'license_evidence':'github_repository_metadata_not_file_level','files_scanned':len(paths),'scan_file_limit':MAX_FILES,
 'primary_capabilities':pri,'secondary_capabilities':sec,'roles':roles,'not_best_for':infer_not_best_for(roles),'capability_scores':cs,'public_api_count':len(usable),'api_level_counts':counts,'functions':usable}
def is_archived(value):
 return str(value).strip().lower() in ('true','1','yes')
def choose():
 if MODE=='test':return TEST_REPOS
 r=json.loads((OUT_DIR/'radar.json').read_text(encoding='utf-8'))
 rows=[x for x in r.get('repositories',[]) if not is_archived(x.get('archived')) and isinstance(x.get('repository'),str) and re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',x['repository'])]
 priority={x.lower():i for i,x in enumerate(PRIORITY_REPOS)}
 # All active Core repositories plus priority specialists and other active code-bearing tiers.
 rows=[x for x in rows if x.get('tier') in ('Core','Research','Emerging') and (x.get('tier')=='Core' or x.get('language') in ('Python','C','C++','Java','JavaScript','TypeScript','Jupyter Notebook') or x['repository'].lower() in priority)]
 return [x['repository'] for x in sorted(rows,key=lambda x:(priority.get(x['repository'].lower(),999),0 if x.get('tier')=='Core' else 1,x['repository'].lower()))]
def load_existing():
 try: old=json.loads((OUT_DIR/'capabilities.json').read_text(encoding='utf-8')).get('repositories',[])
 except FileNotFoundError:return {}
 records={}
 for x in old:
  repo=x['repository']; p=SHARD_DIR/shard_name(repo)
  if not p.is_file():continue
  shard=json.loads(p.read_text(encoding='utf-8'))
  if shard.get('repository')!=repo or not isinstance(shard.get('functions'),list):raise ValueError(f'Invalid existing shard: {repo}')
  records[repo]={**x,**{k:v for k,v in shard.items() if k not in ('generated_at','function_count')}}
 return records
def select_batch(targets,existing,attempts,limit):
 # Prioritize untouched or oldest attempted repositories; failed repos do not starve others.
 return sorted(targets,key=lambda r:(attempts.get(r,''),targets.index(r)))[:limit]
def main():
 OUT_DIR.mkdir(parents=True,exist_ok=True); SHARD_DIR.mkdir(parents=True,exist_ok=True)
 existing=load_existing() if MODE!='test' else {}; errors=[]
 try: attempts=json.loads((OUT_DIR/'function_manifest.json').read_text(encoding='utf-8')).get('last_attempts',{}) if MODE!='test' else {}
 except FileNotFoundError: attempts={}
 targets=choose(); now=datetime.now(timezone.utc).isoformat()
 if not targets:raise RuntimeError('No eligible repositories; refusing empty refresh')
 # Retain existing coverage during migration, including repositories outside the new selection.
 batch=select_batch(targets,existing,attempts,BATCH_SIZE) if MODE!='test' else targets
 indexed=dict(existing)
 for repo in batch:
  attempts[repo]=now
  try:indexed[repo]=index(repo,existing.get(repo))
  except Exception as e:
   print('ERROR',repo,e);errors.append({'repository':repo,'error':str(e)[:500]})
   if repo in indexed:indexed[repo]={**indexed[repo],'refresh_status':'stale_preserved'}
 if not indexed:raise RuntimeError('No usable index; refusing publication')
 indexed=list(indexed.values()); shard_map={};search_repos=[];full_count=0
 for x in indexed:
  shard=f"functions/{shard_name(x['repository'])}";shard_map[x['repository']]=shard;full_count+=len(x['functions'])
  provenance={k:x.get(k) for k in ('index_schema','upstream_revision','indexed_at','refresh_status','repository_license_spdx','license_evidence','files_scanned','scan_file_limit')}
  payload={'generated_at':now,'repository':x['repository'],'language':x.get('language'),'function_count':len(x['functions']),'functions':x['functions'],**provenance}
  (OUT_DIR/shard).write_text(json.dumps(payload,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
  search_repos.append({'repository':x['repository'],'shard':shard,'language':x.get('language'),'description':x.get('description'),'primary_capabilities':x.get('primary_capabilities',[]),'secondary_capabilities':x.get('secondary_capabilities',[]),'roles':x.get('roles',[]),'not_best_for':x.get('not_best_for',[]),'public_api_count':len(x['functions']),'terms':repo_search_terms(x),**provenance})
 c={'generated_at':now,'mode':MODE,'repository_count':len(indexed),'errors':errors,'repositories':[{k:v for k,v in x.items() if k!='functions'} for x in indexed]}
 legacy={'generated_at':now,'mode':MODE,'repository_count':len(indexed),'function_count':sum(min(len(x['functions']),LEGACY_PER_REPO) for x in indexed),'legacy_per_repository_limit':LEGACY_PER_REPO,'repositories':[{'repository':x['repository'],'language':x.get('language'),'functions':x['functions'][:LEGACY_PER_REPO]} for x in indexed]}
 search_index={'generated_at':now,'mode':MODE,'repository_count':len(indexed),'repositories':search_repos}
 manifest={'version':INDEX_SCHEMA,'generated_at':now,'mode':MODE,'repository_count':len(indexed),'function_count':full_count,'shards':shard_map,'legacy_functions_file':'functions.json','search_index':'search_index.json','target_repository_count':len(targets),'last_attempts':attempts,'batch':batch,'pinned_repository_count':sum(bool(x.get('upstream_revision')) for x in indexed),'errors':errors}
 for name,value in [('capabilities.json',c),('functions.json',legacy),('search_index.json',search_index),('function_manifest.json',manifest)]:
  (OUT_DIR/name).write_text(json.dumps(value,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
 print(f"Indexed {len(indexed)} repos, {full_count} usable API symbols, {manifest['pinned_repository_count']} pinned repositories, {len(errors)} errors")
if __name__=='__main__':main()
