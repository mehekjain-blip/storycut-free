import copy,datetime as dt,io,json,pathlib,sys,unittest,urllib.error
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'pipeline'))
import automated_source_verification as a

class SourceCheckTests(unittest.TestCase):
 def setUp(self):
  self.now=dt.datetime(2026,11,28,12,tzinfo=dt.timezone.utc)
  self.p={'source_url':'https://deepmind.google/blog/test','final_url':'https://deepmind.google/blog/test','source_sha256':'a'*64,'publication_metadata':['2026-11-28T08:00:00Z'],'paragraphs':['Google announced a new AI model today for researchers.']}
  self.r={'source_url':'https://techcrunch.com/test','final_url':'https://techcrunch.com/test','source_sha256':'b'*64,'publication_metadata':['2026-11-28T10:00:00Z'],'paragraphs':['Google announced a new AI model, according to the company.']}
  self.result={'claims':[{'claim':'Google announced a new AI model for researchers.','primary_quote':'Google announced a new AI model today for researchers.','report_quote':'Google announced a new AI model, according to the company.'}]}
 def check(self):return a.check(self.p,self.r,self.result,now=self.now,slot=2)
 def test_pass_is_machine_only_and_not_publication(self):
  x=self.check();self.assertEqual(x['status'],'machine_corroborated_candidate');self.assertFalse(x['human_reviewed']);self.assertFalse(x['publication_authorized']);self.assertFalse(x['independent_fact_check'])
 def test_source_url_security(self):
  for bad in ['https://techcrunch.com.evil.test/x','http://techcrunch.com/x','https://x@techcrunch.com/x','https://techcrunch.com:8443/x','https://techcrunch.com/x#fragment']:
   with self.subTest(bad=bad):
    r=copy.deepcopy(self.r);r['source_url']=r['final_url']=bad
    with self.assertRaises(ValueError):a.check(self.p,r,self.result,now=self.now,slot=2)
 def test_fetch_refuses_untrusted_hosts_before_network(self):
  def never(*a,**k):raise AssertionError('Network should not be called')
  with self.assertRaises(ValueError):a.fetch_dossier('https://techcrunch.com.evil.test/story',allowed_hosts=a.REPORT_HOSTS,transport=never)
 def test_redirect_disallowed(self):
  self.r['source_url']='https://techcrunch.com/other'
  with self.assertRaises(ValueError):self.check()
 def test_source_digests_required(self):
  self.p['source_sha256']='bad'
  with self.assertRaises(ValueError):self.check()
 def test_both_quotes_must_be_exact(self):
  for k in ('primary_quote','report_quote'):
   r=copy.deepcopy(self.result);r['claims'][0][k]='A fabricated quotation not present on the source.'
   with self.assertRaises(ValueError):a.check(self.p,self.r,r,now=self.now,slot=2)
 def test_missing_or_conflicting_timestamps(self):
  for stamps in ([],['2026-11-28'],['2026-11-28T10:00:00'],['2026-11-28T10:00:00Z','2026-11-28T11:00:00Z']):
   self.r['publication_metadata']=stamps
   with self.assertRaises(ValueError):self.check()
 def test_future_report_and_future_primary(self):
  for doc in (self.p,self.r):
   old=doc['publication_metadata'];doc['publication_metadata']=['2026-11-28T13:00:00Z']
   with self.assertRaises(ValueError):self.check()
   doc['publication_metadata']=old
 def test_report_before_primary_fails(self):
  self.r['publication_metadata']=['2026-11-28T07:00:00Z']
  with self.assertRaises(ValueError):self.check()
 def test_evening_accepts_sourced_background(self):
  self.p['publication_metadata']=['2026-11-27T10:00:00Z']
  self.assertEqual(self.check()['status'],'machine_corroborated_candidate')
 def test_boundary_in_ist_not_utc(self):
  self.p['publication_metadata']=['2026-11-27T19:00:00Z']
  self.assertEqual(self.check()['status'],'machine_corroborated_candidate')
 def test_empty_duplicate_and_malformed_rejected(self):
  for result in ({'claims':[]},{'claims':[self.result['claims'][0],self.result['claims'][0]]},{'claims':[{'claim':'x'}]},{'claims':self.result['claims'],'extra':True}):
   with self.assertRaises(ValueError):a.check(self.p,self.r,result,now=self.now,slot=2)
 def test_no_unaware_clock(self):
  with self.assertRaises(ValueError):a.check(self.p,self.r,self.result,now=dt.datetime(2026,11,28),slot=2)
 def test_morning_must_be_recent(self):
  self.p['publication_metadata']=['2026-10-01T10:00:00Z']
  with self.assertRaises(ValueError):a.check(self.p,self.r,self.result,now=self.now,slot=1)
 def test_assessment_failure_categories_do_not_leak_raw_model_content(self):
  class Resp:
   def __init__(self,body):self.body=body
   def __enter__(self):return io.StringIO(json.dumps(self.body))
   def __exit__(self,*a):pass
  for body,expected in [({},'no usable candidate'),({'candidates':[{'finishReason':'MAX_TOKENS'}]},'incomplete: MAX_TOKENS'),({'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':'secret invalid json'}]}}]},'missing or invalid JSON text')]:
   with self.subTest(expected=expected):
    with self.assertRaises(RuntimeError) as err:a.request_assessment(self.p,self.r,'test',transport=lambda *args,**kw:Resp(body))
    self.assertIn(expected,str(err.exception));self.assertNotIn('secret',str(err.exception))
 def test_assessment_quota_remains_distinct_no_retry(self):
  calls=[]
  def limited(req,timeout):
   calls.append(1);raise urllib.error.HTTPError('https://example.invalid',429,'rate limited',None,None)
  with self.assertRaises(a.SourceQuotaError):a.request_assessment(self.p,self.r,'test',transport=limited)
  self.assertEqual(len(calls),1)
