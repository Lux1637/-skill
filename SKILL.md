---
name: course-study-pdf
description: Generate clean, formula-accurate Chinese+English study guides, exam-prep handbooks, slide-by-slide PPT companion PDFs, or interactive mock quizzes (with past-exam mimicry, two-pass solver QA, pasted-image support, and AI grading) from course PPTX/PDF/DOCX folders. Use when the user asks to turn slides, homework, or past exams into an editable PDF study guide, slide walkthrough, interactive mock test, or to grade an exported quiz answers JSON.
---

# Course Study PDF & Interactive Practice Generator

Turn a folder of course slides (`.pptx`, `.pdf`), homework (`.docx`), and past exams into editable, zero-garble A4 PDF handbooks—and optionally into self-contained interactive HTML mock exams with past-exam mimicry, two-pass solver QA, clipboard image paste, and AI grading.

## Branch Routing

- **PDF Study Guides (default)**: Follow Steps 1–4 below (`Exam-Prep Mode`, `Slide-by-Slide Mode`, or both).
- **Interactive Quiz / Mock Exam (`--ref` / 模拟卷 / 自测题)**: Follow Step 1, then branch to [PRACTICE.md](PRACTICE.md) (Sections 1–4) and render via [`scripts/quiz_builder.py`](scripts/quiz_builder.py).
- **AI Grading (`grade` / 批改 `*_answers_*.json`)**: Follow [PRACTICE.md](PRACTICE.md) Section 5 using [`scripts/quiz_builder.py`](scripts/quiz_builder.py).

## Workflow

Follow these steps in order. Do not skip the extraction or audit gates.

### Step 1: Extract every source artifact cleanly

1. Run a Python `-I` script using `python-pptx` and `PyMuPDF` (`fitz`) to extract slide text, tables, speaker notes, and OMML math (`m:t`) from every `.pptx` and `.pdf` in the target folder into a temporary directory (`/tmp/course_dump`).
2. Identify **image-only PDFs** (`text_len == 0` with `images > 0`) and **sparse/diagram PPTX slides** (slides containing embedded equations, matrices, or diagrams as images/OLE objects). Render or extract those pages to PNG and inspect them with `Read` before writing content so formulas, matrices, and graph diagrams are never guessed.
3. Also inspect sibling `作业/` or `真题/` folders (or `--ref` files) if present, to align problem types, point weights, and exam language (e.g., all-English exam stems).

### Step 2: Match the deliverable mode to the user's ask

- For study PDFs, read [MODES.md](MODES.md) for the structural split between **Exam-Prep Mode** (grouped by problem type & solution templates) and **Slide-by-Slide Mode** (strictly ordered by teaching sequence with English originals and terminology boxes).
- When the user also asks for practice tests, mock exams, or `--ref` past-exam mimicry, read [PRACTICE.md](PRACTICE.md) and draft items across the 9 supported question types, run the **Two-Pass Solver QA** (Pass 1 stem-only, Pass 2 stem+notes), and emit the interactive HTML quiz with `save_quiz_html()` from [`scripts/quiz_builder.py`](scripts/quiz_builder.py).

### Step 3: Author HTML + MathML + SVG safely (PDF Mode)

Read [RENDERING.md](RENDERING.md) for the mandatory Chrome headless font stack, MathML `ToUnicode` fix (`mathvariant="normal"` + CSS italic), and Python f-string safety rules before generating HTML.

Key invariants (never violate):
- **Never emit raw `$...$` LaTeX** into Chrome-rendered HTML; render math via MathML (`<math xmlns="http://www.w3.org/1998/Math/MathML">`) and diagrams via inline `<svg>`.
- **Never write nested `"""..."""` or unescaped `{m(...)}` inside Python `f"""..."""` strings**: run `ast.parse()` and an `eval()`/brace check across every generator module before building HTML.
- **Avoid macOS font `U+FFFD` glyph corruption** in PDF text extraction: follow the verified font stack and `<mi mathvariant="normal">` rule in [RENDERING.md](RENDERING.md).

### Step 4: Render, audit, and visually inspect

1. Render study-guide HTML to A4 PDF via Google Chrome `--headless --disable-gpu --no-pdf-header-footer --print-to-pdf=...`.
2. Run a `PyMuPDF` (`fitz`) verification pass across **all pages** of the generated PDF:
   - Assert `U+FFFD` count (`\ufffd`) is `0` across every page.
   - Assert zero leftover `{m(`, `{mb(`, `<math`, `<mrow`, or raw `$` delimiters in extracted text.
   - Flag sparse trailing pages (`< 700` chars) and tighten spacing/margins so sections do not spill awkwardly onto an orphan page.
3. Render representative pages (cover, dense formula table, SVG diagram, final page) to PNG and inspect them visually with `Read` to confirm no clipping, overlap, or box-break glitches.
4. For interactive HTML quizzes (`quiz_builder.py`), verify `json.loads()` validity, check all 9 question types render cleanly, and test objective grading + JSON export without console/JS syntax errors.
5. Clean up all `/tmp/` scratch files and copy the final PDF(s) and quiz/report HTML(s) to both the workspace output directory and the user's course directory.
