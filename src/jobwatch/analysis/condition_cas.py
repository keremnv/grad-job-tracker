"""Document-local annotation of sponsorship, work authorisation, citizenship and clearance wording.

This layer says how a sentence is phrased: its target, the cue that governs it, any qualifier and any
stated scope. It does not decide what the phrasing means for a vacancy; condition_mappings.py does.
A target nobody can bind is kept with the reading 'unmarked', so abstention stays visible.
"""
import io
import re

import cassis

from .cas_analysis import typesystem as base_types
from .common import AnalysisError

READINGS = ('offer', 'refusal', 'hedged', 'must_not_need', 'listed', 'requirement', 'preference', 'contingent',
            'acceptance', 'question', 'applicant_need', 'unmarked')
FLAGS = re.I | re.S
_ = lambda p: re.compile(p, FLAGS)

# --- Targets -----------------------------------------------------------------------------------------------------
VISA = r"(?:visas?|work(?:ing)? permits?|immigration|skilled[- ]worker|tier[- ]?2|h-?1b|certificates? of sponsorship|employment authori[sz]ation|work authori[sz]ation)"
PLACE = r"(?:the )?(?:U\.?K\.?|U\.?S\.?A?\.?|E\.?U\.?|EEA|Europe\w*|Ireland|United (?:Kingdom|States)(?: of America)?|[A-Z][a-z]+(?: [A-Z][a-z]+)?)"
PERSON = r"(?:citizens?(?:hip)?|nationals\b|national\b(?=\s*(?:[,.;:)/]|$|\b(?:or|and|with|who|in|to|by|for|holding|status|only|is|are|as|due|because|at)\b))|nationality|persons?|passports?(?: holders?)?)"
NATION = r"(?:british|u\.?k\.?|u\.?s\.?a?\.?|american|irish|e\.?u\.?|eea|european|australian|canadian|five eyes|commonwealth|nato|united (?:kingdom|states))"
CLEAR = r"(?:security|gov(?:\.|ernment)?|developed|counter[- ]terrorist|sc|dv|ctc|esc|edv|bpss|nppv ?\d?|ts(?:/sci)?|top[- ]secret|secret|government|nato|national security|dod|ts/sci with \w+)"
TARGETS = {
    'sponsorship': _(rf"\b(?:{VISA}(?:[ /-]+(?:and|or|&)?[ /-]*(?:{VISA}|relocation))*[ -]+(?:sponsorships?|support|assistance)|"
                     rf"sponsorship licen[cs]e|(?:sponsorships?|support|assistance) (?:for|of|with|towards) (?:\w+ ){{0,3}}?{VISA}|"
                     rf"sponsor(?:s|ed|ing)?\b(?: \S+){{0,6}}? {VISA}|(?:support|assist with|help with|arrange|cover|provide|obtain|get you)\b(?: \S+){{0,5}}? visas?(?: (?:applications?|transfers?|costs?|fees?))?|"
                     rf"unsponsored|sponsorships?|sponsor)\b"),
    'work_authorisation': _(rf"\b(?:(?:(?:full|legal|unrestricted|existing|valid|current|permanent|the|your|a) )*rights?[- ]to[- ](?:live and |legally )?work|working rights|"
                            rf"(?:legally |currently |already |fully )*(?:authori[sz]ed|eligible|entitled|permitted|able|allowed) to (?:live and |legally |lawfully )?work (?:and live )?(?:permanently |full[- ]time |lawfully |legally )?(?:in|within|for any)|"
                            rf"(?:work|employment) (?:authori[sz]ation|eligibility)|(?:legal |full |valid )*(?:eligibility|authori[sz]ation) to (?:live and )?work|permission to work|(?:valid |existing )*work(?:ing)? permits?|"
                            rf"(?:graduate|student|dependent|dependant|work|working|youth mobility|valid|post[- ]study(?: work)?) visas?)\b"),
    'citizenship': _(rf"\b(?:(?:sole |single |dual )?{NATION}(?:[ /-]*(?:and|or|,)?[ /-]*{NATION})*[ -]+{PERSON}|"
                     rf"citizens? of [A-Z]\w+|citizenship|nationality|permanent residen(?:ts?|cy)|green[- ]card(?: holders?)?|indefinite leave to remain|settled status)\b"),
    'clearance': _(rf"\b(?:{CLEAR}(?:[ /,-]*(?:and|or|&)?[ /,-]*{CLEAR})*\)?[ -]*(?:security )?(?:clearances?|cleared|vetting|vetted|checks?)|bpss|clearances?)\b"),
}
TRIGGER = _(r"sponsor|visa|rights?[- ]to|working rights|to work|work(?:ing)? permit|authori[sz]ation|citizen|national|passport|u\.?s\.? person|resident|residen|green[- ]card|leave to remain|settled status|clearance|cleared|vetting|vetted|bpss")

