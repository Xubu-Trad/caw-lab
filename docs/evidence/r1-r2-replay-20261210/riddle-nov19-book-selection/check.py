"""Audit the freedom in R1's book coordinates; run with the hash-pinned eog_djvu.txt."""
from collections import defaultdict
from pathlib import Path
import hashlib, json, re, sys

book = Path(sys.argv[1]).read_bytes()
assert hashlib.sha256(book).hexdigest() == 'b66cfab2ac8fa274638036caeb9e06518f03798c84661601c95abcfccf50e33f'
coords = Path(sys.argv[2]).read_text()
pairs = [tuple(map(int,m)) for m in re.findall(r'(\d+):(\d+)',coords)]
expected = 'QmddMfUi8AgsRyqa8MdsWqoCLYmV6kVJ4PYm6uo3iQ7WCV'
numbers = dict(zip('zero one two three four five six seven eight nine'.split(),'0123456789'))
initial = lambda w: numbers.get(w.lower(),w[0])
tokens, eligible = {}, defaultdict(list)
for row,line in enumerate([s for s in book.decode().splitlines() if s.strip()],1):
    words = [v for s in line.split() if (v:=re.sub(r'^[^A-Za-z0-9]+|[^A-Za-z0-9]+$','',s))]
    for col,word in enumerate(words,1):
        tokens[row,col]=word
        eligible[initial(word)].append((row,col))
assert ''.join(initial(tokens[p]) for p in pairs)==expected
out = {'book_sha256':hashlib.sha256(book).hexdigest(),'token_count':len(tokens),'matched_cid':expected}
out['coordinates']=[{'i':i,'loc':p,'word':tokens[p],'rank':eligible[c].index(p)+1,'choices':len(eligible[c])} for i,(c,p) in enumerate(zip(expected,pairs),1)]
out['V_options']=[(row,col,tokens[row,col]) for row,col in eligible['V']]
out['terminal_letters']=''.join(tokens[p][-1] for p in pairs)
out['terminals_reverse_order']=out['terminal_letters'][::-1]
print(json.dumps(out,indent=2))
