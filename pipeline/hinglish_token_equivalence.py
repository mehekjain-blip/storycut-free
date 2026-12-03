"""Narrow, experimental script-neutral comparison for mixed Hindi/English ASR.

No fuzzy distance, model-written corrections, guessed names, or one-to-many
token mapping. Only explicit transliterations and exact single-token numbers
are equivalent; signs, numeric separators and percent symbols are preserved.
This can reduce spelling/script false rejections but cannot prove that audio
was spoken correctly. Offline diagnostic only: not yet a production gate.
"""
import unicodedata

# Explicitly assessed spellings from one non-news diagnostic; incomplete by
# design. Expand only with evidence and regression tests, never automatically.
_GROUPS=(
    ('यहाँ','यहां'),
    ('technology','टेकनोलजी','टेकनोलिजी','टेक्नोलॉजी'),
    ('english','एंग्लिश'),
    ('test','टेस्ट'),
    ('news','नूज','न्यूज','न्यूज़'),
    ('update','अपडेट'),
    ('google','गूगल'),
    ('ai','एआई'),
    ('model','मॉडल'),
    ('company','कंपनी','कम्पनी'),
)

# Single-token values only. Deliberately no fuzzy pronunciation, composites,
# fractions, percentages, currency, dates, or multi-word numbers.
_NUMBER_WORDS={
    'zero':0,'शून्य':0,'one':1,'एक':1,'two':2,'दो':2,'three':3,'तीन':3,
    'four':4,'चार':4,'five':5,'पांच':5,'पाँच':5,'six':6,'छह':6,
    'seven':7,'सात':7,'eight':8,'आठ':8,'nine':9,'नौ':9,'ten':10,'दस':10,
}


def _norm(token):
    token=unicodedata.normalize('NFKC',token).casefold()
    result=[]
    for i,ch in enumerate(token):
        category=unicodedata.category(ch)
        if category=='Nd':result.append(str(unicodedata.decimal(ch)))
        elif category[0] in ('L','M','N'):result.append(ch)
        # A decimal point or grouping comma between digits changes a number.
        elif ch in '.,' and 0<i<len(token)-1 and token[i-1].isdecimal() and token[i+1].isdecimal():result.append(ch)
        # Preserve signs, currencies and percentages even beside number words
        # (for example '-three' and '₹तीन'); false rejections are safer here.
        elif ch in '%+−-₹$€£':result.append(ch)
    return ''.join(result)


def _number(token):
    if token in _NUMBER_WORDS:return _NUMBER_WORDS[token]
    if token.isascii() and token.isdecimal() and token in tuple(str(i) for i in range(11)):return int(token)
    return None


def semantic_stream(text):
    """Compare spelling exactly while retaining number signs and separators."""
    if not isinstance(text,str):raise ValueError('Invalid comparison text')
    return ''.join(_norm(x) for x in text.split())


def _aliases():
    result={}
    for group in _GROUPS:
        forms=frozenset(_norm(v) for v in group)
        if len(forms)<2 or any(not v or any(c.isdecimal() for c in v) for v in forms):raise RuntimeError('Unsafe alias definition')
        for variant in forms:
            if variant in result:raise RuntimeError('Ambiguous alias definition')
            result[variant]=forms
    return result


def compare(script,recognized_words):
    if not isinstance(script,str) or not script.strip() or len(script)>5000:raise ValueError('Invalid reference script')
    if not isinstance(recognized_words,list) or not recognized_words or len(recognized_words)>1000:raise ValueError('Invalid recognized words')
    expected=[_norm(x) for x in script.split()]
    actual=[]
    for item in recognized_words:
        text=item.get('text') if isinstance(item,dict) else None
        if not isinstance(text,str) or len(text.split())!=1:raise ValueError('Recognizer must provide one word per token')
        actual.append(_norm(text))
    if any(not t for t in expected+actual) or len(expected)!=len(actual):raise ValueError('Word count mismatch')
    aliases=_aliases();used=[]
    for i,(a,b) in enumerate(zip(expected,actual)):
        if a==b:continue
        na,nb=_number(a),_number(b)
        numeric_equivalent=na is not None and nb is not None and na==nb
        if not numeric_equivalent and b not in aliases.get(a,()):raise ValueError('Unrecognized transcription difference at word '+str(i+1))
        used.append({'word_index':i+1,'expected':a,'recognized':b})
    return {'equivalent':True,'aliases_used':used,
            'notice':'A narrow spelling equivalence is not proof of speech accuracy or publication eligibility.'}
