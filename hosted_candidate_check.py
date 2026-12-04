#!/usr/bin/env python3
"""Run a fully offline-generated, fictional candidate renderer smoke test."""
import hashlib,json,os,subprocess,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'pipeline'))
import hosted_check as fixture
# This workflow uses a fixed fictional script only; diagnostic errors may log it.
# Do not import this wrapper into any workflow processing real scripts.
fixture.aligner.checked_text=fixture._fictional_diagnostic_check
import candidate_render,render_fictional

def main():
 if not os.environ.get('RUNNER_TEMP'):raise RuntimeError('Runner temporary directory required')
 base=Path(os.environ['RUNNER_TEMP'])/'storycut-candidate-fixture'
 base.mkdir(parents=True,exist_ok=False)
 vm=base/'models/voice';am=base/'models/asr';cm=base/'models/ctc'
 for name,h in fixture.voice.HASHES.items():fixture.download(vm,name,fixture.BASES['voice']+name,h)
 for name,h in fixture.aligner.ASR_HASHES.items():fixture.download(am,name,fixture.BASES['asr']+name,h)
 for name,h in fixture.aligner.CTC_HASHES.items():fixture.download(cm,name,fixture.BASES['ctc']+('onnx/model_quantized.onnx' if name=='model.onnx' else name),h)
 packet={'version':1,'request_id':'f'*32,'campaign_day':'2026-11-26','slot':2,'story_id':'fictional-test',
         'primary_sha256':'a'*64,'report_sha256':'b'*64,
         'script':'This is a fictional test. We check the words before sharing any story. The pictures are colorful and moving. Nothing in this video is real news.'}
 report=candidate_render.run(packet,base/'output',voice=lambda script:fixture.voice.synthesize(script,python=sys.executable,model_dir=vm),
     align=lambda path,script:fixture.aligner.align(path,script,asr_model_dir=am,ctc_model_dir=cm),render=render_fictional.render)
 if report.get('publication_authorized') is not False or report.get('caption_sync_verified') is not False:raise RuntimeError('Safety flags invalid')
 # Re-synthesize from the same pinned voice to assess whether the original
 # narration is byte-reproducible in this runtime. The test uses fiction.
 regenerated=fixture.voice.synthesize(packet['script'],python=sys.executable,model_dir=vm)
 if hashlib.sha256(regenerated).hexdigest()!=report['audio_sha256']:raise RuntimeError('Bryce narration is not byte-reproducible')
 print('FICTIONAL_BRYCE_AUDIO_REGENERATED_SHA_MATCH')
 # Re-render the same fictional audio and alignment independently into a fresh
 # directory; require byte-for-byte output equality. This checks reproducibility
 # of a known render, not the factual accuracy or real-world caption timing.
 original=base/'output'; rerender=base/'rerender';rerender.mkdir()
 audio=rerender/'narration.wav';audio.write_bytes((original/'narration.wav').read_bytes())
 alignment=json.loads((original/'speech-alignment.json').read_text(encoding='utf8'))
 again=render_fictional.render(rerender,audio,alignment,candidate=True)
 reproduced=hashlib.sha256((rerender/'fictional-reel.mp4').read_bytes()).hexdigest()
 if reproduced!=report['video_sha256'] or again['technical']['sha256']!=reproduced:raise RuntimeError('Candidate render is not byte reproducible')
 print('FICTIONAL_RERENDER_HASH_MATCH')
 # Decode the actual MP4 audio, independently transcribe it, and reject timing
 # discrepancies against the captions used for the deterministic re-render.
 # This is a bounded machine test, not human caption QC or proof of truth.
 import imageio_ffmpeg
 extracted=base/'decoded-video-audio.wav'
 proc=subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),'-hide_banner','-loglevel','error','-i',str(original/'fictional-reel.mp4'),'-map','0:a:0','-ac','1','-ar','22050','-c:a','pcm_s16le','-y',str(extracted)],capture_output=True,timeout=120)
 if proc.returncode or not extracted.is_file():raise RuntimeError('Video audio extraction failed')
 decoded=fixture.aligner.align(extracted,packet['script'],asr_model_dir=am,ctc_model_dir=cm)
 old=alignment['words'];new=decoded['words']
 if len(old)!=len(new):raise RuntimeError('Video transcript length differs')
 for a,b in zip(old,new):
  if a['text'].strip('.,!?;:').lower()!=b['text'].strip('.,!?;:').lower() or abs(a['start']-b['start'])>0.3 or abs(a['end']-b['end'])>0.3:raise RuntimeError('Video speech timing differs from captions')
 print('FICTIONAL_VIDEO_AUDIO_CHECK_PASSED')
 print('FICTIONAL_CANDIDATE_RENDER_PASSED',json.dumps({'request_sha256':report['request_sha256'],'video_sha256':report['video_sha256'],'publication_attempted':False}))

if __name__=='__main__':main()
