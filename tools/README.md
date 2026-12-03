# tools/

Render backend + gates (Task 9), ported from the source explainer project's measured
10-bit pipeline: generic `render_scene.sh`, `render_info.py` (with the
`intermediate: ffv1-bgr0` marker), `check_chroma_steps.py`, `check_zone.py`,
`test_portability.sh`, `env.sh`, `audit_assets.py`.

`check_frame.mjs` (0.8.16) is the measured frame gate: `render_scene.sh` runs it on every staged
scene before capture. It opens the page in the pinned chrome-headless-shell, measures every word
span at rest, and exits 7 when one leaves the safe area (`generate.SAFE_MARGIN`, 5% of W/H per
edge). `node tools/check_frame.mjs --help` lists its arguments and exit codes.
