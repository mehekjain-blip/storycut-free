"""Private-only pinned Piper/Bryce voice prototype; not production wiring.

No TTS service, credentials, publishing or automatic retries. The upstream
voice's public-domain dataset statement is not a complete rights audit for
its weights, base model and software dependencies. This module returns audio
at approximately 1.16x; callers must not apply a second speed transformation.
"""
import hashlib, io, os, subprocess, tempfile, wave
from pathlib import Path

REVISION='e70533d22ac02da609b7427dd1a8bd5349295e98'
MODEL='en_US-bryce-medium.onnx'
CONFIG=MODEL+'.json'
HASHES={MODEL:'dc9caa6c313199ffb5ac698b6e542fa6cba388aeaf2731e25262e33b9810aef1',
        CONFIG:'7ceb1bc4af6d4e41b6d1edbb86c67e91e01eaa71f66db4cd0ae92ac704d415be'}
MAX_AUDIO=20*1024*1024


def verify_model(root):
    root=Path(root)
    for name,expected in HASHES.items():
        p=root/name
        if p.is_symlink() or not p.is_file():raise ValueError('Pinned Bryce model missing')
        h=hashlib.sha256()
        with p.open('rb') as f:
            for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
        if h.hexdigest()!=expected:raise ValueError('Pinned Bryce model hash mismatch')


def check_wav(data):
    if not isinstance(data,bytes) or not 0<len(data)<=MAX_AUDIO:raise ValueError('Invalid audio')
    try:
        with wave.open(io.BytesIO(data),'rb') as w:
            ch,width,rate,frames=w.getnchannels(),w.getsampwidth(),w.getframerate(),w.getnframes()
            if ch!=1 or width!=2 or rate!=22050 or not 0<frames/rate<=120 or w.getcomptype()!='NONE':raise ValueError('Unexpected audio format')
            if len(w.readframes(frames))!=frames*ch*width:raise ValueError('Truncated audio')
    except (wave.Error,EOFError,ZeroDivisionError):raise ValueError('Invalid audio') from None
    return frames/rate


def synthesize(text,*,python,model_dir,runner=subprocess.run):
    if not isinstance(text,str) or not text.strip() or len(text)>2000 or any(ord(c)<32 and c not in '\n\r\t' for c in text):
        raise ValueError('Invalid narration text')
    python=Path(os.path.abspath(os.fspath(python)));model=Path(model_dir).resolve()
    if not python.is_file():raise ValueError('Local Piper runtime missing')
    verify_model(model)
    with tempfile.TemporaryDirectory(prefix='storycut-bryce-') as tmp:
        output=Path(tmp)/'voice.wav'
        env={k:os.environ[k] for k in ('PATH','LANG','LC_ALL') if k in os.environ}
        env.update({'HOME':tmp,'PYTHONNOUSERSITE':'1','OMP_NUM_THREADS':'2','HF_HUB_OFFLINE':'1'})
        args=[str(python),'-m','piper','--model',str(model/MODEL),'--output_file',str(output),'--length-scale','0.862']
        try:
            proc=runner(args,input=text.strip(),text=True,capture_output=True,timeout=120,env=env)
        except (OSError,subprocess.SubprocessError):raise RuntimeError('Local voice generation failed') from None
        if proc.returncode!=0 or not output.is_file() or not 0<output.stat().st_size<=MAX_AUDIO:raise RuntimeError('Local voice generation failed')
        data=output.read_bytes();check_wav(data);return data
