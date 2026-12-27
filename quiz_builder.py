"""Self-contained interactive quiz & AI grade report generator for course-study-pdf.

Supports:
- 9 question types: choice, multi, tf, fill, short, calc, code, essay, comprehensive
- Client-side auto-grading + partial credit + clipboard image paste (Ctrl+V/Cmd+V)
- JSON export for multimodal AI grading of handwritten/code answers
- Standalone HTML grade report with per-KC mastery bars and wrong-item review
"""

import html
import json
import os
import re
from typing import Any, Dict, List


_WELL_FORMED_TAG = re.compile(r"</?[a-zA-Z][a-zA-Z0-9]*(?:\s[^<>]*)?/?>")

_LABELS = {
    "page_title": "模拟测验与自测",
    "section": {
        "choice": "一、选择题",
        "multi": "二、多选题",
        "tf": "三、判断题",
        "fill": "四、填空题",
        "short": "五、简答题",
        "calc": "六、计算与证明题",
        "code": "七、代码题",
        "essay": "八、问答题",
        "comprehensive": "九、综合题",
    },
    "section_order": [
        "choice",
        "multi",
        "tf",
        "fill",
        "short",
        "calc",
        "code",
        "essay",
        "comprehensive",
    ],
    "points_suffix": "分",
    "true_label": "正确",
    "false_label": "错误",
    "placeholder": "在此作答（支持 Ctrl+V / Cmd+V 直接粘贴手写拍照或截图）...",
    "code_placeholder": "在此编写代码（支持 Ctrl+V / Cmd+V 粘贴代码截图）...",
    "pitfall_prefix": "易错提醒：",
    "correct_label": "正确",
    "wrong_label": "错误",
    "partial_label": "部分正确",
    "answer_prefix": "正确答案：",
    "reference_label": "参考答案",
    "graded_label": "已批改",
    "grade_button": "提交批改",
    "score_label": "客观题得分",
}


def escape_stray_lt(text: Any) -> Any:
    """Escape literal `<` outside well-formed HTML tags so browsers never swallow stems."""
    if not isinstance(text, str):
        return text
    parts = []
    last = 0
    for m in _WELL_FORMED_TAG.finditer(text):
        parts.append(text[last : m.start()].replace("<", "&lt;"))
        parts.append(m.group(0))
        last = m.end()
    parts.append(text[last:].replace("<", "&lt;"))
    return "".join(parts)