# --- Things that look like a target but are not ------------------------------------------------------------------
OTHER_SPONSOR = _(r"(?:company|employer|client|project|executive|financial|private equity|event|conference|programme|program|study|exam|business|stakeholder|deal|clinical|trial)[- ]sponsor|"
                  r"sponsor(?:ed|ing|s|ship)?(?: \S+){0,6}? (?:events?|conferences?|exams?|qualifications?|training|stud(?:y|ies)|degrees?|courses?|certifications?|memberships?|initiatives?|engineers|recommendations|401|teams?|clubs?|projects?|open source|meetups?|professional|chartership|accreditation|apprentices?hips?|awards?|causes?|charit\w+)|"
                  r"(?:sales|marketing|brand|partner(?:ship)?s?|budget|speaker|booth|events?|training|exam|study|professional|qualification)\b[^.;]{0,60}\bsponsorships?|sponsorships?,? (?:speaker|sales|and partner|packages?|deals?|logistics)")
MIGRATION = _(rf"\b{VISA}\b|right[s]? to work|work authori|licen[cs]e|overseas|international (?:applicant|candidate|student)|relocat|ukvi|home office|require (?:\w+ ){{0,3}}sponsor|without (?:\w+ ){{0,4}}sponsor|need (?:\w+ ){{0,3}}sponsor|unsponsored")
EQUALITY = _(r"without (?:regard|attention)|regardless|irrespective|discriminat|equal[- ](?:opportunit|employment)|on the basis of|protected (?:by|status|characteristic|class)|"
             r"\b(?:race|ethnicity|gender|religion|disability|sexual orientation)\b[^.]{0,200}\b(?:race|colou?r|ethnicity|gender|religion|age|disability|sexual orientation|belief)\b")
DUTY = _(r"^\W*(?:coordinat|manag|support|review|process|guid|handl|maintain|conduct|audit|ad hoc|respons|administer|oversee|ensur|track|deliver|own|lead|assist|help|liais|advis)\w*\b")
CHECKED = _(r"\b(?:we|you|successful candidates?|all candidates?|applicants?|employees?|offers?)\b[^.;]{0,80}\b(?:verif|e-verify|check)\w*[^.;]{0,80}|\be-verify\b|\bform i-?9\b|right[- ]to[- ]work (?:checks?|documents?|documentation|verification)")
OTHER_CLEARANCE = _(r"customs|medical clearance|clearance (?:sale|rate|price)|payments? clear|trade clear|clearance (?:and|&) settlement|legal clearance|site clearance|(?:credit|background|reference|dbs|criminal) check")

# --- Cues ----------------------------------------------------------------------------------------------------------
NEGATION = _(r"\b(?:unable to|not (?:currently |presently |yet |be |in a position |possible |able |available|offered|provided|eligible|qualify|something|offer|provide|sponsor|support|consider|have|hold|accept)\w*|cannot|can ?not|can['’]?t|"
             r"(?:do|does|did|will|would|is|are|could)(?: not|n['’]?t)|won['’]?t|no longer|ineligible|unavailable|nor|neither|no(?= (?:\S+ ){0,3}?(?:visa|sponsor|work permit)))\b")
