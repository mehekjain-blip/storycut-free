"""EXPERIMENTAL PRIVATE-ONLY independent speech text + CTC timing verifier.

Faster-Whisper provides an independent transcript. Only if the entire transcript
matches the supplied script exactly is that transcript acoustically aligned by
a separate CTC model. The aligner cannot verify speech content on its own.
Requires pre-provisioned pinned model files; makes no network or publication call.
Current scope intentionally rejects digits, contractions and non-ASCII words.
Not a production gate, and no calibration or real-news qualification is claimed.
"""
import dataclasses,hashlib,importlib.util,io,os,re,sys,types,wave
from pathlib import Path
import numpy as np
import hinglish_alignment as ha
import hinglish_token_equivalence as he
import openmotion_render_adapter as render

ASR_HASHES={
 'model.bin':'2a166925539a16005f14ff328359f9b9adb9dc4fb631bb3b227526862e93e2ef',
 'config.json':'f3bc3821e9fc76a27bae538e11ae5b677dcdd352b4600429ce7951d398569aeb',
 'tokenizer.json':'929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df',
 'vocabulary.txt':'ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf'}
CTC_HASHES={
 'model.onnx':'cd5040c147381580ed73258143dd8e0c28e800a09e74ee42ee2b3e8cb4d760a3',
 'vocab.json':'4178db26b3c7570f6a47f14ac6a1c7b32950b8c2800fb097287e53776934f1c5'}
CTC_SOURCE=Path(__file__).resolve().parent/'external-ctc/upstream_align.py'
CTC_SOURCE_HASH='3f254817708289be7bf0a8a2a74d47445084cfe70380b41368c2e10faddd73c3'
MAX_WAV=20*1024*1024


def verify_files(root,manifest):
 root=Path(root)
 for name,expected in manifest.items():
  path=root/name
  if path.is_symlink() or not path.is_file():raise ValueError('Pinned speech model missing')
  h=hashlib.sha256()
  with path.open('rb') as f:
   for part in iter(lambda:f.read(1048576),b''):h.update(part)
  if h.hexdigest()!=expected:raise ValueError('Pinned speech model hash mismatch')


def checked_text(script,recognized):
 if not isinstance(script,str) or not script.strip() or len(script)>2000:raise ValueError('Invalid script')
 if ha.normalized(script)!=ha.normalized(recognized) or he.semantic_stream(script)!=he.semantic_stream(recognized):raise ValueError('Independent transcript differs from script')
 # The experimental CTC model has a letter vocabulary. Never silently drop
 # numbers, contractions, symbols or unsupported characters from timing.
 if not all(re.fullmatch(r'[A-Za-z]+[.,!?;:]*',w) for w in script.split()):raise ValueError('Unsupported token in private CTC alignment')


@dataclasses.dataclass
class Word:
 text:str
 start:float
 end:float
 probability:float


def _ctc_module():
 if not CTC_SOURCE.is_file() or hashlib.sha256(CTC_SOURCE.read_bytes()).hexdigest()!=CTC_SOURCE_HASH:raise ValueError('Pinned alignment code missing or changed')
 # These import stubs satisfy upstream application dependencies; they do not
 # inject transcript or model outputs. This module is private and not deployed.
 for name in ('clipforge','clipforge.analysis','clipforge.media'):
  if name not in sys.modules:
   mod=types.ModuleType(name);mod.__path__=[];sys.modules[name]=mod
 transcribe=types.ModuleType('clipforge.analysis.transcribe');transcribe.Word=Word;sys.modules[transcribe.__name__]=transcribe
 config=types.ModuleType('clipforge.config');config.get_settings=lambda:None;sys.modules[config.__name__]=config
 media=types.ModuleType('clipforge.media.ffmpeg');media.Cancelled=type('Cancelled',(Exception,),{});sys.modules[media.__name__]=media
 spec=importlib.util.spec_from_file_location('storycut_private_ctc_upstream',CTC_SOURCE)
 module=importlib.util.module_from_spec(spec);sys.modules[spec.name]=module;spec.loader.exec_module(module)
 return module


def align(path,script,*,asr_model_dir,ctc_model_dir):
 verify_files(asr_model_dir,ASR_HASHES);verify_files(ctc_model_dir,CTC_HASHES)
 p=Path(path)
 if not p.is_file() or not 0<p.stat().st_size<=MAX_WAV:raise ValueError('Invalid private audio')
 raw=p.read_bytes();digest=hashlib.sha256(raw).hexdigest()
 try:
  with wave.open(io.BytesIO(raw),'rb') as w:
   channels,width,rate,n=w.getnchannels(),w.getsampwidth(),w.getframerate(),w.getnframes()
   if channels!=1 or width!=2 or rate!=22050 or not 0<n/rate<=120 or w.getcomptype()!='NONE':raise ValueError('Invalid private WAV')
   pcm=w.readframes(n)
   if len(pcm)!=n*2:raise ValueError('Truncated private WAV')
 except (wave.Error,EOFError,ZeroDivisionError):raise ValueError('Invalid private WAV') from None
 samples=np.frombuffer(pcm,dtype='<i2').astype(np.float32)/32768
 samples=np.interp(np.arange(round(len(samples)*16000/rate))*rate/16000,np.arange(len(samples)),samples).astype(np.float32)
 from faster_whisper import WhisperModel
 model=WhisperModel(os.fspath(asr_model_dir),device='cpu',compute_type='int8',cpu_threads=2,local_files_only=True)
 # The independent transcript must come from Whisper's full segment text, not
 # its optional word-timestamp reconstruction: the latter can duplicate tokens
 # at segment boundaries. We do not remove words or guess corrections. Acoustic
 # word times are generated separately by CTC only after exact equality.
 segments,_=model.transcribe(samples,language='en',beam_size=5,word_timestamps=False,condition_on_previous_text=False,vad_filter=False)
 spoken=' '.join(s.text.strip() for s in segments)
 del model
 checked_text(script,spoken)
 words=[Word(text,0.0,0.0,0.0) for text in spoken.split()]
 if not words or len(words)>400 or not all(re.fullmatch(r'[A-Za-z]+[.,!?;:]*',w.text) for w in words):raise ValueError('Unsupported recognized word')
 ctc=_ctc_module();session,vocab=ctc._load(str(ctc_model_dir));tokens=[]
 for w in words:
  letters=ctc.letters_of(w.text,vocab)
  if not letters:raise ValueError('Unalignable speech token')
  tokens+=([vocab['|']] if tokens else [])+letters
 logits=ctc.emissions(session,samples);spans=ctc.best_path(logits,tokens,ctc.blank_id(vocab),vocab['|'])
 confidence=ctc.path_confidence(logits,tokens,spans) if spans else 0.0
 if confidence<0.15:raise ValueError('Acoustic match below experimental floor')
 aligned=ctc.align_segment(session,vocab,samples,ctc.Segment(start=0.,end=n/rate,words=words))
 if aligned is None:raise ValueError('Acoustic alignment rejected')
 out=[{'text':w.text,'start':float(w.start),'end':float(w.end)} for w in aligned]
 checked=ha.check_words(script,out,n/rate);render.caption_groups(out)
 if hashlib.sha256(p.read_bytes()).hexdigest()!=digest:raise ValueError('Audio changed during speech verification')
 return {'words':out,'match_ratio':checked['match_ratio'],'audio_sha256':digest,'comparison':'exact',
  'speech_provider':'local_faster_whisper_base_en','timing_provider':'local_wav2vec2_ctc',
  'ctc_path_confidence':confidence,'notice':'Private experiment. CTC assumes the independently recognized transcript; it cannot certify speech, meaning or sync.'}