def sanitize_questions(questions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Normalize tf answers to booleans and escape stray `<` across fields."""
    out = []
    for item in questions:
        if not isinstance(item, dict):
            continue
        q = dict(item)
        if q.get("type") == "tf":
            ans = q.get("answer")
            if isinstance(ans, (int, float)):
                q["answer"] = bool(ans)
            elif isinstance(ans, str):
                s = ans.strip().lower()
                if s in ("0", "false", "错误", "错", "否", "no", "n", "f", "×", "x"):
                    q["answer"] = False
                elif s in ("1", "true", "正确", "对", "是", "yes", "y", "t", "√", "✓"):
                    q["answer"] = True
        for field in ("question", "explanation", "pitfall"):
            if isinstance(q.get(field), str):
                q[field] = escape_stray_lt(q[field])
        if isinstance(q.get("options"), list):
            q["options"] = [
                escape_stray_lt(o) if isinstance(o, str) else o for o in q["options"]
            ]
        if isinstance(q.get("answer"), str):
            q["answer"] = escape_stray_lt(q["answer"])
        elif isinstance(q.get("answer"), list):
            q["answer"] = [
                escape_stray_lt(a) if isinstance(a, str) else a for a in q["answer"]
            ]
        out.append(q)
    return out


# ─── Python-side Objective Grading Helpers (mirrors JS logic) ────────────────


def tf_answer_index(ans: Any) -> int:
    if isinstance(ans, bool):
        return 0 if ans else 1
    if isinstance(ans, (int, float)):
        return 0 if ans else 1
    s = str(ans).strip().lower()
    if s in ("t", "true", "正确", "对", "是", "yes", "y", "√", "✓"):
        return 0
    if s in ("f", "false", "错误", "错", "否", "no", "n", "×", "x", "0"):
        return 1
    return 0 if ans else 1


def choice_answer_index(ans: Any, options: List[str] = None) -> int:
    if isinstance(ans, int):
        return ans
    s = str(ans).strip()
    if re.fullmatch(r"[A-Za-z]", s):
        return ord(s.upper()) - 65
    if re.fullmatch(r"\d+", s):
        return int(s)
    if options:
        for i, opt in enumerate(options):
            if str(opt).strip() == s:
                return i
    return -1


def norm_text(s: Any) -> str:
    txt = str(s).strip().lower()
    txt = re.sub(r"[\s\u3000]+", "", txt)
    txt = re.sub(r'[.,;:!?。，、；：！？“”"\'（）()【】\[\]<>《》]', "", txt)
    out = []
    for ch in txt:
        code = ord(ch)
        if 0xFF01 <= code <= 0xFF5E:
            out.append(chr(code - 0xFEE0))
        else:
            out.append(ch)
    return "".join(out)


def fill_blank_count(question: str) -> int:
    return len(re.findall(r"(?:_{2,}|＿+)", str(question)))


def fill_blank_answers(ans: Any, n_blanks: int) -> List[List[str]]:
    n = max(1, n_blanks)
    if not isinstance(ans, list):
        out = [[str(ans)]]
    elif ans and isinstance(ans[0], list):
        out = [[str(x) for x in sub] for sub in ans]
    elif n == 1:
        out = [[str(x) for x in ans]]
    elif len(ans) == n:
        out = [[str(x)] for x in ans]
    else:
        out = [[str(x) for x in ans]]
    out = out[:n]
    while len(out) < n:
        out.append([""])
    return out


def grade_objective_item(q: Dict[str, Any]) -> Dict[str, Any]:
    """Grade one exported item dict (choice, multi, tf, fill). Returns verdict & score."""
    q_type = q.get("type")
    max_pts = float(q.get("points", 0))
    user_ans = q.get("user_answer")
    corr = q.get("correct_answer")
    opts = q.get("options") or []

    if q_type in ("choice", "tf"):
        ans_idx = tf_answer_index(corr) if q_type == "tf" else choice_answer_index(corr, opts)
        ok = isinstance(user_ans, int) and user_ans == ans_idx
        return {
            "score": max_pts if ok else 0.0,
            "verdict": "correct" if ok else "wrong",
            "comment": "" if ok else "客观题答案与标准答案不一致。",
        }

    if q_type == "multi":
        corr_list = corr if isinstance(corr, list) else [corr]
        want = {choice_answer_index(c, opts) for c in corr_list}
        want.discard(-1)
        picked = set(user_ans) if isinstance(user_ans, list) else set()
        if not want:
            return {"score": 0.0, "verdict": "wrong", "comment": "标准答案配置异常。"}
        if picked == want:
            return {"score": max_pts, "verdict": "correct", "comment": ""}
        if picked and picked.issubset(want):
            partial = round(max_pts * len(picked) / len(want), 1)
            return {
                "score": partial,
                "verdict": "partial",
                "comment": f"漏选 {len(want) - len(picked)} 项，按比例得分。",
            }
        return {"score": 0.0, "verdict": "wrong", "comment": "存在错选或未作答。"}

    if q_type == "fill":
        n_blanks = fill_blank_count(q.get("question", ""))
        blanks = fill_blank_answers(corr, n_blanks)
        user_list = user_ans if isinstance(user_ans, list) else [user_ans or ""]
        hits = 0
        for idx, accepted in enumerate(blanks):
            u_norm = norm_text(user_list[idx] if idx < len(user_list) else "")
            if u_norm and any(norm_text(a) == u_norm for a in accepted if str(a).strip()):
                hits += 1
        n = len(blanks)
        if hits == n:
            return {"score": max_pts, "verdict": "correct", "comment": ""}
        if hits > 0:
            return {
                "score": round(max_pts * hits / n, 1),
                "verdict": "partial",
                "comment": f"共 {n} 空，答对 {hits} 空。",
            }
        return {"score": 0.0, "verdict": "wrong", "comment": "填空未能匹配标准答案。"}

    raise ValueError(f"Not an objective question type: {q_type}")


# ─── Interactive HTML Quiz Builder ───────────────────────────────────────────

_QUIZ_CSS = """
:root {
  --paper: #fdfaf2; --paper-dark: #f3ecda; --ink: #262522; --ink-light: #5c584e;
  --accent: #1d4ed8; --accent-hover: #1e40af; --border: #dfd4bc;
  --ok: #15803d; --ok-bg: #f0fdf4; --no: #b91c1c; --no-bg: #fef2f2;
  --par: #b45309; --par-bg: #fffbeb; --radius: 8px;
}
* { box-sizing: border-box; }
body {
  font-family: "Songti SC", "PingFang SC", "Microsoft YaHei", "Times New Roman", serif;
  max-width: 900px; margin: 0 auto; padding: 22px 20px 64px;
  background: var(--paper); color: var(--ink); line-height: 1.7; font-size: 15.5px;
}
h1 { text-align: center; margin: 0 0 6px; font-size: 1.65em; }
.sub { text-align: center; color: var(--ink-light); font-size: 0.92em; margin-bottom: 18px; }
h3.sec-title {
  border-bottom: 2px solid var(--border); padding-bottom: 4px;
  margin: 26px 0 12px; font-size: 1.15em; color: #1e3a8a;
}
#score-box {
  display: none; background: #fff; border: 1px solid var(--border);
  border-radius: var(--radius); padding: 14px; text-align: center; margin: 14px 0;
}
#score-box .score-num { font-size: 2.1em; font-weight: 700; color: var(--accent); }
#score-box .score-label { font-size: 0.85em; color: var(--ink-light); }
.q-card {
  background: #fff; border: 1px solid var(--border); border-radius: var(--radius);
  padding: 13px 16px; margin: 11px 0;
}
.q-card.correct { border-left: 4px solid var(--ok); background: var(--ok-bg); }
.q-card.wrong { border-left: 4px solid var(--no); background: var(--no-bg); }
.q-card.partial { border-left: 4px solid var(--par); background: var(--par-bg); }
.q-num { font-weight: 700; margin-bottom: 6px; }
.q-meta { font-weight: 400; font-size: 0.82em; color: var(--ink-light); margin-left: 8px; }
.q-text { margin-bottom: 8px; }
.option {
  display: block; padding: 6px 10px; margin: 4px 0; border: 1px solid var(--border);
  border-radius: 5px; cursor: pointer; background: #fffdf8;
}
.option:hover { background: var(--paper-dark); }
.option input { margin-right: 7px; }
.option.selected { border-color: var(--accent); background: #eff6ff; }
.option.correct-answer { border-color: var(--ok); background: #dcfce7; }
.option.wrong-answer { border-color: var(--no); background: #fee2e2; }
.q-textarea {
  width: 100%; min-height: 76px; border: 1px solid var(--border); border-radius: 5px;
  padding: 8px 10px; font-family: inherit; font-size: 0.94em; background: #fffdf8; resize: vertical;
}
.q-code {
  font-family: Menlo, Consolas, "Courier New", monospace; font-size: 0.88em;
  line-height: 1.5; background: #1e2430; color: #e2e8f0; tab-size: 4;
}
.fill-input {
  border: 1px solid var(--border); border-radius: 4px; padding: 2px 8px;
  font-family: inherit; font-size: 0.95em; width: 150px; background: #fffdf8;
}
.fill-input.fill-ok { border-color: var(--ok); background: #dcfce7; }
.fill-input.fill-no { border-color: var(--no); background: #fee2e2; }
.fill-blank-row { display: flex; align-items: center; gap: 8px; margin: 5px 0; }
.fill-blank-row .fill-input { flex: 1; width: auto; }
.paste-img-wrap { margin-top: 8px; position: relative; display: inline-block; max-width: 100%; }
.paste-img-wrap img { max-width: 100%; max-height: 240px; border-radius: 4px; border: 1px solid var(--border); display: block; }
.paste-img-remove {
  position: absolute; top: 4px; right: 4px; width: 20px; height: 20px; border-radius: 50%;
  border: none; background: rgba(0,0,0,0.62); color: #fff; cursor: pointer; line-height: 20px; padding: 0;
}
.result { display: none; margin-top: 9px; padding: 9px 12px; background: #fffdf8; border: 1px solid var(--border); border-radius: 5px; font-size: 0.92em; }
.badge { display: inline-block; padding: 1px 8px; border-radius: 4px; font-weight: 700; font-size: 0.82em; margin-right: 6px; }
.badge-ok { background: #dcfce7; color: #166534; }
.badge-no { background: #fee2e2; color: #991b1b; }
.badge-partial { background: #fef3c7; color: #92400e; }
.badge-ref { background: #dbeafe; color: #1e40af; }
.explanation { margin-top: 5px; }
.pitfall { color: #b45309; margin-top: 4px; font-size: 0.92em; }
.action-bar { display: flex; gap: 12px; justify-content: center; margin: 22px 0; flex-wrap: wrap; }
.action-bar button {
  padding: 9px 24px; border: none; border-radius: 6px; cursor: pointer;
  font-size: 0.98em; font-weight: 600; color: #fff; background: var(--accent);
}
.action-bar button.ai-btn { background: #6d28d9; }
.action-bar button:disabled { background: #9ca3af; cursor: not-allowed; }
#csp-modal {
  display: none; position: fixed; inset: 0; background: rgba(0,0,0,0.58);
  align-items: center; justify-content: center; z-index: 9999;
}
#csp-modal.open { display: flex; }
.csp-dialog { background: #fff; border-radius: 10px; padding: 22px 24px; max-width: 560px; width: 92vw; }
.csp-cmd { background: #1e2430; color: #e2e8f0; padding: 10px 12px; border-radius: 6px; font-family: Menlo, monospace; font-size: 0.86em; word-break: break-all; margin: 10px 0; }
@media print { .no-print { display: none !important; } body { background: #fff; } }
"""

_QUIZ_JS_TEMPLATE = """
var Q = __QUESTIONS_PLACEHOLDER__;
var LABELS = __LABELS_PLACEHOLDER__;
var __cspImages = {};

function tfAnswerIndex(ans) {
  if (typeof ans === 'boolean') return ans ? 0 : 1;
  if (typeof ans === 'number') return ans ? 0 : 1;
  var s = ('' + ans).trim().toLowerCase();
  if (['t','true','正确','对','是','yes','y','√','✓'].indexOf(s) !== -1) return 0;
  if (['f','false','错误','错','否','no','n','×','x','0'].indexOf(s) !== -1) return 1;
  return ans ? 0 : 1;
}

function choiceAnswerIndex(ans, options) {
  if (typeof ans === 'number') return ans;
  var s = ('' + ans).trim();
  if (/^[A-Za-z]$/.test(s)) return s.toUpperCase().charCodeAt(0) - 65;
  if (/^\\d+$/.test(s)) return parseInt(s, 10);
  if (options) {
    for (var i = 0; i < options.length; i++) {
      if (('' + options[i]).trim() === s) return i;
    }
  }
  return -1;
}

function multiAnswerSet(ans, options) {
  var arr = Array.isArray(ans) ? ans : [ans];
  var set = {};
  for (var i = 0; i < arr.length; i++) {
    var idx = choiceAnswerIndex(arr[i], options);
    if (idx >= 0) set[idx] = true;
  }
  return set;
}

function normText(s) {
  s = ('' + s).trim().toLowerCase();
  s = s.replace(/[\\s\\u3000]+/g, '');
  s = s.replace(/[.,;:!?。，、；：！？“”"'（）()【】\\[\\]<>《》]/g, '');
  return s.replace(/[！-～]/g, function(c) {
    return String.fromCharCode(c.charCodeAt(0) - 0xfee0);
  });
}

function fillBlankCount(qtext) {
  var m = ('' + qtext).match(/(_{2,}|＿+)/g);
  return m ? m.length : 0;
}

function fillBlankAnswers(ans, nBlanks) {
  var n = Math.max(1, nBlanks);
  var out;
  if (!Array.isArray(ans)) out = [[ans]];
  else if (ans.length && Array.isArray(ans[0])) out = ans;
  else if (n === 1) out = [ans];
  else if (ans.length === n) out = ans.map(function(a) { return [a]; });
  else out = [ans];
  out = out.slice(0, n);
  while (out.length < n) out.push(['']);
  return out;
}

function renderFill(q, qid) {
  var k = 0;
  var htmlText = ('' + q.question).replace(/(_{2,}|＿+)/g, function() {
    var inp = '<input type="text" class="fill-input" id="fill-' + qid + '-' + k + '" autocomplete="off">';
    k++;
    return inp;
  });
  if (k === 0) {
    var blanks = fillBlankAnswers(q.answer, 1);
    htmlText += '<div>';
    for (var b = 0; b < blanks.length; b++) {
      htmlText += '<div class="fill-blank-row"><span>' + (b + 1) + '.</span><input type="text" class="fill-input" id="fill-' + qid + '-' + b + '" autocomplete="off"></div>';
    }
    htmlText += '</div>';
  }
  return htmlText;
}

function buildQuiz() {
  var container = document.getElementById('questions-container');
  var order = LABELS.section_order || [];
  Q.forEach(function(q, i) { q._i = i; });
  Q.sort(function(a, b) {
    var oa = order.indexOf(a.type); if (oa === -1) oa = 99;
    var ob = order.indexOf(b.type); if (ob === -1) ob = 99;
    return oa - ob || a._i - b._i;
  });
  var h = '', sec = '', titles = LABELS.section;
  for (var i = 0; i < Q.length; i++) {
    var q = Q[i], qid = 'q' + i;
    if (q.type !== sec) {
      sec = q.type;
      if (titles[sec]) h += '<h3 class="sec-title">' + titles[sec] + '</h3>';
    }
    var meta = [q.kc_id, q.difficulty].filter(Boolean).join(' · ');
    h += '<div class="q-card" id="card-' + qid + '">';
    h += '<div class="q-num">' + (i + 1) + '. (' + q.points + ' ' + LABELS.points_suffix + ')' + (meta ? '<span class="q-meta">' + meta + '</span>' : '') + '</div>';
    h += '<div class="q-text">' + (q.type === 'fill' ? renderFill(q, qid) : q.question) + '</div>';
    if (q.type === 'choice') {
      (q.options || []).forEach(function(opt, j) {
        h += '<label class="option" id="opt-' + qid + '-' + j + '" onclick="sel(\\'' + qid + '\\',' + j + ')"><input type="radio" name="' + qid + '" value="' + j + '">' + String.fromCharCode(65 + j) + '. ' + opt + '</label>';
      });
    } else if (q.type === 'multi') {
      (q.options || []).forEach(function(opt, j) {
        h += '<label class="option" id="opt-' + qid + '-' + j + '" onclick="toggleOpt(\\'' + qid + '\\',' + j + ')"><input type="checkbox" name="' + qid + '" value="' + j + '">' + String.fromCharCode(65 + j) + '. ' + opt + '</label>';
      });
    } else if (q.type === 'tf') {
      h += '<label class="option" id="opt-' + qid + '-0" onclick="sel(\\'' + qid + '\\',0)"><input type="radio" name="' + qid + '" value="0">' + LABELS.true_label + '</label>';
      h += '<label class="option" id="opt-' + qid + '-1" onclick="sel(\\'' + qid + '\\',1)"><input type="radio" name="' + qid + '" value="1">' + LABELS.false_label + '</label>';
    } else if (q.type === 'code') {
      h += '<textarea class="q-textarea q-code" id="text-' + qid + '" rows="8" placeholder="' + LABELS.code_placeholder + '" spellcheck="false"></textarea>';
    } else if (q.type !== 'fill') {
      h += '<textarea class="q-textarea" id="text-' + qid + '" rows="4" placeholder="' + LABELS.placeholder + '"></textarea>';
    }
    h += '<div class="result" id="result-' + qid + '"><span class="badge" id="badge-' + qid + '"></span><span id="correct-' + qid + '"></span>';
    h += '<div class="explanation">' + (q.explanation || '') + '</div>';
    if (q.pitfall) h += '<div class="pitfall">' + LABELS.pitfall_prefix + q.pitfall + '</div>';
    h += '</div></div>';
  }
  container.innerHTML = h;
  bindPasteListeners(container);
}

function sel(qid, idx) {
  document.querySelectorAll('[id^="opt-' + qid + '-"]').forEach(function(el) { el.classList.remove('selected'); });
  var target = document.getElementById('opt-' + qid + '-' + idx);
  if (target) target.classList.add('selected');
  var r = document.querySelector('input[name="' + qid + '"][value="' + idx + '"]');
  if (r) r.checked = true;
}

function toggleOpt(qid, idx) {
  var box = document.querySelector('input[name="' + qid + '"][value="' + idx + '"]');
  var label = document.getElementById('opt-' + qid + '-' + idx);
  if (!box) return;
  box.checked = !box.checked;
  if (label) label.classList.toggle('selected', box.checked);
}

function bindPasteListeners(container) {
  container.querySelectorAll('.q-textarea').forEach(function(ta) {
    var qid = ta.id.replace('text-', '');
    ta.addEventListener('paste', function(e) {
      var items = e.clipboardData && e.clipboardData.items;
      if (!items) return;
      for (var j = 0; j < items.length; j++) {
        if (items[j].type.indexOf('image') !== -1) {
          e.preventDefault();
          var file = items[j].getAsFile();
          var reader = new FileReader();
          reader.onload = function(ev) {
            var dataUrl = ev.target.result;
            if (!__cspImages[qid]) __cspImages[qid] = [];
            __cspImages[qid].push(dataUrl);
            var wrap = document.createElement('div');
            wrap.className = 'paste-img-wrap';
            var img = document.createElement('img');
            img.src = dataUrl;
            var rm = document.createElement('button');
            rm.className = 'paste-img-remove';
            rm.textContent = '×';
            rm.onclick = function() {
              var idx = __cspImages[qid].indexOf(dataUrl);
              if (idx !== -1) __cspImages[qid].splice(idx, 1);
              wrap.parentNode.removeChild(wrap);
            };
            wrap.appendChild(img);
            wrap.appendChild(rm);
            ta.parentNode.insertBefore(wrap, ta.nextSibling);
          };
          reader.readAsDataURL(file);
        }
      }
    });
  });
}

function gradeAll() {
  var score = 0;
  Q.forEach(function(q, i) {
    var qid = 'q' + i;
    var card = document.getElementById('card-' + qid);
    var res = document.getElementById('result-' + qid);
    var badge = document.getElementById('badge-' + qid);
    var corrEl = document.getElementById('correct-' + qid);
    res.style.display = 'block';
    if (q.type === 'choice' || q.type === 'tf') {
      var ansIdx = q.type === 'tf' ? tfAnswerIndex(q.answer) : choiceAnswerIndex(q.answer, q.options);
      var radio = document.querySelector('input[name="' + qid + '"]:checked');
      if (radio && parseInt(radio.value, 10) === ansIdx) {
        score += q.points;
        card.classList.add('correct'); badge.className = 'badge badge-ok'; badge.textContent = LABELS.correct_label;
      } else {
        card.classList.add('wrong'); badge.className = 'badge badge-no'; badge.textContent = LABELS.wrong_label;
        var ansTxt = q.type === 'choice' ? String.fromCharCode(65 + ansIdx) + '. ' + (q.options ? q.options[ansIdx] : '') : (ansIdx === 0 ? LABELS.true_label : LABELS.false_label);
        corrEl.innerHTML = LABELS.answer_prefix + ansTxt;
        if (radio) { var w = document.getElementById('opt-' + qid + '-' + radio.value); if (w) w.classList.add('wrong-answer'); }
      }
      var okEl = document.getElementById('opt-' + qid + '-' + ansIdx); if (okEl) okEl.classList.add('correct-answer');
    } else if (q.type === 'multi') {
      var want = multiAnswerSet(q.answer, q.options);
      var wantKeys = Object.keys(want).map(Number);
      var picked = [];
      document.querySelectorAll('input[name="' + qid + '"]:checked').forEach(function(el) { picked.push(parseInt(el.value, 10)); });
      var anyWrong = false, hit = 0;
      picked.forEach(function(p) { if (want[p]) hit++; else anyWrong = true; });
      (q.options || []).forEach(function(_, j) {
        var el = document.getElementById('opt-' + qid + '-' + j);
        if (el) { if (want[j]) el.classList.add('correct-answer'); else if (picked.indexOf(j) !== -1) el.classList.add('wrong-answer'); }
      });
      if (!anyWrong && hit === wantKeys.length && picked.length === wantKeys.length) {
        score += q.points; card.classList.add('correct'); badge.className = 'badge badge-ok'; badge.textContent = LABELS.correct_label;
      } else if (!anyWrong && hit > 0) {
        score += Math.round(q.points * hit / wantKeys.length * 10) / 10;
        card.classList.add('partial'); badge.className = 'badge badge-partial'; badge.textContent = LABELS.partial_label;
        corrEl.innerHTML = LABELS.answer_prefix + wantKeys.map(function(k){ return String.fromCharCode(65+k); }).join(', ');
      } else {
        card.classList.add('wrong'); badge.className = 'badge badge-no'; badge.textContent = LABELS.wrong_label;
        corrEl.innerHTML = LABELS.answer_prefix + wantKeys.map(function(k){ return String.fromCharCode(65+k); }).join(', ');
      }
    } else if (q.type === 'fill') {
      var blanks = fillBlankAnswers(q.answer, fillBlankCount(q.question));
      var hits = 0, disp = [];
      blanks.forEach(function(acc, b) {
        var inp = document.getElementById('fill-' + qid + '-' + b);
        var u = inp ? normText(inp.value) : '';
        var ok = u !== '' && acc.some(function(a) { return a !== '' && normText(a) === u; });
        if (inp) inp.classList.add(ok ? 'fill-ok' : 'fill-no');
        if (ok) hits++;
        disp.push(acc.filter(Boolean).join(' / '));
      });
      score += Math.round(q.points * hits / blanks.length * 10) / 10;
      corrEl.innerHTML = LABELS.answer_prefix + disp.join(' ; ');
      if (hits === blanks.length) { card.classList.add('correct'); badge.className = 'badge badge-ok'; badge.textContent = LABELS.correct_label; }
      else if (hits > 0) { card.classList.add('partial'); badge.className = 'badge badge-partial'; badge.textContent = LABELS.partial_label; }
      else { card.classList.add('wrong'); badge.className = 'badge badge-no'; badge.textContent = LABELS.wrong_label; }
    } else {
      card.classList.add('correct'); badge.className = 'badge badge-ref'; badge.textContent = LABELS.reference_label;
    }
  });
  var sb = document.getElementById('score-box');
  sb.style.display = 'block';
  document.getElementById('score-num').textContent = Math.round(score * 10) / 10;
  document.getElementById('grade-btn').disabled = true;
  document.getElementById('grade-btn').textContent = LABELS.graded_label;
  sb.scrollIntoView({ behavior: 'smooth' });
}

function collectAnswers() {
  return Q.map(function(q, i) {
    var qid = 'q' + i, userAnswer = null;
    if (q.type === 'choice' || q.type === 'tf') {
      var r = document.querySelector('input[name="' + qid + '"]:checked');
      userAnswer = r ? parseInt(r.value, 10) : null;
    } else if (q.type === 'multi') {
      userAnswer = [];
      document.querySelectorAll('input[name="' + qid + '"]:checked').forEach(function(el) { userAnswer.push(parseInt(el.value, 10)); });
    } else if (q.type === 'fill') {
      var blanks = fillBlankAnswers(q.answer, fillBlankCount(q.question));
      userAnswer = [];
      for (var b = 0; b < blanks.length; b++) {
        var inp = document.getElementById('fill-' + qid + '-' + b);
        userAnswer.push(inp ? inp.value : '');
      }
    } else {
      var ta = document.getElementById('text-' + qid);
      userAnswer = ta ? ta.value : '';
    }
    return {
      index: i, type: q.type, question: q.question, options: q.options || null,
      correct_answer: q.answer, user_answer: userAnswer, points: q.points,
      explanation: q.explanation || '', kc_id: q.kc_id || '',
      images: (__cspImages[qid] || []).slice()
    };
  });
}

function saveForGrading() {
  var title = (document.title || 'course').replace(/\\s+/g, '_');
  var ts = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);
  var filename = title + '_answers_' + ts + '.json';
  var payload = JSON.stringify({ chapter: document.title || '', saved_at: new Date().toISOString(), questions: collectAnswers() }, null, 2);
  var blob = new Blob([payload], { type: 'application/json' });
  var url = URL.createObjectURL(blob);
  var a = document.createElement('a'); a.href = url; a.download = filename;
  document.body.appendChild(a); a.click(); document.body.removeChild(a); URL.revokeObjectURL(url);
  document.getElementById('csp-cmd-text').textContent = '请使用 course-study-pdf 批改这个作答文件：~/Downloads/' + filename;
  document.getElementById('csp-modal').classList.add('open');
}

function copyGradeCmd() {
  var txt = document.getElementById('csp-cmd-text').textContent;
  if (navigator.clipboard) navigator.clipboard.writeText(txt);
}

document.addEventListener('DOMContentLoaded', buildQuiz);
"""


def save_quiz_html(
    questions: List[Dict[str, Any]],
    output_path: str,
    title: str,
    subtitle: str = "共 100 分 | 支持客观题自动批改，主观题支持 Ctrl+V / Cmd+V 粘贴照片或代码截图",
) -> str:
    """Build and write a standalone interactive HTML quiz page."""
    clean_q = sanitize_questions(questions)
    q_json = json.dumps(clean_q, ensure_ascii=False)
    labels_json = json.dumps(_LABELS, ensure_ascii=False)
    js_code = _QUIZ_JS_TEMPLATE.replace("__QUESTIONS_PLACEHOLDER__", q_json).replace(
        "__LABELS_PLACEHOLDER__", labels_json
    )

    safe_title = html.escape(title)
    safe_sub = html.escape(subtitle)
    doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1.0"/>
<title>{safe_title}</title>
<style>{_QUIZ_CSS}</style>
</head>
<body>
<h1>{safe_title}</h1>
<div class="sub">{safe_sub}</div>
<div id="score-box"><div class="score-num" id="score-num">0</div><div class="score-label">{_LABELS['score_label']}</div></div>
<div id="questions-container"></div>
<div class="action-bar no-print">
  <button id="grade-btn" onclick="gradeAll()">{_LABELS['grade_button']}</button>
  <button class="ai-btn" onclick="saveForGrading()">导出待批改 JSON（含粘贴图片）</button>
</div>
<div id="csp-modal">
  <div class="csp-dialog">
    <h3>待批改答案已导出</h3>
    <p>包含你的客观题答案、主观题文字与粘贴的照片/代码截图。将下面这句话发给 Claude Code 即可生成 AI 批改与知识点掌握报告：</p>
    <div class="csp-cmd" id="csp-cmd-text"></div>
    <div class="action-bar" style="margin:12px 0 0">
      <button onclick="copyGradeCmd()">复制指令</button>
      <button style="background:#6b7280" onclick="document.getElementById('csp-modal').classList.remove('open')">关闭</button>
    </div>
  </div>
</div>
<script>{js_code}</script>
</body>
</html>"""

    out_dir = os.path.dirname(os.path.abspath(output_path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(doc)
    return output_path


def save_grade_report_html(grade_data: Dict[str, Any], output_path: str) -> str:
    """Render an AI-graded HTML report with per-KC mastery bars and wrong-item list."""
    chapter = html.escape(str(grade_data.get("chapter", "模拟测验")))
    submitted = html.escape(str(grade_data.get("submitted_at", ""))[:16].replace("T", " "))
    graded = html.escape(str(grade_data.get("graded_at", ""))[:16].replace("T", " "))
    total = grade_data.get("total_score", 0)
    max_s = grade_data.get("max_score", 100)
    obj = grade_data.get("objective_score", 0)
    obj_max = grade_data.get("objective_max", 0)
    sub = grade_data.get("subjective_score", 0)
    sub_max = grade_data.get("subjective_max", 0)
    pct = round(total / max_s * 100) if max_s else 0
    results = grade_data.get("results", [])
    kc_mastery = grade_data.get("kc_mastery", {})

    def fmt_ans(q_type: str, ans: Any, options: List[str] = None) -> str:
        if ans is None or ans == "":
            return "（未作答）"
        if q_type == "tf":
            return "正确" if tf_answer_index(ans) == 0 else "错误"
        if q_type == "choice" and options and isinstance(ans, int) and 0 <= ans < len(options):
            return f"{chr(65 + ans)}. {options[ans]}"
        if q_type == "multi" and isinstance(ans, list) and options:
            return "  ".join(f"{chr(65 + i)}. {options[i]}" for i in sorted(ans) if 0 <= i < len(options))
        if isinstance(ans, list):
            return " / ".join(str(x) for x in ans)
        return str(ans)

    cards_html = []
    for r in results:
        v = r.get("verdict", "reference")
        badge_map = {
            "correct": ("<span class='badge badge-ok'>正确</span>", "correct"),
            "partial": ("<span class='badge badge-partial'>部分正确</span>", "partial"),
            "wrong": ("<span class='badge badge-no'>错误</span>", "wrong"),
            "reference": ("<span class='badge badge-ref'>参考</span>", ""),
        }
        badge_html, cls = badge_map.get(v, ("<span class='badge badge-ref'>-</span>", ""))
        opts = r.get("options")
        u_str = escape_stray_lt(fmt_ans(r.get("type", ""), r.get("user_answer"), opts))
        corr_html = ""
        if v in ("wrong", "partial") and r.get("correct_answer") not in (None, -1) and r.get("type") not in (
            "short",
            "calc",
            "code",
            "essay",
            "comprehensive",
        ):
            corr_html = f"<div><strong>标准答案：</strong>{escape_stray_lt(fmt_ans(r['type'], r.get('correct_answer'), opts))}</div>"
        imgs_html = "".join(
            f"<img src='{img}' style='max-width:100%;max-height:220px;border:1px solid #dfd4bc;border-radius:4px;margin:6px 0;display:block'/>"
            for img in (r.get("images") or [])
        )
        comment_html = f"<div style='background:#eef2ff;padding:6px 10px;border-radius:4px;margin-top:6px'><strong>AI 评语：</strong>{r['comment']}</div>" if r.get("comment") else ""
        exp_html = f"<div class='explanation'><strong>解析：</strong>{r['explanation']}</div>" if r.get("explanation") else ""
        cards_html.append(
            f"<div class='q-card {cls}'><div class='q-num'>{r['index']+1}. ({r.get('max_points', 0)}分) {badge_html}"
            f"<span style='float:right'>{r.get('score', 0)} / {r.get('max_points', 0)}</span></div>"
            f"<div class='q-text'>{r.get('question', '')}</div>{imgs_html}"
            f"<div><strong>你的作答：</strong>{u_str}</div>{corr_html}{comment_html}{exp_html}</div>"
        )

    kc_rows = []
    for kc_id, info in kc_mastery.items():
        p = int(info.get("pct", 0))
        color = "#16a34a" if p >= 80 else ("#d97706" if p >= 50 else "#dc2626")
        kc_rows.append(
            f"<tr><td>{html.escape(str(info.get('label', kc_id)))}</td>"
            f"<td>{info.get('score', 0)} / {info.get('max', 0)}</td>"
            f"<td><div style='width:120px;height:8px;background:#e5e7eb;border-radius:4px;display:inline-block;vertical-align:middle'>"
            f"<div style='width:{max(0, min(100, p))}%;height:8px;background:{color};border-radius:4px'></div></div> {p}%</td></tr>"
        )
    kc_section = (
        "<h3 class='sec-title'>知识点掌握度分析</h3>"
        "<table style='width:100%;border-collapse:collapse;background:#fff'>"
        "<thead><tr style='background:#f3ecda'><th style='padding:7px;text-align:left'>知识点</th><th style='padding:7px;text-align:left'>得分</th><th style='padding:7px;text-align:left'>掌握度</th></tr></thead>"
        f"<tbody>{''.join(kc_rows)}</tbody></table>"
        if kc_rows
        else ""
    )

    doc = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"/><title>{chapter} · AI批改报告</title>
<style>{_QUIZ_CSS} table,td,th{{border:1px solid #dfd4bc;padding:6px 9px}}</style></head>
<body>
<h1>{chapter} · AI 批改报告</h1>
<div class="sub">提交：{submitted} | 批改：{graded}</div>
<div id="score-box" style="display:block;display:flex;justify-content:space-around;flex-wrap:wrap;gap:12px">
  <div><div class="score-num">{round(total, 1)}</div><div class="score-label">总分 / {max_s}（{pct}%）</div></div>
  {"<div><div class='score-num' style='color:#15803d'>" + str(round(obj, 1)) + "</div><div class='score-label'>客观题 / " + str(obj_max) + "</div></div>" if obj_max else ""}
  {"<div><div class='score-num' style='color:#b45309'>" + str(round(sub, 1)) + "</div><div class='score-label'>主观题 / " + str(sub_max) + "</div></div>" if sub_max else ""}
</div>
{kc_section}
<h3 class="sec-title">逐题批改详情</h3>
{''.join(cards_html)}
</body></html>"""

    out_dir = os.path.dirname(os.path.abspath(output_path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(doc)
    return output_path
