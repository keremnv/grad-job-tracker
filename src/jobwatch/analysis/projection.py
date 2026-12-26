"""Source-faithful text projection; structural paths are recipe-local, not raw byte offsets."""
from html import unescape
import re
from bs4 import BeautifulSoup, NavigableString, Comment, Tag

from .common import AnalysisError, digest

RECIPE = 'greenhouse-html-blocks-v1'
BOUNDARY = frozenset('address article aside blockquote dd div dl dt fieldset figcaption figure footer form h1 h2 h3 h4 h5 h6 header hr li main nav ol p pre section table tbody td th thead tr ul'.split())
SKIP = {'script','style','template','noscript'}
MAX_TEXT = 2 * 1024 * 1024
MAX_BLOCKS = 20000


def project(source_document):
    raw = source_document['record'].get('content')
    if raw is None:
        return {'recipe':RECIPE,'status':'missing_content','text':'','blocks':[],'links':[],
                'source':source_document['retained_document']}
    if not isinstance(raw,str) or len(raw)>MAX_TEXT or '\x00' in raw:
        raise AnalysisError('unsupported_or_oversize_content')
    # Greenhouse frequently sends escaped HTML. Only decode a markup layer
    # when there is no literal markup; literal HTML entities are parsed once.
    escaped = not re.search(r'<[a-zA-Z/!]',raw) and bool(re.search(r'&lt;[a-zA-Z/!]',raw))
    soup = BeautifulSoup(unescape(raw) if escaped else raw,'html.parser')
    blocks, links, parts, stack = [], [], [], []
    buffer=[]
    offset=0

    def flush(kind, path):
        nonlocal offset
        text=''.join(buffer).strip()
        buffer.clear()
        if not text:
            return
        if len(blocks)>=MAX_BLOCKS:
            raise AnalysisError('too_many_blocks')
        rank=int(kind[1]) if re.fullmatch(r'h[1-6]',kind) else 0
        if rank:
            while stack and stack[-1][0]>=rank:
                stack.pop()
        begin=offset
        end=begin+len(text)
        ordinal=len(blocks)
        blocks.append({'begin':begin,'end':end,'kind':'heading' if rank else ('li' if kind=='li' else 'p'),
                       'rank':rank,'ordinal':ordinal,'field_path':'/content','html_path':path,
                       'headings':[i for _,i in stack]})
        parts.append(text)
        offset=end+1
        if rank:
            stack.append((rank,ordinal))

    def walk(parent, kind, path, depth=0):
        if depth>200:
            raise AnalysisError('html_nesting_limit')
        ordinal=0
        for child in parent.children:
            if isinstance(child,Comment):
                continue
            if isinstance(child,NavigableString):
                buffer.append(str(child))
                continue
            if not isinstance(child,Tag):
                continue
            ordinal+=1
            name=child.name.lower()
            child_path=f'{path}/{name}[{ordinal}]'
            if name in SKIP:
                continue
            if name=='br':
                buffer.append('\n')
                continue
            if name=='a':
                links.append({'path':child_path,'href':str(child.get('href','')),
                              'anchor':child.get_text()})
                if len(links)>MAX_BLOCKS:
                    raise AnalysisError('too_many_links')
            if name in BOUNDARY:
                flush(kind,path)
                walk(child,name,child_path,depth+1)
                flush(name,child_path)
            else:
                walk(child,kind,path,depth+1)
    walk(soup,'p','')
    flush('p','')
    text='\n'.join(parts)
    if len(text)>MAX_TEXT or '\x00' in text:
        raise AnalysisError('unsupported_or_oversize_projection')
    return {'recipe':RECIPE,'status':'projected' if text else 'empty_content','text':text,
            'blocks':blocks,'links':links,'escaped_html':escaped,
            'source':source_document['retained_document']}


def direct(source_document):
    # Preserve explicit source fields, not inferred timing or eligibility.
    record=source_document['record']
    fields=[]
    for name in ('id','title','absolute_url','updated_at','location'):
        if name in record:
            fields.append({'field_path':'/'+name,'value':record[name]})
    return {'fields':fields,'candidates':[],'unresolved':[],
            'source':source_document['retained_document']}
