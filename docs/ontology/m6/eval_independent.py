"""Offline test of finding boards, with employers and websites that did not come from job boards. No network, no database.

  population  UK gender pay gap register (every employer with 250 or more staff that gave a web link of its own),
              or any JSON lines list of {"name", "website"} given with --sites
  truth       a board whose own postings name the same website, whatever the board is called
  inventory   lists of existing boards, to see how often a likely name already belongs to somebody

Truth is only known for boards with UK postings in the data, so recall is an estimate and coverage a lower limit.
Prints counts only. Names go to the private output folder, where mismatches are judged by hand.
"""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit

from jobwatch.discovery.board_addresses import from_url
from jobwatch.discovery.board_guess import board_keys, board_names
from jobwatch.discovery.employer_seeds import site

# Hosts that hold files, reports or pages for many organisations; a link there is not the employer's own site.
SHARED = re.compile(r'(^|\.)(gov\.uk|ctfassets\.net|google\.com|sanity\.io|wbd\.com|website-files\.com|squarespace\.com|live\.com|sharepoint\.com|'
                    r'amazonaws\.com|cloudfront\.net|azureedge\.net|azurefd\.net|windows\.net|dropbox\.com|issuu\.com|linkedin\.com|wixstatic\.com|'
                    r'hubspotusercontent[\w-]*\.net|cloudinary\.com|datocms-assets\.com|yudu\.com|facebook\.com|bit\.ly|onedrive\.com|1drv\.ms|storyblok\.com|'
                    r'contentstack\.io|prismic\.io|wpenginepowered\.com|wpengine\.com|adobe\.com|canva\.(com|link)|flipsnack\.com|rackcdn\.com|hs-sites[\w-]*\.com|'
                    r'hubspot\.com|tinyurl\.com|service-now\.com|cloudfront\.com|digitaloceanspaces\.com|b-cdn\.net|azurewebsites\.net|kc-usercontent\.com|'
                    r'scene7\.com|bynder\.com|pcdn\.co|bigcontent\.io|rewardgateway\.co\.uk)$')
TECHNOLOGY = {'58', '61', '62', '63'}  # publishing, telecoms, software and information services
READABLE = ('ashby', 'lever')  # providers whose board page names the employer's website


def domain(url):
    host = (urlsplit(url if '//' in url else 'https://' + url).hostname or '').lower().rstrip('.')
    return None if SHARED.search(host) else site('https://' + host + '/')


def register(path):
    """One employer per website: several legal entities of a group often share one."""
    groups, skipped = defaultdict(lambda: {'names': [], 'tech': False}), Counter()
    for r in csv.DictReader(path.open(encoding='utf-8-sig')):
        d = domain(r['CompanyLinkToGPGInfo'].strip())
        if d is None:
            skipped['shared or unusable link' if r['CompanyLinkToGPGInfo'].strip() else 'no link'] += 1
            continue
        groups[d]['names'].append(r['CurrentName'] or r['EmployerName'])
        groups[d]['tech'] |= any(x.strip().zfill(5)[:2] in TECHNOLOGY for x in r['SicCodes'].split(',') if x.strip().isdigit())
    return dict(groups), dict(skipped)


def listed(path):
    groups = defaultdict(lambda: {'names': [], 'tech': True})
    for line in path.open(encoding='utf8'):
        r = json.loads(line)
        if d := domain(r['website']):
            groups[d]['names'].append(r['name'])
    return dict(groups), {}


def boards(provider, postings, inventory):
    """(every known board name, website -> boards, board -> websites, board -> company names)"""
    exists, by_name = {}, defaultdict(set)
    for r in csv.DictReader((inventory / f'{provider}.csv').open(encoding='utf8')):
        slug = unquote(r['slug']).lower().rstrip('/').rsplit('/', 1)[-1]
        exists.setdefault(slug, r['name'])
        by_name[r['name'].lower()].add(slug)
    by_site, sites, names = defaultdict(set), defaultdict(set), defaultdict(set)
    for line in (postings / f'{provider}.jsonl').open():
        r = json.loads(line)
        address = from_url(provider, unquote(r['url'] or ''), posting=True)
        slug = address.board.lower() if address else None
        if slug is None and provider == 'workable' and len(by_name[r['company'].lower()]) == 1:
            slug = next(iter(by_name[r['company'].lower()]))
        if slug:
            names[slug].add(r['company'])
            if r.get('company_website') and (d := domain(r['company_website'])):
                by_site[d].add(slug)
                sites[slug].add(d)
    return set(exists) | set(names), by_site, sites, {s: sorted(names.get(s) or [exists[s]]) for s in set(exists) | set(names)}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument('--register', type=Path)
    source.add_argument('--sites', type=Path)
    p.add_argument('--postings', type=Path, required=True, help='folder of <provider>.jsonl with company, url, company_website')
    p.add_argument('--inventory', type=Path, required=True, help='folder of <provider>.csv with name, slug, url')
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    people, skipped = register(a.register) if a.register else listed(a.sites)
    print('employers', len(people), 'technology', sum(g['tech'] for g in people.values()), skipped)
    rows, total, any_site = [], Counter(), defaultdict(set)
    for provider in (*READABLE, 'workable', 'smartrecruiters', 'greenhouse'):
        exists, by_site, sites, names = boards(provider, a.postings, a.inventory)
        flat = defaultdict(set)
        for s in exists:
            flat[re.sub('[^a-z0-9]', '', s)].add(s)
        for d, found in by_site.items():
            any_site[d] |= {(provider, s) for s in found}
        c = Counter()
        for d, g in people.items():
            url = 'https://' + d + '/'
            guesses = {x for n in g['names'] for x in board_names(n, url)}
            search = {s for n in g['names'] for k in board_keys(n, url) for s in flat.get(k, ())}
            truth = by_site.get(d, set())
            c['board known by website'] += bool(truth)
            c['  technology employer'] += bool(truth) and g['tech']
            c['  several boards'] += len(truth) > 1
            c['  name guessed'] += bool(truth & guesses)
            c['  name guessed from the website alone'] += bool(truth & set(board_names('', url)))
            c['  found by searching the list'] += bool(truth & search)
            for s in search & guesses:
                kind = 'same website' if s in truth else 'different website' if sites.get(s) else 'website unknown'
                c['guess is a real board, ' + kind] += 1
                rows.append({'provider': provider, 'site': d, 'names': g['names'][:3], 'board': s, 'kind': kind, 'board_sites': sorted(sites.get(s, ())), 'board_names': names[s][:3]})
            if truth and not truth & guesses:
                rows.append({'provider': provider, 'site': d, 'names': g['names'][:3], 'kind': 'missed', 'boards': sorted(truth), 'searched': bool(truth & search)})
        print(provider, json.dumps(c, indent=1))
    mine = {d: b for d, b in any_site.items() if d in people}
    total['any of four providers'] = len(mine)
    total['Ashby or Lever'] = sum(any(p in READABLE for p, _ in b) for b in mine.values())
    total['several boards'] = sum(len(b) > 1 for b in mine.values())
    print('together', dict(total), '| all websites in the postings', len(any_site), 'with several boards', sum(len(b) > 1 for b in any_site.values()))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps({'population': {d: g['names'][0] for d, g in people.items()}, 'rows': rows}, indent=1))


if __name__ == '__main__':
    csv.field_size_limit(sys.maxsize)
    main()
