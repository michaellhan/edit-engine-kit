"""Avant techniques: original edit forms as reusable, programmable primitives (docs/AVANT.md).

concepts/*.json  recipes (data): [{technique, where, params}]
compile.py       resolves recipes against the measured music and emits frame-exact EditPlan.fx events and
                 per-proxy treatments
treatments.py    numpy / OpenCV / numba pixel processors over proxies (ghost, trails, slitscan, datamosh,
                 dither, pixelsort, glyphs)
run.py           `edit-engine avant`: apply a concept to a finished job and render it
"""
