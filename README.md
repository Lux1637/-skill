# course-study-pdf

A Claude Code skill that turns course slides (`.pptx`, `.pdf`), homework (`.docx`), and past exams into:

1. **Exam-Prep Handbooks (A4 PDF)** — organized by exam problem types, core formulas, step-by-step templates, inline SVG diagrams, and pitfall callouts.
2. **Slide-by-Slide Companion Manuals (A4 PDF)** — following the exact teaching order with Chinese commentary alongside original English terminology.
3. **Interactive Mock Quizzes & AI Grading (HTML)** — 9 question types, past-exam style mimicry (`--ref`), two-pass solver QA, offline clipboard image paste (`Ctrl+V` / `Cmd+V`), and multimodal AI grading reports.

## Installation

Clone this repository directly into your Claude Code skills folder:

```bash
git clone https://github.com/Lux1637/-skill.git ~/.claude/skills/course-study-pdf
```

## Dependencies

- Python 3 with `python-pptx`, `python-docx`, `pymupdf` (`fitz`)
- Google Chrome (macOS/Linux headless `--print-to-pdf` for A4 PDF export)

## Files

- `SKILL.md` — Main skill entrypoint and branch routing
- `MODES.md` — Exam-Prep vs. Slide-by-Slide PDF handbook modes
- `RENDERING.md` — Chrome headless MathML/SVG font stack and PDF verification rules
- `PRACTICE.md` — 9-type question schema, `--ref` mimicry, two-pass solver QA, and AI grading workflow
- `scripts/quiz_builder.py` — Standalone zero-CDN interactive quiz and grade report HTML generator
