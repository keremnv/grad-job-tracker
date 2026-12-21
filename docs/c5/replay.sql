-- Run on one consistent snapshot. Export each result as a JSON array of row arrays.
-- histories.json
with v as (select posting_key k, observed_at d, id, company c, lower(trim(regexp_replace(title,'[^[:alnum:]]+',' ','g'))) t, location_text l, case when length(description_text)>300 then md5(description_text) end h
from jobwatch.posting_versions),
seq as (select *, lag(t) over w prev
from v window w as (partition by k order by d,id)),
queries as (select distinct on(k) *
from seq
where prev<>t order by k,d,id)
select dense_rank() over(order by k),json_agg(json_build_array(extract(epoch
from d),c,t,l,left(h,16)) order by d,id)
from v
where c in (select c
from queries)
group by k order by k;

-- terms.json. If needed, page the queries CTE in posting key order before joining to v.
with v as (select posting_key k, observed_at d, id, company c, lower(trim(regexp_replace(title,'[^[:alnum:]]+',' ','g'))) t, location_text l, case when length(description_text)>300 then md5(description_text) end h
from jobwatch.posting_versions),
seq as (select *, lag(t) over w prev
from v window w as (partition by k order by d,id)),
queries as (select distinct on(k) *
from seq
where prev<>t order by k,d,id) ,
ix as (select distinct k, dense_rank() over(order by k) n
from v
where c in (select c
from queries)),
pairs as (select distinct on (q.k,p.k) q.k a,p.k b,q.id qid,p.id pid
from queries q join v p on q.c=p.c and p.d<q.d
group by q.k,p.k,q.id,p.id,p.d order by q.k,p.k,p.d desc,p.id desc),
scores as (select a.n x,b.n y, round(2.0 * cardinality(array(select unnest(tsvector_to_array(l.search_tsv)) intersect select unnest(tsvector_to_array(r.search_tsv)))) / nullif(length(l.search_tsv)+length(r.search_tsv),0),6) score
from pairs join ix a on a.k=pairs.a join ix b on b.k=pairs.b join jobwatch.posting_versions l on l.id=pairs.qid join jobwatch.posting_versions r on r.id=pairs.pid)
select x,json_agg(array[y,score] order by score desc,y)
from (select *,rank() over(partition by x order by score desc) as rn
from scores) ranked
where rn<=10
group by x order by x;
