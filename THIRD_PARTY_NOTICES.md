# Third-party notices

## home-assistant/core and tuya-device-handlers

The rule pack (`rules/builtin/00-default.json`) and the engine (`rust/engine/`) are a sans-I/O, data-driven reproduction of
[home-assistant/core](https://github.com/home-assistant/core)'s official `tuya` integration (Apache-2.0) and of
[tuya-device-handlers](https://github.com/home-assistant-libs/tuya-device-handlers) (Apache-2.0). The pack's category/platform tables
(`platforms`) and quirk registry (`quirks`) are *generated* from those sources by `scripts/gen_core_tables.py` and
`scripts/gen_quirks.py` against a pinned checkout of each and folded in by `scripts/build_rules.py`, not hand-copied;
the entity specs (`entities`) are hand-authored but reviewed against tuya-device-handlers' `definition/*.py`. Behaviour is
pinned by the golden tests in `scripts/golden/` (built from core's own test fixtures and snapshots).

This project is licensed under MIT. Data and fixtures derived from Apache-2.0 sources retain
their upstream attribution and license obligations.

## tuya-device-sharing-sdk

`rust/engine/src/adapter.rs` reproduces (does not vendor) the `default`, `enum` and `dj_v2_{color,contr,music,scene}_alg`
`value_convert` strategies of [tuya-device-sharing-sdk](https://github.com/tuya/tuya-device-sharing-sdk)
(`strategy_repo/`, Apache-2.0) — specifically `Manager._on_device_report`'s read direction — plus the inverse write
direction the SDK does not have. It is tested against the SDK's own strategies.

## make-all/tuya-local

The product ids in `rules/builtin/20-refresh.json` are those of the device configurations of
[make-all/tuya-local](https://github.com/make-all/tuya-local) (MIT, commit `45e4305508eb2779c7fbcd53cc513c842e2ae889`)
that set `force: true` on DPs 18, 19 and 20. `keyjup78v54myhan` is left out: several different products share it.

Copyright 2018 Nik Rolls, 2026 Jason Rumney, 2022-2026 other contributors as listed in ACKNOWLEDGEMENTS.md

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
