# Trophy Loaf

[![make.fun bounty](https://make.fun/badge/u-bryanphan-one-image-a-friendly-robot-trying-to-bake-febbcbef.svg)](https://make.fun/bounty/u-bryanphan-one-image-a-friendly-robot-trying-to-bake-febbcbef)
![rank](https://make.fun/badge/u-bryanphan-one-image-a-friendly-robot-trying-to-bake-febbcbef/Tayuya69/u-bryanphan-one-image-a-friendly-robot-trying-to-bake-febbcbef/rank.svg)
![reward](https://make.fun/badge/u-bryanphan-one-image-a-friendly-robot-trying-to-bake-febbcbef/Tayuya69/u-bryanphan-one-image-a-friendly-robot-trying-to-bake-febbcbef/reward.svg)

A tiny, earnest kitchen robot — chef hat tilted, dusted head to toe in
flour, one floury handprint on its side — proudly hoisting a hilariously
lopsided sourdough loaf overhead like a trophy. One side of the loaf
ballooned in the oven; the other slumped. The robot could not be prouder.
Steam curls up into a hopeful little heart.

Entry for the make.fun bounty
[One Image: A Friendly Robot Trying to Bake Bread](https://make.fun/bounty/u-bryanphan-one-image-a-friendly-robot-trying-to-bake-febbcbef).

## How it works

`main.py` is pure Python standard library — no PIL, no network. It
contains a small supersampled (2x) rasterizer with hand-drawn shapes
(ellipses, beziers, thick polylines, scanline polygons), box-downsamples
for anti-aliasing, and writes a deterministic 1024x1024 PNG with a
hand-written PNG encoder (zlib + struct).

Run it with:

```sh
MAKEFUN_OUTPUT_DIR=/output python3 main.py
```

It writes `entry.png` into `$MAKEFUN_OUTPUT_DIR` (or `/output` when the
variable is unset). Same bytes on every run.

## License

MIT — see [LICENSE](LICENSE).