NEED_NONE = _(r"(?:\b(?:without|not|no|never)|n['’]t)\b(?:(?!\b(?:can|able|offer|provide)\b)[^.;]){0,60}?\b(?:need|requir|rel(?:y|iance|ying))\w*\b(?:(?!\bbut\b)[^.;]){0,60}$|\bwithout\b(?: \S+){0,6} ?$|\bno (?:need|requirement) for\b[^.;]{0,30}$")
WIDE = _(r"(?:\b(?:not|cannot|unable)|n['’]t)\b[^.;]{0,60}\b(?:all|every(?:one)?|always|guarantee\w*|each|necessarily)\b|\bno guarantee\b")
HEDGE = _(r"\b(?:may|might|case[- ]by[- ]case|consider(?:ed|ation)?|potential(?:ly)?|possibl[ey]|in (?:some|certain|limited|exceptional|rare) (?:cases|circumstances|instances|situations)|"
          r"for (?:some|certain|select(?:ed)?|eligible|exceptional|qualified|qualifying|specific|the right|outstanding|specialist|senior) (?:\w+ )?(?:roles?|positions?|candidates?|applicants?|individuals?|person|hires?|vacanc\w+|specialisms?)|"
          r"depend(?:s|ing|ent)|subject to|provided (?:that|you)|where (?:possible|appropriate|applicable|eligible)|if (?:eligible|you (?:meet|are|have|qualify)|the|they|appropriate|applicable|successful)|only (?:for|if|when|where|available|offered|be)|unless|except(?:ional)?|once (?:you|they|the|it|your|in|completed|passed)|after (?:you|they|your|passing|completing|successful)|"
          r"limited|discretion\w*|eligibility (?:criteria|requirements?)|who meet|that meet|meets? (?:the|our))\b")
OFFER = _(r"\b(?:we (?:can|will|do|are able to|are happy to|are open to|also|offer|provide|sponsor|support|welcome)|we['’](?:ll|re|d) (?:\w+ )?(?:able|happy|open|sponsor|support|help|provide|offer|love)|can sponsor|able to (?:offer|provide|sponsor|support)|happy to|open to|willing to|keen to|"
          r"offer(?:s|ed|ing)?|provid(?:e|es|ed|ing)|available|eligible for|support(?:s|ed)?|included|sponsors?\b|yes)\b")
APPLICANT_NEED = _(r"\b(?:candidates?|applicants?|you|those|anyone|people|individuals?|persons?|if you|who|employees?|students?)\b[^.;?]{0,50}\b(?:requir|need|seek)\w*\b(?: \S+){0,6} ?$")
TURNED_AWAY = _(r"(?:cannot|can['’]?t|unable to|not (?:be )?(?:able to )?|won['’]?t be|ineligible)[^.;]{0,40}?(?:consider|progress|proceed|accept|eligible|hire|employ|support|process|move forward)\w*|need not apply|should not apply|will be rejected")
REQUIRE = _(r"\b(?:must|(?:you|candidates|applicants)(?:['’]ll| will)? need\b|needs? to|needed to|(?:is|are|be) (?:needed|mandatory|essential|necessary|required|a (?:must|requirement))|requir(?:es?|ed|ing|ement)\w*|have to|has to|should|essential|mandatory|only|necessary|condition of|contingent (?:up)?on|conditional (?:up)?on|expected to|prerequisite|limited to|restricted to|sole|exclusively)\b")
PREFER = _(r"\b(?:prefer(?:red|ably|ence)?|desir(?:able|ed)|ideal(?:ly)?|advantage\w*|nice[- ]to[- ]have|bonus|(?:is |a |big |strong )plus|beneficial|welcome but|not (?:required|essential|necessary))\b")
CONTINGENT = _(r"\b(?:may|might|could|some (?:of our )?(?:roles?|projects?|positions?|clients?|customers?|work|teams?)|certain (?:roles?|projects?|positions?|clients?)|depend(?:s|ing|ent)|in (?:some|certain) cases|for (?:some|certain)|where (?:required|necessary|applicable)|if (?:required|necessary|applicable|you))\b")
ACCEPT = _(r"\b(?:may apply|can apply|(?:are|is|also) (?:welcome|accepted|eligible|considered)|welcome to apply|we (?:accept|welcome))\b")
OBTAIN = _(r"\b(?:(?:eligib(?:le|ility)|able|ability|willing(?:ness)?|required|need|prepared|happy|must|suitab\w+)[^.;]{0,30}?(?:\b(?:for|to (?:obtain|gain|achieve|undergo|get|secure|hold|attain|pass|be)|requirements? (?:for|to))\b)|undergo|obtain|gain|achieve|(?:meet|pass)[^.;]{0,40}?(?:requirements?|for|to))\b")
QUALIFIER = _(r"\b(?:case[- ]by[- ]case(?: basis)?|(?:but |and )?(?:if|unless|once|after|except(?: for)?|provided(?: that)?|subject to|depend(?:s|ing|ent) (?:up)?on|only (?:for|if|when|where)|where (?:possible|appropriate|applicable|eligible|necessary|required|needed)|"
              r"(?:in|for) (?:some|certain|limited|exceptional|rare|select(?:ed)?|eligible|specific|specialist|qualified|outstanding)|who meet|not (?:for|in) (?:all|every)|for every|not guarantee\w*)\b[^.;()]{0,160}|at (?:our|the company['’]s) discretion)|\((?:not|except|excluding|unless|only)[^)]{1,120}\)")
