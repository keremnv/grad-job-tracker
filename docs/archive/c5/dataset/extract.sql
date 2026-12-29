-- Execute read-only in one consistent snapshot. Export each result as JSON arrays of rows.
-- histories.json
with v as (select posting_key k,observed_at d,id,company c,lower(trim(regexp_replace(title,'[^[:alnum:]]+',' ','g'))) t,location_text l,case when length(description_text)>300 then left(md5(description_text),16) end h
from jobwatch.posting_versions)
select dense_rank() over(order by k),json_agg(json_build_array(extract(epoch
from d),c,t,l,h)
order by d,id)
from v
group by k
order by k;
-- boards.json
select board,native_id,title,location_text, length(description_text),left(md5(description_text),16)
from jobwatch.research_postings
where company='Lloyds Banking Group'
order by board,native_id;
-- overlap.json (diagnostic, the first 20,000 characters only)
with z as (select company, title,lag(title) over w old,description_text b,lag(description_text) over w a
from jobwatch.posting_versions
window w as (partition by posting_key
order by observed_at,id)),
p as (select *,to_tsvector('simple',left(a,20000)) x,to_tsvector('simple',left(b,20000)) y
from z
where lower(trim(regexp_replace(title,'[^[:alnum:]]+',' ','g')))<>lower(trim(regexp_replace(old,'[^[:alnum:]]+',' ','g'))) and a<>b) select company,old,title,round(2.0*cardinality(array(select unnest(tsvector_to_array(x)) intersect select unnest(tsvector_to_array(y))))/nullif(length(x)+length(y),0),3) s
from p
order by s;
