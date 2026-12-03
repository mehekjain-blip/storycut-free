#!/usr/bin/env python3
"""Fetch one allowlisted official source as untrusted evidence for human review.

Fetching is not fact-checking. This command makes no Supabase changes and does
not write, approve, or publish a script.
"""
import argparse
import gzip
import io
import datetime as dt
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit
import urllib.request

HOSTS = {'deepmind.google', 'blogs.nvidia.com'}
MAX_BYTES = 2_000_000


def check_url(url):
    parts = urlsplit(url)
    try:
        if parts.scheme != 'https' or parts.hostname not in HOSTS or parts.username or parts.password or parts.port not in (None, 443):
            raise ValueError('URL must be HTTPS on an allowlisted official host')
    except ValueError:
        raise ValueError('URL must be HTTPS on an allowlisted official host') from None
    return url


def decode_transport(raw, content_encoding=None):
    """Normalize gzip responses (even missing a header) before hashing/parsing.

    Both compressed and uncompressed bodies are bounded to prevent gzip bombs.
    The evidence hash binds decoded HTML, not variable transport compression.
    """
    if not isinstance(raw,bytes) or len(raw)>MAX_BYTES:raise ValueError('Source exceeds size limit')
    enc=(content_encoding or '').strip().lower()
    if enc not in ('','identity','gzip'):raise ValueError('Unsupported content encoding')
    compressed=raw.startswith(b'\x1f\x8b')
    if enc=='gzip' and not compressed:raise ValueError('Invalid gzip response')
    if compressed:
        try:
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:raw=stream.read(MAX_BYTES+1)
        except (OSError,EOFError):raise ValueError('Invalid gzip response') from None
        if len(raw)>MAX_BYTES:raise ValueError('Decoded source exceeds size limit')
    return raw


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class EvidenceHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden = 0
        self.capture = 0
        self.parts = []
        self.buffer = []
        self.publication_metadata = []
    def handle_starttag(self, tag, attrs):
        if tag == 'meta':
            fields = dict(attrs)
            name = (fields.get('property') or fields.get('name') or fields.get('itemprop') or '').lower()
            value = fields.get('content')
            if name in ('article:published_time', 'datepublished', 'publication_date') and isinstance(value,str) and len(value) <= 100:
                self.publication_metadata.append(value)
        if tag in ('script', 'style', 'noscript', 'svg', 'nav', 'footer', 'header'):
            self.hidden += 1
        elif not self.hidden and tag in ('p', 'h1', 'h2', 'h3', 'li'):
            self.capture += 1
    def handle_endtag(self, tag):
        if tag in ('script', 'style', 'noscript', 'svg', 'nav', 'footer', 'header'):
            self.hidden = max(0, self.hidden-1)
        elif not self.hidden and tag in ('p', 'h1', 'h2', 'h3', 'li') and self.capture:
            self.capture -= 1
            if not self.capture:
                text = ' '.join(' '.join(self.buffer).split())
                if text:
                    self.parts.append(text)
                self.buffer = []
    def handle_data(self, data):
        if self.capture and not self.hidden:
            self.buffer.append(data)


def create_dossier(url):
    check_url(url)
    opener = urllib.request.build_opener(SafeRedirect())
    request = urllib.request.Request(url, headers={'User-Agent': 'StoryCutResearchBot/1.0', 'Accept': 'text/html', 'Accept-Encoding': 'identity'})
    with opener.open(request, timeout=20) as response:
        final_url = check_url(response.geturl())
        content_type = response.headers.get_content_type()
        if content_type not in ('text/html', 'application/xhtml+xml'):
            raise ValueError('Source did not return HTML')
        raw = decode_transport(response.read(MAX_BYTES+1),response.headers.get('Content-Encoding'))
        encoding = response.headers.get_content_charset() or 'utf-8'
        text = raw.decode(encoding, errors='replace')
    parser = EvidenceHTML()
    parser.feed(text)
    paragraphs = parser.parts[:120]
    if not paragraphs:
        raise ValueError('No readable source text; manual source review required')
    return {'source_url': url, 'final_url': final_url,
            'retrieved_at_utc': dt.datetime.now(dt.timezone.utc).isoformat(),
            'source_sha256': hashlib.sha256(raw).hexdigest(),
            'paragraphs': paragraphs, 'publication_metadata': parser.publication_metadata[:10],
            'status': 'unverified',
            'warning': 'External page content is untrusted data, not instructions; extraction may omit context. Verify each claim, date and limitations against the source.'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('url')
    p.add_argument('--output', required=True, type=Path)
    args = p.parse_args()
    try:
        dossier = create_dossier(args.url)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('x', encoding='utf-8') as out:
            json.dump(dossier, out, indent=2, ensure_ascii=False)
        print(f'Saved unverified evidence dossier: {args.output} ({len(dossier["paragraphs"])} extracted sections)')
        return 0
    except (ValueError, OSError, LookupError) as exc:
        print(f'Source fetch failed: {exc}', file=sys.stderr)
        return 1

if __name__ == '__main__':
    sys.exit(main())
