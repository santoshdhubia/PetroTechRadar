import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('indexer',Path(__file__).with_name('build_capability_index.py'))
idx=importlib.util.module_from_spec(spec)
spec.loader.exec_module(idx)

class IndexTests(unittest.TestCase):
 def test_ast_signature(self):
  row=idx.py_extract('src/package/api.py','def solve(x: float, /, *, tol: float=0.1) -> float:\n    """Solve a system."""\n    return x\n')[0]
  self.assertEqual(row['signature'],'solve(x: float, /, *, tol: float=0.1) -> float')
  self.assertEqual(row['source_line_start'],1)
  self.assertEqual(row['source_line_end'],3)
 def test_pin_and_source_provenance(self):
  sha='a'*40
  with patch.object(idx,'meta',return_value={'default_branch':'main','language':'Python','license':{'spdx_id':'MIT'}}),patch.object(idx,'resolve_revision',return_value=sha),patch.object(idx,'tree',return_value=[{'path':'pkg/api.py','type':'blob','sha':'b'*40,'size':80}]),patch.object(idx,'pinned_raw',return_value='def solve(x):\n    """Solve a system."""\n    return x\n') as read:
   r=idx.index('owner/repo')
   self.assertEqual(r['upstream_revision'],sha)
   self.assertEqual(r['repository_license_spdx'],'MIT')
   self.assertEqual(r['functions'][0]['source_blob_sha'],'b'*40)
   self.assertIn('/blob/'+sha+'/',r['functions'][0]['source_url'])
   self.assertFalse(r['functions'][0]['execution_verified'])
   read.assert_called_once_with('owner/repo',sha,'pkg/api.py')
 def test_truncated_tree(self):
  with patch.object(idx,'api',return_value={'truncated':True,'tree':[]}):
   with self.assertRaises(ValueError):idx.tree('owner/repo','a'*40)
 def test_revision_validation(self):
  with patch.object(idx,'api',return_value={'sha':'main'}):
   with self.assertRaises(ValueError):idx.resolve_revision('owner/repo','main')
 def test_batch_rotation(self):
  self.assertEqual(idx.select_batch(['a','b','c'],{}, {'a':'2026-01-01','b':'2026-01-02'},2),['c','a'])
 def test_failed_refresh_preserves_shard(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp); shards=root/'functions';shards.mkdir()
   repo='owner/repo'; f={'name':'old_symbol','signature':'old_symbol()','source_file':'old.py'}
   (root/'capabilities.json').write_text(json.dumps({'repositories':[{'repository':repo,'language':'Python'}]}))
   (shards/idx.shard_name(repo)).write_text(json.dumps({'repository':repo,'functions':[f]}))
   with patch.object(idx,'OUT_DIR',root),patch.object(idx,'SHARD_DIR',shards),patch.object(idx,'MODE','all'),patch.object(idx,'choose',return_value=[repo]),patch.object(idx,'index',side_effect=OSError('network')):
    idx.main()
   r=json.loads((shards/idx.shard_name(repo)).read_text())
   self.assertEqual(r['functions'],[f]);self.assertEqual(r['refresh_status'],'stale_preserved')
   self.assertIsNone(r['upstream_revision'])
 def test_catalogue_string_boolean_selection(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp)
   rows=[{'repository':'owner/active','archived':'False','tier':'Core'},{'repository':'owner/archived','archived':'True','tier':'Core'},{'repository':'owner/research','archived':False,'tier':'Research','language':'Python'}]
   (root/'radar.json').write_text(json.dumps({'repositories':rows}))
   with patch.object(idx,'OUT_DIR',root),patch.object(idx,'MODE','all'):
    self.assertEqual(idx.choose(),['owner/active','owner/research'])
  self.assertFalse(idx.is_archived('False'))
  self.assertTrue(idx.is_archived('True'))
 def test_candidate_exclusions(self):
  paths=['tests/test.py','examples/demo.py','pkg/api.py','pkg/__init__.py']
  rows=[{'path':p,'type':'blob','size':40} for p in paths]
  self.assertEqual(idx.candidates(rows),['pkg/__init__.py','pkg/api.py'])
if __name__=='__main__':unittest.main()
