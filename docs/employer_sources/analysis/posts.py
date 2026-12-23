import duckdb,re,pickle,collections
from lib import *
import glob,os
FS=[f for f in glob.glob('uk/*.parquet') if os.path.getsize(f)>0]
c=duckdb.connect()
UK=r"(?i)\b(united kingdom|england|scotland|wales|northern ireland|uk|gb|gbr|london|manchester|edinburgh|glasgow|bristol|leeds|cardiff|belfast|sheffield|nottingham|reading, |milton keynes|warrington|salford|stockport)\b"
BAD=r"(?i)(london,? ?(on\b|ontario|ky|oh|kentucky|ohio|ca\b|canada)|new england|new south wales|manchester,? ?(nh|new hampshire|ct|connecticut|tn|mo|nj|me|ky|ga|vt|md|pa|ia|in|us)\b|bristol,? ?(ct|pa|tn|va|ri|wi|in|nh|vt|me|connecticut|virginia|tennessee)\b|reading,? ?(pa|ma|oh)\b|cardiff,? ?(ca|by)|belfast,? ?me|glasgow,? ?(ky|de|mt)|edinburgh,? ?(in|tx)|leeds,? ?(al|ma)|nottingham,? ?(md|nh|pa)|sheffield,? ?(al|oh|ma|ia|village)|warrington,? ?(pa|fl)|north wales|united states|\busa?\b|canada|australia|new zealand|jamaica|south africa)"
c.execute(f"""create table p as
 select 'stapply' src,ats_type ats,company,title,location,company_website web from read_parquet({FS}) where country_iso='GB' and is_stale is not true
 union all select 'wjewell',source_system,company,title,location,null from read_csv('raw/wj.csv.gz',header=true,all_varchar=true) where coalesce(is_staffing_agency,'')<>'true' and (country='GB' or (country is null and regexp_matches(coalesce(location,''),'{UK}') and not regexp_matches(location,'{BAD}')))
 union all select 'jobdatalabs',ats,coalesce(company,board),title,location,null from read_json_auto('raw/jdl/*.jsonl.gz') where regexp_matches(coalesce(location,''),'{UK}') and not regexp_matches(location,'{BAD}')""")
EC=r"(?i)\b(graduate|graduates|grad|intern|interns|internship|internships|placement student|industrial placement|student placement|placement year|year in industry|undergraduate|early careers?|entry[- ]level|junior|trainee|apprentice|apprenticeship|new grad|summer analyst|spring week|off[- ]cycle|campus)\b"
NOT=r"(?i)(graduate (recruit|school|admission|stud(y|ies)|research assist|teaching|programme manager)|internal|recruiter|recruitment|talent|early careers? (partner|manager|lead|advis|consult|co-?ord|spec)|intern(ship)? (manager|coord)|post-?graduate|placement (officer|manager|coord|advis)|teacher|lecturer|nurse|manager,? (graduate|early)|midwi)"
STR=r"(?i)\b(graduate|graduates|grad|intern|interns|internship|internships|industrial placement|placement student|placement year|year in industry|undergraduate|new grad|summer analyst|spring week|off[- ]cycle|campus)\b"
print(c.sql("select src,count(*),count(distinct lower(company)) from p group by 1").fetchall())
c.execute(f"create table q as select *,regexp_matches(title,'{EC}') and not regexp_matches(title,'{NOT}') ec, regexp_matches(title,'{STR}') and not regexp_matches(title,'{NOT}') strict from p")
def names(w,src=None):
  s=f" and src='{src}'" if src else ''
  return c.sql(f"select distinct company,web from q where company is not null and {w}{s}").fetchall()
P={'uk':{},'ec':{},'strict':{}}
for k,w in [('uk','true'),('ec','ec'),('strict','strict')]:
  for src in ['stapply','wjewell','jobdatalabs',None]:
    P[k][src or 'all']=names(w,src);print(k,src,len({loose(x[0]) for x in P[k][src or 'all']}))
print(c.sql("select ats,count(distinct lower(company)) uk,count(distinct lower(company)) filter(ec) ec, count(distinct lower(company)) filter(strict) st from q group by 1 order by 4 desc limit 30").fetchall())
print(c.sql("select company,title,location,ats,src from q where strict using sample 25 (reservoir,7)").fetchall())
pickle.dump(P,open('work/posts.pkl','wb'));c.execute("copy (select * from q where ec) to 'work/ec.parquet'")
