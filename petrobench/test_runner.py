import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from bench import generate,read
from runner import plan,run_trial,parse_action
from sandbox import DockerSandbox
from adapters import ChatAdapter,MCPAdapter,SearchAdapter,BraveAdapter,GitHubCodeAdapter,endpoint

CODE="""import json
from pathlib import Path
x=json.loads(Path('/input/input.json').read_text())
s=[(x['a']*x['rw_ohmm']/(r*p**x['m']))**(1/x['n']) for p,r in zip(x['phi'],x['rt_ohmm'])]
Path('/work/output.json').write_text(json.dumps({'saturation':s}))
"""
class MockProvider:
 def __init__(self,actions):self.actions=iter(actions)
 def complete(self,messages,max_tokens,timeout):
  return json.dumps(next(self.actions)),100,50,"mock-v1"
class MockSandbox:
 image="sha256:"+"a"*64
 def execute(self,code,inputs,out,timeout):
  # Stub only, never execute candidate on host.
  out.mkdir(parents=True,exist_ok=True)
  x=read(inputs/"input.json")
  vals=[(x["a"]*x["rw_ohmm"]/(r*p**x["m"]))**(1/x["n"]) for p,r in zip(x["phi"],x["rt_ohmm"])]
  (out/"output.json").write_text(json.dumps({"saturation":vals}))
  return {"success":True,"reason":"completed","log":""}
class MockRetrieval:
 def search(self,tool,args,timeout):return {"results":["synthetic test response"]}
def config():
 return {"models":[{"id":"mock","provider":"mock","model":"mock-v1","revision":"mock-v1","url":"http://localhost:8080"}],"tasks":["archie"],"arms":["A","B","C","D"],"repeats":3,"harness_revision":"test","retrieval":{k:{"url":"http://localhost:8080"} for k in ["web","github_docs","petrotechradar"]}}
class RunnerTests(unittest.TestCase):
 def test_plan(self):
  c=config();r=plan(c);self.assertEqual(len(r),12);self.assertEqual(r,plan(c));self.assertEqual({x["arm"] for x in r},set("ABCD"))
  with self.assertRaises(ValueError):plan({**c,"arms":["A","A"]})
  with self.assertRaises(ValueError):endpoint("http://example.com")
 def test_action(self):
  self.assertEqual(parse_action(json.dumps({"action":"execute","code":CODE}))["code"],CODE)
  with self.assertRaises(ValueError):parse_action('{"action":"execute","code":"x","extra":1}')
 def test_all_arms_mock(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);fixtures=root/"fixtures";generate("evaluation",fixtures);c=config();model=c["models"][0]
   for arm in "ABCD":
    actions=[{"action":"execute","code":CODE}]
    if arm!="A":actions.insert(0,{"action":"retrieve","tool":"search","arguments":{"query":"Archie"}})
    result=run_trial(c,model,{"arm":arm,"task":"archie","repeat":1},fixtures,root/arm,MockProvider(actions),MockSandbox(),MockRetrieval() if arm!="A" else None)
    self.assertEqual(result["status"],"awaiting_review");self.assertEqual(result["scientific_points"],30);self.assertIsNone(result["score"])
    self.assertEqual(read(root/arm/"trial.json")["retrieval_calls"],int(arm!="A"))
   denied=run_trial(c,model,{"arm":"A","task":"archie","repeat":2},fixtures,root/"denied",MockProvider([{"action":"retrieve","tool":"search","arguments":{"query":"Archie"}}]),MockSandbox())
   self.assertEqual(denied["status"],"invalid_trial");self.assertEqual(denied["reason"],"arm_retrieval_violation")
 def test_http_adapter_protocol(self):
  with patch("adapters.request",return_value=({"model":"mock-v1","choices":[{"message":{"content":"hello"}}],"usage":{"prompt_tokens":10,"completion_tokens":3,"total_tokens":13}},{})):
   self.assertEqual(ChatAdapter(config()["models"][0]).complete([],50,2),("hello",10,3,"mock-v1"))
  m=MCPAdapter({"url":"http://localhost:8080"})
  replies=[({"id":1,"result":{"protocolVersion":"2025-03-26"}},{"Mcp-Session-Id":"test"}),(None,{}),({"id":3,"result":{"content":[]}}, {})]
  with patch("adapters.request",side_effect=replies) as call:
   self.assertEqual(m.search("get_task_knowledge",{"task_id":"water_saturation"},2),{"content":[]})
   self.assertEqual(call.call_args_list[2].args[2]["Mcp-Session-Id"],"test")
  with self.assertRaises(ValueError):m.search("get_benchmark_results",{},1)
 def test_native_search_adapters(self):
  with patch.dict(os.environ,{"TEST_KEY":"fake"}):
   with patch("adapters.request",return_value=({"web":{"results":[{"title":"docs","url":"https://example.com","description":"sample"},{"url":"https://github.com/santoshdhubia/PetroTechRadar"}]}},{})) as req:
    result=BraveAdapter({"key_env":"TEST_KEY"}).search("search",{"query":"LAS parsing"},1)
    self.assertEqual(len(result["results"]),1)
    self.assertIn("X-Subscription-Token",req.call_args.kwargs["headers"])
   with patch("adapters.request",return_value=({"items":[{"repository":{"private":False,"full_name":"owner/repo"},"path":"api.py","sha":"abc","text_matches":[{"fragment":"def read():"}]},{"repository":{"private":True,"full_name":"owner/private"}}]},{})):
    result=GitHubCodeAdapter({"key_env":"TEST_KEY"}).search("search",{"query":"read las"},1)
    self.assertEqual(len(result["results"]),1)
    self.assertEqual(result["results"][0]["snippets"],["def read():"])
 @unittest.skipUnless(os.environ.get("PETROBENCH_TEST_IMAGE"),"Docker integration enabled separately")
 def test_real_sandbox(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);fixtures=root/"fixture";generate("evaluation",fixtures)
   code=root/"candidate.py";code.write_text(CODE)
   sandbox=DockerSandbox(os.environ["PETROBENCH_TEST_IMAGE"])
   r=sandbox.execute(code,fixtures/"inputs/archie",root/"output",20);self.assertTrue(r["success"],r)
   self.assertTrue((root/"output/output.json").is_file())
   code.write_text("""import os, json, socket
from pathlib import Path
assert os.getuid()!=0
assert 'GITHUB_TOKEN' not in os.environ
assert not Path('/input/../answers').exists()
assert not Path('/var/run/docker.sock').exists()
try:
 Path('/input/illegal').write_text('x')
except OSError:pass
else:raise AssertionError('input writable')
try:
 socket.create_connection(('1.1.1.1',443),timeout=1)
except OSError:pass
else:raise AssertionError('network enabled')
Path('/work/output.json').write_text(json.dumps({'isolated':True}))
""")
   r=sandbox.execute(code,fixtures/"inputs/archie",root/"isolation",20);self.assertTrue(r["success"],r)
   self.assertEqual(read(root/"isolation/output.json"),{"isolated":True})
   code.write_text("while True: pass")
   r=sandbox.execute(code,fixtures/"inputs/archie",root/"timeout",2);self.assertFalse(r["success"])
if __name__=="__main__":unittest.main()
