"""Apply the separately embedded verse's direction to the model-fitted caption.

The fitted caption is a transcription, not bytes of a text chunk. This script
uses only the three relevant fitted lines and independently checks the binary
verse in the original, hash-pinned PNG.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path


def check(tablet):
    png = tablet.read_bytes()
    assert hashlib.sha256(png).hexdigest() == "889253e7fa85f5e5fd05622b8a105fd61acf83bdfdae3e600bdfedd173b2da41"
    iend = b"\x00\x00\x00\x00IEND\xae\x42\x60"
    assert png.count(iend) == 1 and png.endswith(b"\x82\r\n\r\n")
    verse = bytes.fromhex(png.split(iend)[1][:-5].decode("ascii"))
    assert hashlib.sha256(verse).hexdigest() == "c1dfa2443b0a167034ae06ea67bcac44f1c3714d54a8c671d971b9613f5de19a"
    assert b"orginal 11, but not the 12th" in verse
    assert b"walk backwards." in verse
    caption_lines = ("fragrant Forest(beware for", "the 12th is a Herring of the",
                     "color Red) they tell the story")
    match = re.search(r"\(([^()]*)\)\s+(\w+)", " ".join(caption_lines))
    words = match[1].split()
    capitals = [{"position":i, "word":w} for i,w in enumerate(words, 1) if w[0].isupper()]
    return {"original_tablet_hash":hashlib.sha256(png).hexdigest(), "parenthesis":match[1],
            "inside_words_ordinal_counts_as_one":len(words), "first_word_after_close":match[2],
            "capital_word_positions":capitals, "capital_words_forward":" ".join(c["word"] for c in capitals),
            "capital_words_backwards":" ".join(c["word"] for c in reversed(capitals)),
            "all_words_backwards":" ".join(reversed(words)), "capitalization_rule_explicit_in_verse":False}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("tablet", type=Path)
    print(json.dumps(check(p.parse_args().tablet), indent=2))
