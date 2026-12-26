# qa-marca

[Português](README.md)

Brand QA for design files: checks a piece against the brand kit and answers approved, or a list of errors with what
to fix. Messages, reports and source comments are in Portuguese; kit keys are in English.

    qa-marca exemplo/errada.fig --kit exemplo/padaria-aurora    # four errors, exit 1
    qa-marca exemplo/certa.fig  --kit exemplo/padaria-aurora    # approved, exit 0

Exit codes: 0 approved, 1 errors, 2 could not check (never treat as approved).

## Install

Python 3.9+ and Node. Tested on macOS and Linux, not yet on Windows.

    npm install -g @open-pencil/cli@0.19.0    # .fig reader
    python3 -m venv .venv
    .venv/bin/pip install .

## Checks

Always: colors inside the palette, forbidden colors (a palette color with a usage restriction only warns), scrim,
solid blocks over photos, story photo framing, and WCAG AA contrast of each text over the real photo, measured where
the letters fall (a gradient fails when more than half of the letters are below the minimum). When the kit declares them: logo size and margin, text margin, spacing,
full-bleed photo, solid bands. See `CHECKS` in `src/qamarca/kit.py`.

Layout rules assume 1080 px wide boards, and layers follow naming conventions (`LOGO…`, `FOTO…`, `KIT` page).

## License

[AGPL-3.0](LICENSE); files in `exemplo/` are [MIT](exemplo/LICENSE).
