"""Bounded, operator-configured HTTP adapters. No credentials in logs or candidate environment."""
import json
import os
import re
import urllib.request
import urllib.parse

MAX_RESPONSE=1_000_000
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):raise ValueError("HTTP redirects disabled")
OPENER=urllib.request.build_opener(NoRedirect(),urllib.request.ProxyHandler({}))
def endpoint(url):
 p=urllib.parse.urlsplit(url)
 if p.username or p.password or p.fragment or not p.hostname:raise ValueError("Invalid endpoint")
 if p.scheme!="https" and not (p.scheme=="http" and p.hostname in ("localhost","127.0.0.1","::1")):raise ValueError("Use HTTPS or loopback HTTP")
 return url
def token(name):
 if not name:return None
 if not re.fullmatch(r"[A-Z_][A-Z0-9_]*",name):raise ValueError("Invalid environment variable name")
 value=os.environ.get(name)
 if not value:raise ValueError("Required credential is absent: "+name)
 return value
def request(url,payload=None,headers=None,timeout=30):
 url=endpoint(url);h={"Accept":"application/json","User-Agent":"PetroBench/0.9.1",**(headers or {})}
 data=None if payload is None else json.dumps(payload,allow_nan=False).encode()
 if data is not None:h["Content-Type"]="application/json"
 req=urllib.request.Request(url,data=data,headers=h)
 with OPENER.open(req,timeout=max(.1,min(30,timeout))) as r:
  if r.status==202 or r.status==204:return None,dict(r.headers)
  body=r.read(MAX_RESPONSE+1)
  if len(body)>MAX_RESPONSE:raise ValueError("Adapter response exceeds bound")
  if "text/event-stream" in r.headers.get("Content-Type",""):
   # Finite POST event streams supported; no unsolicited streaming sessions.
   events=[]
   for block in body.decode().replace("\r\n","\n").split("\n\n"):
    lines=[line[5:].lstrip() for line in block.splitlines() if line.startswith("data:")]
    if lines:events.append(json.loads("\n".join(lines)))
   results=[e for e in events if isinstance(e,dict) and "id" in e and ("result" in e or "error" in e)]
   if len(results)!=1:raise ValueError("Unexpected MCP event stream")
   return results[0],dict(r.headers)
  return json.loads(body),dict(r.headers)
def bearer(env):
 t=token(env)
 return {"Authorization":"Bearer "+t} if t else {}

class ChatAdapter:
 """OpenAI-compatible chat-completions endpoint; provider must report usage."""
 def __init__(self,config):
  self.c=config;endpoint(config["url"])
 def complete(self,messages,max_tokens,timeout):
  payload={"model":self.c["model"],"messages":messages,"temperature":self.c.get("temperature",0),"max_tokens":max_tokens,"stream":False}
  r,_=request(self.c["url"],payload,bearer(self.c.get("key_env")),timeout)
  if not isinstance(r,dict) or not r.get("choices"):raise ValueError("Missing chat completion")
  usage=r.get("usage",{});i=usage.get("prompt_tokens");o=usage.get("completion_tokens")
  if type(i)!=int or type(o)!=int or min(i,o)<0 or usage.get("total_tokens",i+o)!=i+o:raise ValueError("Provider token usage missing or inconsistent")
  content=r["choices"][0]["message"]["content"]
  if not isinstance(content,str):raise ValueError("Nontext response")
  return content,i,o,r.get("model")

