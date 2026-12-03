#!/usr/bin/env python3
"""Fictional offline speech test. Only fixed model files are fetched, no APIs."""
import hashlib,json,os,platform,shutil,sys,urllib.request,wave
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'pipeline'))
import bryce_voice as voice
import local_english_aligner as aligner

# The only content is the fixed fictional fixture. Print independent output on
# failure so the hosted test can be diagnosed without weakening equality.
_original_checked_text = aligner.checked_text
def _fictional_diagnostic_check(script, recognized):
 try:
  return _original_checked_text(script, recognized)
 except ValueError:
  print("Fictional expected:", script, flush=True)
  print("Fictional recognized:", recognized, flush=True)
  raise
aligner.checked_text = _fictional_diagnostic_check

SCRIPT=('A fictional company has introduced a new AI model. The reported update includes four features. '
        'This is a private test, not a news report. We check sources before sharing the facts.')
BASES={
 'voice':'https://huggingface.co/rhasspy/piper-voices/resolve/e70533d22ac02da609b7427dd1a8bd5349295e98/en/en_US/bryce/medium/',
 'asr':'https://huggingface.co/Systran/faster-whisper-base.en/resolve/3d3d5dee26484f91867d81cb899cfcf72b96be6c/',
 'ctc':'https://huggingface.co/Xenova/wav2vec2-base-960h/resolve/a19f851b3d42865797e410752b4c570c871e4825/',
}

def download(root,name,url,expected):
 root.mkdir(parents=True,exist_ok=True); path=root/name
 def digest(p):
  h=hashlib.sha256()
  with p.open('rb') as f:
   for data in iter(lambda:f.read(1024*1024),b''):h.update(data)
  return h.hexdigest()
 if path.is_file() and not path.is_symlink() and digest(path)==expected:return
 if path.exists() or path.is_symlink():raise ValueError('Model file exists but hash is wrong; remove the private test folder before trying again')
 part=root/(name+'.partial')
 if part.exists() or part.is_symlink():raise ValueError('Incomplete model file exists; remove the private test folder before trying again')
 print('Downloading',name,'from the pinned public model revision...',flush=True)
 try:
  req=urllib.request.Request(url,headers={'User-Agent':'Storycut-private-check/1'})
  with urllib.request.urlopen(req,timeout=180) as r, part.open('xb') as f:
   total=0
   while chunk:=r.read(1024*1024):
    total+=len(chunk)
    if total>400*1024*1024:raise ValueError('Model download exceeds safety size')
    f.write(chunk)
  if digest(part)!=expected:raise ValueError('Model SHA-256 did not match; test stopped')
  part.rename(path)
 finally:
  if part.is_file() and not part.is_symlink():part.unlink()

def main():
 # Ephemeral workspace on a standard GitHub runner; no publishing calls.
 if not os.environ.get('RUNNER_TEMP'):raise RuntimeError('RUNNER_TEMP must be set')
 root=Path(os.environ['RUNNER_TEMP'])/'storycut-fictional-check'
 root.mkdir(parents=True,exist_ok=True)
 vm=root/'models/voice';am=root/'models/asr';cm=root/'models/ctc'
 for name,h in voice.HASHES.items():download(vm,name,BASES['voice']+name,h)
 for name,h in aligner.ASR_HASHES.items():download(am,name,BASES['asr']+name,h)
 for name,h in aligner.CTC_HASHES.items():download(cm,name,BASES['ctc']+('onnx/model_quantized.onnx' if name=='model.onnx' else name),h)
 print('Creating private fictional narration locally...',flush=True)
 data=voice.synthesize(SCRIPT,python=sys.executable,model_dir=vm)
 audio=root/'private-fictional-test.wav';audio.write_bytes(data)
 print('Independently checking speech and word timings locally...',flush=True)
 result=aligner.align(audio,SCRIPT,asr_model_dir=am,ctc_model_dir=cm)
 result.update({'status':'private_test_passed','script':SCRIPT,'os':platform.system(),'machine':platform.machine(),
                'voice':'Piper Bryce','speed':'approximately 1.16x','publication_attempted':False,
                'production_ready':False,'scheduler_enabled':False})
 (root/'private-test-result.json').write_text(json.dumps(result,indent=2),encoding='utf8')
 print('Rendering and checking a fictional portrait video...',flush=True)
 import render_fictional
 rendered=render_fictional.render(root,audio,result)
 print('FICTIONAL VIDEO TECHNICAL QC:',json.dumps(rendered,sort_keys=True),flush=True)
 print('\nPRIVATE TEST PASSED: local voice and independent transcript matched.')
 print('No Instagram post, schedule, login or paid API call was made.')
 print('This does not prove caption sync or authorize live production.')
 print('Fictional diagnostic only; no production or publishing.')
 print('Test files remain on the ephemeral runner; no artifacts uploaded.')

if __name__=='__main__':
 try:main()
 except Exception as exc:
  print('\nPRIVATE TEST STOPPED:',str(exc)[:400],file=sys.stderr)
  print('No Instagram post or scheduled automation was started.',file=sys.stderr)
  raise SystemExit(1)
