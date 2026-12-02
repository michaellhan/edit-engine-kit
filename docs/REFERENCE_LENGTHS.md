# Reference edit lengths (2026-11-27)

The user asked: find more references, note their lengths, try different lengths, find good ones.

## Data
Public TikTok profile metadata (yt-dlp `--flat-playlist`, no downloads). 357 videos from 9 creators who make
Palantir/Thiel/Karp/tech-CEO/history "aura" edits: aggi.cc, anuk_36, casketbasket_, grizzly.aep, iaries11,
marcus.ar3, mercurytm, paypalthiel, viktermanuel. The two user-liked references (anuk_36 Jensen edit,
marcus.ar3 Rome edit) are among them.

Raw view counts mostly measure follower count, so each video is compared with **its creator's median views**
(rel = views / creator median). "Hit" = 3x the creator's median or more.

| length | n | median rel views | hit rate (>=3x) | median engagement (likes+3*reposts)/views |
|---|---|---|---|---|
| <=10 s | 53 | 0.76 | 13% | 0.091 |
| 11-15 s | 58 | 1.00 | 22% | 0.093 |
| 16-20 s | 58 | 1.08 | **33%** | 0.100 |
| 21-25 s | 41 | 1.01 | 22% | 0.084 |
| 26-30 s | 45 | **1.36** | **33%** | **0.111** |
| 31-45 s | 71 | 0.92 | 24% | 0.083 |
| 46-60 s | 23 | 0.98 | 30% | 0.093 |
| > 60 s | 8 | 0.57 | 25% | 0.104 |

Top-5 videos per creator (length in seconds): anuk_36 10/11/15/9/10; paypalthiel 11/17/11/17/14;
casketbasket_ 5/13/23/18/15; grizzly.aep 33/35/41/30/43 (up to 3.5M views); mercurytm 27/22/28/37/26;
aggi.cc 16/41/50/30/25.

## Reading
- There is no single ideal length. Each creator's style decides more than length does.
- There are **two clusters**:
  - **Short "one idea" edits, 11-20 s.** An on-camera quote or a news clip sets up a clear idea for
    about 8 s, then a beat-cut payoff montage runs about 7 s. Both user-liked refs are this kind (15 s,
    17 s).
  - **Long "corporatocracy" montages, 26-43 s**, with a fuller arc.
- Very short (<= 10 s) does worst relative to each creator. Over 60 s is rare and weak.
- Our earlier candidates were 25-40 s with long quote hooks. The user's refs suggest trying shorter.

## What the pipeline does with it
`create --target experiment` (the default) asks for one design at about 15 s, one at 20 s and one at 30 s
(`create.LENGTH_EXPERIMENT_S`). The user's verdicts on those candidates are the real measurement. Feed them
back through `assets/references/links.txt` and the feedback notes.

Caveats: 9 creators is a small sample; view counts are only a proxy for quality; and the profiles were read
in their newest-first order, so newer videos have had less time to collect views.
