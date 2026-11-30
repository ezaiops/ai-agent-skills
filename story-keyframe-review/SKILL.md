---
name: story-keyframe-review
description: 对 agnes-media 管线已生成的关键帧做"故事描述 vs 图像"审片——逐张打开生成的 PNG，与该图对应的故事画面描述（06_storyboard.md 关键帧构图 + 05_scenes.md 场景/光/气氛 + 03_script_v2.md 分幕叙述与台词 + 04_roles.md 角色护照）比对，揪出图像与故事描述不符的情况（画面主体偏离分镜、场景/光线/气氛错、角色跨图漂移、计数错、活体/蜕壳混淆、画面出字、特写被背景吃掉），输出带逐字证据的 markdown 报告 + 补拍脚本。当用户要求"审故事和图对不对得上""图跟分镜符不符合""story-keyframe-review""哪几张图跟剧本画面不搭"，或 gen_v2.sh 跑完、进渲染前需要"故事画面层"质量闸门时调用。只审不改：只 flag + 给补拍提示词，不覆盖已生成的图。
---

# 故事描述 vs 关键帧 审片

定位：**只审，不改图**。基准是**故事画面描述**（中文剧本层），不是英文生图提示词。

为什么要单独一个：`keyframe-review` 审的是"图 vs 英文提示词"（gen_v2.sh），本 skill 审的是"图 vs 故事描述"（06_storyboard / 05_scenes / 03_script_v2 / 04_roles）。两者可能不一致——提示词写跑偏了，图跟提示词对得上但跟故事画面描述对不上。这是渲染前最后一道"故事画面层"闸门。

与 `keyframe-review` 的分工：
- `keyframe-review` = 图 vs 提示词（生图层吻合）
- `story-keyframe-review` = 图 vs 故事描述（故事层吻合，本 skill）
- 两个都过才放行；只过提示词层不算数。

---

## 一、运行时机（Gate）

- **必跑**：`gen_v2.sh` 跑完、`story/<slug>/keyframes/` 17 张齐、**尚未**进 build/渲染之前。
- **重跑**：任何关键帧被 `redo_<slug>.sh` 补拍后，对该 slug 重跑一遍。
- 全片交付前，本报告所有 🔴 项清零才允许进渲染。

## 二、输入（三级自动探测）

脚本 `brief_story.py` 自动探测输入分级，缺什么降级用什么，**绝不因缺文件而报错退出**：

| 分级 | 条件 | 画面描述来源 |
|---|---|---|
| **A（权威）** | 有 `06_storyboard.md` | S1..S10 关键帧构图（k{i:02d}↔S{i}）+ `05_scenes.md` 场景/光/气氛 + `04_roles.md` 护照 |
| **B（半降级）** | 无 06，有 `03_script_v2.md` ± `v2_config.json` | 从 03_script_v2 分幕叙述的"非台词 bullet + 旁白/原文行"按 shot 顺序切 10 个画面 beat → beat_i↔k{i:02d}；承载台词从 v2_config 抽（若有） |
| **C（最简）** | 只有 `03_script_v2.md`（连 v2_config 都没有） | 同 B，但 beat 全来自 03_script_v2 的叙述 bullet；承载台词列省略 |

各文件用途：

| 输入 | 用途 |
|---|---|
| `06_storyboard.md` | **权威画面描述**：S1..S10 关键帧构图（直接 k01..k10） |
| `05_scenes.md` | 场景/时刻/光/气氛（合并进每张 k 的描述） |
| `03_script_v2.md` | 分幕叙述 + 台词（B/C 的画面 beat 来源 + 语义冲突核对） |
| `04_roles.md` | 角色护照（锁定句 + 特征 + 全局风格锚，一致性基准） |
| `v2_config.json` | shot→lineIds→台词映射（承载台词；B 级有则抽） |
| `keyframes/{k01..k10,i1..i7}.png` | 被审的 17 张生成图 |

映射规则：
- **A 级**：k 文件名序号 = S 行序号（k01↔S1 … k10↔S10，与 shot 顺序无关）。
- **B/C 级**：叙述 beat 按 shot 里 k 文件的出现序对齐 k01..k10；不足 10 个 beat 的尾部 k 标注"（顺挂 k{last}）"，审片时与前一个 k 同一基准。
- `i` 插入镜头无独立 S/beat，审片时顺挂到最近的前一个 k，用同一基准。

只给了部分文件？照审，简报头部标注"覆盖：06=有/无 05=有/无 04=有/无 v2_config=有/无"，不因此放宽已覆盖部分。

