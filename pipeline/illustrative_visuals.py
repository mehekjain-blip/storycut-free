#!/usr/bin/env python3
"""Create generic procedural, labelled AI-themed background illustrations.

No real company footage is produced. The graphics are NOT photorealistic and do
not illustrate the specific event; human review is needed. No generative image
API, captions, voice, approval or publishing are provided.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import random
import sys
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W,H=1080,1920

def font(size):
    try:
        return ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',size)
    except OSError:
        return ImageFont.load_default()

def background(seed, destination):
    rng=random.Random(seed)
    # Vivid, GPU-free abstract illustrations; never depict a real event.
    top,bottom=rng.choice([((30,12,85),(4,103,146)),((58,10,82),(12,65,130)),((6,66,100),(100,20,106)),((35,17,113),(130,29,70))])
    img=Image.new('RGB',(W,H),top); d=ImageDraw.Draw(img)
    for y in range(H):
        t=y/H
        d.line((0,y,W,y),fill=tuple(round(a+(b-a)*t) for a,b in zip(top,bottom)))
    glow=Image.new('RGBA',(W,H),(0,0,0,0)); gd=ImageDraw.Draw(glow)
    colors=[(255,64,153,105),(35,224,230,110),(255,184,65,95),(133,87,255,115)]
    for _ in range(12):
        x=rng.randrange(-150,W+150); y=rng.randrange(150,H-200); r=rng.randrange(110,270)
        gd.ellipse((x-r,y-r,x+r,y+r),fill=rng.choice(colors))
    img=Image.alpha_composite(img.convert('RGBA'),glow.filter(ImageFilter.GaussianBlur(85)))
    d=ImageDraw.Draw(img,'RGBA')
    nodes=[(rng.randrange(100,W-100),rng.randrange(280,H-360)) for _ in range(26)]
    for i,(x,y) in enumerate(nodes):
        nearest=sorted(nodes[:i]+nodes[i+1:],key=lambda v:(v[0]-x)**2+(v[1]-y)**2)[:2]
        for nx,ny in nearest:d.line((x,y,nx,ny),fill=(160,234,255,120),width=3)
    for x,y in nodes:
        r=rng.randrange(5,13); d.ellipse((x-r,y-r,x+r,y+r),fill=rng.choice([(130,255,232,230),(255,204,95,230),(255,151,213,230)]))
    d.rounded_rectangle((40,110,415,159),radius=10,fill=(0,0,0,150))
    d.text((57,120),'ILLUSTRATIVE VISUAL',font=font(21),fill=(255,255,255,230))
    img.convert('RGB').save(destination,'PNG')


def create(draft_path,out_dir):
    data=json.loads(Path(draft_path).read_text(encoding='utf8'))
    scenes=data.get('draft',{}).get('scenes') if isinstance(data,dict) else None
    if not isinstance(scenes,list) or not 1<=len(scenes)<=10:
        raise ValueError('Draft must contain one to ten scenes')
    out_dir=Path(out_dir);out_dir.mkdir(parents=True,exist_ok=True)
    files=[]
    for n,scene in enumerate(scenes,1):
        if not isinstance(scene,dict) or not isinstance(scene.get('visual_prompt'),str) or not scene['visual_prompt'].strip():
            raise ValueError('Each scene requires a visual prompt')
        # Prompt only seeds the pattern; no claim of semantic image generation.
        seed=int.from_bytes(hashlib.sha256((str(n)+scene['visual_prompt']).encode()).digest()[:8],'big')
        dst=out_dir/f'scene{n}.png';background(seed,dst);files.append(str(dst))
    return files

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--draft',required=True,type=Path)
    p.add_argument('--output-dir',required=True,type=Path)
    a=p.parse_args()
    try:
        print(json.dumps({'files':create(a.draft,a.output_dir),'qc':'not_assessed','publication':'not_attempted'},indent=2));return 0
    except (OSError,ValueError,TypeError) as exc:
        print(f'Visual generation failed: {exc}',file=sys.stderr);return 1
if __name__=='__main__':sys.exit(main())
