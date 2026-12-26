"""Comparators for the condition extractor. Fixed on development data before the single test run.

keyword       the M6 coverage-scan patterns, given the most favourable reading they support
polarity      a careful sentence-level regular expression with negation and hedging: what direct SQL or Python would do
embedding     a local MiniLM encoder with logistic regression, trained on development sentences and the synthetic cases
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import numpy as np

HERE = Path(__file__).parent
F = re.I | re.S
SPLIT = re.compile(r'<[^<>]{1,400}>|\n+|(?<=[.!?;])\s+(?=[A-Z0-9])')
CLASSES = [('sponsorship', 'offered'), ('sponsorship', 'conditional'), ('sponsorship', 'unavailable'), ('work_authorisation', 'required'),
           ('work_authorisation', 'preferred'), ('work_authorisation', 'accepted'), ('citizenship', 'required'), ('clearance', 'required'),
           ('clearance', 'preferred'), ('clearance', 'unresolved')]
EMBED = '''
import json, sys, torch, numpy as np
from transformers import AutoModel, AutoTokenizer
torch.set_num_threads(4)
src, dst, model = sys.argv[1:]
t, m, s, out = AutoTokenizer.from_pretrained(model, local_files_only=True), AutoModel.from_pretrained(model, local_files_only=True).eval(), json.load(open(src)), []
order = sorted(range(len(s)), key=lambda i: len(s[i]))
with torch.no_grad():
    for i in range(0, len(s), 64):
        b = t([s[j] for j in order[i:i + 64]], padding=True, truncation=True, max_length=128, return_tensors='pt')
        h, k = m(**b).last_hidden_state, b['attention_mask'].unsqueeze(-1)
        out.append(torch.nn.functional.normalize((h * k).sum(1) / k.sum(1), dim=1).numpy())
x = np.concatenate(out); y = np.empty_like(x); y[order] = x
np.save(dst, y)
'''


def sentences(text):
    return [s.strip() for s in SPLIT.split(text) if len(s.strip()) > 3]


def keyword(text):
    out = set()
    if re.search(r'\bvisa\b|right to work|work authori[sz]ation|work permit', text, F):
        out.add(('work_authorisation', 'required'))
    if re.search(r"(?:not|unable|cannot|can.t|don.t) .{0,40}\bsponsor", text, F):
        out.add(('sponsorship', 'unavailable'))
    elif re.search(r'\bsponsor(?:ship)?\b.{0,30}\b(?:available|offered|provided)\b|\b(?:offer|provide)s?\b.{0,30}\bsponsorship', text, F):
        out.add(('sponsorship', 'offered'))
    return out


def polarity_revised(text):
    """The same regular expression after one correction pass over the round-one errors, as the extractor had."""
    out = set()
    for s in sentences(text):
        topic = re.search(r'visa|work permit|sponsorship (?:is|for|at)|(?:offer|provide|require|need|without) .{0,30}sponsorship|sponsorship licen[cs]e', s, F) and re.search(r'sponsor', s, F)
        if topic and not re.search(r'\bevents?\b|\bexams?\b|executive|partnership|^\W*[a-z]+ing\b', s, F):
            if re.search(r"\b(?:may|might|case.by.case|some roles|not all|not every|eligible roles|once|after|subject to|depending)\b", s, F):
                out.add(('sponsorship', 'conditional'))
            elif re.search(r"\b(?:not|unable|cannot|without|no|never|unavailable)\b|n['’]t\b", s, F):
                out.add(('sponsorship', 'unavailable'))
            else:
                out.add(('sponsorship', 'offered'))
        soft = 'preferred' if re.search(r'prefer|desirable|ideally|a plus|advantage|beneficial', s, F) else None
        if re.search(r'right to work|(?:eligible|authori[sz]ed|authori[sz]ation|eligibility) to work', s, F) and not re.search(r'\bverif', s, F):
            out.add(('work_authorisation', soft or 'required'))
        if re.search(r'\b(?:security|SC|DV|CTC|NATO|secret|gov|developed)\b.{0,30}\b(?:clearance|vetting)\b', s, F):
            out.add(('clearance', soft or ('unresolved' if re.search(r'\bmay need\b|\bsome\b|if required', s, F) else 'required')))
        if re.search(r'\b(?:british|uk|us|u\.s\.) (?:citizen\w*|nationals?\b(?! (?:security|law|insurance)))', s, F):
            out.add(('citizenship', soft or 'required'))
    return out


def polarity(text):
    out = set()
    for s in sentences(text):
        if re.search(r'visa sponsor|sponsor\w* .{0,30}\bvisas?\b|sponsorship|work permit sponsor', s, F) and not re.search(r'\bevents?\b|\bexams?\b|executive|partnership', s, F):
            if re.search(r"\b(?:may|might|case.by.case|consider|some roles|not all|not every|eligible roles)\b", s, F):
                out.add(('sponsorship', 'conditional'))
            elif re.search(r"\b(?:not|unable|cannot|without|no|never|unavailable)\b|n['’]t\b", s, F):
                out.add(('sponsorship', 'unavailable'))
            else:
                out.add(('sponsorship', 'offered'))
        soft = 'preferred' if re.search(r'prefer|desirable|ideally|a plus|advantage|beneficial', s, F) else None
        if re.search(r'right to work|(?:eligible|authori[sz]ed|authori[sz]ation|eligibility) to work', s, F):
            out.add(('work_authorisation', soft or 'required'))
        if re.search(r'\b(?:security|SC|DV|CTC|NATO|secret)\b.{0,30}\b(?:clearance|vetting)\b', s, F):
            out.add(('clearance', soft or ('unresolved' if re.search(r'\bmay\b|\bsome\b|if required', s, F) else 'required')))
        if re.search(r'\b(?:british|uk|us|u\.s\.) (?:citizen|national)\w*', s, F):
            out.add(('citizenship', soft or 'required'))
    return out


def embed(texts, work, python, model):
    """Vectors for sentences, kept in a private cache so each distinct sentence is encoded once."""
    store = work / 'embeddings.npz'
    known = {}
    if store.exists():
        with np.load(store) as z:
            known = dict(zip(z['key'].tolist(), z['vector']))
    key = lambda s: hashlib.sha256(s.encode()).hexdigest()[:20]
    new = {key(s): s for s in texts if key(s) not in known}
    if new:
        with tempfile.TemporaryDirectory(dir=work) as tmp:
            src, dst = Path(tmp) / 'in.json', Path(tmp) / 'out.npy'
            src.write_text(json.dumps(list(new.values())))
            subprocess.run([python, '-c', EMBED, str(src), str(dst), str(model)], check=True, env={'HF_HUB_OFFLINE': '1', 'TRANSFORMERS_OFFLINE': '1', 'PATH': '/usr/bin'})
            known.update(zip(new, np.load(dst)))
        np.savez(store, key=np.array(list(known)), vector=np.stack(list(known.values())))
    return np.stack([known[key(s)] for s in texts])


class Classifier:
    """One-vs-rest logistic regression on sentence embeddings; the threshold comes from employer-held-out development folds."""

    def __init__(self, work, python, model, splits=('dev',)):
        from sklearn.linear_model import LogisticRegression
        self.args = (work, python, model)
        self.new = lambda: LogisticRegression(class_weight='balanced', max_iter=2000, **({'alpha': .1} if 'alpha' in LogisticRegression().get_params() else {'C': 10}))
        docs = [d for s in splits for d in json.loads((work / f'sample-{s}.json').read_text())]
        gold = {x['doc']: x['labels'] for s in splits for x in json.loads((work / f'labels-{s}.json').read_text())}
        net = re.compile(r'sponsor|visa|right to work|authori|clearance|citizen|national', F)
        rows = []
        for d in docs:
            for s in sentences(d['text']):
                y = {(g['kind'], g['value']) for g in gold[d['doc']] if g['quote'] in s}
                # An unlabelled repeat of a labelled reading is neither a positive nor a fair negative.
                if y or not (gold[d['doc']] and net.search(s)):
                    rows.append((d['slug'], s, y, d['doc']))
        extra = [('synthetic', c['text'], {tuple(e) for e in c['expect']}) for c in json.loads((HERE / 'synthetic_cases.json').read_text())]
        self.rows = rows + extra
        self.x = embed([r[1] for r in self.rows], work, python, model)
        groups = sorted({r[0] for r in rows})
        score = np.zeros((len(rows), len(CLASSES)))
        for fold in range(5):
            held = {g for i, g in enumerate(groups) if i % 5 == fold}
            keep = np.array([r[0] not in held for r in self.rows])
            at = [i for i, r in enumerate(rows) if r[0] in held]
            score[at] = self._fit(keep)(self.x[at])
        where = {d['doc']: [i for i, r in enumerate(rows) if r[3] == d['doc']] for d in docs}

        def f1(t):
            tp = fp = fn = 0
            for d in docs:
                at = where[d['doc']]
                got = {CLASSES[j] for j in np.where((score[at] >= t).any(0))[0]} if at else set()
                want = {(g['kind'], g['value']) for g in gold[d['doc']]}
                tp, fp, fn = tp + len(got & want), fp + len(got - want), fn + len(want - got)
            return 2 * tp / (2 * tp + fp + fn)
        self.threshold = max((round(t, 2) for t in np.arange(.3, .99, .02)), key=f1)
        self.cv = f1(self.threshold)
        self.model = self._fit(np.ones(len(self.rows), bool))

    def _fit(self, keep):
        x, models = self.x[keep], []
        for c in CLASSES:
            y = np.array([c in r[2] for r, k in zip(self.rows, keep) if k])
            models.append(self.new().fit(x, y) if y.sum() > 1 else None)
        return lambda q: np.stack([m.predict_proba(q)[:, 1] if m else np.zeros(len(q)) for m in models], 1)

    def predict(self, docs):
        parts = [(d['doc'], s) for d in docs for s in sentences(d['text'])]
        work, python, model = self.args
        p = self.model(embed([s for _, s in parts], work, python, model))
        out = {d['doc']: set() for d in docs}
        for (doc, _), row in zip(parts, p):
            out[doc] |= {CLASSES[j] for j in np.where(row >= self.threshold)[0]}
        return out


def run(work, split, python, model):
    from score import compare, paired, predictions, summary, weighted
    docs = json.loads((work / f'sample-{split}.json').read_text())
    labels = {x['doc']: x for x in json.loads((work / f'labels-{split}.json').read_text())}
    as_items = lambda s: [{'kind': k, 'value': v} for k, v in s]
    clf = Classifier(work, python, model)
    learned = clf.predict(docs)
    methods = {'keyword': lambda d: as_items(keyword(d['text'])), 'polarity': lambda d: as_items(polarity(d['text'])),
               'embedding': lambda d: as_items(learned[d['doc']]), 'ontology': lambda d: predictions(d)[0]}
    if split == 'round2':
        # The extractor was corrected with round one, so the comparators may learn from it too.
        clf = Classifier(work, python, model, ('dev', 'test'))
        relearned = clf.predict(docs)
        methods.update(polarity_revised=lambda d: as_items(polarity_revised(d['text'])), embedding_retrained=lambda d: as_items(relearned[d['doc']]))
    rows = {n: compare(docs, labels, f) for n, f in methods.items()}
    out = {n: summary(r) for n, r in rows.items()}
    weights = {d['doc']: d['cluster_docs'] for d in docs}
    for n, r in rows.items():
        out[n]['advert_weighted'] = weighted(r, weights)
        if n != 'ontology':
            out[n]['ontology_minus_this_f1'] = paired(rows['ontology'], r)
    out['embedding_retrained' if split == 'round2' else 'embedding'].update(threshold=float(clf.threshold), dev_cross_validated_f1=clf.cv)
    return out, rows


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--work', type=Path, required=True)
    p.add_argument('--split', choices=('dev', 'test', 'round2'), default='dev')
    p.add_argument('--model', type=Path, required=True)
    p.add_argument('--model-python', required=True)
    p.add_argument('--out', type=Path)
    p.add_argument('--show', action='store_true')
    p.add_argument('--encode-only', action='store_true', help='fill the sentence cache and stop, computing no prediction')
    a = p.parse_args()
    sys.path.insert(0, str(HERE))
    if a.encode_only:
        texts = [s for d in json.loads((a.work / f'sample-{a.split}.json').read_text()) for s in sentences(d['text'])]
        print('encoded', embed(texts, a.work, a.model_python, a.model).shape)
        sys.exit()
    out, rows = run(a.work, a.split, a.model_python, a.model)
    for n, s in out.items():
        print(n, *(f"{k}:{'-' if v['f1'] is None else format(v['f1'], '.2f')}({v['tp']}/{v['fp']}/{v['fn']})" for k, v in s.items() if isinstance(v, dict) and 'tp' in v),
              'P', s['all']['precision'] and round(s['all']['precision'], 3), 'R', s['all']['recall'] and round(s['all']['recall'], 3), s['interval_95_by_employer']['f1'])
    if a.show:
        for n, rs in rows.items():
            for r in rs:
                if r['fp'] or r['fn']:
                    print(n, r['doc'], 'WRONG', sorted(r['fp']), 'MISSED', sorted(r['fn']))
    if a.out:
        a.out.write_text(json.dumps(out, indent=1) + '\n')
