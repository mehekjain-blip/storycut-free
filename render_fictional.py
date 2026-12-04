"""Render a fictional portrait diagnostic; never research, upload, or publish.

Inputs must be the same final narration and the independently checked CTC
alignment. The output is ephemeral and is not a publication-approved reel.
"""
import hashlib, math, shutil, subprocess, wave
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import openmotion_render_adapter
import illustrative_visuals
import video_qc


def _timestamp(value):
    if not isinstance(value,(float,int)) or not math.isfinite(value) or value<0:raise ValueError('Invalid caption timestamp')
    n=round(value*100)
    return f'{n//360000}:{(n//6000)%60:02d}:{(n//100)%60:02d}.{n%100:02d}'


def _run(args,timeout=300):
    try:proc=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False)
    except (OSError,subprocess.SubprocessError):raise RuntimeError('Renderer could not run') from None
    if proc.returncode!=0:raise RuntimeError('Renderer failed: '+proc.stderr.decode('utf8','replace')[-1200:])
    return proc.stdout


def _captions(words,duration):
    captions=openmotion_render_adapter.caption_groups(words)
    header='''[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 2\nScaledBorderAndShadow: yes\n[V4+ Styles]\nFormat: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\nStyle: Caption,DejaVu Sans,55,&H00FFFFFF,&H00FFFFFF,&H99110A27,&H99110A27,-1,0,0,0,100,100,0,0,3,16,0,2,90,90,350,1\n[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n'''
    lines=[]
    for c in captions:
        a,b=c['start'],c['end']; text=c['text']
        if not 0<=a<b<=duration or any(x in text for x in ('\\','{','}','\n','\r')):raise ValueError('Unsafe caption')
        start,end=_timestamp(a),_timestamp(b)
        if start==end:raise ValueError('Caption too short after timestamp conversion')
        lines.append(f'Dialogue: 0,{start},{end},Caption,,0,0,0,,{text}\n')
    return header+''.join(lines)


def _panel(path,index,*,candidate=False):
    illustrative_visuals.background(3101+index,path)
    img=Image.open(path).convert('RGB'); d=ImageDraw.Draw(img,'RGBA')
    regular='/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
    bold='/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
    title=ImageFont.truetype(bold,82); small=ImageFont.truetype(regular,35)
    d.rounded_rectangle((60,260,1020,660),radius=45,fill=(9,10,42,200),outline=(180,228,255,220),width=3)
    if candidate:
        d.text((100,305),'STORY CUT',font=title,fill=(255,255,255,255))
        d.text((100,405),('THE UPDATE','THE CONTEXT','THE DETAILS','WHY IT MATTERS')[index],font=title,fill=(255,255,255,255))
        d.text((100,550),'AI VISUALS ARE ILLUSTRATIVE',font=small,fill=(160,255,224,255))
    else:
        d.text((100,305),'FICTIONAL',font=title,fill=(255,255,255,255))
        d.text((100,405),'SPEECH TEST',font=title,fill=(255,255,255,255))
        d.text((100,550),f'SCENE {index+1}  /  NOT NEWS',font=small,fill=(160,255,224,255))
    img.save(path)


def _motion(ffmpeg,clip,duration):
    # Compare the decoded upper-background region at two distinct times in
    # every scene; captions cannot create a false motion pass. This is only a
    # low-cost movement check, not an assessment of visual quality.
    if duration<1.2:raise ValueError('Scene too short for movement check')
    def frame(t):
        return _run([ffmpeg,'-hide_banner','-loglevel','error','-ss',str(t),'-i',str(clip),'-frames:v','1','-vf','crop=1080:180:0:0,scale=120:20,format=rgb24','-f','rawvideo','pipe:1'],120)
    first=frame(.2);second=frame(duration-.2)
    if len(first)!=120*20*3 or len(first)!=len(second):raise ValueError('Movement frame missing')
    delta=sum(abs(a-b) for a,b in zip(first,second))/len(first)
    if delta<0.10:raise ValueError('Scene motion below diagnostic threshold')
    return round(delta,3)


def render(root,audio,alignment,*,candidate=False):
    if type(candidate) is not bool:raise ValueError('Invalid render mode')
    root=Path(root).resolve();audio=Path(audio).resolve()
    if root not in audio.parents or not audio.is_file():raise ValueError('Narration must be in test folder')
    if not isinstance(alignment,dict) or alignment.get('comparison')!='exact':raise ValueError('Exact independent alignment required')
    if hashlib.sha256(audio.read_bytes()).hexdigest()!=alignment.get('audio_sha256'):raise ValueError('Audio/alignment hash mismatch')
    with wave.open(str(audio),'rb') as w:duration=w.getnframes()/w.getframerate()
    words=alignment.get('words')
    if not isinstance(words,list) or len(words)<8 or not 10<=duration<=90:raise ValueError('Invalid speech length')
    cuts=[0.]+[float(words[(i*len(words))//4]['start']) for i in range(1,4)]+[duration]
    if any(not math.isfinite(x) for x in cuts) or any(b-a<1.2 for a,b in zip(cuts,cuts[1:])):raise ValueError('Invalid scene boundaries')
    ffmpeg=shutil.which('ffmpeg')
    if not ffmpeg:raise ValueError('System ffmpeg is missing')
    captions=root/'captions.ass';captions.write_text(_captions(words,duration),encoding='utf8')
    clips=[];motion=[]
    for i,(start,end) in enumerate(zip(cuts,cuts[1:])):
        path=root/f'fictional-scene-{i}.png';_panel(path,i,candidate=candidate);clip=root/f'fictional-clip-{i}.mp4'; clips.append(clip)
        frames=round((end-start)*24)
        filt="zoompan=z='min(pzoom+0.00030,1.30)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=24,format=yuv420p"
        _run([ffmpeg,'-hide_banner','-loglevel','error','-loop','1','-i',str(path),'-vf',filt,'-frames:v',str(frames),'-c:v','libx264','-preset','ultrafast','-crf','23','-threads','2','-y',str(clip)],300)
        motion.append(_motion(ffmpeg,clip,(end-start)))
    concat=root/'fictional-concat.txt';concat.write_text(''.join("file '"+str(p)+"'\n" for p in clips),encoding='utf8')
    joined=root/'fictional-video.mp4';_run([ffmpeg,'-hide_banner','-loglevel','error','-f','concat','-safe','0','-i',str(concat),'-c','copy','-y',str(joined)],120)
    final=root/'fictional-reel.mp4';
    # Path is a fixed runner temporary path, not arbitrary external content.
    if any(c in str(captions) for c in "':,[]\\\n\r"):raise ValueError('Unsafe caption file path')
    _run([ffmpeg,'-hide_banner','-loglevel','error','-i',str(joined),'-i',str(audio),'-vf','ass='+str(captions),'-c:v','libx264','-preset','veryfast','-crf','21','-threads','2','-c:a','aac','-b:a','128k','-shortest','-movflags','+faststart','-y',str(final)],480)
    result=video_qc.inspect(final)
    if result['technical_status']!='passed':raise ValueError('Rendered diagnostic failed technical checks')
    return {'technical':result,'scene_motion_deltas':motion,'publication_attempted':False,'production_ready':False}
