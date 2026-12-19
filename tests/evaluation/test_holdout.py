import hashlib
import json
import re
import unicodedata
from collections import Counter
from itertools import product
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
DATASETS = ROOT / 'evaluation/datasets'
HOLDOUT = DATASETS / 'holdout'
GUIDE = ROOT / 'docs/engineering/EVALUATION.md'
PREFIXES = {'e-commerce': 'ec', 'education': 'ed', 'employment': 'em'}
CATEGORIES = {'explicit', 'single_ambiguity', 'multiple_ambiguities', 'missing_information', 'unsupported'}


def unique_object(pairs):
    obj = dict(pairs)
    assert len(obj) == len(pairs), f'Duplicate JSON key(s) in {list(key for key, _ in pairs)}'
    return obj


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=unique_object)


@pytest.fixture(scope='module')
def examples():
    return read_json(HOLDOUT / 'holdout.json')['examples']


def normalize(text):
    text = unicodedata.normalize('NFKC', text).casefold()
    return ' '.join(''.join(c if c.isalnum() else ' ' for c in text).split())


def development_prompts():
    files = sorted((DATASETS / 'dev').rglob('*.json'))
    assert files, 'No development annotations found'
    for path in files:
        dataset = read_json(path)
        assert dataset['split'] == 'development' and dataset['examples'], path
        for row in dataset['examples']:
            assert ('source' in row) != ('fixture' in row), (path, row['id'])
            if 'fixture' in row:
                fixture = ROOT / 'tests/fixtures/csl/valid' / row['fixture']
                source = read_json(fixture)['source']
            else:
                source = row['source']
            assert normalize(source), (path, row['id'])
            yield source


def assert_disjoint(rows, dev_sources):
    exact_dev = set(dev_sources)
    normalized_dev = {normalize(source) for source in exact_dev}
    seen = set()
    for row in rows:
        source = row['source']
        assert source not in exact_dev, f"Exact development overlap: {row['id']}"
        normalized = normalize(source)
        assert normalized and normalized not in normalized_dev, f"Normalized development overlap: {row['id']}"
        assert normalized not in seen, f"Duplicate normalized holdout prompt: {row['id']}"
        seen.add(normalized)


def test_json_schema():
    schema = read_json(HOLDOUT / 'holdout.schema.json')
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema).validate(read_json(HOLDOUT / 'holdout.json'))


def test_unique_ids_and_balance(examples):
    assert len({row['id'] for row in examples}) == len(examples) == 30
    assert Counter(row['domain'] for row in examples) == dict.fromkeys(PREFIXES, 10)
    assert Counter((row['domain'], row['category']) for row in examples) == dict.fromkeys(
        product(PREFIXES, CATEGORIES), 2
    )
    for row in examples:
        assert row['id'].split('-')[0] == PREFIXES[row['domain']]


def test_category_agrees_with_expected_annotations(examples):
    for row in examples:
        expected = row['expected']
        count = len(expected['ambiguities'])
        if expected['missing_facts']:
            assert not count and not expected['unsupported'], row['id']
            category = 'missing_information'
        elif expected['unsupported']:
            assert not count, row['id']
            category = 'unsupported'
        else:
            category = ('explicit', 'single_ambiguity', 'multiple_ambiguities')[min(count, 2)]
        assert row['category'] == category, row['id']


def test_no_development_overlap(examples):
    assert_disjoint(examples, development_prompts())


@pytest.mark.parametrize('normalized', [False, True])
def test_overlap_detector_rejects_fixture_source(normalized):
    fixture = ROOT / 'tests/fixtures/csl/valid/checkout_discount_shipping.json'
    source = read_json(fixture)['source']
    if normalized:
        source = '　' + source.upper().replace('.', '！').replace(' ', '  ')
    with pytest.raises(AssertionError, match='Normalized development overlap' if normalized else 'Exact development overlap'):
        assert_disjoint([{'id': 'test', 'source': source}], development_prompts())


def test_evidence_is_verbatim_and_uniquely_locatable(examples):
    for row in examples:
        for annotations in row['expected'].values():
            for item in annotations:
                for quote in item['evidence']:
                    start = row['source'].find(quote)
                    assert start >= 0 and row['source'].rfind(quote) == start, (row['id'], quote)


def test_frozen_bytes_match_manifest_and_guide():
    digest = hashlib.sha256((HOLDOUT / 'holdout.json').read_bytes()).hexdigest()
    assert (HOLDOUT / 'SHA256SUMS').read_text(encoding='utf-8') == f'{digest}  holdout.json\n'
    assert re.findall(r'^- SHA-256: `([a-f0-9]{64})`$', GUIDE.read_text(encoding='utf-8'), re.MULTILINE) == [digest]


def test_blind_sample_and_separate_key(examples):
    sample = read_json(HOLDOUT / 'review_sample.json')
    key = read_json(HOLDOUT / 'review_key.json')
    by_id = {row['id']: row for row in examples}
    assert len(sample) == len(key) == len({row['dataset_id'] for row in key}) == 6
    domains = Counter()
    for index, (blind, answer) in enumerate(zip(sample, key, strict=True), start=1):
        row = by_id[answer['dataset_id']]
        review_id = f'R{index:02}'
        assert blind == {'review_id': review_id, 'source': row['source']}
        assert answer == {
            'review_id': review_id,
            'dataset_id': row['id'],
            'category': row['category'],
            'labels': [item['label'] for entries in row['expected'].values() for item in entries],
        }
        domains[row['domain']] += 1
    assert domains == dict.fromkeys(PREFIXES, 2)
