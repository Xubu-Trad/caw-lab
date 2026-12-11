"""Check the tablet's reflection wording against the pinned Sandars OCR and audio.

Usage: python check.py eog_djvu.txt caw-lab-directory decoded-canonical.wav
"""
import hashlib
import json
import re
import sys
import wave
from pathlib import Path


def checked(value, expected):
    if hashlib.sha256(value).hexdigest() != expected:
        raise ValueError(f'Input SHA-256 differs from {expected}')
    return value


book_file, lab, wav = map(Path, sys.argv[1:])
book = checked(book_file.read_bytes(), 'b66cfab2ac8fa274638036caeb9e06518f03798c84661601c95abcfccf50e33f')
rows = [line for line in book.decode('utf-8').splitlines() if line.strip()]
png = checked((lab/'docs/assets/r1-tablet.png').read_bytes(), '889253e7fa85f5e5fd05622b8a105fd61acf83bdfdae3e600bdfedd173b2da41')
start = png.rindex(b'IEND') + 7
verse = checked(bytes.fromhex(png[start:png.index(b'\x82', start)].decode('ascii')), 'c1dfa2443b0a167034ae06ea67bcac44f1c3714d54a8c671d971b9613f5de19a')
assert b'he searches for his primal reflection.' in verse

words = [[word for raw in line.split() if (word := re.sub(r'^[^A-Za-z0-9]+|[^A-Za-z0-9]+$', '', raw))] for line in rows]
matches = [(i,j) for i,line in enumerate(words,1) for j,w in enumerate(line,1) if w.lower() == 'reflection']
creation_line, = [i for i,line in enumerate(rows,1) if 'enkidu was created' in line.lower()]
first_row = matches[0][0]
assert 'his own reflection, his second self;' in ' '.join(' '.join(rows[first_row-1:first_row+1]).split())
assert 'without reflection' in rows[matches[1][0]-1]
candidate = re.search(r'([A-Z][a-z]+) was created', rows[creation_line-1]).group(1).lower()

# The verifier is in the same canonical audio that the book's original coordinates name.
with wave.open(str(wav),'rb') as audio:
    assert (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) == (2,2,48000)
    pcm = checked(audio.readframes(audio.getnframes()), '9a50dfecbbe8612b6470f804e6a752d2d98ad43c2daae126fd80fc4bf094086d')
header = bytes(((pcm[i]&15)<<4)|(pcm[i+2]&15) for i in range(0,26*4,4))
assert header[:6] == b'DSCF\x04\x01'
verifiers = {word:hashlib.sha1(word.encode('ascii').ljust(32,b'\0')).digest() == header[6:26]
             for word in (candidate, 'gilgamesh', 'enlil', 'reflection', 'primal')}
assert [word for word,accepted in verifiers.items() if accepted] == [candidate]

pairs = [tuple(map(int, m)) for m in re.findall(r'(\d+):(\d+)', (lab/'layers/R1-010_friderici_poem_coords/EVIDENCE/full_coords.txt').read_text())]
digit = dict(zip('zero one two three four five six seven eight nine'.split(),'0123456789'))
def cidv0(text):
    alphabet = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
    if len(text) != 46 or any(c not in alphabet for c in text):
        return False
    n = 0
    for c in text:
        n = n*58 + alphabet.index(c)
    raw = n.to_bytes((n.bit_length()+7)//8, 'big')
    return len(raw) == 34 and raw[:2] == b'\x12\x20'

def lookup(backward_lines, backward_words, coordinates=pairs):
    out = []
    for row, col in coordinates:
        line = words[-row] if backward_lines else words[row-1]
        if col > len(line):
            out.append('?')
        else:
            w = line[-col] if backward_words else line[col-1]
            out.append(digit.get(w.lower(),w[0]))
    text = ''.join(out)
    return {'initials':text,'coordinates_outside_line':text.count('?'), 'cidv0':cidv0(text),'reverse_order_is_cidv0':cidv0(text[::-1])}

directions = {name:lookup(a,b) for name,a,b in [('original',False,False),('from_line_ends',False,True),('from_last_line',True,False),('both_reflected',True,True)]}
assert directions['original']['initials'] == 'QmddMfUi8AgsRyqa8MdsWqoCLYmV6kVJ4PYm6uo3iQ7WCV'
# The 46-pair table shown immediately before the separate 46-word list in Xubu's
# February 2026 article. Preserve both readings; the tablet determines the primary list.
article_table = '''173:21 55:4 144:20 227:11 99:7 91:2 91:14 121:12 707:16 710:1 187:10 90:12 11:2 441:4 493:4 579:5 196:3 49:11 457:6 268:9 47:12 444:7 218:3 218:5 17:11 49:8 20:13 203:20 896:1 813:2 74:10 593:5 1019:5 604:4 1104:2 172:4 731:7 379:12 733:7 790:15 351:8 445:5 896:1 933:1 1112:2 379:12'''
article_pairs = [tuple(map(int,p.split(':'))) for p in article_table.split()]
assert len(article_pairs) == len(pairs) == 46
article_result = lookup(False,False,article_pairs)
article_result['different_pairs'] = [i for i,(a,b) in enumerate(zip(pairs,article_pairs),1) if a != b]
article_result['same_initials'] = sum(a==b for a,b in zip(article_result['initials'],directions['original']['initials']))
changed = article_result['different_pairs']
article_result['middle_pairs_found_elsewhere_in_primary'] = [i for i in changed if article_pairs[i-1] in pairs]
article_result['middle_columns_differ_from_primary'] = sum(pairs[i-1][1] != article_pairs[i-1][1] for i in changed)
raw_words = [[w for raw in s.split() if (w:=re.sub(r'^[^A-Za-z0-9]+|[^A-Za-z0-9]+$','',raw))] for s in book.decode().splitlines()]
ref = [words[row-1][col-1] for row,col in pairs]
def shifted_read(table, coord, shift):
    out = []
    for r,c in coord:
        idx = r+shift-1
        row = table[idx] if 0 <= idx < len(table) else []
        out.append(row[c-1] if 1 <= c <= len(row) else '')
    return out

for name, table in [('nonblank_rows',words),('raw_rows',raw_words)]:
    middle = article_pairs[10:38]
    exact = []
    for shift in range(1-max(r for r,c in middle), len(table)-min(r for r,c in middle)+1):
        shifted = shifted_read(table,middle,shift)
        exact.append((sum(w==v for w,v in zip(shifted,ref[10:38])),shift))
    top = max(score for score,shift in exact)
    ordinary = shifted_read(table,middle,0)
    article_result[name] = {'unshifted_middle_outside_rows_or_columns':ordinary.count(''),
                         'unshifted_exact_middle_words':sum(w==v for w,v in zip(ordinary,ref[10:38])),
                         'best_exact_middle_words_under_any_constant_row_offset':top,
                         'maximizing_offsets':[shift for score,shift in exact if score==top]}
article_result['best_exact_coordinate_overlap_under_cyclic_rotation'] = max(sum(a == pairs[(i+shift)%46] for i,a in enumerate(article_pairs) if 10 <= i < 38) for shift in range(46))
article_result['source'] = 'https://medium.com/@xubutrad/va-gru-chefhvg-bs-gehgu-610efb781ca5'
print(json.dumps({'reflection_coordinates':matches,'first_reflection_nonblank_row':first_row,'named_creation_nonblank_row':creation_line,
                  'password_candidate_from_subject':candidate,'audio_password_checks':verifiers,'book_directions':directions,
                  'february_medium_displayed_coordinates':article_result}, indent=2))