DURATION = _(r"\b(?:for|through|throughout|within|at any (?:point|time))\b[^.;,()]{0,40}?\b(?:duration of (?:the|this|your) [\w-]+|(?:\d+|two|three|five|twelve)[- ](?:weeks?|months?|years?)(?: from the date of application| internship| programme)?|in the future)|\bnow (?:and|or) in the future\b")
SCOPE = _(r"\b(?:for|to|in|within|across|on)\s+(?!(?:the |a )?(?:full|entire|whole|duration|minimum)\b)(?:(?:this|these|the|our|all|any|some|certain|either|both|most|non-|UK|US)\b[- ]?)(?:(?!\b(?:and|but|who|which|that|for|to|in|without|with)\b)[\w'’&/-]+ ){0,5}?(?:roles?|positions?|programmes?|programs?|schemes?|opportunit(?:y|ies)|vacanc(?:y|ies)|internships?|placements?|intakes?|jobs?|posts?|hires?|offices?|graduates?|interns?)\b|"
          r"\b(?:this|these) (?:roles?|positions?|programmes?|programs?|schemes?|opportunit(?:y|ies)|vacanc(?:y|ies)|internships?|placements?|intakes?|jobs?|posts?)\b")
LISTED = _(r"^\W*(?:(?:you(?:['’]ll| will)? (?:have|hold|are|be)|you['’](?:re|ve)|have|has|hold(?:ing|s)?|be|being|are|possess|meet|full|valid|current|existing|legal(?:ly)?|proof of|evidence of|the|a|an|uk|british|sole|active|already|eligib\w+(?: (?:for|to))?|authori[sz]\w+|ability to|able to|please note|note)[\s:,-]*(?:\S+ ){0,7}?)?$")
BENEFIT = _(r"benefit|perk|offer|what you(?:['’]ll| will)? get|reward|compensation|package|why (?:join|us|work)|relocat|we provide|in return")
WANTED = _(r"requir|qualif|about you|you(?:['’]ll| will)? (?:need|have|bring|are)|looking for|must|essential|criteria|eligib|who you are|skills|experience|ideal|right to work")
ELLIPSIS = _(r"\b(?:consider|available|qualif|offer|possib|eligible|sponsor)\w*\b")
EXPLICIT = _(r"^\W*(yes|no|not (?:available|offered|provided|possible)|none|n/?a|available)\b\W*$")
HIRING = _(r"\b(?:roles?|positions?|vacanc\w+|programmes?|schemes?|internships?|candidates?|applicants?|employment|hires?|opportunit\w+|jobs?|unable|cannot|available)\b")
COUNTRY = re.compile(r"\s*(?:the )?(?:U\.?K\b|U\.?S\b|U\.?S\.?A\b|E\.?U\b|EEA\b|[Uu]nited (?:[Kk]ingdom|[Ss]tates)|Europe|(?:country|countries|jurisdiction|region|location)\b|(?:this|that|your|our) (?:country|location|region)|[A-Z][a-z]+)")
STRICT_COUNTRY = re.compile(r"\s*(?:the )?(?:U\.?K\b|U\.?S\b|U\.?S\.?A\b|E\.?U\b|EEA\b|[Uu]nited (?:[Kk]ingdom|[Ss]tates)|country\b)(?! office)")
NAMED_VISA = _(r"visas?$|permits?$")
TITLE_ONLY = _(r"^\W*(?:(?:the )?right to work|work authori[sz]ation|citizenship|nationality|security clearance)(?: (?:requirements?|status|information|statement|policy|checks?|and \w+))?\W*$")
STRONGLY_WANTED = _(r"requir|about you|who you are|you(?:['’]ll| will)? (?:need|have|bring|are)|looking for|must|essential|criteria|eligib")
TASK = _(r"^\W*(?!offering|providing|sponsoring|having|holding|being|meeting|possessing)[a-z]+ing\b")
COUNTRY_LABEL = _(r"^\W*(?:in |for )?(?:the )?(?:uk|united kingdom|us|usa|united states|france|germany|spain|ireland|italy|netherlands|poland|portugal|sweden|switzerland|singapore|india|canada|australia|japan|emea|europe|luxembourg|belgium|denmark|austria)(?: (?:only|based|office|benefits|employees|roles))?\W*$")
TAGS = r"<[^<>]{1,400}>|&lt;.{1,400}?&gt;"
BREAK = re.compile(rf"{TAGS}|\n+|(?<=[.!?])(?<!\b[UE]\.[SKU]\.)(?<!\be\.g\.)(?<!\bi\.e\.)[\"”')]*\s+(?=[\"“'(A-Z0-9✅•·*-])|\s[•·]\s")
CLAUSE = _(r";|,? but\b|,? however,?|,? although\b|,? though\b|,? whereas\b|\s[–—]\s|,? (?:and|so) (?:is |are |we )?(?:therefore|consequently)\b|, so\b|(?<=\w): ")