ALLOWED_MCP={"search_engineering_tasks","get_task_knowledge","compare_methods","get_method_implementations","recommend_repositories","recommend_function_v2","get_repository_api","recommend_workflow_v2","search_capabilities","list_validated_workflows","get_validated_workflow"}
class MCPAdapter:
 """Minimal Streamable HTTP JSON-RPC client; read-only allowlisted tools only."""
 def __init__(self,config):
  self.url=endpoint(config["url"]);self.headers={"Accept":"application/json, text/event-stream",**bearer(config.get("key_env"))};self.seq=0;self.ready=False
 def rpc(self,method,params,timeout,notification=False):
  self.seq+=1;msg={"jsonrpc":"2.0","method":method,"params":params}
  if not notification:msg["id"]=self.seq
  response,headers=request(self.url,msg,self.headers,timeout)
  session=next((v for k,v in headers.items() if k.lower()=="mcp-session-id"),None)
  if session:self.headers["Mcp-Session-Id"]=session
  if notification:return None
  if not isinstance(response,dict) or response.get("id")!=self.seq or "error" in response or "result" not in response:raise ValueError("MCP RPC failed")
  return response["result"]
 def search(self,tool,args,timeout):
  if tool not in ALLOWED_MCP or not isinstance(args,dict):raise ValueError("Disallowed MCP tool")
  if not self.ready:
   init=self.rpc("initialize",{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"PetroBench","version":"0.9.1"}},timeout)
   version=init.get("protocolVersion")
   if version not in ("2025-03-26","2025-06-18","2025-11-25"):raise ValueError("Unsupported MCP protocol")
   self.headers["MCP-Protocol-Version"]=version
   self.rpc("notifications/initialized",{},timeout,True);self.ready=True
  result=self.rpc("tools/call",{"name":tool,"arguments":args},timeout)
  if result.get("isError"):raise ValueError("MCP tool error")
  return result
class SearchAdapter:
 """B/C operator-supplied dedicated retrieval gateway; no implicit web access."""
 def __init__(self,config,kind):
  self.c=config;self.kind=kind;endpoint(config["url"])
 def search(self,tool,args,timeout):
  if tool!="search" or set(args)!={"query"} or not isinstance(args["query"],str):raise ValueError("Expected search(query)")
  result,_=request(self.c["url"],{"query":args["query"],"mode":self.kind},bearer(self.c.get("key_env")),timeout)
  if not isinstance(result,dict) or not isinstance(result.get("results"),list):raise ValueError("Retrieval gateway must return results array")
  return result

class BraveAdapter:
 """Public web search snippets; no arbitrary site fetching."""
 def __init__(self,config):self.key=token(config["key_env"])
 def search(self,tool,args,timeout):
  if tool!="search" or set(args)!={"query"} or not isinstance(args["query"],str) or not 1<=len(args["query"])<=400:raise ValueError("Expected bounded search(query)")
  q=args["query"]+" -site:github.com/santoshdhubia/PetroTechRadar"
  result,_=request("https://api.search.brave.com/res/v1/web/search?"+urllib.parse.urlencode({"q":q,"count":5}),headers={"X-Subscription-Token":self.key},timeout=timeout)
  rows=result.get("web",{}).get("results",[])
  return {"results":[{"title":r.get("title"),"url":r.get("url"),"description":r.get("description")} for r in rows[:5] if "petrotechradar" not in str(r.get("url","")).lower()]}

class GitHubCodeAdapter:
 """Authenticated public code search and text-match snippets only."""
 def __init__(self,config):self.headers={**bearer(config["key_env"]),"Accept":"application/vnd.github.text-match+json"}
 def search(self,tool,args,timeout):
  if tool!="search" or set(args)!={"query"} or not isinstance(args["query"],str) or not 1<=len(args["query"])<=350:raise ValueError("Expected bounded search(query)")
  q=args["query"]+" -repo:santoshdhubia/PetroTechRadar -repo:santoshdhubia/PetroTechRadar-MCP-Private"
  result,_=request("https://api.github.com/search/code?"+urllib.parse.urlencode({"q":q,"per_page":5}),headers=self.headers,timeout=timeout)
  rows=[]
  for r in result.get("items",[])[:5]:
   repo=r.get("repository",{});name=str(repo.get("full_name",""))
   if repo.get("private") is not False or "petrotechradar" in name.lower():continue
   rows.append({"repository":name,"path":r.get("path"),"url":r.get("html_url"),"blob_sha":r.get("sha"),"snippets":[str(t.get("fragment",""))[:1500] for t in r.get("text_matches",[])[:3]]})
  return {"results":rows,"incomplete_results":result.get("incomplete_results",False)}

def make_search_adapter(config,kind):
 adapter=config.get("adapter","gateway")
 if adapter=="gateway":return SearchAdapter(config,kind)
 if adapter=="brave" and kind=="web":return BraveAdapter(config)
 if adapter=="github_code" and kind=="github_docs":return GitHubCodeAdapter(config)
 raise ValueError("Retrieval adapter incompatible with arm")
