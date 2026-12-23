from lib import *
import cover,pickle,collections,duckdb,itertools
from rulings import R
S=dict(cover.S);ref=cover.ref
d=LH.parse('raw/p_yoc_sup.html').getroot();b=d.xpath('//*[contains(text(),"Current number of supporters")]')[0];p=b.getparent()
while len(p.text_content())<20000:p=p.getparent()
cs={}
for e in p.iter('strong','a'):
  t=re.sub(r'\s+',' ',e.text_content()).strip()
  if e.tag=='a' and (e.get('href')or'').startswith('http') and '@' not in e.get('href') and 1<len(t)<45 and '.' not in t[-5:]: cs[t]=e.get('href')
S['cambridge_cs_supporters']=[(k,dom(v)) for k,v in cs.items()]
h=LH.parse('raw/p_targetjobs300.html').getroot();tj={}
for a in h.iter('a'):
  if (a.get('href')or'').startswith('/organisations/'):
    t=[x.strip() for x in a.itertext() if x.strip() and not x.startswith(('const ','{'))]
    if t: tj[t[0]]=''
S['targetjobs_uk300']=list(tj.items())
wl=[(e['company'],dom(e.get('careers_url'))) for e in json.load(open('../../employer-population-sources/config/employers.json'))['employers']]
# groups
VC=[k for k in S if k.startswith(('vc_','spin_'))];S['vc_and_spinout_portfolios']=sum((S[k] for k in VC),[])
for k in VC: del S[k]
S['grad_repos']=S.pop('workopia_uk_grad')+S.pop('eti_uk_ie')+S.pop('simplify_interns_uk')
M={}
for k,v in S.items():
  E,D=cover.build(v);M[k]={r['name'] for r in ref if cover.hit(r,E,D)}
for (k,n),(ok,_) in R.items():
  if k in M: (M[k].add if ok else M[k].discard)(n)
M['postings_uk_stapply']|=set();N={r['name'] for r in ref};st=collections.OrderedDict((s,[r['name'] for r in ref if r['stratum']==s]) for s in dict.fromkeys(r['stratum'] for r in ref))
size={k:len({loose(n) for n,_ in v if n}) for k,v in S.items()}
out={'reference_n':len(N),'coverage':{k:{'names':size[k],'ref':len(M[k]),**{s:len(M[k]&set(x)) for s,x in st.items()}} for k in sorted(M,key=lambda k:-len(M[k]))}}
print('strata',{s:len(x) for s,x in st.items()})
for k,v in out['coverage'].items(): print(k.ljust(27),v)
SUB={'postings_uk_stapply','postings_uk_wjewell','postings_uk_jobdatalabs','postings_uk_early_career'}
def greedy(cands,start=()):
  C=set().union(*[M[k] for k in start]) if start else set();o=[]
  while 1:
    k=max(cands,key=lambda k:(len(M[k]-C),-size[k]))
    if not M[k]-C:break
    o.append((k,len(M[k]-C),len(C|M[k]),sorted(M[k]-C)[:14]));C|=M[k]
  return o,C
print('\nGREEDY any');g,C=greedy([k for k in M if k not in SUB]);[print(' ',x) for x in g];print('never',sorted(N-C))
print('\nGREEDY starting from postings');g2,C2=greedy([k for k in M if k not in SUB],['postings_uk_all']);[print(' ',x) for x in g2]
out['greedy']=g2
# selective evidence (sources implying recruiting relevance)
rel=['postings_uk_early_career','gradcracker_hubs','targetjobs_uk300','ise_employers','grad_repos','cambridge_cs_supporters']
Cr=set().union(*[M[k] for k in rel]);print('\nrelevance-bearing union',len(Cr),{s:len(Cr&set(x)) for s,x in st.items()},'missing',sorted(N-Cr))
# independent benchmarks
def cover_list(L,k):
  E,D=cover.build(S[k]) if isinstance(k,str) else k;n=0
  for a,dd in L:
    if (norm(a) in E or loose(a) in E) and len(loose(a))>1 or (dd and dd in D): n+=1
  return n
bench={'targetjobs_uk300':S['targetjobs_uk300'],'gradcracker_hubs':S['gradcracker_hubs'],'cambridge_cs_supporters':S['cambridge_cs_supporters'],'project_watchlist':wl}
out['benchmarks']={}
combo={'postings+sponsors':['postings_uk_all','home_office_sponsors'],'postings+sponsors+gpg':['postings_uk_all','home_office_sponsors','gender_pay_gap'],'postings+sponsors+gpg+govuk+iuk':['postings_uk_all','home_office_sponsors','gender_pay_gap','govuk_orgs','innovate_uk'],'postings+gpg+govuk':['postings_uk_all','gender_pay_gap','govuk_orgs']}
for b,L in bench.items():
  L=list(L);r={k:cover_list(L,k) for k in ['postings_uk_all','postings_uk_early_career','ats_directory','home_office_sponsors','gender_pay_gap','modern_slavery_registry','disability_confident','innovate_uk','ocg_uk_websites','ise_employers','grad_repos']}
  for c,ks in combo.items(): r[c]=cover_list(L,cover.build(sum((S[k] for k in ks),[])))
  out['benchmarks'][b]={'n':len(L),**r};print('\nBENCH',b,len(L),r)
for c,ks in combo.items():
  u=set().union(*[M[k] for k in ks]);out.setdefault('combos',{})[c]={'ref':len(u),'names':len({loose(n) for k in ks for n,_ in S[k] if n}),'missing':sorted(N-u)};print(c,out['combos'][c])
# overlap by normalised name
big=['postings_uk_all','postings_uk_early_career','home_office_sponsors','gender_pay_gap','modern_slavery_registry','disability_confident','innovate_uk','ocg_uk_websites','wikidata_ch','ats_directory','ads_members','gradcracker_hubs','targetjobs_uk300','ise_employers','grad_repos','vc_and_spinout_portfolios','govuk_orgs']
Z={k:{loose(n) for n,_ in S[k] if n}-{''} for k in big}
out['overlap']={a:{b:len(Z[a]&Z[b]) for b in big} for a in big}
print('\nOVERLAP % of row in column');print(' '*26,' '.join(b[:8] for b in big))
for a in big: print(a.ljust(26),str(len(Z[a])).rjust(6),' '.join(f'{100*len(Z[a]&Z[b])/len(Z[a]):.0f}'.rjust(8) for b in big))
json.dump(out,open('work/analysis.json','w'),indent=1,default=list);pickle.dump((S,M,st),open('work/final.pkl','wb'))