def typesystem():
    ts = base_types()
    s = ts.create_type(name='gjw.ConditionStatement', supertypeName='uima.tcas.Annotation')
    for name, target in {'block': 'gjw.SourceBlock', 'target': 'gjw.Mention', 'cue': 'gjw.Mention', 'qualifier': 'gjw.Mention',
                         'scope': 'gjw.Mention', 'prompt': 'gjw.Mention', 'reading': 'uima.cas.String'}.items():
        ts.create_feature(domainType=s, name=name, rangeType=target)
    return ts


def sentences(text):
    """Sentence spans inside one block. Markup kept as text by older records also ends a sentence."""
    start = 0
    for m in list(BREAK.finditer(text)) + [None]:
        end = m.start() if m else len(text)
        a, b = start, end
        while a < b and text[a].isspace():
            a += 1
        while b > a and text[b - 1].isspace():
            b -= 1
        if a < b:
            yield a, b
        start = m.end() if m else end


def _clause(s, a, b):
    lo = max([m.end() for m in CLAUSE.finditer(s) if m.end() <= a], default=0)
    hi = min([m.start() for m in CLAUSE.finditer(s) if m.start() >= b], default=len(s))
    return lo, hi


def _first(pattern, s, lo, hi):
    m = pattern.search(s, lo, hi)
    return (m.start(), m.end()) if m else None


