#!/usr/bin/env python3
"""story-keyframe-review helper：为一集组装"故事描述 vs 关键帧"审片简报。

与 keyframe-review（图 vs 英文提示词）不同，本简报把比对基准换成
**故事画面描述**——优先从 06_storyboard.md（关键帧构图）+ 05_scenes.md（场景/光/气氛）
+ 03_script_v2.md（分幕叙述 + 台词）+ 04_roles.md（角色护照）抽取；
若 06/05/04 缺失，则降级从 03_script_v2.md 的分幕叙述 bullet 推导 10 个画面 beat，
供视觉模型逐张比对"生成的关键帧 PNG"与"故事描述"是否吻合。

输入分级（自动探测）：
  A. 有 06_storyboard.md → 用 S1..S10 关键帧构图（权威画面描述）
     + 05_scenes.md 场景/光/气氛（若存在）+ 04_roles.md 护照（若存在）
  B. 无 06，有 03_script_v2.md（± v2_config.json）
     → 从 03_script_v2 分幕叙述的"非台词 bullet"按 shot 顺序切成 10 个画面 beat
     → beat_i 对应 k{i:02d}；i 插入镜头顺挂最近的前一个 k
  C. 只有 03_script_v2.md（无 v2_config.json）
     → 全部叙述 bullet（含台词标注）按顺序均分 10 段，第 i 段对应 k{i:02d}

用法：
  python3 brief_story.py <slug>            # 打印人类可读简报
  python3 brief_story.py <slug> --json     # dump JSON 给模型读
"""
import json, os, re, sys

ROOT = "/home/june/workspace/videospace"

# 这些词一旦出现在故事描述里，说明该图"必须干净无文字"（模型高发翻车点）
TEXT_FREE_HINTS = ["无字", "无文", "不出现", "干净", "无符号", "无水印", "无刻", "no text"]
# 计数类关键词 → 需要人工逐个核对数量
COUNT_WORDS = {
    "九": 9, "八": 8, "七": 7, "五": 5, "四": 4, "三": 3, "两": 2, "二": 2, "双": 2, "一": 1, "单": 1,
}
NOUNS = ["尾", "首", "角", "蛇", "足", "眼", "耳", "爪", "鳞"]
DIALOG_RE = re.compile(r"^(旁白|原文|古卷|[一-龥A-Za-z]{1,6})[：:]\s*(.+)$")


def read_md(slug, fname):
    p = f"{ROOT}/story/{slug}/{fname}"
    if not os.path.exists(p):
        return None
    return open(p, encoding="utf-8").read()


def parse_storyboard(slug):
    """解析 06_storyboard.md 表格 → {S1: '关键帧构图', ...}。"""
    txt = read_md(slug, "06_storyboard.md") or ""
    out = {}
    for ln in txt.splitlines():
        ln = ln.strip()
        if not ln.startswith("|"):
            continue
        cells = [c.strip() for c in ln.strip("|").split("|")]
        if len(cells) < 3:
            continue
        sid = cells[0]
        if re.fullmatch(r"S\d{1,2}", sid):
            out[sid] = cells[1]
    return out


def parse_scenes(slug):
    """解析 05_scenes.md 表格 → {S1: '场景/时刻/光/气氛/备注', ...}。"""
    txt = read_md(slug, "05_scenes.md") or ""
    out = {}
    for ln in txt.splitlines():
        ln = ln.strip()
        if not ln.startswith("|"):
            continue
        cells = [c.strip() for c in ln.strip("|").split("|")]
        if len(cells) < 2:
            continue
        sid = cells[0]
        if re.fullmatch(r"S\d{1,2}", sid):
            out[sid] = " / ".join(cells[1:6])
    return out


