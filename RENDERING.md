# Chrome Headless HTML + MathML Rendering Reference

Lessons learned from debugging macOS Chrome PDF generation (`U+FFFD` text corruption, f-string crashes, and orphan pages).

## 1. Mandatory Font & MathML Setup (Zero `U+FFFD` in PDF Text Layer)

On macOS, Chrome PDF export produces corrupted `ToUnicode` mappings (`\ufffd` replacement characters when copying text or running `fitz.get_text()`) under two conditions:
1. Using `Hiragino Sans GB` / `STHeiti` for Chinese + spaces in `@page` margin boxes or body text;
2. Using bare `<mi>x</mi>` with `STIXTwoMath`, which maps variables to Mathematical Alphanumeric Symbols (U+1D434+) whose PDF `ToUnicode` table breaks on several letters (`g`, `k`, `n`, `S`, `W`, etc.).

**Verified fix (tested to 0 `U+FFFD` across 43 pages):**
- **CSS fonts**:
  ```css
  @page {
    size: A4;
    margin: 15mm 14mm 15mm 14mm;
    @top-left { font-family: "Songti SC", "Arial Unicode MS", serif; }
    @top-right { font-family: "Times New Roman", serif; }
    @bottom-center { font-family: "Songti SC", "Arial Unicode MS", serif; }
  }
  body { font-family: "Songti SC", "Arial Unicode MS", "Times New Roman", serif; }
  math { font-family: "STIXGeneral", "Times New Roman", serif; }
  math mi { font-style: italic; }
  ```
- **MathML `<mi>` helper**: emit `<mi mathvariant="normal">x</mi>` for Latin/Greek symbols and `<mtext>...</mtext>` for CJK labels inside formulas. Chrome keeps standard ASCII codepoints in the PDF text layer (copy/paste and search work cleanly) while `math mi { font-style: italic; }` renders variables in classic math italics.
- **SVG text**: also use `'Songti SC', 'Arial Unicode MS', 'Times New Roman', serif` instead of `'Hiragino Sans GB'`.

## 2. Python Generator Safety

- **Never nest `"""..."""` inside `f"""..."""`** (SyntaxError in Python < 3.12).
- **Prefer a tag evaluator** (like `_eval_math_tags` scanning balanced `{m(...)}` / `{mb(...)}` substrings) over giant multi-page f-strings: set-theory braces `{a, b}` in prose will never collide with template interpolation.
- **Pre-flight check**: run `ast.parse()` on all `.py` files and dry-run `eval()` on every `{m(...)}` / `{mb(...)}` tag before invoking Chrome.

## 3. Layout & Page-Balance Rules

- Put `page-break-inside: avoid;` on `.slide-block`, `.card`, `.formula-box`, `.svg-wrap`, and `table`.
- Put `page-break-after: avoid;` on `h2` and `h3` headings.
- Fit cover cards + summary tables onto **Page 1** by sizing `.cover` padding (`18pt`) and `.cover-box table` (`8.3pt`) conservatively.
- After rendering, inspect the last page of each major part: if a short checklist or single paragraph spills onto an otherwise empty page, tighten table/card vertical margins by `2–4pt` so it fits cleanly.