def _sponsorship(s, a, b, heading):
    lo, hi = _clause(s, a, b)
    before = s[lo:a]
    if s[a:b].lower() == 'unsponsored':
        return 'must_not_need', (a, b)
    if s.rstrip().endswith('?'):
        return 'question', None
    stated = EXPLICIT.match(s[b:])
    if stated:
        span = (b + stated.start(1), b + stated.end(1))
        return ('offer' if stated[1].lower() in ('yes', 'available') else 'refusal'), span
    if WIDE.search(s) and not NEED_NONE.search(before):
        return 'hedged', _first(WIDE, s, 0, len(s))
    need = APPLICANT_NEED.search(before)
    none = NEED_NONE.search(before)
    if none:
        # "If you do not need sponsorship ..." addresses the reader; it excludes nobody.
        if re.search(r'\b(?:if|whether)\b', before, re.I):
            return 'applicant_need', None
        return 'must_not_need', (lo + none.start(), lo + none.end())
    if need:
        away = TURNED_AWAY.search(s)
        if away:
            return 'refusal', away.span()
        welcome = re.search(r'\b(?:welcome|encourage\w*|happy to|keen to|we (?:can|will|do) (?:support|sponsor|help))\b', s, re.I)
        return ('offer', welcome.span()) if welcome else ('applicant_need', None)
    negative = None
    for m in NEGATION.finditer(s, lo, hi):
        # A negation governs what follows it, or the sponsorship noun directly before it.
        if m.start() >= b or a - m.end() < 90 or m.start() < a < m.end():
            negative = m.span()
            break
    hedge = _first(HEDGE, s, lo, hi)
    if negative:
        limited = re.search(r'\b(?:unless|except\b|may not|might not|(?:not|n[\'’]?t)\b[^.;]{0,40}\bonly)', s[lo:], re.I)
        return ('hedged', (lo + limited.start(), lo + limited.end())) if limited else ('refusal', negative)
    if hedge:
        return 'hedged', hedge
    offer = _first(OFFER, s, lo, hi)
    if offer:
        return 'offer', offer
    if len(s) < 140 and not re.search(r'\bsponsor\b$', s[a:b], re.I):
        return ('listed', _first(BENEFIT, heading, 0, len(heading)) and (a, b))
    return 'unmarked', None


def _applicant(kind, s, a, b, heading):
    lo, hi = _clause(s, a, b)
    if s.rstrip().endswith('?'):
        return 'question', None
    accept = _first(ACCEPT, s, lo, hi)
    prefer = _first(PREFER, s, lo, hi)
    if prefer:
        return 'preference', prefer
    need = [m.span() for m in REQUIRE.finditer(s) if m.end() <= a or (m.start() >= b and m.start() - b < 60) or a <= m.start() < b]
    loose = _first(CONTINGENT, s, lo, hi)
    # "You will need SC, which may involve travel": what follows a firm demand does not soften it.
    if loose and need and loose[0] > b + 25 and any(x[1] <= a for x in need):
        loose = None
    if loose and kind in ('clearance', 'citizenship'):
        return 'contingent', loose
    if accept and kind != 'clearance':
        return 'acceptance', accept
    if need:
        return 'requirement', need[-1] if need[-1][1] <= a else need[0]
    held = not NAMED_VISA.search(s[a:b]) or re.search(r'\b(?:have|hold|holding|possess|in possession of)\b[^.;]{0,30}$', s[:a], re.I)
    if held and not TITLE_ONLY.match(s) and LISTED.match(s[:a]) and (WANTED.search(heading) or not BENEFIT.search(heading)):
        return 'listed', (a, b)
    if held and kind == 'work_authorisation' and len(s) < 140 and STRONGLY_WANTED.search(heading) and not NEGATION.search(s):
        return 'listed', (a, b)
    return 'unmarked', None


