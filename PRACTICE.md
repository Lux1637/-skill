# Exam Practice, Mock Mimicry & AI Grading Reference

Practice-and-grading branch for `course-study-pdf`. Loaded when generating interactive mock exams, running two-pass item QA, or grading exported answer JSONs (including pasted handwritten/code images).

## 1. Nine Question Types & Item Schema

Every item lives in a JSON array (`questions.json`) with fields:

| `type` | Meaning | `options` | `answer` | Grading |
| :--- | :--- | :--- | :--- | :--- |
| `choice` | Single choice | `["optA", "optB", ...]` (no `A.`/`B.` prefix) | `0` (index) or `"A"` | Auto (full points or `0`) |
| `multi` | Multiple choice | `["optA", ...]` | `[0, 2]` or `["A", "C"]` | Auto (partial credit if subset with zero wrong picks) |
| `tf` | True / False | `[]` | `true` or `false` (**boolean only**, never `0`/`1`) | Auto |
| `fill` | Fill-in-the-blank (`____` in `question`) | `[]` | `"ans"` / `["syn1", "syn2"]` / `[["b1_s1"], ["b2_s1"]]` | Auto per blank (normalized punctuation/width/case) |
| `short` | Short answer | `[]` | `-1` | Subjective (self-check + AI grading) |
| `calc` | Calculation / proof | `[]` | `-1` | Subjective (text + pasted photo) |
| `code` | Coding / pseudocode (dark monospace box) | `[]` | `-1` | Subjective (code + pasted screenshot) |
| `essay` | Open explanation | `[]` | `-1` | Subjective |
| `comprehensive` | Multi-step synthesis | `[]` | `-1` | Subjective |

Required metadata per item: `kc_id` (maps back to a syllabus topic/chapter), `cognitive_level` (`remember` | `understand` | `apply` | `analyze`), `difficulty` (`basic` | `medium` | `hard`, target ~25% / 45% / 30%), `points`, `explanation` (step-by-step solution + rubric + why each distractor fails), and `pitfall`.

**Distractor & Escaping Rules:**
- Construct `choice`/`multi` distractors from real student misconceptions (condition omitted, swapped direction, missing base case, confusion between sibling theorems); keep options parallel in length and syntax; balance `choice` answers evenly across `A`/`B`/`C`/`D` (count spread <= 1, no 3 consecutive identical letters).
- Escape literal `<` outside valid HTML tags as `&lt;` (e.g., `low&lt;high`, `i&lt;n`) so browsers never parse inequalities as unclosed HTML tags.
- Use `「」` instead of raw ASCII `"` inside JSON string values; write LaTeX backslashes as `\\frac`, `\\sum`. Validate with `json.loads()`.

## 2. Past-Exam Mimicry (`--ref`) & Subject-Adaptive Blueprint

When past exams (`真题/` or user-provided `--ref` PDFs/images) exist, inspect them first (render image-only PDFs to PNG and read visually) and write a brief style profile before generating items:
1. **Question-type spectrum & point weights**: exact question types, counts, and point shares.
2. **Topic weight & phrasing patterns**: which chapters dominate, stem templates (e.g., `"Prove that..."`, `"Given recurrence..., find..."`, `"Find a counterexample..."`), and exam language (all-English vs. Chinese).
3. **Difficulty mix & signature traps**: proportion of warm-up vs. multi-step synthesis problems.

Match the blueprint's **style, phrasing, and weightings** to the past exam while drawing all **content coverage** strictly from the course slides and homework. If no `--ref` is available, select question types by course nature: algorithms/data structures emphasize `calc` + `code` + `comprehensive`; discrete math/theory emphasizes `calc` + `short` + proof-style `essay`; memorization-heavy subjects emphasize `choice` + `tf` + `fill` + `short`. Target total score = `100` for a full mock exam (or `50` for a single-chapter quiz).

## 3. Two-Pass Solver QA (Before Rendering Quiz HTML)