if __name__=='__main__':unittest.main()


def test_rolling_24_hour_boundary():
 now=dt.datetime(2026,11,28,12,tzinfo=dt.timezone.utc)
 assert a.eligible_primary(now-dt.timedelta(hours=24),now,1)
 assert not a.eligible_primary(now-dt.timedelta(hours=24,seconds=1),now,1)
 assert not a.eligible_primary(now+dt.timedelta(seconds=1),now,2)
 assert a.eligible_primary(now-dt.timedelta(days=365),now,2)

def test_undated_ceo_essay_requires_fresh_independent_report_without_inventing_time():
 now=dt.datetime(2026,12,1,6,0,tzinfo=dt.timezone.utc)
 p={'source_url':'https://darioamodei.com/post/example','final_url':'https://darioamodei.com/post/example','source_sha256':'a'*64,'publication_metadata':[],'paragraphs':['Anthropic delayed pretraining its next model by at least six weeks.']}
 r={'source_url':'https://www.theverge.com/ai/example','final_url':'https://www.theverge.com/ai/example','source_sha256':'b'*64,'publication_metadata':['2026-11-30T15:10:00Z'],'paragraphs':['Anthropic delayed pretraining its next model by at least six weeks.']}
 result={'claims':[{'claim':'Anthropic said it delayed pretraining by six weeks.','primary_quote':p['paragraphs'][0],'report_quote':r['paragraphs'][0]}]}
 packet=a.check(p,r,result,now=now,slot=1)
 assert packet['primary_published'] is None and packet['report_published']=='2026-11-30T15:10:00+00:00'
 with unittest.TestCase().assertRaises(ValueError):a.check(p,r,result,now=now+dt.timedelta(days=1),slot=1)
 with unittest.TestCase().assertRaises(ValueError):a.check(p,r,result,now=now,slot=2)
 p['source_url']=p['final_url']='https://openai.com/index/example'
 with unittest.TestCase().assertRaises(ValueError):a.check(p,r,result,now=now,slot=1)

def test_undated_primary_can_be_rechecked_without_asserting_publication_time():
 import machine_evidence_binding as binding
 now=dt.datetime(2026,12,1,6,tzinfo=dt.timezone.utc)
 p={'source_url':'https://darioamodei.com/post/test','final_url':'https://darioamodei.com/post/test','source_sha256':'a'*64,'publication_metadata':[],'paragraphs':['Anthropic delayed pretraining its next model by at least six weeks.']}
 r={'source_url':'https://www.theverge.com/ai/test','final_url':'https://www.theverge.com/ai/test','source_sha256':'b'*64,'publication_metadata':['2026-11-30T16:00:00Z'],'paragraphs':['Anthropic delayed pretraining its next model by at least six weeks.']}
 result={'claims':[{'claim':'Anthropic delayed pretraining by six weeks.','primary_quote':p['paragraphs'][0],'report_quote':r['paragraphs'][0]}]}
 candidate=a.check(p,r,result,now=now,slot=1)
 candidate.update({'story_id':'story-1','slot':1,'assessment_provider':'gemini'})
 checked,assessed=binding.check_sources(candidate,p,r,now=now+dt.timedelta(seconds=1),slot=1)
 assert checked['primary_published'] is None and checked['claims']==candidate['claims']
