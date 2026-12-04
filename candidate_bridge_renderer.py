#!/usr/bin/env python3
"""Public-runner candidate rendering client (not a publishing entrypoint).

Requires a separately implemented private bridge that authenticates GitHub
OIDC identity AND binds an individual request to the expected workflow run.
No such production bridge is enabled by this file. The renderer must remain
untrusted; the private publisher must verify all returned bytes independently.
It deliberately does not download a voice model or synthesize a replacement:
the exact trusted private narration is the only input audio.
"""
import hashlib
import io
import json
import os
import re
import sys
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'pipeline'))
import candidate_render
import local_english_aligner as aligner
import render_fictional

ASR = 'https://huggingface.co/Systran/faster-whisper-base.en/resolve/3d3d5dee26484f91867d81cb899cfcf72b96be6c/'
CTC = 'https://huggingface.co/Xenova/wav2vec2-base-960h/resolve/a19f851b3d42865797e410752b4c570c871e4825/'
MAX_AUDIO = 20_000_000
MAX_VIDEO = 15_000_000
MAX_PACKAGE = 36_000_000


class Stopped(RuntimeError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _read_response(response, limit):
    data = response.read(limit + 1)
    if len(data) > limit:
        raise Stopped('Bridge response too large')
    return data


def _token(env, opener, bridge):
    endpoint = env.get('ACTIONS_ID_TOKEN_REQUEST_URL', '')
    request_token = env.get('ACTIONS_ID_TOKEN_REQUEST_TOKEN', '')
    parsed = urllib.parse.urlsplit(endpoint)
    if (parsed.scheme != 'https' or not parsed.hostname
            or not (parsed.hostname == 'actions.githubusercontent.com'
                    or parsed.hostname.endswith('.actions.githubusercontent.com'))
            or parsed.username or parsed.password or parsed.fragment or not request_token):
        raise Stopped('GitHub OIDC unavailable')
    url = endpoint + ('&' if parsed.query else '?') + urllib.parse.urlencode({'audience': bridge})
    try:
        with opener(urllib.request.Request(url, headers={'Authorization': 'Bearer ' + request_token}), timeout=20) as response:
            value = json.loads(_read_response(response, 20_000)).get('value')
    except Exception:
        raise Stopped('OIDC request failed') from None
    if not isinstance(value, str) or not 1 <= len(value) <= 16_000:
        raise Stopped('OIDC token missing')
    return value


def _bridge(opener, bridge, token, request_id, part, *, method='GET', body=None, limit=16_384):
    if not re.fullmatch(r'[0-9a-f]{32}', request_id) or part not in ('manifest', 'audio', 'result'):
        raise Stopped('Invalid bridge request')
    url = bridge + '?' + urllib.parse.urlencode({'request': request_id, 'part': part})
    headers = {'Authorization': 'Bearer ' + token, 'Accept': 'application/octet-stream'}
    if body is not None:
        headers['Content-Type'] = 'application/zip'
    try:
        with opener(urllib.request.Request(url, method=method, data=body, headers=headers), timeout=120) as response:
            if response.geturl() != url:
                raise Stopped('Bridge redirect rejected')
            return _read_response(response, limit)
    except Stopped:
        raise
    except Exception:
        # A failed result upload may have succeeded; never automatically resend.
        raise Stopped('Bridge request failed or outcome unknown; do not retry') from None


def _download(root, name, url, expected):
    root.mkdir(parents=True, exist_ok=True)
    path = root / name
    if path.exists() or path.is_symlink():
        raise Stopped('Fresh model directory required')
    part = root / (name + '.partial')
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'StoryCut-candidate/1'}), timeout=180) as response, part.open('xb') as target:
            total = 0
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > 400_000_000:
                    raise Stopped('Pinned model exceeds size limit')
                target.write(chunk)
        digest = hashlib.sha256()
        with part.open('rb') as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(chunk)
        if digest.hexdigest() != expected:
            raise Stopped('Pinned model hash mismatch')
        part.rename(path)
    finally:
        if part.exists() and not part.is_symlink():
            part.unlink()


