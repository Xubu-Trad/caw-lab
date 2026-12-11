"""Audit the raw OCR tokens at the R1 book coordinates. Python standard library only."""
from bisect import bisect
from collections import defaultdict
from pathlib import Path
from random import Random
import hashlib
import json
import math
import re
import sys


def sha(data):
    return hashlib.sha256(data).hexdigest()


def gap(path):
    return sum(abs(b[0] - a[0]) for a, b in zip(path, path[1:])) / (len(path) - 1)


def simulate(pools, observed, trials=20000):
    rng = Random(20261119)
    target = gap(observed)
    values = sorted(gap([rng.choice(pool) for pool in pools]) for _ in range(trials))
    return {
        'trials': trials, 'observed_mean_line_gap': target,
        'simulation_median': values[trials // 2], 'simulations_at_or_below_observed': bisect(values, target),
    }


def check(book_path, coords_path):
    book = book_path.read_bytes()
    assert sha(book) == 'b66cfab2ac8fa274638036caeb9e06518f03798c84661601c95abcfccf50e33f'
    receipt = coords_path.read_bytes().replace(b'\r\n', b'\n').strip()
    assert sha(receipt) == '58fcc5651f8b672cfa328caaf9249c70a9a2a6cf3338dd971d1bac86a65b8542'
    pairs = [tuple(map(int, p)) for p in re.findall(rb'(\d+):(\d+)', receipt)]
    lines = [s for s in book.decode('utf8').splitlines() if s.strip()]
    numbers = dict(zip('zero one two three four five six seven eight nine'.split(), '0123456789'))
    def label(word):
        return numbers.get(word.lower(), word[0])

    permissive = defaultdict(list)
    bare = defaultdict(list)
    literal = defaultdict(list)
    token = {}
    for rn, line in enumerate(lines, 1):
        cn = 0
        for raw in line.split():
            cleaned = re.sub(r'^[^A-Za-z0-9]+|[^A-Za-z0-9]+$', '', raw)
            if not cleaned:
                continue
            cn += 1
            pos = (rn, cn)
            permissive[label(cleaned)].append(pos)
            token[pos] = raw
            if re.fullmatch(r'[A-Za-z]+', raw):
                bare[label(raw)].append(pos)
                literal[raw].append(pos)
    # Independent direct read: no stripping punctuation, skipping tokens, or filtering the source.
    selected = [lines[r - 1].split()[c - 1] for r, c in pairs]
    assert all(re.fullmatch(r'[A-Za-z]+', w) and w == token[p] for p, w in zip(pairs, selected))
    cid = ''.join(map(label, selected))
    assert cid == 'QmddMfUi8AgsRyqa8MdsWqoCLYmV6kVJ4PYm6uo3iQ7WCV'
    distinct_pool_sizes = {ch: [len(permissive[ch]), len(bare[ch])] for ch in dict.fromkeys(cid)}
    # A bare-token preference was noticed retrospectively. These are descriptive
    # probabilities for the specified independent draws, not author intent.
    rest = [ch for ch in cid if ch.isalpha() and ch != 'V']
    products = {name: math.prod(len(bare[ch]) / len(permissive[ch]) for ch in seq)
                for name, seq in [('all', cid), ('excluding_V_and_digits', rest)]}
    counts = {'first': 0, 'last': 0, 'next_after_previous_actual_wrapping': 0}
    previous = (0, 0)
    for ch, actual in zip(cid, pairs):
        pool = bare[ch]
        counts['first'] += pool[0] == actual
        counts['last'] += pool[-1] == actual
        counts['next_after_previous_actual_wrapping'] += pool[bisect(pool, previous) % len(pool)] == actual
        previous = actual
    return {
        'book_sha256': sha(book), 'coordinate_receipt_sha256_after_lf_and_strip': sha(receipt),
        'raw_tokens_in_order': selected, 'direct_cid': cid, 'digits_all_spelled': sum(ch.isdigit() for ch in cid),
        'bare_token_count': len(selected), 'V_options': [[*p, token[p]] for p in permissive['V']],
        'eligible_counts_cleaned_then_bare': distinct_pool_sizes,
        'positions_with_single_bare_option': [i for i,ch in enumerate(cid,1) if len(bare[ch])==1],
        'single_draw_bare_probability_product': products, 'simple_rule_coordinate_matches': counts,
        'all_adjacent_gaps': {
            'uniform_among_bare_matching_initial': simulate([bare[ch] for ch in cid], pairs),
            'uniform_among_bare_matching_exact_word': simulate([literal[w] for w in selected], pairs),
        },
    }


if __name__ == '__main__':
    print(json.dumps(check(Path(sys.argv[1]), Path(sys.argv[2])), indent=2))
