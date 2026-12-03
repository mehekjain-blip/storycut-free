"""Experimental producer -> OpenMotion's HyperFrames renderer adapter.

Builds an editable portrait project from the producer's already-processed WAV,
images and alignment, then runs a local HyperFrames CLI. No network, provider,
tracker or publishing calls are made by this adapter. Actual OpenMotion Studio
integration, publisher handoff, spoken-caption fidelity and asset rights are not
established. Caller must supply locally installed dependencies and licenses.
"""
import hashlib,math,os,subprocess,tempfile
from pathlib import Path
import openmotion_project
import narration_speed

def sha(path):
 h=hashlib.sha256()
 with Path(path).open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()

def caption_groups(words):
 """Cover every supplied word; bridge only short inter-caption pauses.

 Alignment must be independently checked against the actual final audio. These
 grouping rules do not correct an inaccurate transcript or prove sync.
 """
 if not isinstance(words,list) or not words:raise ValueError('Aligned words required')
 groups=[];current=[];size=0;previous_end=0.
 for word in words:
  if not isinstance(word,dict) or not isinstance(word.get('text'),str) or not word['text'].strip():raise ValueError('Invalid aligned word')
  text=word['text'].strip();start=word.get('start');end=word.get('end')
  if len(text)>36:raise ValueError('Caption word too long')
  if type(start) not in (int,float) or type(end) not in (int,float) or not math.isfinite(start) or not math.isfinite(end) or start<0 or end<=start or start<previous_end-.05:raise ValueError('Invalid caption word timing')
  previous_end=end
  if current and (len(current)>=4 or size+1+len(text)>36):
   groups.append(current);current=[];size=0
  current.append(word);size+=len(text)+(1 if size else 0)
 if current:groups.append(current)
 captions=[]
 for i,group in enumerate(groups):
  start=group[0]['start'];end=max(w['end'] for w in group)
  if i+1<len(groups):
   next_start=groups[i+1][0]['start']
   if next_start<end:raise ValueError('Overlapping caption groups cannot cover every word')
   if next_start-end<=.35:end=next_start
  if end<=start:raise ValueError('Cannot construct timed caption')
  captions.append({'text':' '.join(w['text'].strip() for w in group),'start':start,'end':end})
 return captions

