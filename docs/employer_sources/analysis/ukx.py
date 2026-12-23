import duckdb,time
c=duckdb.connect();c.execute("load httpfs;set threads=3;set http_timeout=60;set http_retries=4")
A="workday successfactors oracle smartrecruiters phenom greenhouse teamtailor workable ashby lever eightfold avature talentbrew icims career_site taleo_enterprise taleo pageup cornerstone pinpoint personio recruitee bamboohr breezy rippling amazon google apple meta tiktok tesla uber jobvite comeet brassring zoho_recruit dayforce ukg gem paradox bending_spoons shopify magnit ycombinator adp homerun".split()
t=time.time()
import os
for a in [x for x in A if not os.path.exists(f'uk/{x}.parquet')]:
  try:
    c.execute(f"""copy (select ats_type,company,title,location,country_iso,company_website,is_stale from 'https://storage.stapply.ai/jobs/v1/{a}/jobs.parquet'
    where country_iso='GB' or (country_iso is null and regexp_matches(coalesce(location,''),'(?i)united kingdom|england|scotland|wales\\b|\\buk\\b|london'))) to 'uk/{a}.parquet' (format parquet)""")
    n=c.execute(f"select count(*),count(distinct company) from 'uk/{a}.parquet'").fetchone();print(a,n,round(time.time()-t),flush=True)
  except Exception as e: print(a,'ERR',str(e)[:100],flush=True)
