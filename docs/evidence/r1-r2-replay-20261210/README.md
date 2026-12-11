# Tablet, strip and audio replay · December 10, 2026

All 800 cell centers of the companion strip can be reconstructed from the public tablet and two white gaps. A search across the recording after subtracting the commercial track produced no statistically distinctive strip-timed audio pattern.

## Reproduce the strip with this checkout

Run from the repository root with Python 3, NumPy and Pillow.

```sh
d=docs/evidence/r1-r2-replay-20261210
python3 "$d/verify_strip.py"
```

The tablet contains 290 coordinate bytes interleaved across RGB. Red contributes 774 samples from that text. Seven further red samples are zero padding. Strip cells 1–640 reproduce the first tablet row, 641–652 are white, 653–793 reproduce the next 141 red samples, and 794–800 are white. Exhaustively allocating the two gaps gave one fit. Expanding the 800 centers back to native resolution by nearest neighbor differs at column 5506 (zero-based) of 5,555. The comparison rendering matches all 1,280 sampled positions. The purpose of the gaps and the authorship of the renderings remain unknown.

The Base64 inputs are lossless grayscale derivatives with metadata removed. The verifier pins their hashes. The [label and strip receipt](label-strip-followup.json) gives the original hashes. Across all 312 invertible affine substitutions, one reading starts with “beep”, yielding “beep deheu”. No full phrase matched adjacent words in either tested corpus.

## Replay the original audio and the commercial subtraction

Use FFmpeg, Python 3, NumPy and Pillow. Extract the APE from [Ten’s public bundle](../r1-reproduction-20261111/README.md). Supply the reference FLAC separately. The [track 14 receipt](cd-reference/candidate.json) gives the source URL and hashes; the [CD checks](cd-reference/) preserve the initial failed metadata assumption and subsequent checks. Set INPUTS to an empty scratch directory, CANONICAL_APE to the extracted file and FLAC to the reference.

```sh
mkdir -p "$INPUTS"
cp "$CANONICAL_APE" "$INPUTS/QmddMfUi8AgsRyqa8MdsWqoCLYmV6kVJ4PYm6uo3iQ7WCV.ape"
base64 -d "$d/fc4.png.b64" > "$INPUTS/fc4.png"
export OPENBLAS_NUM_THREADS=1
python3 "$d/beep-43.py" "$INPUTS"
python3 "$d/cd-subtraction.py" "$FLAC" "$INPUTS"
python3 "$d/strip-whole-track.py" "$FLAC" "$INPUTS"
```

| Test | Observation | Control |
| --- | --- | --- |
| [Original audio](beep-43.json) and [subtraction at 43 seconds](cd-subtraction.json) | Alignment was 576 samples at 48 kHz. No residual event met the stable-tone threshold in the four seconds centered on 43 s in left, right, mid or side. | For 4-, 8- and 16-second templates, 39 of 399 shuffled strips matched or beat the observed maximum. |
| [Full 135.232-second recording](strip-whole-track.json) | The largest absolute correlation was 0.1558, at 48.687 s in the stereo difference, 150–500 Hz. The aligned reference covers 0.012–135.212 s. | 78 of 199 run-preserving shuffles equaled or exceeded that maximum, giving a plus-one empirical p of 0.395. |
| Injected eight-second strip-keyed tone at 3.8 kHz, −70 dBFS peak | The same scan found the injection at 87.315 s. | None of 199 shuffles scored as high. Sensitivity depends on signal level, timing and frequency. |

The software tag reads “RYO OS 0.43”. These checks establish no timestamp instruction or new plaintext. The decoder verifies native PCM hashes. Numerical output can vary slightly across FFT and linear-algebra implementations.

## Additional replays and their evidence limits

- [Tablet replay](tablet-replay.py) and [receipt](tablet-results.json) cover the IEND verse, 46 book coordinates, edition alignment, historical plate, overlay boxes, thumbnail and PSD layers. Run the script with `--telegram INPUTS` against the original named comparison files. The public strip verifier above runs independently of them.
- [Caption fit](riddle-next-tablet-20261119/) and [independent punctuation check](riddle-next-glyph-crosscheck-20261119/) favor the detached “the”, the parenthetical warning and “only the his / lover may hear”. Terminal punctuation remains uncertain. Reading the two capitals backwards as “Red Herring” depends on selecting those capitals from the transcribed warning.
- [PNG structure](riddle-nov19-r1-carrier/), [book coordinates](riddle-nov19-book-selection/), [selection controls](riddle-next-selection-20261119/) and [reflection reading](riddle-r1-book-followup-20261119/) preserve alternative readings and their controls. The scripts pin the relevant editions.
- [Audio and R2 replay](audio-r2-replay.py) and [receipt](audio-r2-results.json) check the CID, PCM tail, extracted Enkidu data, manifesto and R2 round trip. Run with the original named input files, Python cryptography and FFmpeg. The separately supplied MIDI contains a Melobytes sequencer tag.
- [Audio records and spacing](riddle-new-layer-20261119/), [frequency and picture-header tests](riddle-next-audio-20261119/), [audio bit-order controls](riddle-r1-audio-followup-20261119/) and [cipher reuse](riddle-followup-20261119/) retain bounded continuation tests. Scripts specify the WAV, comparison audio, book or archive required.
- [R2 identifier](riddle-nov19-r2-identifier/) and [R2 replay](riddle-r2-followup-20261119/) use repository inputs. Encoding uppercase as one and lowercase as zero gives 43 for zrUfKaKV. No independent clue selects that convention.
- [Historical R2 fragment checks](riddle-next-r2-source-20261119/) retain anonymous hashes and offsets. Two early-labeled fields equal `cipher[0:61] + cipher[133:194]` and `cipher[0:43] + cipher[44:61]`. Rechecking their date labels requires the original exports. A field hash alone cannot authenticate its date.