def parse_script_v2(slug):
    """抽 03_script_v2.md 的：分幕叙述 bullet、台词、原文、结尾卡。

    返回：
      acts      {幕名: [bullet, ...]}          所有 "- ..." 条目（含台词行）
      narrative [bullet, ...]                  仅非台词 bullet（画面叙述）
      lines     [(spk, text), ...]             所有对白（"角色：..."）
      quote     原文段落
      endcard   结尾大字卡
    """
    txt = read_md(slug, "03_script_v2.md")
    if txt is None:
        return {"acts": {}, "narrative": [], "lines": [], "quote": None, "endcard": None}
    acts, narrative, lines = {}, [], []
    cur, in_acts = None, False
    quote, endcard = None, None
    # 旁白/原文 行 = 画面叙述 beat；角色对白 = 台词
    NARR_SPK = {"旁白", "原文", "古卷", "大字卡", "标题卡"}
    for ln in txt.splitlines():
        s = ln.strip()
        if s.startswith("## "):
            title = s[3:].strip()
            if "幕" in title:
                cur, in_acts = title, True
                acts.setdefault(cur, [])
            else:
                in_acts = False
                if "原文" in title:
                    quote = title
                elif "结尾" in title or "字卡" in title:
                    endcard = title
            continue
        if s.startswith("> "):
            continue
        if in_acts and s.startswith("- "):
            body = s[2:].strip()
            acts.setdefault(cur, []).append(body)
            dm = DIALOG_RE.match(body)
            if dm and dm.group(1) in NARR_SPK:
                # 旁白/原文 行既是台词也是画面 beat
                narrative.append(dm.group(2))
                lines.append((dm.group(1), dm.group(2)))
            elif dm:
                lines.append((dm.group(1), dm.group(2)))
            else:
                narrative.append(body)
    # 原文段落正文（"## 原文" 下一行的纯文本）
    if txt and quote:
        m = re.search(r"##\s*原文\s*\n+([^\n#>]+)", txt)
        if m:
            quote = m.group(1).strip()
    # 结尾卡正文
    if endcard:
        m = re.search(r"##\s*(?:结尾|结尾大字卡|结尾卡|结尾大字卡)\s*\n+([^\n#>]+)", txt)
        if m:
            endcard = m.group(1).strip()
    return {"acts": acts, "narrative": narrative, "lines": lines,
            "quote": quote, "endcard": endcard}


def parse_roles(slug):
    """抽 04_roles.md 的角色锁定句 + 特征 + 全局风格锚。"""
    txt = read_md(slug, "04_roles.md") or ""
    out = {"passports": [], "global_anchor": None}
    if not txt.strip():
        return out
    for m in re.finditer(r"###\s*(\S+)", txt):
        name = m.group(1)
        start = m.end()
        nxt = txt.find("\n###", start)
        block = txt[start: nxt if nxt != -1 else len(txt)]
        lock = re.search(r"锁定句：\s*`([^`]+)`", block)
        feat = []
        for l in block.splitlines():
            s = l.strip()
            if s.startswith("-"):
                s = s.lstrip("-").strip()
                s = re.sub(r"\*\*", "", s)
                s = re.sub(r"；+\s*$", "", s)
                feat.append(s)
        out["passports"].append({"name": name,
                                 "lock": lock.group(1).strip() if lock else None,
                                 "features": feat})
    ga = re.search(r"##\s*全局风格锚\s*\n+```(.*?)```", txt, re.S)
    if ga:
        out["global_anchor"] = ga.group(1).strip()
    return out


def split_into_10(items):
    """把 N 个叙述 beat 尽量均分成 10 段，第 i 段对应 k{i:02d}。"""
    if not items:
        return {}
    n = len(items)
    seg = {}
    if n <= 10:
        # 不足 10 段：按序填，末尾补齐"同上"
        for i in range(1, 11):
            if i <= n:
                seg[f"k{i:02d}"] = items[i - 1]
            else:
                seg[f"k{i:02d}"] = f"（顺挂 k{n:02d}，无独立 beat，审片时与 k{n:02d} 同一基准）"
        return seg
    # 超过 10 段：均分
    idx = 0
    per = n / 10
    for i in range(1, 11):
        lo = int((i - 1) * per)
        hi = int(i * per) if i < 10 else n
        chunk = items[lo:hi]
        seg[f"k{i:02d}"] = "；".join(chunk) if chunk else "（顺挂前一 k）"
    return seg


def auto_checks(desc, role_feats):
    """按故事描述关键词自动标注"必须吻合"检查项。"""
    checks = []
    low = desc.lower()
    for w, nn in COUNT_WORDS.items():
        for noun in NOUNS:
            if f"{w}{noun}" in desc or f"{w} {noun}" in low:
                checks.append(f"计数核对：{w}{noun}（应 {nn} 个）——逐个数")
    if any(h in desc for h in TEXT_FREE_HINTS):
        checks.append("禁文核对：画面不得出现任何文字/字母/符号/雕刻纹")
    if "特写" in desc or "极近" in desc or "close-up" in low:
        checks.append("特写核对：主体应占满画面，不被背景叙事吃掉")
    if any(w in desc for w in ["蛇蜕", "蜕", "骨", "壳", "残页", "旧"]):
        checks.append("材质/活体核对：确认画的是描述里的具体物，不要画成活物")
    if any(w in desc for w in ["角", "尾", "首", "蹄"]):
        checks.append("器官位置：角/尾/首/蹄必须长在描述指定位置且与相邻结构分离")
    if role_feats:
        checks.append("角色一致性：对照 04_roles 护照锁定句（发型/服装/道具/体态）")
    return checks


