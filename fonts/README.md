# fonts/

The code font of the board and the item pages (command blocks, inline code): **Stackshot Mono**, Naver's D2Coding cut into WOFF2
slices by `unicode-range`, so a page downloads only the slices holding characters it shows. The server serves them itself, at
`/fonts/<file>?v=<first 12 hex of the file's SHA-256>` (`stackshot/web/auth/signin.py` `_FONT_PATHS`, public like the icons, kept a year
when `?v=` is the version of the bytes on disk), and `render.py` names each in an `@font-face` (`font-display:swap`) ahead of the
`ui-monospace,...` stack, which stays as the fallback.

- `StackshotMono-*.woff2`: the slices of **D2Coding Ver 1.4.0 (20261003)**, regular weight, the non-ligature build. No code is bold,
  so no bold file. Together they hold every character of the full font, with its outlines, hinting and advance widths.
  - `latin`: ASCII, Latin-1, combining marks, punctuation, arrows, math operators, box drawing and shapes.
  - `symbols`: the other scripts and symbols.
  - `cjk`: kana, CJK punctuation, full-width forms. `hanja-1` to `hanja-3`: the ideographs.
  - `private`: the private-use glyphs.
  - `hangul`: the 2350 syllables of KS X 1001 and the compatibility jamo. `hangul-rare-1` to `hangul-rare-8`: the other syllables.
    `hangul` is declared after them with the whole syllable block, and a browser tries the last face first.
- `slices.json`: each slice's file and `unicode-range`, in `@font-face` order. Written by the generator.
- `OFL.txt`: the font's licence, as shipped in the release zip. D2Coding is under the SIL Open Font License 1.1 with Reserved Font Names
  "D2Coding" and "D2Coding-Bold". A subset is a Modified Version, which may not use those names, so the family name in the slices and
  in the CSS is "Stackshot Mono". The copyright and licence records stay in each file.

Source: https://github.com/naver/d2-coding-font/releases/tag/VER1.4.0 (the repository was `naver/d2codingfont`),
asset `D2Coding-Ver1.4.0-20261003.zip`, SHA-256 `17e2da5e2879006eb725b87943f7988736ef8b6c9f8b84bc8e3bdbcb8dd46744`.

To rebuild (it downloads that asset, checks its SHA-256 and checks every character it wrote against the source):

    uv run --locked --extra fonts python -m stackshot.tools.font_slices

`deploy.sh` restarts the server when `fonts/*` changes.
