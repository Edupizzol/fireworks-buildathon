import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
DATA = ROOT / 'evaluation/datasets'
FIXTURES = ROOT / 'tests/fixtures/csl/valid'
AMBIGUITIES = {
    'boundary_inclusion', 'operation_ordering', 'rounding_position',
    'percentage_composition', 'boolean_grouping', 'rule_precedence',
}
CONTROLS = {'explicit_requirement', 'missing_information', 'unsupported_requirement'}


def test_development_annotations():
    data = json.loads((DATA / 'dev/ambiguity_taxonomy.json').read_text())
    assert set(data) == {'split', 'examples'} and data['split'] == 'development'
    rows = data['examples']
    assert isinstance(rows, list)
    assert len({row['id'] for row in rows}) == len(rows)
    assert {row['label'] for row in rows} == AMBIGUITIES | CONTROLS
    assert {row['domain'] for row in rows} == {'checkout', 'education', 'employment'}
    for domain in {row['domain'] for row in rows}:
        assert CONTROLS <= {row['label'] for row in rows if row['domain'] == domain}
    for row in rows:
        assert set(row) - {'fixture', 'source'} == {
            'id', 'domain', 'label', 'evidence', 'readings', 'rationale',
        }
        assert ('fixture' in row) != ('source' in row)
        if 'fixture' in row:
            assert row['fixture'].startswith(row['domain'] + '_')
            source = json.loads((FIXTURES / row['fixture']).read_text())['source']
        else:
            source = row['source']
        assert isinstance(source, str) and source.strip()
        assert all(isinstance(row[k], str) and row[k].strip() for k in ('id', 'rationale'))
        assert isinstance(row['evidence'], list) and row['evidence']
        assert all(isinstance(q, str) and q.strip() and q in source for q in row['evidence'])
        assert isinstance(row['readings'], list)
        assert all(isinstance(r, str) and r.strip() for r in row['readings'])
        assert len(set(row['readings'])) == (2 if row['label'] in AMBIGUITIES else 0)


def test_no_exact_holdout_overlap():
    dev = DATA / 'dev'
    files = [p for p in dev.rglob('*') if p.is_file()]
    rows = json.loads((dev / 'ambiguity_taxonomy.json').read_text())['examples']
    # Check file payloads and whole IDs/source texts without loading holdout as training data.
    identities = {row['id'] for row in rows}
    identities.update(row.get('source') or json.loads(
        (FIXTURES / row['fixture']).read_text())['source'] for row in rows)
    for holdout in DATA.glob('holdout*/**/*'):
        if holdout.is_file():
            raw = holdout.read_bytes()
            assert all(raw != p.read_bytes() for p in files)
            assert all(json.dumps(value, ensure_ascii=False).encode() not in raw
                       and json.dumps(value).encode() not in raw for value in identities)
