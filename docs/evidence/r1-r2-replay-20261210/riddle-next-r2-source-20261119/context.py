"""Audit matched February and August export pages without emitting private names."""
import argparse, hashlib, json, re, subprocess
from datetime import datetime, timezone
from pathlib import Path
from html import unescape
from urllib.parse import urlsplit

p = argparse.ArgumentParser()
p.add_argument("telegram", type=Path)
p.add_argument("--locate", action="store_true")
args = p.parse_args()
target = {'2d2c55dd85f6c656bf99c034ddc2488f3e70d9ce46c35bd1c9da5831d5224f4a':'280cc9a3b2f8462b43edfc8e4178df8e0c8fca04c4ac6fc3b34451568c478987',
          '597dc1719dd241dc99a4440fcac9ab50232d049f27d758651c84fbb656a1da7d':'282714229619d7abb86e6872108fc4b965b27ba073729f00de040587358f9676',
          '109af11be937e159ccbf6217edde254ba2693ec32e39072132ce83e6cde5f0cf':'c3332803b46e87484b2291dbccbbb30a6b2022ce78e1bd46c0238f83fab6a35e',
          '2ce60c980c849136a88164f242b3088f4edbff97ebdd44f77b257c7f537bea5b':'1222a1f7892439bc20709ae73bc8da4af14bc21ad0d7a4c9733f1c1e5aa25ab5'}
rows_re = re.compile(rb'<div class="message (?:default|service)[^"]*" id="message(-?\d+)">(.*?)(?=<div class="message (?:default|service)|\Z)',re.S)
body = re.compile(rb'<div class="text"[^>]*>(.*?)</div>',re.S)
sha=lambda v:hashlib.sha256(v).hexdigest()
paths=subprocess.run(['rg','-il','-g','messages*.html','60732020686075696e2f7d716e6e6825|zrufkakv',str(args.telegram)],
    encoding='utf-8',capture_output=True,check=True).stdout.splitlines()
records, images=[], {}
for name in paths:
    path=Path(name)
    data=path.read_bytes()
    key=sha(data)
    if key not in target: continue
    allrows=rows_re.findall(data)
    index_by_id={int(mid):n for n,(mid,_) in enumerate(allrows)}
    for j,(mid,row) in enumerate(allrows):
        visible=' '.join(unescape(re.sub(rb'<[^>]*>',b' ',text).decode(errors='replace')) for text in body.findall(row))
        if sha(visible.encode()) != target[key]: continue
        replies=[int(x) for x in re.findall(rb'go_to_message(\d+)',row)]
        idx=set(range(max(0,j-4),min(len(allrows),j+5)))
        idx.update(index_by_id[r] for r in replies if r in index_by_id)
        m=[]
        for i in sorted(idx):
            imlinks=re.findall(rb'(?:href|src)="(photos/[^"]+)"',allrows[i][1])
            for rel in imlinks:
                photo=path.parent/unescape(rel.decode())
                if photo.is_file() and not photo.name.endswith('_thumb.jpg'):
                    h=sha(photo.read_bytes())
                    images[h]=str(photo)
                    m.append({'distance_in_rows':i-j,'sha256':h})
        # Inspect visible labels as a bounded check, never equate it with
        # server edit history. Detect explicit UTC timestamps and edit tags.
        dates=re.findall(rb'class="[^"]*date details[^"]*" title="([^"]+ UTC[+-][\d:]+)"',row)
        status_ids=[int(v) for v in re.findall(rb'(?:twitter\.com|x\.com)/[^/" ]+/status/(\d+)',row)]
        latest_status=datetime.fromtimestamp(((max(status_ids)>>22)+1288834974657)/1000,timezone.utc) if status_ids else None
        records.append({'page_sha256':key,'body_sha256':target[key],
                        'full_verbatim_cipher_as_hex_run':any(sha(s.encode())=='18f043170bc47a7d3aa9ee6989fe964803d240c90d62717b7fb7ad16539acd76' for s in re.findall(r'[a-fA-F0-9]{2884}',visible)),
                        'date_fields':[s.decode() for s in dates],
                        'edited_marker_in_markup':b'edited' in row.lower(),
                        'forwarded_marker_in_markup':b'forwarded' in row.lower(),
                        'public_link_hosts':sorted(s for s in {urlsplit(v.decode()).hostname for v in re.findall(rb'href="(https?://[^"]+)"',row)} if s),
                        'explicit_year_tokens':sorted(set(re.findall(r'\b20[12][0-9]\b',visible))),
                        'mentions_july_17_transaction':b'cae4b15350b3ccc2b37fec5caa718560241ec181bc49741d5d1199d1d32412d4' in row.lower(),
                        'latest_snowflake_utc_from_linked_statuses':latest_status.isoformat() if latest_status else None,
                        'technical_surrounding_words':[s for s in ('screenshot','photo','crop','first','line','hidden','found','copied','transcribed','picture','hash','0x','https','paste','file','img') if s in visible.lower()],
                        'number_of_reply_anchors':len(replies),
                        'reply_targets_on_page':sum(r in index_by_id for r in replies),
                        'photos_in_reply_target_or_four_neighbor_rows':m})
print(json.dumps(images if args.locate else records,indent=2))
