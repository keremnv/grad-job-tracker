from lib import *
import pickle,sys,os,collections
S=pickle.load(open('work/base.pkl','rb'));P=pickle.load(open('work/posts.pkl','rb'))
if os.path.exists('raw/ise.json'): S['ise_employers']=[(x,'') for x in json.load(open('raw/ise.json'))]
S['postings_uk_all']=[(a,dom(b)) for a,b in P['uk']['all']]
S['postings_uk_stapply']=[(a,dom(b)) for a,b in P['uk']['stapply']]
S['postings_uk_wjewell']=[(a,dom(b)) for a,b in P['uk']['wjewell']]
S['postings_uk_jobdatalabs']=[(a,dom(b)) for a,b in P['uk']['jobdatalabs']]
S['postings_uk_early_career']=[(a,dom(b)) for a,b in P['strict']['all']]
g=lambda f:json.load(open(R+f'p_{f}.html'))
S['workopia_uk_grad']=[(x['company_name'],'') for x in g('wkl')['listings']]
S['eti_uk_ie']=[(x['company'],'') for k in('newgrad','intern') for x in g('eti')[k]['UK & Ireland']]
SOFT={'uk','gb','united','kingdom','group','plc','holdings','international','europe','emea','services','technologies','technology','solutions','careers','london','bank','systems','operations','corporate','global'}
ref=refset()
def build(v):
  E=collections.defaultdict(set);D=collections.defaultdict(set)
  for n,d in v:
    if n:
      E[norm(n)].add(n);l=loose(n)
      if len(l)>2:E[l].add(n)
    if d:D[d].add(n)
  return E,D
def hit(r,E,D):
  o=set()
  for x in r['names']:
    if x in E:o|=E[x]
  for d in r['domains']:
    if d in D:o|={f'[{d}] '+str(sorted(map(str,D[d]))[0])}
  return o
if __name__=='__main__':
  M={};aud={}
  for k,v in S.items():
    E,D=build(v);M[k]={};
    for r in ref:
      h=hit(r,E,D);M[k][r['name']]=bool(h);aud[(k,r['name'])]=sorted(map(str,h))[:4]
  pickle.dump((M,aud,ref,{k:len({loose(n) for n,_ in v if n}) for k,v in S.items()}),open('work/cov.pkl','wb'))
  st=sorted({r['stratum'] for r in ref});N=collections.Counter(r['stratum'] for r in ref)
  print('source'.ljust(27),'all  ',' '.join(x[:9].ljust(9) for x in st));print(' '*27,len(ref),[N[x] for x in st])
  for k in sorted(M,key=lambda k:-sum(M[k].values())):
    print(k.ljust(27),str(sum(M[k].values())).rjust(3),'  ',' '.join(str(sum(M[k][r['name']] for r in ref if r['stratum']==x)).ljust(9) for x in st))
  for k in ['home_office_sponsors','ats_directory','postings_uk_all']: print('\nMISS',k,[r['name'] for r in ref if not M[k][r['name']]])
