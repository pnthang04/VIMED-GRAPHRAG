import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import fda_labels as fda
import load_medline as loader


def test_convert_groups_sections_and_incomplete_line(tmp_path):
    path, out = tmp_path / 'labels', tmp_path / 'articles'
    def record(date, sections):
        return {'name': 'Example', 'label': {'openfda': {'substance_name': ['EXAMPLE'], 'route': ['ORAL'], 'brand_name': ['BRAND']}, 'set_id': 'abc', 'effective_time': date, **sections}}
    old = record('20200101', {'pregnancy': ['PREGNANCY Old.']})
    new = record('20210101', {'pregnancy': ['8 PREGNANCY 5 mg daily. [see Warnings (5.8)]'], 'drug_interactions': ['7 DRUG INTERACTIONS Take 2.5 mg. ( 5.4 , 7.1 )']})
    path.write_text('\n'.join(map(json.dumps, [old, new])) + '\n{"incomplete":', encoding='utf8')
    fda.convert(path, out)
    articles = [json.loads(line) for line in out.read_text(encoding='utf8').splitlines()]
    assert len(articles) == 1
    article = articles[0]
    assert '5 mg daily' in article['summary'] and '2.5 mg' in article['summary']
    assert '5.8' not in article['summary'] and '5.4' not in article['summary']
    assert 'Old.' not in article['summary'] and 'Brand' in article['title']
    assert all(c.startswith('Example (Brand), ') and len(c) <= 1200 for c in article['chunks'])
    assert 'Boxed warning' not in article['summary']


def test_convert_omits_overdose_text_from_chunks_and_summary(tmp_path):
    path, out = tmp_path / 'labels', tmp_path / 'articles'
    overdose_text = 'Synthetic overdose guidance for hospital staff.'
    label = {
        'openfda': {'substance_name': ['EXAMPLE'], 'route': ['ORAL']},
        'description': ['An example drug.'],
        'overdosage': [f'10 OVERDOSAGE {overdose_text}'],
    }
    path.write_text(json.dumps({'name': 'Example', 'label': label}) + '\n', encoding='utf8')
    fda.convert(path, out)
    article = json.loads(out.read_text(encoding='utf8'))
    assert 'Example, Description: An example drug.' in article['chunks']
    assert all(overdose_text not in chunk for chunk in article['chunks'])
    assert overdose_text not in article['summary']


def test_long_sections_and_chunks():
    text = ' '.join(['A sentence with 2.5 mg.'] * 300)
    trimmed = fda.trim(text)
    assert len(trimmed.split()) <= fda.WORD_LIMIT and trimmed.endswith('.')
    chunks = list(fda.passages('Example', 'Uses', trimmed))
    assert len(chunks) > 1 and all(len(c) <= 1200 and c.startswith('Example, Uses: ') for c in chunks)
    assert ''.join(c.split(': ', 1)[1] for c in fda.passages('Example', 'Uses', 'x' * 3000)) == 'x' * 3000


def test_loader_ready_chunks():
    a = {'id': 'x', 'title': 'X', 'summary': 'Original text.', 'source_url': 'url', 'chunks': ['ready', 'made']}
    assert loader.article_chunks(a) == ['ready', 'made']
    assert loader.article_chunks({k: v for k, v in a.items() if k != 'chunks'}) == loader.chunk_text(a['summary'])
    stored = {'x': ('X', 'Original text.', 'url', ['ready', 'made'])}
    assert loader.changed_articles([a], stored) == []
    assert loader.dry_run([a], [])['chunks'] == 2
    assert list(loader.in_batches([a])) == [[a]]


def test_cleaning_keeps_results_and_text_after_an_unclosed_bracket():
    table = 'Nasopharyngitis 7(5.7) 5 (4.1) 12% (1.6) anxiety (300.02)'
    assert fda.clean(table, 'adverse_reactions') == table
    assert fda.clean('Reduce the dose ( 5.4 , 7.1 ) slowly (2.3).', 'drug_interactions') == 'Reduce the dose slowly .'
    unclosed = '[see Warnings (5.8) ' + 'Dizziness was common. ' * 20 + '[see Dosage (2.1)] End'
    assert fda.clean(unclosed, 'adverse_reactions').count('Dizziness was common.') == 20


def test_homeopathic_products_are_left_out(tmp_path):
    label = {'openfda': {'substance_name': ['TOAD'], 'route': ['ORAL']}, 'pregnancy': ['Ask a doctor.'],
             'spl_unclassified_section': ['Homeopathic medicine, HPUS.']}
    path, out = tmp_path / 'labels', tmp_path / 'articles'
    path.write_text(json.dumps({'name': 'Toad', 'label': label}) + '\n', encoding='utf8')
    fda.convert(path, out)
    assert out.read_text(encoding='utf8') == ''
