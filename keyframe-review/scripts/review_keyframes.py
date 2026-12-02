#!/usr/bin/env python3
"""keyframe-review helper：为一集组装"逐图审片简报"。

读 story/<slug>/ 下：
  - gen_v2.sh        每张图的提示词（gen <name> '<prompt>'）
  - v2_config.json   shot→lineIds→script text，以及 cast（角色音色）
  - 02_adaptation.md / 04_roles.md（若存在）角色护照/改编锚点

输出：
  - 一张 review-brief.json（每张图：提示词、对应台词、"必须吻合"检查项、自动标注的"禁文"检查）
  - 终端打印一份人类可读的 checklist

用法：
  python3 review_keyframes.py <slug>            # 打印简报
  python3 review_keyframes.py <slug> --json     # 只 dump JSON 给模型读
"""
import json, os, re, sys, shlex

ROOT = "/home/june/workspace/videospace"
STYLE_RE = re.compile(r"^(Chinese mythological ink-wash meets cinematic realism[^.]*\.)\s*", re.I)
# 这些词一旦出现在提示词里，说明该图"必须干净无文字"，是模型最容易翻车的地方
TEXT_FREE_HINTS = ["no text", "no watermark", "no letters", "no writing", "no symbols", "no carvings"]


def parse_prompts(slug):
    """从 gen_v2.sh 抽每张图的 (name, prompt, subject)。subject 去掉公共 STYLE 前缀。"""
    p = f"{ROOT}/story/{slug}/gen_v2.sh"
    if not os.path.exists(p):
        return {}
    out = {}
    for ln in open(p):
        m = re.match(r"^gen\s+(\S+)\s+(.*)$", ln.strip())
        if not m:
            continue
        name, raw = m.group(1), m.group(2).strip()
        if raw.startswith(("'", '"')) and raw.endswith(("'", '"')):
            prompt = raw[1:-1]
        else:
            try:
                prompt = shlex.split(raw)[0]
            except ValueError:
                prompt = raw
        # gen_v2.sh 用 shlex.quote() 生成，单引号被写成 '"'"'，这里还原成 '
        prompt = prompt.replace("'\"'\"'", "'")
        sm = STYLE_RE.match(prompt)
        subject = prompt[sm.end():].strip() if sm else prompt
        out[name] = {"prompt": prompt, "subject": subject}
    return out


def load_shotmap(slug):
    c = json.load(open(f"{ROOT}/story/{slug}/v2_config.json"))
    lines = {l[0]: {"spk": l[1], "text": l[2]} for l in c["lines"]}
    shots = []
    for sh in c["shots"]:
        img = sh.get("img")
        texts = [f"{lines[x]['spk']}：{lines[x]['text']}" for x in sh.get("lineIds", []) if x in lines]
        shots.append({"id": sh["id"], "img": img, "act": sh.get("act"), "texts": texts})
    return shots, lines, c.get("cast", {}), c.get("roles", {})


def check_terms(name, subject):
    """自动标注该图需要重点核对的"必须吻合"项。"""
    checks = []
    low = subject.lower()
    # 计数类（九尾/九首/五尾/四角…）—— PLAN 质量闸门要求人工计数
    for m in re.finditer(r"\b(nine|five|four|eight|seven|ten|two|single|a)\b\s*(\w*heads?|tails?|horns?|faces?|feet|limbs|snakes?|eyes|ears)\b", low):
        checks.append(f"计数核对：主体有「{m.group(1)} {m.group(2)}」——逐个数")
    if any(h in low for h in TEXT_FREE_HINTS):
        checks.append("禁文核对：画面不得出现任何文字/字母/符号/雕刻纹（no text/symbols）")
    # 角/器官位置（历史上最易翻车）
    if re.search(r"\bhorn\b", low):
        checks.append("器官位置：角必须长在描述指定位置（如背中部），且与头部明确分离")
    # 活体 vs 蜕/壳/骨
    if re.search(r"\b(shed|skin|bone|skeleton|tusk)\b", low):
        checks.append("材质/活体核对：确认画的是描述里的具体物（骨/蜕/壳），不要画成活物")
    if re.search(r"\b(close-up|close up|macro)\b", low):
        checks.append("特写核对：主体应占满画面，无多余背景叙事")
    return checks


def main():
    args = [a for a in sys.argv[1:] if a != "--json"]
    as_json = "--json" in sys.argv
    if not args:
        sys.exit("usage: review_keyframes.py <slug> [--json]")
    slug = args[0]
    prompts = parse_prompts(slug)
    shots, lines, cast, roles = load_shotmap(slug)
    shot_by_img = {}
    for sh in shots:
        if sh["img"]:
            shot_by_img.setdefault(sh["img"], []).append(sh)

    brief = []
    for name in [f"k{i:02d}" for i in range(1, 11)] + [f"i{i}" for i in range(1, 8)]:
        p = prompts.get(name)
        if not p:
            continue
        b = {
            "img": name,
            "path": f"story/{slug}/keyframes/{name}.png",
            "prompt": p["prompt"],
            "subject": p["subject"],
            "shots": [sh["id"] for sh in shot_by_img.get(name, [])],
            "lines": [t for sh in shot_by_img.get(name, []) for t in sh["texts"]],
            "checks": check_terms(name, p["subject"]),
        }
        brief.append(b)

    if as_json:
        print(json.dumps({"slug": slug, "items": brief}, ensure_ascii=False, indent=1))
        return

    print(f"# 审片简报 — {slug}（{len(brief)} 张图）")
    print(f"角色音色表：{json.dumps(cast, ensure_ascii=False)}\n")
    for b in brief:
        print(f"## {b['img']}  ({','.join(b['shots']) or '无台词'})")
        print(f"  主体：{b['subject']}")
        if b["lines"]:
            for t in b["lines"]:
                print(f"    台词：{t}")
        for c in b["checks"]:
            print(f"    ⚠ {c}")
        print()


if __name__ == "__main__":
    main()
