"""Run the actual extraction graph on a private JSONL export, no DB/model/network."""
import argparse
import base64
from collections import Counter
import json
from pathlib import Path
from jobwatch.analysis.common import AnalysisError
from jobwatch.analysis.evaluation import evaluate_record, extraction_summary


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('rows',type=Path,help='JSONL arrays in the exact SELECT order in README.md')
    parser.add_argument('report',type=Path,help='New private aggregate report')
    parser.add_argument('--labels',type=Path,help='Private JSON array of independently adjudicated labels')
    parser.add_argument('--private-results',type=Path,help='New private result file with per-version envelopes')
    args=parser.parse_args()
    results=[]
    failures=Counter()
    for line in args.rows.read_text().splitlines():
        vals=json.loads(line)
        row=dict(zip(('id','provider','origin','board','native_id','region','evidence_sha256','evidence','observed_at'),vals,strict=True))
        row['evidence']=base64.b64decode(row['evidence'],validate=False)
        try:
            results.append(evaluate_record(row))
        except AnalysisError as exc:
            failures[str(exc)]+=1
            results.append({'version_id':row['id'],'evidence_sha256':row['evidence_sha256'],
                'provider':row['provider'],'origin':row['origin'],
                'families':{f:{'status':'source_failed','published':[],'review':[],'unresolved':[]}
                            for f in ('qualification','timing')},'failures':{'source':str(exc)}})
    labels=json.loads(args.labels.read_text()) if args.labels else []
    report={'records':len(results),'source_failures':dict(failures),'overall':extraction_summary(results,labels),
            'strata':{f'{p}/{o}':extraction_summary([r for r in results if (r['provider'],r['origin'])==(p,o)])
                      for p,o in sorted({(r['provider'],r['origin']) for r in results})}}
    with args.report.open('x',encoding='utf-8') as f:
        json.dump(report,f,indent=2)
    if args.private_results:
        with args.private_results.open('x',encoding='utf-8') as f:
            json.dump(results,f,indent=2)


if __name__=='__main__':
    main()
