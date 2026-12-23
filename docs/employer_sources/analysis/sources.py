from lib import *
import openpyxl,duckdb,pickle,os
S={}
def add(k,it): S[k]=[(n or '',dom(u) if u else '') for n,u in it if n or u]; print(k,len(S[k]),len({loose(n) for n,_ in S[k] if n}),sum(bool(d) for _,d in S[k]),flush=True)
sp=list(rows('sponsors.csv'))
add('home_office_sponsors',{(r['Organisation Name'],'') for r in sp if r['Route']=='Skilled Worker'})
g=list(rows('gpg2025.csv'));add('gender_pay_gap',[(n,r['CompanyLinkToGPGInfo']) for r in g for n in {r['EmployerName'],r['CurrentName']}])
m=list(rows('msr2026.csv'))+list(rows('msr2025.csv'))
add('modern_slavery_registry',{(n,r['StatementURL']) for r in m for n in (r['OrganisationName'],r['ParentName']) if n and not n.isdigit()})
w=openpyxl.load_workbook(R+'disability.xlsx',read_only=True).worksheets[0]
add('disability_confident',[(str(x[0]),'') for x in w.iter_rows(min_row=2,max_row=20000,max_col=1,values_only=True) if x[0]])
if not os.path.exists('work/iuk.pkl'):
  w=openpyxl.load_workbook(R+'iuk.xlsx',read_only=True).worksheets[0]
  pickle.dump(sorted({(str(x[10]),str(x[12] or ''),str(x[8])) for x in w.iter_rows(min_row=2,values_only=True) if x[10]}),open('work/iuk.pkl','wb'))
iu=pickle.load(open('work/iuk.pkl','rb'));add('innovate_uk',{(a,'') for a,_,_ in iu})
add('wikidata_ch',{(r['iLabel'],r['site']) for r in rows('wd_uk_sites.csv')})
y=json.load(open(R+'yc_all.json'))
add('yc_uk',[(c['name'],c.get('website')) for c in y if 'United Kingdom' in str(c.get('all_locations'))+str(c.get('regions')) and c['status']!='Inactive'])
go={}
for f in glob.glob(R+'gov/*.json'):
  try:
    for o in json.load(open(f))['results']:
      if o['details']['govuk_status'] in('live','exempt','transitioning','joining'): go[o['title']]=''
  except Exception as e: print('bad',f)
add('govuk_orgs',go.items())
c=duckdb.connect()
add('ocg_uk_websites',c.sql("select name,website from 'raw/ukweb.parquet'").fetchall())
pr=[]
for f in ['banks','ins','bs','desig']:
  for r in csv.reader(open(R+f'p_pra_{f}.html',encoding='utf-8-sig',errors='replace')):
    if len(r)>1 and re.fullmatch(r'\d{5,7}',(r[1] or '').strip()): pr.append((r[0],''))
add('pra_lists',pr)
add('ats_directory',c.sql("select name,url from 'raw/st_companies.parquet'").fetchall())
add('storesignal_boards',c.sql("select coalesce(company_name,slug),null from read_csv('raw/storesignal.csv',all_varchar=true)").fetchall())
add('targetjobs_uk300',{(slug(h),'') for _,h in links('targetjobs300',r'^/organisations/')})
add('gradcracker_hubs',{(x.strip().split('/')[1].replace('-',' '),'') for x in open(R+'gc_hubs.txt')})
ads=re.findall(r'/members/([a-z0-9-]+)/</loc>',open(R+'p_adsprof.html').read());add('ads_members',{(re.sub(r'-\d+$','',x).replace('-',' '),'') for x in ads})
d=LH.parse(R+'p_yoc_sup.html').getroot();t=[re.sub(r'\s+',' ',e.text_content()).strip() for e in d.xpath('//h2|//h3|//h4|//strong')];add('cambridge_cs_supporters',{(x,'') for x in t if 1<len(x)<50})
add('vc_index',{(slug(h),'') for _,h in links('index',r'^/companies/[a-z0-9-]+/?$')})
add('vc_mmc',{(slug(h),'') for _,h in links('mmc',r'/portfolio/[a-z0-9-]+/$')})
add('vc_ose',{(slug(h),'') for _,h in links('ose',r'^/portfolio/')})
add('vc_seedcamp',{(dom(h).split('.')[0],h) for _,h in links('seedcamp',r'^http://')})
for k,f in [('vc_balderton','balder2'),('spin_cambridge_enterprise','ce2'),('spin_oui','oui'),('vc_parkwalk','parkwalk'),('vc_northern_gritstone','ngritstone')]:
  add(k,{(dom(h).split('.')[0],h) for _,h in links(f,r'^https?://',r'cam\.ac\.uk|linkedin|youtube|twitter|x\.com|instagram|balderton\.|ox\.ac\.uk|adfs4|parkwalk\.vc|gritstone|google|ukri|unpri')if dom(h)})
def gh(f): return json.load(open(R+f'p_{f}.html'))
add('simplify_interns_uk',{(r['company_name'],'') for r in gh('simply') if re.search(r'\bUK\b|United Kingdom|London|England',' '.join(r['locations']))})
pickle.dump(S,open('work/base.pkl','wb'))