def run(env=None):
    env = os.environ if env is None else env
    if (env.get('GITHUB_EVENT_NAME') != 'workflow_dispatch' or env.get('GITHUB_REF') != 'refs/heads/main'
            or env.get('GITHUB_RUN_ATTEMPT') != '1' or env.get('GITHUB_REPOSITORY') != 'mehekjain-blip/storycut-free'):
        raise Stopped('Untrusted renderer context')
    bridge = env.get('STORYCUT_BRIDGE_URL', '')
    parsed = urllib.parse.urlsplit(bridge)
    if (parsed.scheme != 'https' or not re.fullmatch(r'[a-z0-9]{20}\.supabase\.co', parsed.hostname or '')
            or parsed.path != '/functions/v1/storycut-candidate-bridge' or parsed.query or parsed.fragment
            or parsed.username or parsed.password or parsed.port):
        raise Stopped('Bridge configuration invalid')
    request_id = env.get('STORYCUT_REQUEST_ID', '')
    if not re.fullmatch(r'[0-9a-f]{32}', request_id):
        raise Stopped('Invalid candidate request')
    temp = env.get('RUNNER_TEMP', '')
    if not temp or not Path(temp).is_dir():
        raise Stopped('Runner temporary directory missing')
    root = Path(temp) / ('storycut-candidate-' + request_id)
    if root.exists() or root.is_symlink():
        raise Stopped('Fresh candidate directory required')
    root.mkdir()
    opener = urllib.request.build_opener(NoRedirect()).open
    token = _token(env, opener, bridge)
    try:
        manifest = json.loads(_bridge(opener, bridge, token, request_id, 'manifest'))
    except (ValueError, TypeError):
        raise Stopped('Invalid candidate manifest') from None
    if not isinstance(manifest, dict) or set(manifest) != {'request', 'audio_sha256'}:
        raise Stopped('Invalid candidate manifest')
    packet = manifest['request']
    candidate_render.canonical(packet)
    if packet['request_id'] != request_id or not re.fullmatch(r'[0-9a-f]{64}', str(manifest['audio_sha256'])):
        raise Stopped('Candidate manifest mismatch')
    audio = _bridge(opener, bridge, token, request_id, 'audio', limit=MAX_AUDIO)
    if not audio or _digest(audio) != manifest['audio_sha256']:
        raise Stopped('Narration digest mismatch')
    am, cm = root / 'models' / 'asr', root / 'models' / 'ctc'
    for name, expected in aligner.ASR_HASHES.items():
        _download(am, name, ASR + name, expected)
    for name, expected in aligner.CTC_HASHES.items():
        _download(cm, name, CTC + ('onnx/model_quantized.onnx' if name == 'model.onnx' else name), expected)
    output = root / 'output'
    receipt = candidate_render.run(packet, output, voice=lambda _: audio,
        align=lambda path, script: aligner.align(path, script, asr_model_dir=am, ctc_model_dir=cm),
        render=render_fictional.render)
    returned_audio = (output / 'narration.wav').read_bytes()
    video = (output / 'fictional-reel.mp4').read_bytes()
    if (_digest(returned_audio) != manifest['audio_sha256'] or not 0 < len(video) <= MAX_VIDEO
            or receipt.get('video_sha256') != _digest(video)):
        raise Stopped('Returned media mismatch')
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, 'w', compression=zipfile.ZIP_STORED) as z:
        z.writestr('receipt.json', json.dumps(receipt, sort_keys=True, separators=(',', ':')).encode())
        z.writestr('audio.wav', returned_audio)
        z.writestr('video.mp4', video)
    payload = packed.getvalue()
    if not 0 < len(payload) <= MAX_PACKAGE:
        raise Stopped('Candidate result exceeds limit')
    # Model download and rendering can outlive an OIDC token; obtain a fresh
    # identity just before the one-shot result upload.
    token = _token(env, opener, bridge)
    result = json.loads(_bridge(opener, bridge, token, request_id, 'result', method='POST', body=payload))
    if not isinstance(result, dict) or result.get('stored') is not True or result.get('package_sha256') != _digest(payload):
        raise Stopped('Result not confirmed; do not retry')
    return {'status': 'candidate_returned', 'publication_authorized': False}


if __name__ == '__main__':
    try:
        print(json.dumps(run(), sort_keys=True), flush=True)
    except Exception:
        # Never print request contents, token, URL, script, or private provider data.
        print('Candidate render stopped; no publication attempted.', file=sys.stderr, flush=True)
        raise SystemExit(1)