def main():
    args = [a for a in sys.argv[1:] if a != "--json"]
    as_json = "--json" in sys.argv
    if not args:
        sys.exit("usage: brief_story.py <slug> [--json]")
    slug = args[0]

    sb = parse_storyboard(slug)
    sc = parse_scenes(slug)
    sv2 = parse_script_v2(slug)
    roles = parse_roles(slug)

    cfg_path = f"{ROOT}/story/{slug}/v2_config.json"
    config = json.load(open(cfg_path)) if os.path.exists(cfg_path) else None

    # shot -> 承载台词
    shot_lines = {}
    if config:
        lines_by_id = {l[0]: {"spk": l[1], "text": l[2]} for l in config.get("lines", [])}
        for sh in config.get("shots", []):
            if sh.get("img"):
                for lid in sh.get("lineIds", []):
                    if lid in lines_by_id:
                        shot_lines.setdefault(sh["img"], []).append(
                            f"{lines_by_id[lid]['spk']}：{lines_by_id[lid]['text']}"
                        )

    # shot 顺序里 k 文件的出现序（用于把 narrative beat 按 k 顺序分配）
    k_shot_order = []
    if config:
        for sh in config.get("shots", []):
            if sh.get("img") and re.fullmatch(r"k\d+", sh["img"]):
                if sh["img"] not in k_shot_order:
                    k_shot_order.append(sh["img"])
    k_shot_order = k_shot_order or [f"k{i:02d}" for i in range(1, 11)]

    tier = "A" if sb else ("B" if (sv2["narrative"] and config) else "C")
    role_feats = bool(roles["passports"])

    brief = []
    if tier == "A":
        # 权威：S1..S10 关键帧构图（k{i:02d} ↔ S{i}）
        inv = {f"S{i}": f"k{i:02d}" for i in range(1, 11)}
        for sid in sorted(sb, key=lambda x: int(x[1:])):
            kname = inv.get(sid)
            if not kname:
                continue
            brief.append({
                "s": sid, "img": kname,
                "path": f"story/{slug}/keyframes/{kname}.png",
                "board": sb[sid],
                "scene": sc.get(sid, ""),
                "lines": shot_lines.get(kname, []),
                "checks": auto_checks(sb[sid], role_feats),
            })
    else:
        # B/C：从 03_script_v2 叙述 beat 推导 10 个画面描述
        beats = split_into_10(sv2["narrative"])
        for kname in k_shot_order:
            if kname not in beats:
                continue
            desc = beats[kname]
            brief.append({
                "s": f"beat{kname[1:]}", "img": kname,
                "path": f"story/{slug}/keyframes/{kname}.png",
                "board": desc,
                "scene": "",
                "lines": shot_lines.get(kname, []),
                "checks": auto_checks(desc, role_feats),
            })
        brief.sort(key=lambda b: int(b["img"][1:]))

    if as_json:
        print(json.dumps({
            "slug": slug, "tier": tier,
            "has_storyboard": bool(sb), "has_scenes": bool(sc),
            "has_roles": role_feats, "has_config": bool(config),
            "global_anchor": roles["global_anchor"],
            "passports": roles["passports"],
            "acts": sv2["acts"],
            "quote": sv2["quote"], "endcard": sv2["endcard"],
            "items": brief,
        }, ensure_ascii=False, indent=1))
        return

    print(f"# 故事描述 vs 关键帧 审片简报 — {slug}（{len(brief)} 张 k 帧，输入分级 {tier}）")
    print(f"  覆盖：06_storyboard={'有' if sb else '无'}  05_scenes={'有' if sc else '无'}  "
          f"04_roles={'有' if role_feats else '无'}  v2_config={'有' if config else '无'}")
    if roles["global_anchor"]:
        print(f"\n全局风格锚：{roles['global_anchor']}")
    for pp in roles["passports"]:
        print(f"\n护照·{pp['name']}：{'；'.join(pp['features'])[:120]}")
        if pp["lock"]:
            print(f"   锁定句：{pp['lock']}")
    if sv2["quote"]:
        print(f"\n原文：{sv2['quote']}")
    if sv2["endcard"]:
        print(f"结尾卡：{sv2['endcard']}")
    print()
    for b in brief:
        print(f"## {b['img']}  ↔ {b['s']}")
        print(f"  画面描述：{b['board']}")
        if b["scene"]:
            print(f"  场景/光/气氛：{b['scene']}")
        if b["lines"]:
            for t in b["lines"]:
                print(f"    台词：{t}")
        for c in b["checks"]:
            print(f"    ⚠ {c}")
        print()
    print("（i 插入镜头无独立 S/beat，挂到最近的前一个 k；审片时按同上基准顺查）")


if __name__ == "__main__":
    main()