def readings(text, blocks):
    """Yield one entry per bound or unbound target. Offsets are absolute in the projection."""
    prompt = place = None
    for block in blocks:
        body = text[block['begin']:block['end']]
        # A bare country name above a list limits what follows it, up to the next one or the next section.
        if COUNTRY_LABEL.match(body):
            place = block
        elif block['kind'] == 'heading' or (place and place['headings'] != block['headings'] and place['ordinal'] not in block['headings']):
            place = None
        heading = ' / '.join(text[blocks[i]['begin']:blocks[i]['end']] for i in block['headings'])
        spans = list(sentences(body)) if TRIGGER.search(body) or prompt else []
        if not spans:
            prompt = None
            continue
        for a, b in spans:
            s = body[a:b]
            base = block['begin'] + a
            found = []
            if TRIGGER.search(s) and not EQUALITY.search(s):
                for kind, pattern in TARGETS.items():
                    for m in pattern.finditer(s):
                        # "sponsor work visas" names one thing, not also a visa the applicant holds.
                        inside = any(k == 'sponsorship' and x < m.end() and m.start() < y for k, x, y in found)
                        if not inside and _genuine(kind, s, m, heading, prompt):
                            found.append((kind, m.start(), m.end()))
            answer = None
            if prompt and not any(k == 'sponsorship' for k, *_ in found):
                short = re.match(r'\W*(yes|no|unfortunately,? (?:no|not)|not (?:currently|at this time|at the moment))\b', s, re.I)
                if short:
                    answer = short
            for kind, x, y in found:
                reading, cue = (_sponsorship(s, x, y, heading) if kind == 'sponsorship' else _applicant(kind, s, x, y, heading))
                if block['kind'] == 'heading' and reading in ('listed', 'unmarked', 'applicant_need'):
                    continue   # A bare section title is context for what follows, not a statement.
                q = QUALIFIER.search(s) if reading not in ('question', 'listed', 'applicant_need', 'unmarked') else None
                if kind == 'work_authorisation' and reading in ('requirement', 'listed'):
                    q = q or DURATION.search(s)
                if kind == 'clearance' and reading in ('requirement', 'listed', 'preference'):
                    q = OBTAIN.search(s) or q
                scope = None
                for m in SCOPE.finditer(s):
                    if scope is None or abs(m.start() - y) < abs(scope[0] - y):
                        scope = m.span()
                local = place if place and place is not block and kind == 'sponsorship' and scope is None else None
                at = lambda span: (base + span[0], base + span[1]) if span and span[0] < span[1] else None
                yield {'kind': kind, 'reading': reading, 'block': block['ordinal'], 'statement': (base, base + len(s)),
                       'target': at((x, y)), 'cue': at(cue), 'qualifier': at(q.span()) if q else None,
                       'scope': (local['begin'], local['end'], local['ordinal']) if local else at(scope),
                       'prompt': prompt if kind == 'sponsorship' and reading != 'question' else None}
                more = _continuation(s, x, y) if kind == 'sponsorship' and reading in ('refusal', 'offer') else None
                if more:
                    # "We cannot sponsor this intake; experienced hires may qualify." The second clause is its own statement.
                    lo, hi, hedge = more
                    where = SCOPE.search(s, lo, hi)
                    yield {'kind': kind, 'reading': 'hedged', 'block': block['ordinal'], 'statement': (base + lo, base + hi), 'target': at((x, y)),
                           'cue': at(hedge), 'qualifier': None, 'scope': at(where.span()) if where else None, 'prompt': (base, base + lo, block['ordinal'])}
            if answer:
                yield {'kind': 'sponsorship', 'reading': 'offer' if answer[1].lower() == 'yes' else 'refusal', 'block': block['ordinal'],
                       'statement': (base, base + len(s)), 'target': at_answer(base, answer), 'cue': at_answer(base, answer),
                       'qualifier': None, 'scope': None, 'prompt': prompt}
            asks = s.rstrip().endswith('?') and any(k == 'sponsorship' for k, *_ in found)
            prompt = (base, base + len(s), block['ordinal']) if asks else None


def _continuation(s, a, b):
    _lo, hi = _clause(s, a, b)
    rest = re.match(r'(?:;|,? but\b|,? however,?|,? although\b)\s*', s[hi:], re.I)
    if not rest or TARGETS['sponsorship'].search(s, hi):
        return None
    lo = hi + rest.end()
    end = len(s.rstrip(' .'))
    hedge = HEDGE.search(s, lo, end)
    return (lo, end, hedge.span()) if hedge and ELLIPSIS.search(s, lo, end) else None


def at_answer(base, m):
    return base + m.start(1), base + m.end(1)