def render(images,headings,audio,durations,words,output,*,date_label,source_label,hyperframes,gsap_file,gsap_license,font_file,font_license,runner=subprocess.run,caption_clips=None,allow_known_variants=False):
 if not isinstance(images,list) or len(images)!=4 or not isinstance(headings,list) or len(headings)!=4 or not isinstance(durations,list) or len(durations)!=4:raise ValueError('Four timed scenes required')
 root=Path(output).resolve().parent;audio=Path(audio).resolve();output=Path(output).resolve()
 paths=[Path(p).resolve() for p in images]
 if output.suffix!='.mp4' or output.exists() or audio.parent!=root or any(p.parent!=root for p in paths):raise ValueError('Invalid render paths')
 if any(type(d) not in (float,int) or not math.isfinite(d) or d<.5 or d>90 for d in durations):raise ValueError('Invalid scene timing')
 if not isinstance(words,list) or not words:raise ValueError('Aligned words required')
 duration=narration_speed.info(audio.read_bytes())[2]
 if abs(sum(durations)-duration)>.25:raise ValueError('Scene timing does not match processed audio')
 boundaries=[sum(durations[:i]) for i in range(5)];scenes=[];seen=[];previous=0.
 for w in words:
  if not isinstance(w,dict) or not isinstance(w.get('text'),str) or not w['text'].strip():raise ValueError('Invalid aligned word')
  a=w.get('start');b=w.get('end')
  if type(a) not in (int,float) or type(b) not in (int,float) or not all(map(math.isfinite,(a,b))) or a<0 or a<previous-.05 or b<=a or b>duration:raise ValueError('Invalid alignment timing')
  previous=b
 for i,(p,d) in enumerate(zip(paths,durations)):
  # Match producer cuts: each word belongs to the scene containing its start.
  segment=[w['text'].strip() for w in words if boundaries[i]<=w['start']<(boundaries[i+1] if i<3 else boundaries[i+1]+.251)]
  if not segment:raise ValueError('Scene has no aligned speech')
  seen.extend(segment);scenes.append({'image':p.name,'sha256':sha(p),'text':headings[i],'duration':d})
 if seen!=[w['text'].strip() for w in words]:raise ValueError('Alignment does not partition cleanly')
 if caption_clips is None:
  captions=caption_groups(words)
 else:
  # A phrase's timing comes from its generated PCM, not ASR word timestamps.
  # The complete script still has to match independent ASR before rendering.
  import hinglish_alignment
  if not isinstance(caption_clips,list) or not caption_clips:raise ValueError('Phrase captions required')
  previous=0.
  for c in caption_clips:
   if not isinstance(c,dict) or set(c)!={'text','start','end'} or not isinstance(c['text'],str) or not c['text'].strip() or len(c['text'])>42:raise ValueError('Invalid phrase caption')
   a=c['start'];b=c['end']
   if type(a) not in (int,float) or type(b) not in (int,float) or not all(map(math.isfinite,(a,b))) or abs(a-previous)>1e-6 or b<=a or b>duration+1e-6:raise ValueError('Incomplete or invalid phrase caption coverage')
   previous=b
  if abs(previous-duration)>1e-6 or type(allow_known_variants) is not bool:raise ValueError('Phrase captions do not cover verified speech')
  caption_script=' '.join(c['text'] for c in caption_clips)
  if allow_known_variants:
   import hinglish_token_equivalence
   try:hinglish_token_equivalence.compare(caption_script,words)
   except ValueError:raise ValueError('Phrase captions do not cover verified speech') from None
  else:
   import hinglish_token_equivalence
   spoken=' '.join(w['text'] for w in words)
   if (hinglish_alignment.normalized(caption_script)!=hinglish_alignment.normalized(spoken) or
       hinglish_token_equivalence.semantic_stream(caption_script)!=hinglish_token_equivalence.semantic_stream(spoken)):
    raise ValueError('Phrase captions do not cover verified speech')
  captions=caption_clips
 config={'scenes':scenes,'audio':audio.name,'audio_sha256':sha(audio)}
 project=root/'openmotion-project'
 openmotion_project.create(root,project,config,gsap_file,gsap_license,font_file,font_license,source_label=source_label,date_label=date_label,captions=captions)
 cli=Path(hyperframes).resolve()
 if not cli.is_file():raise ValueError('Local HyperFrames executable unavailable')
 # Rendering and browser child processes do not need publisher/API tokens.
 # Restrict inherited environment rather than handing every secret to Node.
 env={k:os.environ[k] for k in ('PATH','HOME','LANG','LC_ALL','TMPDIR','XDG_CACHE_HOME','CHROME_PATH','PUPPETEER_EXECUTABLE_PATH') if k in os.environ}
 env['HF_SEGMENTED_CAPTURE']='false';env['HYPERFRAMES_EXTRACT_CACHE_DIR']=str(root/'hf-frame-cache')
 # Chrome's profile uses a Unix-domain socket with a short path limit. A
 # project-local TMPDIR can exceed it on GitHub's deeply nested workspace.
 # Use a fresh mode-0700 system temporary directory and remove it after use.
 # Never trust an inherited TMPDIR or pass provider credentials to children.
 with tempfile.TemporaryDirectory(prefix='sc-hf-',dir='/tmp') as tmpdir:
  env['TMPDIR']=tmpdir
  # The resolved executable uses env node; caller supplies pinned local Node.
  def run(args,timeout):
   try:r=runner(args,capture_output=True,text=True,timeout=timeout,env=env)
   except (OSError,subprocess.SubprocessError):raise RuntimeError('OpenMotion engine failed') from None
   if r.returncode!=0:raise RuntimeError('OpenMotion engine '+args[1]+' failed')
   return r
  run([str(cli),'check',str(project),'--samples','3'],120)
  run([str(cli),'render',str(project),'-o',str(output),'--fps','24','--workers','1','--low-memory-mode'],600)
 if not output.is_file() or not output.stat().st_size:raise RuntimeError('OpenMotion render missing')
 return sum(durations)