---

## 三、方法：先出"逐图故事简报"，再逐张视觉比对

### Step 1｜出简报（脚本）

```bash
python3 /home/june/.agents/skills/story-keyframe-review/scripts/brief_story.py <slug>
python3 /home/june/.agents/skills/story-keyframe-review/scripts/brief_story.py <slug> --json   # 给模型读
```

简报对每张 k 帧给出：
- **分镜构图**（06_storyboard 该 S 行的画面描述，逐字）
- **场景/光/气氛**（05_scenes 该 S 行：场景/时刻/光/气氛/备注）
- **承载台词**（该图 shot 上骑的剧本句子，逐字）
- **角色护照**（04_roles 锁定句 + 特征，跨图一致性基准）
- **自动 ⚠ 检查项**：按描述关键词自动标注——
  - 计数核对：`两青蛇/九尾/四蹄…` → 必须逐个数
  - 禁文核对：含"无字/无文/干净" → 画面不得出现任何字/符号
  - 特写核对：含"特写/极近" → 主体应占满画面
  - 材质/活体核对：含"蛇蜕/骨/壳/残页" → 确认画的是描述里那个物
  - 器官位置：含"角/尾/首" → 必须长在指定位置且分离
  - 角色一致性：对照护照锁定句

### Step 2｜逐张视觉比对（模型）

对简报里每张图，**打开 PNG**（`read` 工具读图），与"分镜构图 + 场景/光/气氛 + 承载台词 + 自动 ⚠ 项"逐条比对，判断：
- 画面里的**主体**是否就是分镜构图描述的那个（不是别的动物/人/物）
- **场景/时刻/光**是否吻合（分镜说"夜/月/孤"，图却画成白天）
- **气氛**是否吻合（分镜说"苍茫/静/安"，图却喧闹）
- **计数**是否对（两青蛇=2 条、九尾=9 条、四蹄=4 蹄，逐个数）
- 画面是否**混入文字/符号/水印/雕刻纹**（即使描述写"无字"）
- **角色一致性**：同一角色跨图（发型/服装/道具/体态）是否漂移（对照 04_roles 护照）
- 特写图**主体是否占满画面**
- 与**承载台词**在语义上是否冲突（台词静态，图却剧烈动作）
- **i 插入镜头**：顺挂最近的前一个 k，用同一 S 行基准顺查

### Step 3｜定级 + 出补拍脚本

每张图给一个结论：**✅ 通过 / 🟠 瑕疵（可接受或需补） / 🔴 不符（必须补拍）**。所有 🔴 项汇总成 `story/<slug>/redo_story_<slug>.sh`，沿用现网 `gen_image.py` 的调用方式，**只重拍不合格那几张**（补拍提示词 = 原 STORY 前缀 + 正向强化故事画面描述 + 负向排除翻车点）。

---

## 四、检查维度（按故事层高发度排序）

### 1. 主体偏离分镜 🔴（最高发）
- 分镜构图说 A，模型画成 B（如分镜"部落边人远望"，图却画成"神正面站立"）。
- 证据：逐字引分镜构图 + 描述实际看到的主体。

### 2. 场景/光线/气氛错 🔴
- 分镜说"夜/月/孤"或"晨/金/守"，图却画成相反的时段/光/气氛。
- 证据：引 05_scenes 该 S 行的场景/光/气氛 + 实际。

### 3. 计数错 🔴
- 两青蛇/九尾/四蹄等数量与 04_roles 护照/分镜不符。
- 证据：写清"描述要 N，数到 M"。

### 4. 画面出字 / 出符号 🔴
- 画面出现文字、字母、纹样、水印、雕刻符号，即使描述声明"无字/干净"。
- 证据：指出文字出现的位置与内容。

### 5. 器官/结构错位 🔴
- 角、尾、首、蹄等关键结构长错位置或与相邻结构粘连。
- 证据：引描述指定位置 vs 实际。

### 6. 角色一致性漂移 🟠
- 同一角色跨图发型/服装/道具/年龄/体态不一致（对照 04_roles 护照 + 本集其它图）。
- 证据：两图对比 + 护照字段/锁定句。

### 7. 特写被背景吃掉 🟠
- `特写/极近` 图主体占比过小，背景喧宾夺主。

### 8. 与承载台词冲突 🟠
- 画面内容与骑在该图上的剧本句子语义打架（台词静态、画面剧烈动作等）。

