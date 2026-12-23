import re,csv,json,glob,unicodedata
from urllib.parse import urlparse
import lxml.html as LH
R='raw/'
LEGAL={'public','limited','ltd','plc','llp','lp','inc','incorporated','llc','corp','corporation','co','company','cic','cio','bv','b','v','ag','sa','se','gmbh','nv','ab','as','oy','spa','sarl','pte','pty','the'}
GEN=LEGAL|{'uk','gb','united','kingdom','group','holdings','holding','international','europe','emea','global','services','london','england','careers','career','jobs','great','britain','and','plc.','worldwide','external','site','early','graduate','talent'}
def toks(s):
  s=unicodedata.normalize('NFKD',s or '').encode('ascii','ignore').decode().lower().replace('&',' and ').replace("'",'')
  return re.sub(r'[^a-z0-9]+',' ',s).split()
def norm(s):
  """strict: legal form words removed only"""
  t=[x for x in toks(s) if x not in LEGAL and x!='and'];return ' '.join(t)
def loose(s):
  t=[x for x in toks(s) if x not in GEN];return ' '.join(t) or norm(s)
TWO={'co.uk','org.uk','ac.uk','gov.uk','nhs.uk','ltd.uk','plc.uk','com.au','co.jp','me.uk','net.uk','mod.uk'}
SHARED={'linkedin.com','facebook.com','wordpress.com','wixsite.com','google.com','sharepoint.com','azureedge.net','amazonaws.com','windows.net','cloudfront.net','ctfassets.net','hubspotusercontent.net','gov.uk','service.gov.uk','youtube.com','twitter.com','x.com','instagram.com','dropbox.com','issuu.com','bit.ly','squarespace.com','wix.com','github.com','notion.site','gender-pay-gap.service.gov.uk','crunchbase.com','ashbyhq.com','greenhouse.io','lever.co','workable.com'}
def dom(u):
  u=(u or '').strip().lower()
  if not u or '.' not in u:return ''
  try:h=urlparse(u if '//' in u else 'http://'+u).netloc.split('@')[-1].split(':')[0]
  except ValueError:return ''
  p=h.strip('.').split('.')
  if len(p)<2:return ''
  d='.'.join(p[-3:]) if '.'.join(p[-2:]) in TWO and len(p)>2 else '.'.join(p[-2:])
  return '' if d in SHARED else d
def rows(f,enc='utf-8-sig'): return csv.DictReader(open(R+f,encoding=enc,errors='replace'))
def refset():
  o=[]
  for r in csv.DictReader(open('reference.psv'),delimiter='|'):
    al=[a.strip() for a in r['aliases'].split(';') if a.strip()]
    ds={dom(a) for a in al+[r['domain']] if '.' in a and ' ' not in a.strip() and '/' not in a}-{''}
    nm=[r['name']]+[a for a in al if not re.fullmatch(r'[\w-]+(\.[\w-]+)+',a) and '/' not in a]
    if '(' in r['name']: nm.append(re.sub(r'\(.*?\)','',r['name']).strip())
    o.append(dict(name=r['name'],stratum=r['stratum'],domains=ds,names={norm(x) for x in nm}|{loose(x) for x in nm if len(loose(x))>2}))
  return o
def links(f,pat,neg=None):
  d=LH.parse(R+f'p_{f}.html').getroot();o=[]
  for a in d.iter('a'):
    h=a.get('href') or ''
    if re.search(pat,h) and not(neg and re.search(neg,h)): o.append((re.sub(r'\s+',' ',a.text_content()).strip(),h))
  return o
def slug(h): return h.rstrip('/').split('/')[-1].replace('-',' ')
