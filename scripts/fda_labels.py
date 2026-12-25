"""Download openFDA drug labels, or convert them into articles for load_medline.py.

python scripts/fda_labels.py download labels.jsonl      (safe to run again: resumes)
python scripts/fda_labels.py convert labels.jsonl articles.jsonl
"""
import argparse
import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

WORD_LIMIT = 500
CHUNK_LIMIT = 1200
HOMEOPATHIC = re.compile(r'homeopath|\bHPUS\b', re.I)  # listed by the FDA but never reviewed for safety or effect
# A label has sections 1 to 17. After a digit or % the same form is a result, as in "7 (5.7)": keep it.
SECTION_NUMBER = r'(?:1[0-7]|[1-9])\.\d{1,2}'
SECTION_REFERENCE = re.compile(rf'(?<![\d%])(?<![\d%]\s)\(\s*{SECTION_NUMBER}(?:\s*,\s*{SECTION_NUMBER})*\s*\)')
# Omit overdosage: it is written for hospital staff, and the model used it for other substances.
SECTIONS = [
    (('boxed_warning',), 'Boxed warning'), (('indications_and_usage',), 'Uses'),
    (('contraindications',), 'Who should not use'), (('dosage_and_administration',), 'Dosage and administration'),
    (('warnings_and_cautions', 'warnings', 'precautions', 'general_precautions'), 'Warnings and precautions'),
    (('drug_interactions',), 'Drug interactions'), (('adverse_reactions',), 'Adverse reactions'),
    (('pregnancy',), 'Pregnancy'), (('nursing_mothers', 'lactation'), 'Breastfeeding'),
    (('pediatric_use',), 'Children'), (('geriatric_use',), 'Older adults'),
    (('description',), 'Description'),
    (('mechanism_of_action',), 'How it works'), (('how_supplied',), 'How supplied'),
    (('storage_and_handling',), 'Storage and handling'), (('information_for_patients',), 'Information for patients'),
]


def values(value):
    return value if isinstance(value, list) else [value] if value else []


def sections(label):
    result = []
    for keys, heading in SECTIONS:
        chosen = keys
        if keys[0] == 'warnings_and_cautions' and label.get(keys[0]):
            chosen = keys[:1]
        elif keys[0] == 'warnings_and_cautions':
            chosen = keys[1:]
        elif len(keys) > 1:
            chosen = next(((k,) for k in keys if label.get(k)), ())
        text = ' '.join(clean(str(v), k) for k in chosen for v in values(label.get(k)))
        if text.strip():
            result.append((heading, trim(text.strip())))
    return result


def clean(text, key):
    heading = {'warnings_and_cautions': r'warnings\s+and\s+precautions', 'information_for_patients': r'(?:information for patients|patient counseling information)'}.get(key, key.replace('_', r'[\s\-]+'))
    text = re.sub(r'^\s*(?:\d+(?:\.\d+)*\s+)?' + heading + r'\s*[:\-]?\s*', '', text, flags=re.I)
    # The length limit matters: some labels never close the bracket.
    text = re.sub(r'\[\s*see\s+[^\[\]]{0,300}\]', '', text, flags=re.I)
    text = SECTION_REFERENCE.sub('', text)
    text = re.sub(r'\b(?:NDC\s*)?\d{4,5}-\d{3,4}-\d{1,2}\b', '', text, flags=re.I)
    text = re.sub(r'(?i)\bto report (?:suspected )?adverse reactions[^\n]{0,300}?(?:www\.fda\.gov/medwatch|1-800-FDA-1088)(?:\.)?', '', text)
    return ' '.join(text.split())


def trim(text):
    words = text.split()
    if len(words) <= WORD_LIMIT:
        return text
    prefix = ' '.join(words[:WORD_LIMIT])
    ends = list(re.finditer(r'[.!?](?=\s|$)', prefix))
    return prefix[:ends[-1].end()] if ends else prefix


def passages(name, heading, text):
    prefix = f'{name}, {heading}: '
    room = CHUNK_LIMIT - len(prefix)
    if room < 1:
        raise ValueError('Drug name and heading exceed chunk size')
    while text:
        if len(text) <= room:
            yield prefix + text
            break
        part = text[:room + 1]
        ends = list(re.finditer(r'[.!?](?=\s)', part))
        cut = ends[-1].end() if ends else part.rfind(' ', 0, room + 1)
        if cut <= 0:
            cut = room
        yield prefix + text[:cut].strip()
        text = text[cut:].strip()


def slug(text):
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-') or 'unknown'


def snapshot(path):
    with open(path, 'rb') as f:
        size = f.seek(0, 2)
        f.seek(0)
        while f.tell() < size:
            line = f.readline(size - f.tell())
            if not line.endswith(b'\n'):
                break
            if line.strip():
                yield json.loads(line)


