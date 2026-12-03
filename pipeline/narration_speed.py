"""Prepare 1.25x WAV narration before alignment and scene timing.

This local, review-only helper does not choose or synthesize a voice. It is
wired to the legacy review-only producer, not the requested D1/OpenMotion
production workflow. Pitch-preserving time stretching is performed once;
callers must align captions to the returned audio, not the original.
"""
import io,math,subprocess,tempfile,wave
from pathlib import Path
import imageio_ffmpeg

SPEED=1.25
MAX_WAV=50*1024*1024

def info(raw):
 if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_WAV:raise ValueError('Invalid WAV bytes')
 try:
  with wave.open(io.BytesIO(raw),'rb') as w:
   channels=w.getnchannels();width=w.getsampwidth();rate=w.getframerate();frames=w.getnframes();compression=w.getcomptype()
   if channels not in (1,2) or width not in (1,2,3,4) or not 8000<=rate<=96000 or frames<=0 or compression!='NONE':raise ValueError('Unsupported WAV format')
   duration=frames/rate
   if not math.isfinite(duration) or not 0<duration<=180:raise ValueError('Invalid WAV duration')
   actual=w.readframes(frames)
   if len(actual)!=frames*channels*width:raise ValueError('Truncated WAV')
   return channels,rate,duration
 except (wave.Error,EOFError,ZeroDivisionError):raise ValueError('Invalid WAV') from None

def stretch(raw):
 channels,rate,duration=info(raw)
 with tempfile.TemporaryDirectory(prefix='storycut-speed-') as tmp:
  path=Path(tmp)/'narration.wav'
  try:
   subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),'-hide_banner','-loglevel','error','-f','wav','-i','pipe:0','-af','atempo=1.25','-ar',str(rate),'-ac',str(channels),'-c:a','pcm_s16le','-n',str(path)],input=raw,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,check=True,timeout=120)
   if not path.is_file() or path.stat().st_size>MAX_WAV:raise ValueError('Invalid processed WAV')
   result=path.read_bytes()
  except (OSError,subprocess.SubprocessError):raise RuntimeError('Narration speed conversion failed') from None
 new_channels,new_rate,new_duration=info(result)
 if (new_channels,new_rate)!=(channels,rate) or abs(new_duration-duration/SPEED)>max(.15,duration*.03):raise ValueError('Unexpected speed conversion result')
 return result
