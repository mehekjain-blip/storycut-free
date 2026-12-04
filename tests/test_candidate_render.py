import copy,hashlib,sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import candidate_render as c

@pytest.fixture
def packet():return {'version':1,'request_id':'f'*32,'campaign_day':'2026-11-26','slot':2,'story_id':'rss-example','primary_sha256':'a'*64,'report_sha256':'b'*64,'script':'This is an example of an independently reviewed news script.'}

def voice(script):return b'audio'
def alignment(path,script):return {'comparison':'exact','audio_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'words':[{'text':x,'start':i,'end':i+.5} for i,x in enumerate(script.split())]}
def render(root,audio,words,*,candidate):
    assert candidate is True
    raw=b'video';(root/'fictional-reel.mp4').write_bytes(raw)
    return {'technical':{'technical_status':'passed','sha256':hashlib.sha256(raw).hexdigest()},'publication_attempted':False}

def test_untrusted_candidate_bound_but_never_authorized(packet,tmp_path):
    result=c.run(packet,tmp_path/'new',voice=voice,align=alignment,render=render)
    assert result['request_sha256']==hashlib.sha256(c.canonical(packet)).hexdigest()
    assert result['video_sha256']==hashlib.sha256(b'video').hexdigest()
    assert result['publication_authorized'] is False and result['caption_sync_verified'] is False

@pytest.mark.parametrize('field,value',[('slot',True),('campaign_day','2026-02-30'),('primary_sha256','x'*64),('report_sha256','a'*64),('request_id','../x'),('story_id','../x'),('script','Eight words with digit 1 not allowed now.'),('script','One two three four five six seven eight\nextra')])
def test_invalid_packet_never_renders(packet,tmp_path,field,value):
    packet[field]=value;calls=[]
    with pytest.raises(ValueError):c.run(packet,tmp_path/'new',voice=lambda *_:calls.append(1),align=alignment,render=render)
    assert not calls

def test_wrong_audio_or_words_stops_render(packet,tmp_path):
    for i,mutate in enumerate((lambda x:x.update(audio_sha256='f'*64),lambda x:x['words'][0].update(text='incorrect'))):
        def bad(path,script):
            x=alignment(path,script);mutate(x);return x
        calls=[]
        with pytest.raises(ValueError):c.run(packet,tmp_path/str(i),voice=voice,align=bad,render=lambda *a,**kw:calls.append(1))
        assert not calls

def test_video_or_qc_mismatch_stops_receipt(packet,tmp_path):
    def bad(root,audio,alignment,*,candidate):
        result=render(root,audio,alignment,candidate=candidate);result['technical']['sha256']='0'*64;return result
    with pytest.raises(ValueError):c.run(packet,tmp_path/'new',voice=voice,align=alignment,render=bad)
    assert not (tmp_path/'new/render-receipt.json').exists()

def test_existing_output_directory_rejected(packet,tmp_path):
    with pytest.raises(ValueError):c.run(packet,tmp_path,voice=voice,align=alignment,render=render)
