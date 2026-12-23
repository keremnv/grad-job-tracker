import pickle,cover,duckdb,re,json,collections,glob,os
from lib import *
S,M,st=pickle.load(open('work/final.pkl','rb'))
core=['postings_uk_all','home_office_sponsors','gender_pay_gap','govuk_orgs']
E,D=cover.build(sum((S[k] for k in core),[]))
toksets=[ ' '+' '.join(toks(n))+' ' for k in core for n,_ in S[k] if n]
blob='\n'.join(toksets)
for b in ['targetjobs_uk300','gradcracker_hubs','cambridge_cs_supporters']:
  miss=[a for a,d in S[b] if not((norm(a) in E or loose(a) in E) or (d and d in D))]
  print('\n',b,len(S[b]),'auto-missed',len(miss))
  for a in miss:
    k=' '.join(toks(loose(a))[:2]);h=[l.strip() for l in re.findall(r'\n ?'+re.escape(k)+r' [^\n]*',blob)][:4]
    if h and len(k)>1: print('   ',a,'->',h)
# domain and careers link availability for early-career employers
c=duckdb.connect()
dm=collections.defaultdict(set)
for k in ['gender_pay_gap','modern_slavery_registry','ocg_uk_websites','wikidata_ch','postings_uk_all','yc_uk','vc_and_spinout_portfolios']:
  for n,d in S[k]:
    if n and d: dm[loose(n)].add((k,d))
ats={loose(n) for n,_ in S['ats_directory'] if n}
for k in ['postings_uk_early_career','postings_uk_all','gender_pay_gap','targetjobs_uk300']:
  z={loose(n) for n,_ in S[k] if n};per=collections.Counter(s for x in z for s in {a for a,_ in dm.get(x,())});print(k,len(z),'any domain',sum(x in dm for x in z),'careers board',sum(x in ats for x in z),dict(per))
FS=[f for f in glob.glob('uk/*.parquet') if os.path.getsize(f)>0]
GM=r"(?i)\b(manchester|salford|stockport|bolton|bury|oldham|rochdale|trafford|wigan|altrincham|warrington|macclesfield|cheadle|wilmslow|knutsford|daresbury)\b"
print('GM employers',c.sql(f"select count(distinct lower(company)),count(*) from read_parquet({FS}) where country_iso='GB' and regexp_matches(coalesce(location,''),'{GM}')").fetchall())
print('non-ATS',c.sql(f"select count(distinct lower(company)) from read_parquet({FS}) where country_iso='GB' and company_website is not null").fetchall())
g=list(rows('gpg2025.csv'));sec=collections.Counter()
def tech(s): return any(re.match(r'(62|63|26|27|28|29|30|61|64|65|66|71|72|35|21|20|06|42|58)\d{3}$',x.strip().zfill(5)) for x in s.replace('\n',',').split(','))
print('GPG relevant SIC',sum(tech(r['SicCodes']) for r in g),len(g))
iu=pickle.load(open('work/iuk.pkl','rb'));print('IUK orgs',len({a.lower() for a,_,_ in iu}),'with CRN',len({b for _,b,_ in iu if b and b!='None'}),'since 2022/23',len({a.lower() for a,_,y in iu if y>='2022'}))
nums={k:v for k,v in {'gpg':{r['CompanyNumber'].strip().zfill(8) for r in g if r['CompanyNumber'].strip()},'msr':{r['CompanyNumber'].strip().zfill(8) for f in('msr2026.csv','msr2025.csv') for r in rows(f) if r['CompanyNumber'].strip()},'iuk':{str(b).zfill(8) for _,b,_ in iu if b and b!='None'},'ocg':{x[0] for x in c.sql("select number from 'raw/ukweb.parquet'").fetchall()},'wd':{r['ch'].strip().zfill(8) for r in rows('wd_uk_sites.csv')}}.items()}
print('ID sizes',{k:len(v) for k,v in nums.items()});print('ID overlap',{a+'&'+b:len(nums[a]&nums[b]) for a in nums for b in nums if a<b})
gd={r['CompanyNumber'].strip().zfill(8) for r in g if dom(r['CompanyLinkToGPGInfo'])};md={r['CompanyNumber'].strip().zfill(8) for f in('msr2026.csv','msr2025.csv') for r in rows(f) if dom(r['StatementURL'])}
print('GPG numbers with own link domain',len(gd&nums['gpg']),'+msr/ocg/wd',len((gd|md|nums['ocg']|nums['wd'])&nums['gpg']))
print('reference union careers board',len(M['ats_directory']))
