#!/usr/bin/env python3
"""Render a private, already-drafted candidate without credentials or publishing.

Input is untrusted, not a publication authorization. The caller must verify the
source evidence, draft, returned bytes, independently verify speech and caption
fidelity, and bind the output to its ledger before any publication. No API,
Meta, ledger, or credential access is implemented here. Model downloads use the
pinned test helper and are explicitly requested by the calling workflow.
"""
import datetime as dt
import hashlib
import json
import re
from pathlib import Path

FIELDS={'version','request_id','campaign_day','slot','story_id','primary_sha256','report_sha256','script'}
HEX=re.compile(r'^[0-9a-f]{64}$')
ID=re.compile(r'^[a-zA-Z0-9_-]{1,100}$')
WORD=re.compile(r'^[A-Za-z]+[.,!?;:]*$')


def canonical(packet):
    if not isinstance(packet,dict) or set(packet)!=FIELDS or type(packet['version']) is not int or packet['version']!=1:raise ValueError('Invalid request schema')
    if not isinstance(packet['request_id'],str) or not re.fullmatch(r'[0-9a-f]{32}',packet['request_id']):raise ValueError('Invalid request ID')
    if type(packet['slot']) is not int or packet['slot'] not in (1,2):raise ValueError('Invalid slot')
    if not isinstance(packet['story_id'],str) or not ID.fullmatch(packet['story_id']):raise ValueError('Invalid story ID')
    for key in ('primary_sha256','report_sha256'):
        if not isinstance(packet[key],str) or not HEX.fullmatch(packet[key]):raise ValueError('Invalid evidence hash')
    if packet['primary_sha256']==packet['report_sha256']:raise ValueError('Duplicate evidence hash')
    try:
        if not isinstance(packet['campaign_day'],str) or dt.date.fromisoformat(packet['campaign_day']).isoformat()!=packet['campaign_day']:raise ValueError()
    except (ValueError,TypeError):raise ValueError('Invalid campaign day') from None
    script=packet['script']
    if not isinstance(script,str) or not 8<=len(script.split())<=150 or len(script)>2000 or script!=' '.join(script.split()) or not all(WORD.fullmatch(x) for x in script.split()):raise ValueError('Unsupported English narration')
    return json.dumps(packet,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode('ascii')


def run(packet,root,*,voice,align,render):
    """Use supplied local providers; output is untrusted, never publication-ready."""
    request_bytes=canonical(packet);root=Path(root)
    if root.exists():raise ValueError('Fresh output directory required')
    root.mkdir(parents=True)
    raw=voice(packet['script'])
    if not isinstance(raw,bytes) or not 0<len(raw)<=20_000_000:raise ValueError('Invalid audio')
    audio=root/'narration.wav';audio.write_bytes(raw)
    audio_hash=hashlib.sha256(raw).hexdigest()
    alignment=align(audio,packet['script'])
    if not isinstance(alignment,dict) or alignment.get('comparison')!='exact' or alignment.get('audio_sha256')!=audio_hash:raise ValueError('Unbound or inexact speech')
    words=alignment.get('words')
    if not isinstance(words,list) or not words or not all(isinstance(w,dict) and isinstance(w.get('text'),str) for w in words):raise ValueError('Invalid aligned words')
    # Recheck even though the local aligner does the same; never trust a forced
    # alignment whose words do not independently match the requested script.
    normalized=lambda text:re.findall(r'[a-z]+',text.lower())
    if normalized(' '.join(w['text'] for w in words))!=normalized(packet['script']):raise ValueError('Aligned transcript differs')
    if hashlib.sha256(audio.read_bytes()).hexdigest()!=audio_hash:raise ValueError('Audio changed')
    report=render(root,audio,alignment,candidate=True)
    if not isinstance(report,dict) or report.get('technical',{}).get('technical_status')!='passed' or report.get('publication_attempted') is not False:raise ValueError('Render QC failed')
    video=root/'fictional-reel.mp4'
    if video.is_symlink() or not video.is_file() or not 0<video.stat().st_size<=15_000_000:raise ValueError('Invalid returned video')
    video_hash=hashlib.sha256(video.read_bytes()).hexdigest()
    if report['technical'].get('sha256')!=video_hash:raise ValueError('QC video mismatch')
    if hashlib.sha256(audio.read_bytes()).hexdigest()!=audio_hash:raise ValueError('Audio changed during render')
    receipt={'version':1,'request_sha256':hashlib.sha256(request_bytes).hexdigest(),'audio_sha256':audio_hash,'video_sha256':video_hash,
             'publication_authorized':False,'human_reviewed':False,'caption_sync_verified':False,
             'notice':'Untrusted rendering result. Private independent source, speech, visual, rights, caption, ledger and publisher checks remain mandatory.'}
    (root/'render-receipt.json').write_text(json.dumps(receipt,sort_keys=True,separators=(',',':')),encoding='utf8')
    (root/'speech-alignment.json').write_text(json.dumps(alignment,sort_keys=True,separators=(',',':')),encoding='utf8')
    return receipt
