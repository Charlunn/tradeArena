"""Same restricted tagged JSON wire, without materializing its full tag tree.

Only a bounded in-memory byte buffer is changed; no new checkpoint format or
service path. The existing lexical/schema checks still apply. Room/history
construction and the outer framing are intentionally unchanged.
"""
from io import BytesIO
from datetime import date
import json,math
from scripts.shadow_experiment.json_budget import BODY_BUDGET,preflight

def encode_document(value,budget=BODY_BUDGET):
    buffer=BytesIO();written=0
    def emit(raw):
        nonlocal written
        if written+len(raw)>budget.max_bytes:raise ValueError('JSON byte budget')
        buffer.write(raw);written+=len(raw)
    def scalar(value):
        if type(value) is str and len(value)>budget.max_string_bytes:raise ValueError('JSON field byte budget')
        emit(json.dumps(value,ensure_ascii=True,allow_nan=False,separators=(',',':')).encode())
    def sequence(values,depth):
        for index,item in enumerate(values):
            if index:emit(b',')
            visit(item,depth+1)
    def visit(item,depth=0):
        if depth>40:raise ValueError('checkpoint nesting too deep')
        if type(item) in (str,int,bool,type(None)):
            scalar(item);return
        if type(item) is float:
            if not math.isfinite(item):raise ValueError('non-finite checkpoint number')
            scalar(item);return
        if type(item) is date:
            emit(b'{"date":');scalar(item.isoformat());emit(b'}');return
        if isinstance(item,dict):
            emit(b'{"map":[')
            for index,(key,value) in enumerate(item.items()):
                if index:emit(b',')
                emit(b'[');visit(key,depth+1);emit(b',');visit(value,depth+1);emit(b']')
            emit(b']}');return
        if isinstance(item,tuple):
            emit(b'{"tuple":[');sequence(item,depth);emit(b']}');return
        if isinstance(item,set):
            emit(b'{"set":[');sequence(item,depth);emit(b']}');return
        if isinstance(item,list):
            emit(b'[');sequence(item,depth);emit(b']');return
        raise ValueError('unsupported checkpoint data type')
    try:
        visit(value);raw=buffer.getvalue();preflight(raw,budget);return raw
    finally:
        buffer.close()
