"""Offline verification of the PostgreSQL row hash, using a disposable single-user DB.

This does not use or simulate pg_dump/pg_restore; full PG17 qualification is separate.
"""
import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument('--pg-bin', type=Path, required=True)
args = parser.parse_args()
env = {k:v for k,v in os.environ.items() if not k.startswith(('PG','JOBWATCH_'))}
with tempfile.TemporaryDirectory(prefix='gjw-hash-') as work:
    db = Path(work)/'data'
    subprocess.run([str(args.pg_bin/'initdb'),'-D',str(db),'--locale=C','-E','UTF8',
                    '-U','postgres','--auth-local=trust','--auth-host=reject'],
                   stdout=subprocess.DEVNULL,check=True,env=env)
    def sql(query):
        result=subprocess.run([str(args.pg_bin/'postgres'),'--single','-j','-D',str(db),'postgres'],
                              input=query+'\n\n',text=True,stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT,check=True,env=env).stdout
        assert not re.search(r'(?:ERROR|FATAL|PANIC):',result),result
        return result
    sql("""CREATE TABLE sample (id int,body bytea,amount numeric,observed_at timestamptz,data jsonb);
           INSERT INTO sample VALUES (1,decode('00ffc3a9','hex'),0.12345678901234567890,
           '2026-12-24 00:00:00+00','{"z":1,"a":null}');""")
    digest="""SELECT pg_catalog.encode(pg_catalog.sha256(pg_catalog.convert_to(
              pg_catalog.to_jsonb(t)::text,'UTF8')),'hex') AS row_sha256 FROM sample AS t;"""
    def fingerprint(initial):
        output=sql(initial+""" BEGIN; SET LOCAL TimeZone='UTC'; SET LOCAL DateStyle='ISO, YMD';
          SET LOCAL IntervalStyle='postgres'; SET LOCAL bytea_output='hex';
          SET LOCAL extra_float_digits=3; """+digest+" COMMIT;")
        return re.findall(r'"([0-9a-f]{64})"',output)
    first=fingerprint("SET TimeZone='America/New_York'; SET bytea_output='escape';")
    assert len(first)==1,first
    assert first==fingerprint("SET TimeZone='Asia/Tokyo'; SET bytea_output='hex';")
    sql("UPDATE sample SET amount=amount+0.00000000000000000001;")
    second=fingerprint("")
    assert len(second)==1 and first!=second
    sql("UPDATE sample SET body=decode('00fec3a9','hex');")
    third=fingerprint("")
    assert len(third)==1 and second!=third
    print('PASS: arbitrary binary, session-independent rendering, exact numeric sensitivity, binary sensitivity')
