#!/usr/bin/env python3
"""Technical checks on a rendered MP4. Not editorial or publication approval.

Decodes the entire file, reports stream properties, detects extended black
video and silent/very quiet audio, and binds the result to the video SHA-256.
It cannot judge factual accuracy, visual rights, harmful imagery, readable
captions, or whether narration actually matches the displayed text.
"""
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import imageio_ffmpeg

FFMPEG=imageio_ffmpeg.get_ffmpeg_exe()


def run(cmd,timeout):
    try:return subprocess.run(cmd,capture_output=True,text=True,timeout=timeout)
    except (OSError,subprocess.SubprocessError):raise RuntimeError('Video decoder failed or timed out') from None


def inspect(path, *, runner=run, expected_width=1080, expected_height=1920, min_seconds=10, max_seconds=90):
    path=Path(path)
    if not path.is_file() or not 0<path.stat().st_size<=200*1024*1024:raise ValueError('MP4 missing or size invalid')
    digest=hashlib.sha256(path.read_bytes()).hexdigest()
    meta=runner([FFMPEG,'-hide_banner','-i',str(path)],30)
    text=meta.stderr
    dm=re.search(r'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)',text)
    video=re.search(r'Stream[^\n]*Video:\s*([^,]+),[^\n]*?\b(\d{2,5})x(\d{2,5})\b',text)
    audio=re.search(r'Stream[^\n]*Audio:\s*([^,]+)',text)
    if not dm or not video or not audio:raise ValueError('Required audio or video stream not found')
    duration=int(dm.group(1))*3600+int(dm.group(2))*60+float(dm.group(3))
    issues=[]
    if not min_seconds<=duration<=max_seconds:issues.append('Duration outside allowed range')
    if (int(video.group(2)),int(video.group(3)))!=(expected_width,expected_height):issues.append('Unexpected video dimensions')
    if video.group(1).strip().split()[0]!='h264':issues.append('Video is not H.264')
    if audio.group(1).strip().split()[0]!='aac':issues.append('Audio is not AAC')
    # ffmpeg decodes both streams end-to-end. The audio log includes mean_volume;
    # blackdetect reports individual continuous black intervals >2 seconds.
    limit=max(120,int(duration*15))
    v=runner([FFMPEG,'-hide_banner','-v','info','-i',str(path),'-map','0:v:0','-vf','blackdetect=d=2:pix_th=0.05','-an','-f','null','-'],limit)
    a=runner([FFMPEG,'-hide_banner','-v','info','-i',str(path),'-map','0:a:0','-af','volumedetect','-vn','-f','null','-'],limit)
    if v.returncode!=0 or a.returncode!=0:issues.append('Full audio/video decode failed')
    if re.search(r'black_duration:',v.stderr):issues.append('Extended black video detected')
    volume=re.search(r'mean_volume:\s*(-?\d+(?:\.\d+)?|-inf)\s*dB',a.stderr)
    if not volume or volume.group(1)=='-inf':issues.append('Audio level missing or silent')
    elif float(volume.group(1)) < -45:issues.append('Audio too quiet')
    return {'technical_status':'failed' if issues else 'passed','issues':issues,'sha256':digest,
            'duration_seconds':duration,'width':int(video.group(2)),'height':int(video.group(3)),
            'editorial_qc':'not_assessed','caption_alignment':'not_assessed',
            'publication_authorized':False,'notice':'Technical tests cannot establish factual accuracy, rights, caption alignment, or visual safety.'}


def main():
    import argparse,sys
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('video');p.add_argument('--output',type=Path);a=p.parse_args()
    try:
        result=inspect(a.video)
        if a.output:a.output.write_text(json.dumps(result,indent=2),encoding='utf8')
        print(json.dumps(result,indent=2));return 1 if result['issues'] else 0
    except (ValueError,RuntimeError,OSError) as exc:
        print('Technical QC stopped:',str(exc),file=sys.stderr);return 2
if __name__=='__main__':raise SystemExit(main())
