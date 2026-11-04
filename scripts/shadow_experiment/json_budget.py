"""Bounded JSON lexical preflight BEFORE stdlib object allocation. Experiment only.

Budgets do not authenticate data. Existing schema/engine/prefix validation remains
mandatory. String/key limits count encoded content bytes, not decoded characters.
"""
from dataclasses import dataclass
import json,math,os,re,stat

@dataclass(frozen=True)
class Budget:
    max_bytes:int=32*1024*1024
    max_depth:int=40
    max_nodes:int=2_000_000
    max_items:int=250_000
    max_string_bytes:int=65_536
    max_key_bytes:int=128
    max_number_bytes:int=128
    def __post_init__(self):
        if any(type(x)is not int or x<1 for x in vars(self).values()):raise ValueError('invalid JSON budget')

BODY_BUDGET=Budget()
WRAPPER_BUDGET=Budget(max_string_bytes=BODY_BUDGET.max_bytes)
_NUMBER=re.compile(rb'-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?\Z')
# Skip ordinary string bytes in C; escapes/control bytes still use explicit checks.
_STRING_SPECIAL=re.compile(rb'["\\\x00-\x1f]')
_SPACE=b' \t\r\n';_END=b' \t\r\n,]}'

def preflight(raw,budget=BODY_BUDGET):
    if not isinstance(raw,bytes) or len(raw)>budget.max_bytes:raise ValueError('JSON byte budget')
    stack=[];root=False;nodes=0;i=0;n=len(raw)
    def node():
        nonlocal nodes
        nodes+=1
        if nodes>budget.max_nodes:raise ValueError('JSON node budget')
    def value():
        nonlocal root
        if not stack:
            if root:raise ValueError('multiple JSON roots')
            root=True;return
        frame=stack[-1]
        if frame[0]==91 and frame[1] in ('first','value'):
            frame[2]+=1;frame[1]='comma'
            if frame[2]>budget.max_items:raise ValueError('JSON array item budget')
        elif frame[0]==123 and frame[1]=='value':frame[1]='comma'
        else:raise ValueError('unexpected JSON value')
    while i<n:
        c=raw[i]
        if c in _SPACE:i+=1;continue
        if c in (91,123):
            value();node()
            if len(stack)+1>budget.max_depth:raise ValueError('JSON depth budget')
            stack.append([c,'first',0]);i+=1;continue
        if c in (93,125):
            if not stack or (stack[-1][0],c) not in ((91,93),(123,125)) or stack[-1][1] not in ('first','comma'):raise ValueError('invalid JSON closing container')
            stack.pop();i+=1;continue
        if c==44:
            if not stack or stack[-1][1]!='comma':raise ValueError('unexpected JSON comma')
            stack[-1][1]='value' if stack[-1][0]==91 else 'key';i+=1;continue
        if c==58:
            if not stack or stack[-1][0]!=123 or stack[-1][1]!='colon':raise ValueError('unexpected JSON colon')
            stack[-1][1]='value';i+=1;continue
        if c==34:
            key=bool(stack and stack[-1][0]==123 and stack[-1][1] in ('first','key'))
            limit=budget.max_key_bytes if key else budget.max_string_bytes
            start=i+1;i=start
            while i<n:
                if i-start>limit:raise ValueError('JSON field byte budget')
                # Never scan beyond the first forbidden content byte. A closing
                # quote at exactly start+limit is valid; one byte later is not.
                stop=min(n,start+limit+1)
                special=_STRING_SPECIAL.search(raw,i,stop)
                if special is None:
                    if stop<n:raise ValueError('JSON field byte budget')
                    i=n;break
                i=special.start()
                if raw[i]==34:break
                if raw[i]<32:raise ValueError('JSON string control character')
                if raw[i]==92:
                    i+=1
                    if i>=n:raise ValueError('truncated JSON escape')
                    if raw[i]==117:
                        if i+4>=n or any(x not in b'0123456789abcdefABCDEF' for x in raw[i+1:i+5]):raise ValueError('invalid JSON unicode escape')
                        i+=4
                    elif raw[i] not in b'"\\/bfnrt':raise ValueError('invalid JSON escape')
                i+=1
            if i>=n:raise ValueError('truncated JSON string')
            if i-start>limit:raise ValueError('JSON field byte budget')
            node()
            if key:
                stack[-1][2]+=1
                if stack[-1][2]>budget.max_items:raise ValueError('JSON object item budget')
                stack[-1][1]='colon'
            else:value()
            i+=1;continue
        start=i
        while i<n and raw[i] not in _END:
            i+=1
            if i-start>max(budget.max_number_bytes,5):raise ValueError('JSON number/literal byte budget')
        token=raw[start:i]
        if not token:raise ValueError('invalid JSON token')
        if token not in (b'true',b'false',b'null'):
            if len(token)>budget.max_number_bytes:raise ValueError('JSON number byte budget')
            if not _NUMBER.fullmatch(token):raise ValueError('invalid JSON number')
            if any(x in token for x in (b'.',b'e',b'E')) and not math.isfinite(float(token)):raise ValueError('nonfinite JSON number')
        node();value()
    if stack or not root:raise ValueError('incomplete JSON document')
    return {'bytes':n,'nodes':nodes}

def _pairs(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError('duplicate JSON object key')
        result[key]=value
    return result

def loads_document(raw,budget=BODY_BUDGET):
    preflight(raw,budget)
    try:return json.loads(raw,object_pairs_hook=_pairs)
    except (UnicodeError,RecursionError) as error:raise ValueError('invalid bounded JSON encoding') from error

def dumps_document(value,budget=BODY_BUDGET):
    # Writer consumes trusted in-memory state; guard final bytes before any file
    # write. This does not bound construction of that state/encoder intermediates.
    raw=json.dumps(value,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
    preflight(raw,budget);return raw

def read_document(path,budget=BODY_BUDGET):
    with open(path,'rb') as stream:
        info=os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size>budget.max_bytes:raise ValueError('JSON file byte budget/type')
        raw=stream.read(budget.max_bytes+1)
    return loads_document(raw,budget)