### 9. 与分幕叙述/改编锚点冲突 🟡
- 与 03_script_v2 分幕叙述或 02_adaptation.md 的"原著锚点→改编落点"表冲突（先标 🟡 待用户确认）。

---

## 五、输出格式（一份 markdown 报告 + 一个补拍脚本）

```
## 故事描述 vs 关键帧 审片报告 — <slug>
结论：✅ 全过 / 🟠 N 张瑕疵（建议补） / 🔴 M 张不符（必须补）
覆盖：17/17 张；未覆盖 [列表]（若缺图）

### 🔴 必须补拍
| # | 图 | 分镜/场景(逐字) | 实际看到的 | 问题 | 补拍提示词 |
### 🟠 建议补
| # | 图 | 证据 | 实际 | 问题 | 建议 |
### 🟡 待确认（可能是设计）
| # | 图 | 疑问 | 需要确认什么 |
```

- 每条证据**逐字引分镜构图/场景/台词/护照原文**，禁止凭印象复述；无证据的怀疑降一级或入 🟡。
- 补拍提示词 = 原 STYLE 前缀 + **正向强化**故事画面描述 + **负向排除**翻车点。
- 报告里附：`已生成 redo_story_<slug>.sh，运行 bash story/<slug>/redo_story_<slug>.sh 即可只补不合格图。`
- 不评判审美/光影/构图好坏，只查"图与故事描述是否吻合"。

### 补拍脚本模板（`redo_story_<slug>.sh`）

```bash
#!/usr/bin/env bash
# <slug> 故事层审片补拍：k03 主体偏离分镜 / i4 光线错 / i6 出字
set -u
GEN="/home/june/.agents/skills/agnes-media/scripts/gen_image.py"
STYLE="…（沿用本集 04_roles 全局风格锚前缀）…"
D=/home/june/workspace/videospace/story/<slug>/keyframes
gen() { echo ">>>> redo $1"; python3 "$GEN" --prompt "$2" --ratio 16:9 --size 1K --out "$D/$1.png"; }
gen k03 '<强化提示词，正向写故事画面 + 负向排翻车点>'
gen i4 '<强化提示词>'
echo "[redo_story] done $(date '+%F %T')"
```

> 补拍后对该 slug 重跑本 skill，确认 🔴 清零再放行。

---

## 六、纪律

1. **只审，不改图**：不直接覆盖已生成 PNG；只出报告 + 补拍脚本，补拍由用户/管线执行。
2. **证据逐字**：每条结论可回指到分镜/场景/台词/护照原文 + 图中实际所见；无证据降级或入 🟡。
3. **区分"翻车"与"可能是设计"**：🟡 项先列出来让用户裁决，不算 bug。
4. **计数必逐个数**：两青蛇/九尾/四蹄类不许目测，写清"要 N 数到 M"。
5. **不评判文笔/光影/构图**，只查"图与故事描述是否吻合"。

## 七、快速自查（跑审片前先过一遍，减少模型判断负担）

```bash
# 看每个 slug 的输入分级 + 10 张 k 帧是否齐
python3 /home/june/.agents/skills/story-keyframe-review/scripts/brief_story.py <slug> --json | \
  python3 -c "import json,sys; d=json.load(sys.stdin); print('tier', d['tier'], 'items', len(d['items']),
      'missing_k', [x['img'] for x in d['items'] if not __import__('os').path.exists(__import__('os').path.join('/home/june/workspace/videospace', x['path']))])"

# 批量看 17 个 slug 的分级
for s in bashe chenghuang fenghuang fuzhu gudiao jimeng jumang kaiming leishen lushu mafu qiangliang rushou shebishi xiwangmu yuqiang zheng; do
  python3 /home/june/.agents/skills/story-keyframe-review/scripts/brief_story.py $s --json | \
    python3 -c "import json,sys; d=json.load(sys.stdin); print('$s', 'tier', d['tier'])"
done
```

## 八、与流水线的衔接

- 由 `agnes-media` 在 `gen_v2.sh` 出图后、build/渲染前调用；报告 🔴 清零才放行。
- 与 `keyframe-review`（提示词层）配合：**先过提示词层，再过故事层**，两层都清零才进渲染。
- 本 skill 只读 `story/<slug>/{03_script_v2.md, 04_roles.md, 05_scenes.md, 06_storyboard.md, v2_config.json, keyframes/*.png}`，唯一写盘是 `redo_story_<slug>.sh`（补拍脚本）与报告文本。
