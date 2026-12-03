"""Create an editable OpenMotion/HyperFrames portrait project from reviewed assets.

No model calls, rendering or posting. The generated project is an integration
prototype: it must pass OpenMotion's pinned native linter and visual/audio QC
before use. Provide a local GSAP distribution and its applicable license; do not
fetch scripts or generate missing footage automatically.
"""
import hashlib,html,json,math,os,re,wave
from pathlib import Path

MAX_IMAGE=12*1024*1024
MAX_AUDIO=50*1024*1024

def safe_asset(root,relative,digest,limit):
 if not isinstance(relative,str) or not relative or not isinstance(digest,str) or not re.fullmatch(r'[a-f0-9]{64}',digest):raise ValueError('Missing asset path or hash')
 root=Path(root).resolve();p=(root/relative).resolve()
 if not p.is_relative_to(root) or not p.is_file():raise ValueError('Asset outside project or missing')
 with p.open('rb') as f:data=f.read(limit+1)
 if not data or len(data)>limit or hashlib.sha256(data).hexdigest()!=digest:raise ValueError('Asset bytes do not match expected hash')
 return data

def create(root,output,config,gsap_file,gsap_license,font_file,font_license,*,source_label=None,date_label=None,captions=None):
 if any(v is not None and (not isinstance(v,str) or not v.strip() or len(v)>100 or any(ord(c)<32 for c in v)) for v in (source_label,date_label)):raise ValueError('Invalid source or date label')
 if not isinstance(config,dict) or set(config)!={'scenes','audio','audio_sha256'}:raise ValueError('Invalid project configuration')
 scenes=config['scenes']
 if not isinstance(scenes,list) or not 2<=len(scenes)<=8:raise ValueError('Require two to eight scenes')
 images=[];timeline=[];total=0.
 for scene in scenes:
  if not isinstance(scene,dict) or set(scene)!={'image','sha256','text','duration'}:raise ValueError('Invalid scene')
  text=scene['text'];duration=scene['duration']
  if not isinstance(text,str) or not 1<=len(text.strip())<=140 or any(ord(x)<32 and x not in '\n\t' for x in text):raise ValueError('Invalid scene text')
  if type(duration) not in (int,float) or not math.isfinite(duration) or not .5<=duration<=90:raise ValueError('Invalid scene duration')
  image=safe_asset(root,scene['image'],scene['sha256'],MAX_IMAGE)
  if image.startswith(b'\x89PNG\r\n\x1a\n'):ext='png'
  elif image.startswith(b'\xff\xd8\xff'):ext='jpg'
  else:raise ValueError('Only PNG and JPEG are supported')
  images.append((image,ext));timeline.append((total,float(duration),text.strip()));total+=float(duration)
 if total>180:raise ValueError('Video too long')
 if captions is None:captions=[]
 if not isinstance(captions,list) or len(captions)>1000:raise ValueError('Invalid captions')
 previous=0.
 for c in captions:
  if not isinstance(c,dict) or set(c)!={'text','start','end'}:raise ValueError('Invalid caption')
  text=c['text'];a=c['start'];b=c['end']
  if not isinstance(text,str) or not text.strip() or len(text)>80 or any(ord(x)<32 for x in text):raise ValueError('Invalid caption text')
  if type(a) not in (int,float) or type(b) not in (int,float) or not math.isfinite(a) or not math.isfinite(b) or a<previous-.001 or b<=a or b>total+.25:raise ValueError('Invalid caption timing')
  previous=b
 audio=safe_asset(root,config['audio'],config['audio_sha256'],MAX_AUDIO)
 import io
 try:
  with wave.open(io.BytesIO(audio),'rb') as w:
   actual=w.getnframes()/w.getframerate()
   if w.getcomptype()!='NONE' or not math.isfinite(actual) or abs(actual-total)>.25:raise ValueError('Narration duration does not match scenes')
 except (wave.Error,EOFError,ZeroDivisionError):raise ValueError('Invalid WAV narration') from None
 gsap=Path(gsap_file).read_bytes();license_bytes=Path(gsap_license).read_bytes()
 font=Path(font_file).read_bytes();font_license_bytes=Path(font_license).read_bytes()
 if not 1<=len(gsap)<=2_000_000 or not 1<=len(license_bytes)<=100_000:raise ValueError('GSAP distribution or license unavailable')
 if not 1<=len(font)<=5_000_000 or not 1<=len(font_license_bytes)<=100_000:raise ValueError('Devanagari font or license unavailable')
 output=Path(output)
 if output.exists():raise ValueError('Output already exists')
 output.mkdir(parents=True,exist_ok=False);(output/'assets').mkdir()
 (output/'assets'/'gsap.min.js').write_bytes(gsap);(output/'assets'/'GSAP-LICENSE.txt').write_bytes(license_bytes)
 (output/'assets'/'devanagari.ttf').write_bytes(font);(output/'assets'/'FONT-LICENSE.txt').write_bytes(font_license_bytes)
 (output/'assets'/'narration.wav').write_bytes(audio)
 clips=[];anims=[]
 for i,((data,ext),(start,duration,text)) in enumerate(zip(images,timeline),1):
  name=f'scene-{i}.{ext}';(output/'assets'/name).write_bytes(data)
  attribution=' · '.join(html.escape(v.strip()) for v in (source_label,date_label) if v)
  clips.append(f'<section id="scene-{i}" class="clip scene" data-start="{start:.3f}" data-duration="{duration:.3f}" data-track-index="{i}"><img src="assets/{name}" alt="Illustrative visual"><div class="shade"></div><div class="copy"><div class="eyebrow">STORY CUT · AI NEWS</div><h1 id="title-{i}">{html.escape(text)}</h1><p class="disclosure">{attribution}</p><p class="disclosure">AI VISUALS ARE ILLUSTRATIVE</p></div></section>')
  # The background itself moves for the entire scene, not just its opening
  # title. Alternate direction so motion continues across every scene change.
  direction=1 if i%2 else -1
  anims.append(f'tl.fromTo("#scene-{i} img",{{scale:1.06,xPercent:{-1.2*direction:.1f},yPercent:0.6}},{{scale:1.16,xPercent:{1.2*direction:.1f},yPercent:-0.6,duration:{duration:.3f},ease:"none",immediateRender:false}},{start:.3f});')
  anims.append(f'tl.fromTo("#title-{i}",{{opacity:0,y:32}},{{opacity:1,y:0,duration:0.35,ease:"power2.out",immediateRender:false}},{start:.3f});')
 caption_clips=[]
 for i,c in enumerate(captions,1):
  caption_clips.append(f'<div id="caption-{i}" class="clip caption" data-start="{c["start"]:.3f}" data-duration="{c["end"]-c["start"]:.3f}" data-track-index="15">{html.escape(c["text"].strip())}</div>')
 page='''<!doctype html><html lang="hi"><head><meta charset="UTF-8"><meta name="viewport" content="width=1080,height=1920"><script src="assets/gsap.min.js"></script><style>
@font-face{font-family:Hindi;src:url('assets/devanagari.ttf') format('truetype');font-weight:100 900}*{box-sizing:border-box}html,body{margin:0;width:1080px;height:1920px;overflow:hidden;background:#0b101b;font-family:Hindi,system-ui,sans-serif}#root,.scene{position:absolute;inset:0;width:1080px;height:1920px;overflow:hidden}.scene img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}.shade{position:absolute;inset:0;background:linear-gradient(0deg,rgba(3,7,17,.96),rgba(3,7,17,.05) 85%)}.copy{position:absolute;left:115px;right:115px;bottom:390px;color:white}.eyebrow{font-size:32px;letter-spacing:5px;color:#79ebd5;font-weight:800}h1{font-size:78px;line-height:1.16;white-space:pre-wrap;margin:35px 0}.disclosure{font-size:28px;letter-spacing:2px;opacity:.8}.caption{position:absolute;z-index:50;left:100px;right:100px;bottom:190px;text-align:center;background:#101a2aeF;color:white;border-radius:20px;padding:18px 25px;font-size:51px;line-height:1.3;font-weight:700}
</style></head><body><main id="root" data-composition-id="storycut" data-start="0" data-duration="DURATION" data-width="1080" data-height="1920">CLIPSCAPTIONS<audio id="narration" class="clip" src="assets/narration.wav" data-start="0" data-duration="DURATION" data-track-index="20"></audio></main><script>window.__timelines=window.__timelines||{};const tl=gsap.timeline({paused:true});ANIMS window.__timelines["storycut"]=tl;tl.seek(0);</script></body></html>'''
 page=page.replace('DURATION',f'{total:.3f}').replace('ANIMS',''.join(anims)).replace('CAPTIONS',''.join(caption_clips)).replace('CLIPS',''.join(clips))
 (output/'index.html').write_text(page,encoding='utf8')
 (output/'project.json').write_text(json.dumps({'title':'Story Cut','note':'Prototype: not verified for publication'},indent=2),encoding='utf8')
 return {'duration':total,'scenes':len(scenes),'width':1080,'height':1920,'publication_authorized':False}
