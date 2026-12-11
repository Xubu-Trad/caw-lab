"""Search local Telegram exports for actual R2 ciphertext. Emit dates and hashes only."""
import argparse
from collections import defaultdict
from datetime import datetime, timezone
from difflib import SequenceMatcher
import hashlib
from html import unescape
import json
from pathlib import Path
import re
import subprocess

def sha(b): return hashlib.sha256(b).hexdigest()
def stamp(s):
    return datetime.strptime(s.decode(), "%d.%m.%Y %H:%M:%S UTC%z").astimezone(timezone.utc).isoformat()

ap = argparse.ArgumentParser()
ap.add_argument("telegram", type=Path)
ap.add_argument("cipher", type=Path)
ap.add_argument("--locate-media", action="store_true")
args = ap.parse_args()
hextext = args.cipher.read_text().strip().lower()
assert sha(hextext.encode()) == '18f043170bc47a7d3aa9ee6989fe964803d240c90d62717b7fb7ad16539acd76'
# Thirteen windows across the complete payload. Inputs may contain spaces or
# line wrapping between any hexadecimal digits in each candidate window.
starts = sorted(set([0, len(hextext)-32] + list(range(240, len(hextext)-32, 240))))
samples = [hextext[i:i+32] for i in starts]
prefilter = r"(?:\s*)"
query = "|".join(["zrufkakv"]+[prefilter.join(s[:12]) for s in samples])
paths = subprocess.run(["rg", "-i", "-l", "-g", "messages*.html", query, str(args.telegram)],
                       check=True, capture_output=True, encoding="utf-8").stdout.splitlines()
allpages = len(list(args.telegram.rglob("messages*.html")))
rowpat = re.compile(rb'<div class="message (?:default|service)[^"]*"[^>]*>')
dates = re.compile(rb'class="[^"]*date details[^"]*" title="([^"]+ UTC[+-][\d:]+)"')
body_pat = re.compile(rb'<div class="text"[^>]*>(.*?)</div>', re.S)
zero_width = str.maketrans("", "", "\u200b\u200c\u200d\ufeff\u2060")
rows = defaultdict(lambda: {"copies":0, "page_hashes":set()})
july_media = set()
media_paths = {}
for pagepath in paths:
    data = Path(pagepath).read_bytes()
    page_hash = sha(data)
    for row in rowpat.split(data)[1:]:
        body = body_pat.findall(row)
        if not body:
            continue
        visible = ' '.join(unescape(re.sub(rb'<[^>]*>', b' ', text).decode(errors="replace")) for text in body)
        normalized = "".join(visible.lower().translate(zero_width).split())
        matches = [i for i, s in zip(starts, samples) if s in normalized]
        marker = "zrufkakv" in normalized
        if not matches and not marker:
            continue
        ts = dates.findall(row)
        if not ts:
            continue
        create_date = stamp(ts[0])
        original_date = stamp(ts[-1]) if len(ts)>1 else None
        kind = "full" if hextext in normalized else "windows" if matches else "identifier_only"
        evidence = rows[kind, create_date, original_date, sha(visible.encode()), tuple(matches)]
        evidence['copies'] += 1
        evidence['page_hashes'].add(page_hash)
        if marker and (original_date or create_date).startswith("2022-07"):
            for rel in re.findall(rb'(?:src|href)="([^"]+)"',row):
                if rel.startswith((b'photos/', b'files/', b'video_files/')):
                    path = Path(pagepath).parent / unescape(rel.decode(errors="replace"))
                    if path.is_file():
                        digest = sha(path.read_bytes())
                        july_media.add(('file', digest))
                        media_paths[digest] = str(path)
                    else:
                        july_media.add(('unavailable',sha(rel)))
        if (original_date or create_date) < "2025-08-01" and matches:
            # Ignore HTML and whitespace for discovery; also test verbatim
            # source bytes without removal of spacing or case changes.
            if 'longest' not in evidence:
                block = SequenceMatcher(None,hextext,normalized,autojunk=False).find_longest_match()
                value = hextext[block.a:block.a+block.size]
                field = max(re.findall(r'[a-fA-F0-9]{12,}',visible),key=len,default='').lower()
                local_matches=SequenceMatcher(None,hextext[:max(len(field)*2,32)],field,autojunk=False).get_opcodes()
                evidence['longest']={'source_offset':block.a, 'hex_characters':block.size,
                    'verbatim_in_visible_text':value in visible,
                    'matched_fragment_sha256':sha(value.encode()),
                    'contains_identifier':marker, 'any_media_markup':b'class="media' in row,
                    'visible_text_length':len(visible), 'hex_runs_12_or_longer_lengths':
                        sorted([len(s) for s in re.findall(r'[a-fA-F0-9]{12,}',visible)],reverse=True)[:8],
                    'nearest_prefix_edit_segments': [{'type':op,'canonical_range':[a,b],
                            'observed_range':[c,d]} for op,a,b,c,d in local_matches if c!=d or b < len(field)*2],
                    'hex_field_sha256':sha(field.encode()),
                    'visible_text_contains_research_terms':sorted(t for t in ['hex','riddle','pastebin','code','caw']
                                                                    if t in visible.lower()),
                    'contains_twitter_link':bool(re.search(rb'https?://(?:twitter\.com|x\.com)/',row,re.I)),
                    'contains_pastebin_link':b'pastebin.com' in row.lower()}
counts = {}
for key in ("full","windows","identifier_only"):
    candidates = [(a,b,c,d,e,v) for (a,b,c,d,e),v in rows.items() if a == key]
    dates_presented = sorted(candidates, key=lambda t:(t[2] or t[1],t[1]))
    dates_observed = sorted(candidates,key=lambda t:t[1])
    def describe(t):
        _,message,forward,body_hash,offsets,v=t
        return {'message_utc':message, 'forward_label_utc':forward, 'visible_body_sha256':body_hash,
                'window_count':len(offsets), 'export_copies':v['copies'], 'one_page_sha256':min(v['page_hashes'])}
    counts[key] = {'distinct_date_body_entries': len(candidates),
                   'pre_august_2025_verbatim_checks':[dict(describe(t),**t[-1]['longest']) for t in dates_presented if 'longest' in t[-1]],
                   'earliest_displayed_original_or_message': [describe(t) for t in dates_presented[:3]],
                   'earliest_outer_message': [describe(t) for t in dates_observed[:3]],
                   '2022_july_as_original_or_message':sum((t[2] or t[1]).startswith('2022-07') for t in candidates)}
if args.locate_media:
    print(json.dumps(media_paths))
    raise SystemExit()
print(json.dumps({'source_sha256':sha(hextext.encode()),'pages_found':allpages,
    'pages_screened_after_prefilter':len(paths),'window_offsets':starts,'kinds':counts,
    'media_referenced_in_july_identifier_rows':sorted(july_media)},indent=2))
