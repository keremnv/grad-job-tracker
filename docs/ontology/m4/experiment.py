"""Private experiment files only. No production SQL, collection, or default paid inference."""
import argparse
import json
import os
from pathlib import Path
from jobwatch.resolution import evaluation
from jobwatch.resolution.jev import JevClient

def read(path):
    return json.loads(path.read_text())

def write(path,value):
    with path.open('x') as f:
        json.dump(value,f,indent=2,sort_keys=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--records',type=Path,required=True)
    p.add_argument('--freeze',type=Path,required=True)
    p.add_argument('--queries',type=Path,help='Create new freeze; list of query version IDs')
    p.add_argument('--relations',nargs='+',default=['opportunity'])
    p.add_argument('--labels',type=Path)
    p.add_argument('--output',type=Path)
    p.add_argument('--model',default='not-run')
    p.add_argument('--replicate',default='1')
    p.add_argument('--approved-public-inputs',action='store_true')
    p.add_argument('--live',action='store_true')
    p.add_argument('--receipt-ledger',type=Path,help='New private JSONL ledger for live requests')
    p.add_argument('--replay-ledger',type=Path,help='Reuse exact recorded receipts; never dispatch')
    p.add_argument('--max-calls',type=int)
    p.add_argument('--usd-limit',type=float)
    p.add_argument('--usd-per-million',type=float)
    p.add_argument('--base-url',default='https://api.typesafe.ai')
    a=p.parse_args()
    records=read(a.records)
    if a.queries:
        if a.live or a.labels or a.output:
            p.error('Freeze in a separate step before looking at labels or calling a model')
        write(a.freeze,evaluation.freeze(records,read(a.queries),relations=a.relations))
        return
    if not a.labels or not a.output or a.output.exists():
        p.error('Provide private labels and a new output path')
    client=None
    recorded={}
    if a.live and a.replay_ledger:
        p.error('Live and replay are mutually exclusive')
    if a.replay_ledger:
        for line in a.replay_ledger.read_text().splitlines():
            receipt=json.loads(line)
            if receipt.get('status') in ('ok','failed'):
                if receipt['request_digest'] in recorded:
                    p.error('Duplicate completed receipt')
                recorded[receipt['request_digest']]=receipt
    if a.live:
        if not a.approved_public_inputs or not all(x is not None for x in (a.max_calls,a.usd_limit,a.usd_per_million)) or a.model=='not-run' or a.receipt_ledger is None:
            p.error('Live comparison requires reviewed public inputs, explicit model and approved budgets')
        client=JevClient(api_key=os.environ['TYPESAFE_API_KEY'],base_url=a.base_url,model=a.model,
              max_calls=a.max_calls,usd_limit=a.usd_limit,usd_per_million=a.usd_per_million,ledger_path=a.receipt_ledger)
    try:
        from jobwatch.analysis.common import digest
        replay=lambda q:recorded.get(digest(q),{'status':'not_run','request_digest':digest(q)})
        result=evaluation.compare(read(a.freeze),records,read(a.labels),
            model_config={'model':a.model,'replicate':a.replicate},
            receipt_provider=client.evaluate if client else replay if a.replay_ledger else None)
        if client:
            result['request_reservations']=client.calls
            result['estimated_or_reported_reserved_usd']=client.reserved_usd
        write(a.output,result)
    finally:
        if client:
            client.close()

if __name__=='__main__':
    main()
