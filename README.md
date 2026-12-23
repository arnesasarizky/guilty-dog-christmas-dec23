# Caught Red-Pawed

[![Stars](https://img.shields.io/github/stars/arnesarizky/guilty-dog-christmas-dec23?style=flat)](https://github.com/arnesarizky/guilty-dog-christmas-dec23)
[![Last commit](https://img.shields.io/github/last-commit/arnesarizky/guilty-dog-christmas-dec23?style=flat)](https://github.com/arnesarizky/guilty-dog-christmas-dec23)
[![License](https://img.shields.io/github/license/arnesarizky/guilty-dog-christmas-dec23?style=flat)](https://github.com/arnesarizky/guilty-dog-christmas-dec23)

A funny picture of a dog caught red-handed beside a ruined Christmas
dinner, trying to look innocent — drumstick still in its raised paw,
gravy paw prints absolutely everywhere, and a speech bubble that says
the only thing it can: "WASN'T ME."

`main.py` is a pure-stdlib deterministic renderer: it draws the whole
scene with analytic shapes on a 2x supersampled buffer, box-downsamples
to exactly 1024x1024, and writes `entry.png` to `$MAKEFUN_OUTPUT_DIR`
(or `/output`) using only `zlib` and `struct` for the PNG encoding.
Same input, same bytes, every run.
