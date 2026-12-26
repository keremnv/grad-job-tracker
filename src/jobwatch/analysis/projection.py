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


def _html(source_document, raw, field_path="/content"):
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
                       'rank':rank,'ordinal':ordinal,'field_path':field_path,'html_path':path,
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


def project(source_document):
    if 'source_fields' not in source_document:
        return _html(source_document, source_document['record'].get('content'))
    from .retained import at
    blocks, links, parts = [], [], []
    offset = 0
    pending_heading = None
    present = False
    for path, kind in source_document['source_fields']:
        raw = at(source_document['record'], path)
        if raw is None:
            pending_heading = None
            continue
        present = True
        if raw == '':
            pending_heading = None
            continue
        if not isinstance(raw, str) or len(raw)>MAX_TEXT or '\x00' in raw:
            raise AnalysisError('unsupported_or_oversize_content')
        if kind == 'html':
            fragment = _html(source_document, raw, path)
        else:
            # Preserve plain text as text, not HTML (e.g. C++ templates).
            value = raw.strip()
            fragment = {'text': value, 'links': [], 'blocks': [
                {'begin': 0, 'end': len(value), 'kind': 'heading' if kind=='heading' else 'p',
                 'rank': 2 if kind=='heading' else 0, 'ordinal': 0, 'field_path': path,
                 'html_path': '', 'headings': []}] if value else []}
        if not fragment['text']:
            pending_heading = None
            continue
        base = len(blocks)
        # Only a Lever list's own directly preceding title may scope its body.
        inherited = [pending_heading] if (pending_heading is not None
                     and path.endswith('/content') and path.rsplit('/',1)[0] ==
                         blocks[pending_heading]['field_path'].rsplit('/',1)[0]) else []
        for block in fragment['blocks']:
            blocks.append({**block, 'begin': block['begin']+offset, 'end': block['end']+offset,
                'ordinal': block['ordinal']+base,
                'headings': inherited + [h+base for h in block['headings']]})
        for link in fragment['links']:
            links.append({**link,'field_path':path})
        pending_heading = base if kind=='heading' else None
        parts.append(fragment['text'])
        offset += len(fragment['text'])+1
        if offset>MAX_TEXT+1 or len(blocks)>MAX_BLOCKS or len(links)>MAX_BLOCKS:
            raise AnalysisError('retained_projection_limit')
    return {'recipe':'retained-provider-fields-v1','status':'projected' if parts else
            ('empty_content' if present else 'missing_content'),
            'text':'\n'.join(parts),'blocks':blocks,'links':links,
            'source':source_document['retained_document']}


def direct(source_document):
    # Preserve explicit source fields, not inferred timing or eligibility.
    record=source_document['record']
    fields=[]
    if 'source_fields' not in source_document:
        for name in ('id','title','absolute_url','updated_at','location'):
            if name in record:
                fields.append({'field_path':'/'+name,'value':record[name]})
        return {'fields':fields,'candidates':[],'unresolved':[],
                'source':source_document['retained_document']}
    from .retained import at
    provider=source_document.get('provider','greenhouse')
    paths={
        'greenhouse':('/id','/title','/absolute_url','/updated_at','/location'),
        'ashby':('/id','/title','/jobUrl','/publishedAt','/location'),
        'lever':('/id','/text','/hostedUrl','/categories','/createdAt'),
        'workable':('/shortcode','/title','/url','/published_on','/locations'),
        'workday':('/job_url','/json_ld/title','/json_ld/jobLocation','/json_ld/datePosted','/json_ld/validThrough'),
        'smartrecruiters':('/detail/id','/detail/name','/detail/applyUrl','/detail/location','/detail/releasedDate','/summary/releasedDate'),
    }[provider]
    if source_document.get('evidence_origin')=='legacy_index':
        paths=('/legacy_row/title','/legacy_row/url','/legacy_row/location','/legacy_row/external_id')
    for path in paths:
        value=at(record,path)
        if value is not None:
            fields.append({'field_path':path,'value':value})
    return {'fields':fields,'candidates':[],'unresolved':[],
            'source':source_document['retained_document']}
