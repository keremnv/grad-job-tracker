"""Opt-in single-dispatch Jev adapter. No retries, no implicit credentials or paid calls."""
import math
import os
import json
import time
from jobwatch.analysis.common import digest,pack,AnalysisError


class JevClient:
    """Only explicitly approved public-record experiments may construct a live client.

    max_calls counts reservations before dispatch. The USD cap is conservative
    estimated input cost plus reported costs when available, not a provider billing guarantee.
    """
    def __init__(self,*,api_key,base_url,model,max_calls,usd_limit,usd_per_million,transport=None,ledger_path=None):
        import httpx
        if base_url.rstrip('/') not in ('https://api.typesafe.ai','https://openrouter.ai/api'):
            raise AnalysisError('unapproved_jev_endpoint')
        if not api_key or not model or type(max_calls)!=int or not 0<max_calls<=2000:
            raise AnalysisError('explicit_jev_budget_required')
        if not all(type(x) in (int,float) and math.isfinite(x) and x>0 for x in (usd_limit,usd_per_million)):
            raise AnalysisError('explicit_jev_budget_required')
        if transport is None and ledger_path is None:
            raise AnalysisError('live_receipt_ledger_required')
        self.ledger=None
        if ledger_path is not None:
            self.ledger=os.fdopen(os.open(ledger_path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w')
        self.url=base_url.rstrip('/')+'/v1/systemone'
        self.model=model
        self.max_calls=max_calls
        self.usd_limit=usd_limit
        self.price=usd_per_million
        self.calls=0
        self.reserved_usd=0.0
        self.client=httpx.Client(transport=transport,follow_redirects=False,trust_env=False,timeout=30,
            headers={'Authorization':'Bearer '+api_key,'Accept':'application/json','Content-Type':'application/json'})

    def _log(self,record):
        if self.ledger is not None:
            self.ledger.write(json.dumps(record,sort_keys=True)+"\n")
            self.ledger.flush()
            os.fsync(self.ledger.fileno())

    def evaluate(self,question):
        keys=tuple(question['questions'])
        if not 1<=len(keys)<=64 or any(question['questions'][key].get('type')!='noul' for key in keys):
            raise AnalysisError('invalid_jev_question_batch')
        ident=digest(question)
        base={'request_digest':ident,'model':question['model'],'replicate':question['replicate']}
        if question['model']!=self.model:
            raise AnalysisError('wrong_requested_model')
        body={k:question[k] for k in ('model','state','questions')}
        encoded=pack(body)
        if len(encoded)>262144:
            raise AnalysisError('jev_body_limit')
        # One token per UTF-8 byte plus overhead: deliberately high estimate.
        estimate=(len(encoded)+1024)*self.price/1_000_000
        if self.calls>=self.max_calls or self.reserved_usd+estimate>self.usd_limit:
            return {**base,'status':'budget_exhausted'}
        self.calls+=1
        self.reserved_usd+=estimate
        self._log({**base,'status':'reserved','estimated_usd':estimate,'request_number':self.calls})
        started=time.monotonic()
        try:
            with self.client.stream('POST',self.url,content=encoded) as response:
                if response.status_code!=200:
                    raise AnalysisError('jev_http_failure')
                raw=bytearray()
                for chunk in response.iter_bytes():
                    if len(raw)+len(chunk)>65536:
                        raise AnalysisError('jev_response_limit')
                    raw.extend(chunk)
            import json
            data=json.loads(raw)
            if data['model']!=self.model:
                raise AnalysisError('model_revision_mismatch')
            answers=data['answers']
            if set(answers)!=set(question['questions']):
                raise AnalysisError('missing_or_extra_answers')
            scores={}
            for key in keys:
                v=answers[key]['noul']
                if answers[key]['type']!='noul' or type(v) not in (int,float) or not 0<=v<=1:
                    raise AnalysisError('invalid_noul')
                scores[key]=v
            usage=data.get('usage') or {}
            kept={k:v for k,v in usage.items() if k in ('cost','input_tokens','output_tokens')
                  and type(v) in (int,float) and math.isfinite(v) and v>=0}
            cost=kept.get('cost')
            if cost is not None:
                self.reserved_usd+=max(0,cost-estimate)
            result={**base,'status':'ok','scores':scores,'usage':kept,'estimated_usd':estimate,
                    'seconds':round(time.monotonic()-started,6)}
        except Exception:
            # A failed/unknown reply can still cost money. Keep reservation;
            # do not automatically retry or substitute a probability.
            result={**base,'status':'failed','estimated_usd':estimate,'seconds':round(time.monotonic()-started,6)}

        self._log(result)
        return result

    def close(self):
        self.client.close()
        if self.ledger is not None:
            self.ledger.close()
