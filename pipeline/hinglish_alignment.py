"""Conservative mixed Hindi/English speech alignment prototype.

Uses multilingual Whisper rather than base.en. Text matching preserves Hindi
letters and marks; it does not assume Romanized Hindi and Devanagari are
interchangeable. Recognition quality and factual support still require genuine
human QC. Not connected to live production.
"""
import difflib,math,re,subprocess,unicodedata
from pathlib import Path
import imageio_ffmpeg

def normalized(text):
 text=unicodedata.normalize('NFKC',text).casefold()
 return ''.join(ch for ch in text if unicodedata.category(ch)[0] in ('L','M','N'))

def numbers(text):
 def convert(m):
  return ''.join(str(unicodedata.decimal(c)) for c in m.group())
 return [convert(m) for m in re.finditer(r'\d+',unicodedata.normalize('NFKC',text))]

def check_words(script,words,duration):
 if not isinstance(script,str) or not script.strip() or len(script)>5000:raise ValueError('Invalid script')
 if not isinstance(words,list) or not words or type(duration) not in (float,int) or not math.isfinite(duration) or duration<=0:raise ValueError('Invalid transcription')
 out=[];last=0
 for w in words:
  text=w.get('text') if isinstance(w,dict) else None;a=w.get('start') if isinstance(w,dict) else None;b=w.get('end') if isinstance(w,dict) else None
  if not isinstance(text,str) or not text.strip() or type(a) not in (float,int) or type(b) not in (float,int) or not all(map(math.isfinite,(a,b))) or a<last-0.05 or b<a or b>duration+0.25:raise ValueError('Invalid word timing')
  out.append({'text':text.strip(),'start':float(a),'end':float(b)});last=b
 expected=normalized(script);actual=normalized(' '.join(x['text'] for x in out))
 if not expected or not actual:raise ValueError('Empty transcription')
 ratio=difflib.SequenceMatcher(a=expected,b=actual,autojunk=False).ratio()
 if ratio<0.95 or numbers(script)!=numbers(' '.join(x['text'] for x in out)):raise ValueError('Hinglish narration does not closely match supplied script')
 return {'words':out,'match_ratio':round(ratio,4),'duration':round(duration,3),'notice':'Mixed-language ASR and timings are approximate; human source, pronunciation, audio and visual QC remain necessary.'}

def align(path,script):
 import numpy as np
 from faster_whisper import WhisperModel
 path=Path(path)
 if not path.is_file() or not 0<path.stat().st_size<=50*1024*1024:raise ValueError('Invalid audio file')
 try:
  data=subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),'-v','error','-i',str(path),'-ar','16000','-ac','1','-f','f32le','pipe:1'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=120).stdout
 except (OSError,subprocess.SubprocessError):raise RuntimeError('Audio decoding failed') from None
 audio=np.frombuffer(data,dtype='<f4')
 if not 0<len(audio)<=16000*180:raise ValueError('Audio duration invalid')
 model=WhisperModel('base',device='cpu',compute_type='int8')
 segs,_=model.transcribe(audio,beam_size=3,word_timestamps=True,vad_filter=False)
 words=[{'text':w.word.strip(),'start':float(w.start),'end':float(w.end)} for seg in segs for w in (seg.words or []) if w.word.strip()]
 return check_words(script,words,len(audio)/16000)