def convert(source, out):
    groups = {}
    count = 0
    for record in snapshot(source):
        count += 1
        label = record['label']
        info = label.get('openfda') or {}
        substances = tuple(sorted(set(str(x).strip().casefold() for x in values(info.get('substance_name')) if str(x).strip())))
        routes = tuple(sorted(set(str(x).strip().casefold() for x in values(info.get('route')) if str(x).strip())))
        if not substances or HOMEOPATHIC.search(json.dumps(label)):
            continue
        kept = sections(label)
        score = (len(kept), str(label.get('effective_time', '')))
        key = (substances, routes)
        if key not in groups or score > groups[key][0]:
            groups[key] = (score, record, kept)
    used = set()
    articles = chunks_count = words = longest = empty = 0
    with open(out, 'w', encoding='utf-8', newline='\n') as f:
        for key, (_, record, kept) in sorted(groups.items()):
            if not kept:
                empty += 1
                continue
            label = record['label']
            info = label.get('openfda') or {}
            name = str(record['name']).strip().title()
            brands = sorted({str(b).strip().title() for b in values(info.get('brand_name')) if str(b).strip() and str(b).strip().casefold() != name.casefold()})
            display = name + (f" ({', '.join(brands)})" if brands else '')
            route = ', '.join(key[1]).title() or 'Unknown route'
            article_id = f"fda-{slug(name)}-{slug(route)}"
            if article_id in used:
                article_id += '-' + hashlib.sha256(repr(key).encode()).hexdigest()[:12]
            if article_id in used:
                raise ValueError('Article ID collision')
            used.add(article_id)
            chunks = [chunk for heading, text in kept for chunk in passages(display, heading, text)]
            setids = values(label.get('set_id')) or values(info.get('spl_set_id'))
            article = {'id': article_id, 'title': f'{display} ({route}, FDA label)', 'summary': ' '.join(chunks),
                       'source': 'FDA', 'source_url': 'https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=' + urllib.parse.quote(str(setids[0]) if setids else ''), 'chunks': chunks}
            f.write(json.dumps(article, ensure_ascii=False) + '\n')
            articles += 1
            chunks_count += len(chunks)
            words += sum(len(c.split()) for c in chunks)
            longest = max(longest, max(map(len, chunks), default=0))
    print(f'labels read: {count}; articles: {articles}; chunks: {chunks_count}; words: {words}; longest chunk: {longest}; groups without sections: {empty}')


def download(out):
    rx = 'openfda.product_type:"HUMAN+PRESCRIPTION+DRUG"'
    def get(query):
        for wait in (5, 20, 60):
            try:
                with urllib.request.urlopen('https://api.fda.gov/drug/label.json?' + query, timeout=40) as response:
                    return json.load(response)['results']
            except urllib.error.HTTPError as error:
                if error.code == 404:
                    return []
                print('HTTP', error.code, flush=True)
            except OSError as error:
                print(type(error).__name__, flush=True)
            time.sleep(wait)
        raise RuntimeError('API keeps failing; run again later')
    names = [r['term'] for r in get(f'search={rx}&count=openfda.generic_name.exact&limit=1000') if ' AND ' not in r['term'] and ',' not in r['term']]
    path = Path(out)
    if path.exists() and path.stat().st_size:
        with path.open('rb') as f:
            f.seek(-1, 2)
            if f.read(1) != b'\n':
                raise ValueError('Output has an incomplete last line; repair it before resuming')
    done = {r['name'] for r in snapshot(path)} if path.exists() else set()
    def fetch(name):
        result = get(f'search={rx}+AND+openfda.generic_name.exact:"{urllib.parse.quote_plus(name)}"&sort=effective_time:desc&limit=1')
        time.sleep(0.5)
        return name, result
    missing = 0
    with path.open('a', encoding='utf-8') as f, ThreadPoolExecutor(6) as pool:
        for name, result in pool.map(fetch, (n for n in names if n not in done)):
            if result:
                print(json.dumps({'name': name, 'label': result[0]}, ensure_ascii=False), file=f, flush=True)
            else:
                missing += 1
    print(f'names: {len(names)}; not found: {missing}')


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('download').add_argument('out')
    conv = sub.add_parser('convert')
    conv.add_argument('labels')
    conv.add_argument('out')
    args = parser.parse_args()
    if args.action == 'download':
        download(args.out)
    else:
        if Path(args.labels).resolve() == Path(args.out).resolve():
            parser.error('input and output must differ')
        convert(args.labels, args.out)


if __name__ == '__main__':
    main()