Run a strict two-pass verification on every drafted item (prefer a clean subagent pass per pass so Pass 1 cannot peek at notes or keys):
1. **Pass 1 — Stem only (no study guide, no answer key)**: Attempt every question from the stem alone. Flag items solvable purely by test-taking cues/stem leaks (`too_easy`, `leak`) or unanswerable due to missing preconditions/ambiguous wording (`ambiguous`).
2. **Pass 2 — Stem + extracted slides/study notes (still no answer key)**: Solve every question using only course material. Compare against the draft key:
   - Solved only after reading notes -> `ok`
   - Valid question, but notes/guide missed the required detail -> `notes_gap` (patch the study guide too)
   - Relies on material absent from course slides -> `out_of_scope`
   - Computed result disagrees with draft key -> `answer_suspect` (re-derive and fix)
3. **Revise once**: Fix all flagged items (`too_easy`, `leak`, `ambiguous`, `notes_gap`, `out_of_scope`, `answer_suspect`), re-verify `json.loads()`, total points = blueprint target, and balanced `A`/`B`/`C`/`D` distribution.

## 4. Client-Side Interactive Quiz & Image Paste

Render interactive quizzes via [`scripts/quiz_builder.py`](scripts/quiz_builder.py), which builds a self-contained single-file HTML page (`<课程>-模拟测验.html`) supporting:
- **All 9 question types** with grouped sections, inline multi-blank inputs, dark monospace code editors, and MathML/clean HTML math rendering (zero external CDN required for basic math, optional MathJax fallback only if needed—prefer clean HTML/Unicode/MathML so the quiz works 100% offline).
- **Clipboard image paste (`Ctrl+V` / `Cmd+V`)** on `short`/`calc`/`code`/`essay`/`comprehensive` textareas: students can solve math/proofs on paper or an iPad, paste a photo or code screenshot directly into the answer box, preview/remove thumbnails, and export everything together.
- **Instant client-side grading (`提交批改`)**: auto-grades `choice`, `tf`, `multi` (with partial credit for incomplete-but-clean subsets), and normalized `fill` blanks, revealing per-item explanations and `pitfall` callouts.
- **AI grading export (`导出待批改JSON`)**: bundles `chapter`, `saved_at`, and per-question `{index, type, question, options, correct_answer, user_answer, points, explanation, kc_id, images}` (base64 data URLs) into a downloadable JSON file and displays the exact follow-up prompt/command for Claude Code to grade.

## 5. AI Grading Workflow (`grade <answers.json>`)

When the user supplies an exported `*_answers_*.json` file:
1. **Auto-grade objective items** (`choice`, `multi`, `tf`, `fill`) in Python using the exact same normalization rules as the client JS (`tfAnswerIndex`, `choiceAnswerIndex`, `multiAnswerSet`, `normText`, `fillBlankAnswers`). If a `tf` item's `correct_answer` clearly contradicts its `explanation`, trust `explanation` and flag for review.
2. **Grade subjective items** (`short`, `calc`, `code`, `essay`, `comprehensive`) with multimodal vision:
   - Extract any base64 `images` attached to a question to temporary PNGs under `/tmp/csp_grade_imgs/` and inspect them with `Read` before scoring (never guess handwritten math/diagrams without viewing).
   - Score `0` to `max_points` against the rubric in `explanation`, write concise actionable feedback (`comment`) pointing out exact step/code errors, and mark `verdict` (`correct` / `partial` / `wrong`).
3. **Aggregate mastery & render HTML report**:
   - Compute `total_score`, `objective_score`, `subjective_score`, `kc_mastery` (`score / max` percentage per `kc_id`), and `wrong_questions`.
   - Call `save_grade_report_html()` in [`scripts/quiz_builder.py`](scripts/quiz_builder.py) to write `<chapter>_批改报告_<timestamp>.html` alongside the JSON file (and optionally compile to PDF via Chrome headless if the user wants a printable report). Clean up `/tmp/csp_grade_imgs/`.