def _genuine(kind, s, m, heading, prompt):
    around = s
    if kind == 'sponsorship':
        word = m.group().lower()
        plain = re.fullmatch(r'sponsor(?:ship|ships)?', word)
        if plain and OTHER_SPONSOR.search(around) and not re.search(rf'\b{VISA}\b', around, re.I):
            return False
        if plain and not (MIGRATION.search(around) or re.search(r'sponsor|visa|right to work', heading, re.I) or prompt
                          or (word.startswith('sponsorship') and HIRING.search(around))):
            return False
        if (DUTY.search(around) or TASK.search(around)) and not re.search(r'\b(?:we|you|applicants?|candidates?)\b', around, re.I):
            return False
        return bool(re.search(r'sponsor|visa', word) or re.search(r'permit|immigration', word))
    if kind == 'clearance':
        return not OTHER_CLEARANCE.search(around[max(0, m.start() - 25):m.end() + 15]) and not (DUTY.search(around) and 'vetting' in m.group().lower())             and (m.group().lower() not in ('clearance', 'clearances') or bool(re.search(r'security|vetting|government|\bSC\b|\bDV\b', s + heading)))
    if kind == 'work_authorisation':
        verb = re.search(r'\b(able|allowed|authori[sz]ed|eligible|entitled|permitted) to\b.*\bin$', m.group(), FLAGS)
        if verb and not (STRICT_COUNTRY if verb[1].lower() in ('able', 'allowed') else COUNTRY).match(s, m.end()):
            return False
        return not DUTY.search(around) and not (CHECKED.search(around) and not re.search(r'\bmust\b|requir', around, re.I))
    if kind == 'citizenship':
        if re.match(r'citizens? of ', m.group(), re.I) and not s[m.start():].split(' of ', 1)[1][:1].isupper():
            return False
        if re.fullmatch(r'nationality', m.group(), re.I) and TARGETS['clearance'].search(around):
            return False   # Part of what the clearance itself demands.
        if re.search(r'export', around, re.I) and not re.search(r'\bmust\b|\bonly\b|required to be', around, re.I):
            return False
        return not DUTY.search(around) and not re.search(r'citizen develop|\b(?:their|user|customer|people)\b', around[:m.start()], re.I)
    return True


def annotate(projection):
    if not TRIGGER.search(projection['text']):
        return {'xmi': None, 'status': projection['status'], 'statements': 0}
    found = list(readings(projection['text'], projection['blocks']))
    if not found:
        return {'xmi': None, 'status': projection['status'], 'statements': 0}
    ts = typesystem()
    cas = cassis.Cas(typesystem=ts)
    cas.sofa_string = projection['text']
    blocks = {}
    for o in sorted({f['block'] for f in found} | {f[k][2] for f in found for k in ('prompt', 'scope') if f[k] and len(f[k]) > 2}):
        b = projection['blocks'][o]
        blocks[o] = ts.get_type('gjw.SourceBlock')(begin=b['begin'], end=b['end'], ordinal=o, fieldPath=b['field_path'])
        cas.add(blocks[o])

    def mention(kind, value, span, ordinal):
        if span is None:
            return None
        m = ts.get_type('gjw.Mention')(begin=span[0], end=span[1], kind=kind, value=value, block=blocks[ordinal])
        cas.add(m)
        return m
    for f in found:
        o = f['block']
        cas.add(ts.get_type('gjw.ConditionStatement')(
            begin=f['statement'][0], end=f['statement'][1], block=blocks[o], reading=f['reading'],
            target=mention('condition', f['kind'], f['target'], o), cue=mention('cue', f['reading'], f['cue'], o),
            qualifier=mention('qualifier', 'qualifier', f['qualifier'], o), scope=mention('scope', 'scope', f['scope'] and f['scope'][:2], f['scope'][2] if f['scope'] and len(f['scope']) > 2 else o),
            prompt=mention('prompt', 'question', f['prompt'][:2], f['prompt'][2]) if f['prompt'] else None))
    return {'xmi': cas.to_xmi(), 'status': projection['status'], 'statements': len(found)}


def load(annotation, projection):
    if annotation['xmi'] is None:
        return None
    cas = cassis.load_cas_from_xmi(io.BytesIO(annotation['xmi'].encode()), typesystem=typesystem())
    if cas.sofa_string != projection['text']:
        raise AnalysisError('cas_projection_mismatch')
    return cas
