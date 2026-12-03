"""Bind source triage and content preflight WITHOUT authorizing publication.

Both source pages must be freshly retrieved by the caller. This verifies
machine-result provenance, quotes, timestamps and byte hashes, then verifies
the produced files against the machine content preflight. It is not proof of
truth, independent reporting, audiovisual quality or permission to publish.
It never creates human review records, calls a provider, writes a tracker,
stages media or calls Meta.
"""
import datetime as dt
import hashlib
import json
import re
from pathlib import Path
import automated_source_verification as source


def check_sources(candidate, primary, report, *, now, slot):
    if not isinstance(candidate,dict) or candidate.get('status')!='machine_corroborated_candidate':
        raise ValueError('Machine source candidate missing')
    if candidate.get('human_reviewed') is not False or candidate.get('independent_fact_check') is not False or candidate.get('publication_authorized') is not False:
        raise ValueError('Invalid machine provenance')
    if candidate.get('assessment_provider') not in ('gemini','cloudflare_fallback','cloudflare'):
        raise ValueError('Machine assessment provider missing')
    sid=candidate.get('story_id')
    if not isinstance(sid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',sid) or candidate.get('slot')!=slot:
        raise ValueError('Tracker identity or slot missing')
    if not isinstance(now,dt.datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise ValueError('Timezone-aware time required')
    try:
        assessed=dt.datetime.fromisoformat(candidate['assessed_at'].replace('Z','+00:00'))
        if assessed.tzinfo is None or assessed.utcoffset() is None:raise ValueError('Timezone missing')
        age=now.astimezone(dt.timezone.utc)-assessed.astimezone(dt.timezone.utc)
        if age<dt.timedelta(0) or age>dt.timedelta(hours=12 if slot==2 else 48):raise ValueError('Source assessment is stale or in the future')
        claims=candidate['claims']
        result={'claims':[{'claim':x['claim'],'primary_quote':x['primary_quote'],'report_quote':x['report_quote']} for x in claims]}
        checked=source.check(primary,report,result,now=now,slot=slot)
        for key in ('primary_url','primary_sha256','primary_published','report_url','report_sha256','report_published','claims'):
            if candidate.get(key)!=checked[key]:raise ValueError('Source evidence changed: '+key)
        if assessed.astimezone(dt.timezone.utc)<dt.datetime.fromisoformat(checked['report_published']):raise ValueError('Assessment predates report')
    except (KeyError,TypeError,AttributeError) as e:
        raise ValueError('Invalid machine evidence packet') from None
    return checked,assessed


def check(candidate, primary, report, directory, *, now, slot):
    import automated_content_qc as content  # renderer-only dependencies
    checked,assessed=check_sources(candidate,primary,report,now=now,slot=slot)
    sid=candidate['story_id']
    try:
        root=Path(directory)
        draft=json.loads((root/'draft.json').read_text(encoding='utf8'))
        preflight=json.loads((root/'machine-preflight.json').read_text(encoding='utf8'))
        if draft.get('source_url')!=checked['primary_url'] or draft.get('source_sha256')!=checked['primary_sha256']:
            raise ValueError('Draft is not bound to primary source')
        import machine_claim_numbers
        machine_claim_numbers.check(draft.get('draft'),checked['claims'])
        if checked.get('primary_published') is None:machine_claim_numbers.check_undated(draft.get('draft'))
        writer=draft.get('writer_provider');providers=preflight.get('audit_providers')
        permitted=('gemini','cloudflare_fallback','cloudflare')
        if writer not in permitted or not isinstance(providers,dict) or set(providers)!={'script','caption'} or any(v not in permitted for v in providers.values()):
            raise ValueError('Writer or audit provenance missing')
        video=content.verify_binding(root,draft,preflight)
    except (KeyError,TypeError,AttributeError,OSError,json.JSONDecodeError) as e:
        raise ValueError('Invalid machine evidence packet') from None
    # Rechecking the same evidence at a later time must not alter the binding;
    # checked['assessed_at'] is the current check time, not source evidence.
    stable_source={k:v for k,v in checked.items() if k!='assessed_at'}
    material={'story_id':sid,'slot':slot,'source':stable_source,'assessment_timestamp':assessed.isoformat(),
              'assessment_provider':candidate['assessment_provider'],'writer_provider':writer,'audit_providers':providers,
              'content_sha256':preflight['content_sha256'],'video_sha256':video}
    digest=hashlib.sha256(json.dumps(material,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
    return {'status':'machine_evidence_bound','binding_sha256':digest,'story_id':sid,'slot':slot,
            'assessment_provider':candidate['assessment_provider'],'writer_provider':writer,'audit_providers':providers,
            'human_reviewed':False,'independent_fact_check':False,'publication_authorized':False,
            'limitations':'This binds machine checks; it does not establish factual truth, independent reporting, visual safety, rights, or final caption fidelity.'}
