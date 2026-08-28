#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
短视频矩阵生产管线：1 素材 -> 9 变体
（画面重排 + 章节间承转卡[图文+短金句TTS]，不含 BGM——BGM 由剪映后期选择）

用法:
  python pipeline.py transcribe <video>   # P1 语音转文字(faster-whisper, 带时间戳)
  python pipeline.py chapters  <video>    # P2 章节切分(PySceneDetect) -> chapters.json
  python pipeline.py merge     <video>    # P3 语音文字按章节归并 -> 每章 summary
  python pipeline.py annotate  <video>    # P4 打印人工待填清单(visual_desc/extra/opinion/global_notes)
  python pipeline.py generate  <video>    # P5 deepseek 生成 9 组{顺序,承转,封面,话题,免责} -> variants.json
  python pipeline.py render    <video>    # P6a 渲染承转卡图(PIL 文字排版, 不用视觉模型)
  python pipeline.py compose   <video>    # P6b 金句TTS(edge-tts) + 合成 9 成片 + 发布包(含免责图)

数据均输出到 out/<素材名>/ ，人工编辑 chapters.json / variants.json 后重跑即可。
"""
import asyncio
import json
import os
import random
import subprocess
import sys
import textwrap
from pathlib import Path

FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"
FONT = "C:/Windows/Fonts/msyh.ttc"      # 微软雅黑(Windows)
VOICE = "zh-CN-XiaoxiaoNeural"          # edge-tts 中文女声
CARD_SEC = 2.0                          # 承转卡最短时长(秒) —— 2026-08-17 压缩：2.8→2.0（用户反馈转场耗时）
OV_SEC = 2.0                            # 片头概述页时长(秒) —— 2026-08-17 压缩：2.5→2.0，概述文字同步减 2/5
DESYNC_MARGIN = 0.18                    # desync 差异化裁切安全边距：plan 最坏单边裁 17%（v9 zoom=0.83 全偏边），统一留 18%
SSAA = 3                                # 标注/字幕文字超采样倍数：成片保持源分辨率，文字以 3× 高分辨率渲染后用
                                        # LANCZOS 抗锯齿缩回叠加，消除低分辨率下的锯齿与清晰度损失。
N_VARIANTS = 9
DEEPSEEK_BASE = "https://api.deepseek.com"
DEEPSEEK_MODEL = "deepseek-chat"
OUT_ROOT = Path(__file__).resolve().parent / "out"
ASSETS = Path(__file__).resolve().parent / "assets"   # 流水线级共享素材（默认封面背景图等）
# whisper 模型下载目录（D 盘，环境变量 WHISPER_MODEL_DIR 可覆盖）
WHISPER_ROOT = Path(os.environ.get("WHISPER_MODEL_DIR", r"D:\Workspace\operation\ZGM\models"))


def run(*a):
    r = subprocess.run(a, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print(r.stderr[-2000:])
        sys.exit(r.returncode)
    return r


MEDIA_SUFFIXES = {".mp4", ".mp3", ".mkv", ".mov", ".avi", ".m4a", ".wav", ".flac", ".webm"}


def workdir(video):
    # 素材名=视频文件名去媒体扩展名；素材名本身可含点(如 qd.geng、0816.1)，不得误剥
    p = Path(video)
    name = p.stem if p.suffix.lower() in MEDIA_SUFFIXES else str(p)
    d = OUT_ROOT / name
    d.mkdir(parents=True, exist_ok=True)
    return d


def load_json(p):
    return json.loads(p.read_text(encoding="utf-8"))


def save_json(p, data):
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def probe_dur(p):
    r = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=noprint_wrappers=1:nokey=1", str(p)],
                       capture_output=True, text=True)
    return float(r.stdout.strip())


def probe_size(video):
    r = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v:0",
                        "-show_entries", "stream=width,height",
                        "-of", "csv=p=0:s=x", str(video)],
                       capture_output=True, text=True)
    w, h = r.stdout.strip().split("x")
    return int(w), int(h)


# ---------------- P1 语音转文字 ----------------
def cmd_transcribe(video):
    from faster_whisper import WhisperModel
    from opencc import OpenCC
    cc = OpenCC("t2s")   # 繁转简：whisper 对中文常输出繁体
    WHISPER_ROOT.mkdir(parents=True, exist_ok=True)
    d = workdir(video)
    print(f"[transcribe] 加载 whisper medium（模型下载到 {WHISPER_ROOT}，首次约 1.5GB）…")
    model = WhisperModel("medium", device="cpu", compute_type="int8",
                         download_root=str(WHISPER_ROOT))
    segments, _ = model.transcribe(video, language="zh", vad_filter=True)
    segs = [{"start": round(s.start, 3), "end": round(s.end, 3),
             "text": cc.convert(s.text.strip())}
            for s in segments if s.text.strip()]
    save_json(d / "transcript.json", {"video": video, "language": "zh", "segments": segs})
    print(f"[transcribe] {len(segs)} 段语音 -> out/{Path(video).stem}/transcript.json")


# ---------------- P2 章节切分（场景优先，过粗时降级语音段切分） ----------------
def parse_scene_csv(d):
    csvs = list(d.glob("*-Scenes.csv"))
    if not csvs:
        return None
    lines = [ln.strip() for ln in csvs[0].read_text(encoding="utf-8-sig").splitlines() if ln.strip()]
    hi = next(i for i, ln in enumerate(lines) if ln.startswith("Scene Number"))
    header = [h.strip() for h in lines[hi].split(",")]
    rows = [dict(zip(header, [c.strip() for c in ln.split(",")])) for ln in lines[hi + 1:]]
    return [{
        "id": int(r["Scene Number"]),
        "start_tc": r["Start Timecode"], "end_tc": r["End Timecode"],
        "start_sec": float(r["Start Time (seconds)"]),
        "end_sec": float(r["End Time (seconds)"]),
        "duration_sec": float(r["Length (seconds)"]),
        "summary": "", "visual_desc": "", "extra": "", "opinion": "",
        "label": "", "tags": [], "keep": True,
    } for r in rows]


def fmt_tc(sec):
    h = int(sec // 3600); m = int(sec % 3600 // 60); s = sec % 60
    return f"{h:02d}:{m:02d}:{s:06.3f}"


def voice_chapters(d, video):
    """按 whisper 语音段切分：每段语音一章，章界取相邻两段中点（画面单一视频适用）。"""
    tr = load_json(d / "transcript.json")
    segs = tr["segments"]
    if not segs:
        sys.exit("[chapters] transcript 为空，无法语音切分")
    total = probe_dur(video)
    chapters = []
    for i, s in enumerate(segs, 1):
        start = 0.0 if i == 1 else s["start"]   # 第一章含片头(0s 起)
        end = s["end"]
        if i < len(segs):
            end = (s["end"] + segs[i]["start"]) / 2
        end = min(end, total)
        chapters.append({
            "id": i,
            "start_tc": fmt_tc(start), "end_tc": fmt_tc(end),
            "start_sec": round(start, 3), "end_sec": round(end, 3),
            "duration_sec": round(end - start, 3),
            "summary": s["text"],
            "visual_desc": "", "extra": "", "opinion": "",
            "label": "", "tags": [], "keep": True,
        })
    return chapters


def cmd_chapters(video):
    d = workdir(video)
    run("python", "-m", "scenedetect", "-i", video, "detect-adaptive",
        "list-scenes", "-o", str(d))
    chapters = parse_scene_csv(d)
    if chapters is None:
        sys.exit("[chapters] 未找到 Scenes.csv，切分失败")
    if len(chapters) < 3:
        if (d / "transcript.json").exists():
            print("[chapters] 场景切分过粗(<3章)，降级为语音段切分")
            chapters = voice_chapters(d, video)
        else:
            print(f"[chapters] 场景切分过粗(仅{len(chapters)}章)，建议先 transcribe 再重跑以获得语音级切分")
    save_json(d / "chapters.json",
              {"video": video, "global_notes": "", "chapters": chapters})
    print(f"[chapters] {len(chapters)} 章 -> out/{Path(video).stem}/chapters.json")


# ---------------- P3 语音文字归并到章节 ----------------
def cmd_merge(video):
    d = workdir(video)
    tr = load_json(d / "transcript.json")
    data = load_json(d / "chapters.json")
    for ch in data["chapters"]:
        words = [s["text"] for s in tr["segments"]
                 if s["start"] < ch["end_sec"] - 0.05 and s["end"] > ch["start_sec"] + 0.05]
        ch["summary"] = "".join(words)
    save_json(d / "chapters.json", data)
    for ch in data["chapters"]:
        s = ch["summary"]
        print(f"  #{ch['id']} {ch['start_tc']}->{ch['end_tc']}: {s[:50]}" if s else f"  #{ch['id']}: (无语音)")


# ---------------- P4 人工标注清单 ----------------
def cmd_annotate(video):
    d = workdir(video)
    data = load_json(d / "chapters.json")
    print(f"=== 人工标注清单（编辑 out/{Path(video).stem}/chapters.json）===")
    print(f"global_notes(章节外的背景信息): {data.get('global_notes') or '(待填)'}")
    for ch in data["chapters"]:
        print(f"\n#{ch['id']} {ch['start_tc']}->{ch['end_tc']} ({ch['duration_sec']:.1f}s) keep={ch.get('keep', True)}")
        print(f"  summary(语音): {ch['summary'][:70] or '(无)'}")
        print(f"  待填 visual_desc(画面描述): {ch['visual_desc'] or '(待填)'}")
        print(f"  待填 extra(背景信息): {ch['extra'] or '(待填)'}")
        print(f"  待填 opinion(观点): {ch['opinion'] or '(待填)'}")


# ---------------- 语义块合并（画面标注 -> 块，重排单位） ----------------
def cmd_blocks(video, gap=2.5):
    """把重要画面标注按时间近邻合并成语义块（重排单位）。
    相邻重要标注间隔 < gap 秒 → 同一块；否则新块。人工微调 blocks.json 确认边界。"""
    d = workdir(video)
    notes = load_json(d / "notes.json")
    imp = sorted([(i, n) for i, n in enumerate(notes) if n.get("important", True)],
                 key=lambda x: x[1]["start"])
    blocks, cur = [], None
    for i, n in imp:
        if cur is None or n["start"] - cur["end"] > gap:
            cur = {"id": len(blocks) + 1, "start": n["start"], "end": n["end"],
                   "title": n["text"][:14], "texts": [n["text"]], "note_ids": [i]}
            blocks.append(cur)
        else:
            cur["end"] = max(cur["end"], n["end"])
            cur["texts"].append(n["text"])
            cur["note_ids"].append(i)
    for b in blocks:
        b["duration_sec"] = round(b["end"] - b["start"], 3)
        b["text"] = "；".join(b["texts"])
        b["keep"] = True   # 人工改 false=删除该块（不被任何变体选中）
        b.pop("texts")
    save_json(d / "blocks.json", {"video": video, "gap_sec": gap, "blocks": blocks})
    print(f"[blocks] {len(blocks)} 个语义块 -> out/{Path(video).stem}/blocks.json"
          f"（人工确认边界：编辑该文件后重跑 generate/compose）")
    for b in blocks:
        print(f"  块{b['id']} [{b['start']:7.2f}-{b['end']:7.2f}s {b['duration_sec']:5.1f}s] {b['title']}")


# ---------------- 9 组不同的重排顺序（块级局部调序） ----------------
def gen_orders(ids):
    """块级局部调序（playbook 四）：钩子前置 + 其余保持原相对顺序 + 少量相邻交换。
    块数少时顺序空间不足 9 种，允许循环复用（差异化主要靠承转/封面/话题文案）。"""
    rnd = random.Random(20260812)
    hooks = ids[1:] or ids          # 张力块候选 = 非首个块
    max_swaps = 1 if len(ids) >= 4 else 2   # 块少时允许更多交换扩大空间
    pool, seen = [], set()
    for i in range(max(200, len(ids) * 60)):
        hook = hooks[i % len(hooks)]
        rest = [x for x in ids if x != hook]
        o = [hook] + rest[:]
        for _ in range(max_swaps):
            if len(rest) >= 2 and rnd.random() < 0.6:
                k = rnd.randint(0, len(rest) - 2)
                o[k + 1], o[k + 2] = o[k + 2], o[k + 1]
        t = tuple(o)
        if t not in seen:
            seen.add(t)
            pool.append(o)
    if not pool:
        pool = [ids]
    return [list(pool[i % len(pool)]) for i in range(N_VARIANTS)]


def break_positions(order, ids):
    """需要承转卡的位置 k（第 k 块之后）：仅当新顺序相邻两块在原顺序中不连续
    （真正被打乱处）才插卡；原序连续的衔接保持原滋原味不插卡。"""
    pos = {bid: i for i, bid in enumerate(ids)}
    return [k for k in range(len(order) - 1) if pos[order[k + 1]] != pos[order[k]] + 1]


def transition_cap(total_sec):
    """承转卡数量上限（playbook 二：按时长区间）。"""
    if total_sec < 30:
        return 1
    if total_sec < 90:
        return 2
    if total_sec < 180:
        return 3
    return 5


# ---------------- P5 承转/封面/话题/免责 生成(deepseek) ----------------
def get_deepseek_key():
    """优先读环境变量，其次读同目录 deepseek.key 文件。"""
    k = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if k:
        return k
    kf = Path(__file__).resolve().parent / "deepseek.key"
    if kf.exists():
        return kf.read_text(encoding="utf-8").strip()
    return ""


def llm_json(prompt):
    from openai import OpenAI
    key = get_deepseek_key()
    if not key:
        sys.exit("[generate] 缺少 DEEPSEEK_API_KEY（环境变量或 deepseek.key 文件）")
    client = OpenAI(api_key=key, base_url=DEEPSEEK_BASE)
    r = client.chat.completions.create(
        model=DEEPSEEK_MODEL,
        messages=[{"role": "system",
                   "content": "你是资深的短视频内容策划与文案专家，输出严格 JSON。"},
                  {"role": "user", "content": prompt}],
        temperature=0.9, response_format={"type": "json_object"})
    return json.loads(r.choices[0].message.content)


def cmd_generate(video):
    d = workdir(video)
    bd = load_json(d / "blocks.json")
    blocks = [b for b in bd["blocks"] if b.get("keep", True)]   # 未被选择/人工 keep=false 的块直接删除
    ids = [b["id"] for b in blocks]
    by_id = {b["id"]: b for b in blocks}
    total = probe_dur(video)   # 用视频实际时长定承转上限（playbook 二），非块时长和
    orders = gen_orders(ids)
    variants = []
    used_titles = []   # 2026-08-17：9 个变体标题互不重复（用户反馈标题易重复）
    for v, order in enumerate(orders, 1):
        breaks = break_positions(order, ids)[:transition_cap(total)]
        seq = [{"id": bid, "title": by_id[bid]["title"], "text": by_id[bid]["text"]}
               for bid in order]
        # 2026-08-17：每手机号一种文案风格（用户：不同视频用不同的）
        style = ["正向惊叹风：基调惊叹+感恩（力度不可思议、感恩国家），标题抓眼球有力",
                 "悬念疑问风：基调悬念+疑问（谁还的？神秘操作），标题设问勾起好奇",
                 "写实记录风：基调平实客观，如实记录还款明细，标题陈述式不渲染"][(v - 1) // 3]
        used = "、".join(used_titles) if used_titles else "（无）"
        prompt = f"""对一个真实录屏短视频做结构化改编。视频共 {len(seq)} 个语义块，重排后顺序如下。
【文案风格】{style}（9 个变体分别用 3 种风格轮换，本变体严格按此风格写）。
请为**需要承转的块衔接处**（下方 breaks 中的位置 k：第 k 块之后）写承转卡金句：
对前块内容的一句点评 + 引出后块的钩子，含明确个人观点，口语化，**每条<=20字**（短而有力）。
未列出的衔接处保持原样，不写承转。
另为整片写：封面标题(<=18字，抓眼球)、封面副标题(<=25字)、3-5个话题标签、一句免责声明
（金融类素材须提示：不构成借贷/投资建议）。
**标题去重硬性要求**：9 个变体的封面标题必须两两不同。目前已用标题：{used}。
本变体标题必须与上面所有已用标题不同（换个说法/换个爆点角度均可）。
输出JSON: {{"transitions":[{{"position":0,"text":"..."}},...],
"cover":{{"title":"...","subtitle":"..."}},"topics":["#..."],"disclaimer":"..."}}
breaks位置: {breaks}
块内容(JSON): {json.dumps(seq, ensure_ascii=False)}"""
        vd = llm_json(prompt)
        vd["variant"] = v
        vd["block_order"] = order
        vd["breaks"] = breaks
        used_titles.append(vd["cover"]["title"])
        variants.append(vd)
        print(f"  [generate] 变体#{v} 块序: {' -> '.join(map(str, order))}  承转@{breaks}  标题: {vd['cover']['title']}")
    save_json(d / "variants.json", variants)
    print("[generate] 9 组已写入 variants.json；人工抽查承转 = 编辑该文件后重跑 render/compose")


# ---------------- P6a 承转卡渲染(PIL 纯渲染, 不用视觉模型) ----------------
def render_card(text, out_png, size=(736, 1280), solid=None):
    from PIL import Image, ImageDraw, ImageFont
    w, h = size
    img = Image.new("RGB", size)
    dr = ImageDraw.Draw(img)
    if solid:  # 免责等纯色卡
        dr.rectangle([0, 0, w, h], fill=solid)
    else:      # 纵向渐变底
        top, bot = (16, 24, 42), (12, 14, 26)
        for y in range(h):
            t = y / h
            dr.line([(0, y), (w, y)], fill=tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3)))
    # 文字约束到中心安全区（desync 最坏单边裁 17%，统一留 18%）：首行大字、其余小字，像素宽度换行；
    # 字号按卡片宽 / 736 缩放（736×1280 为设计基准），成片放大时文字像素同步翻倍更清晰。
    sx, sy = int(w * DESYNC_MARGIN), int(h * DESYNC_MARGIN)
    safe_w, safe_h = w - 2 * sx, h - 2 * sy
    fscale = w / 736.0
    f_big = ImageFont.truetype(FONT, max(12, int(round(56 * fscale))))
    f_small = ImageFont.truetype(FONT, max(12, int(round(34 * fscale))))
    lines = []
    paras = (text or "").strip().split("\n")
    if paras:
        lines.extend(wrap_lines(paras[0], f_big, safe_w))
        for para in paras[1:]:
            lines.extend(wrap_lines(para, f_small, safe_w))
    lh = max(40, int(round(78 * fscale)))
    if lines and len(lines) * lh > safe_h:
        lh = max(40, safe_h // len(lines))
    total_h = len(lines) * lh
    y = (h - total_h) // 2
    for i, ln in enumerate(lines):
        f = f_big if i == 0 else f_small
        box = dr.textbbox((0, 0), ln, font=f)
        dr.text(((w - (box[2] - box[0])) // 2, y), ln, font=f, fill=(240, 242, 248))
        y += lh
    img.save(out_png)


def cmd_render(video):
    d = workdir(video)
    variants = load_json(d / "variants.json")
    assets = d / "assets"
    assets.mkdir(exist_ok=True)
    for vd in variants:
        v = vd["variant"]
        for tr in vd["transitions"]:
            k = tr.get("position", 0)
            p = assets / f"v{v}_card{k}.png"
            render_card(tr["text"], p)
            print(f"  [render] 变体#{v} 承转卡@{k} -> {p.name}")


# ---------------- 金句 TTS(edge-tts) ----------------
async def tts_save(text, out_mp3):
    import edge_tts
    c = edge_tts.Communicate(text, VOICE)
    await c.save(str(out_mp3))


# ---------------- 画面标注叠加（块级文字条） ----------------
def overlay_bar(seg_in, seg_out, text, vw, vh):
    """在视频段底部叠加半透明文字条（PIL 生成 PNG + ffmpeg overlay），突出关键画面信息。"""
    from PIL import Image, ImageDraw, ImageFont
    text = (text or "").strip()
    if not text:
        seg_in.replace(seg_out)
        return
    font = ImageFont.truetype(FONT, 30)
    lines = textwrap.wrap(text, width=max(6, vw // 30))[:4]
    bh = 14 + len(lines) * 38
    bar = Image.new("RGBA", (vw, bh), (0, 0, 0, 150))
    dr = ImageDraw.Draw(bar)
    y = 8
    for ln in lines:
        dr.text((14, y), ln, font=font, fill=(255, 255, 255, 255))
        y += 38
    bar_png = seg_in.with_name(seg_in.stem + ".bar.png")
    bar.save(bar_png)
    run(FFMPEG, "-y", "-loglevel", "error",
        "-i", str(seg_in), "-i", str(bar_png),
        "-filter_complex", f"[0:v][1:v]overlay=0:{vh - bh - 6}[v]",
        "-map", "[v]", "-map", "0:a",
        "-c:v", "libx264", "-preset", "veryfast", "-c:a", "copy", str(seg_out))
    bar_png.unlink()


def make_card_video(png, out, dur, vw, vh):
    """静态卡图 -> 视频段（固定时长、静音轨、等比缩放+黑边填充到视频分辨率）。
    -pix_fmt yuv420p：PNG 源默认会编成 yuv444p，多数播放器/平台不支持。"""
    run(FFMPEG, "-y", "-loglevel", "error",
        "-loop", "1", "-i", str(png),
        "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
        "-vf", f"scale={vw}:{vh}:force_original_aspect_ratio=decrease,"
               f"pad={vw}:{vh}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1",
        "-t", f"{dur:.2f}", "-c:v", "libx264", "-preset", "veryfast",
        "-pix_fmt", "yuv420p", "-r", "30",
        "-c:a", "aac", "-ar", "44100", "-shortest", str(out))


# ---------------- 人工突出标注叠加（纯文字：无气泡框/圆点） ----------------
FONT_MAP = {
    "微软雅黑": (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhbd.ttc"),
    "宋体": (r"C:\Windows\Fonts\simsun.ttc", None),
    "黑体": (r"C:\Windows\Fonts\simhei.ttf", None),
    "楷体": (r"C:\Windows\Fonts\simkai.ttf", None),
    "仿宋": (r"C:\Windows\Fonts\simfang.ttf", None),
}


def font_file(name, bold=False):
    """按字体名取 Windows 字体文件；未知字体回落微软雅黑。"""
    name = (name or "").strip()
    reg, bd = FONT_MAP.get(name, FONT_MAP.get("微软雅黑"))
    p = bd if (bold and bd) else reg
    return p if os.path.exists(p) else FONT


def hex_to_rgb(h):
    """'#rrggbb' -> (r,g,b,255)；解析失败回落金色。"""
    h = (h or "#ffd166").lstrip("#")
    try:
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) + (255,)
    except ValueError:
        return (255, 209, 102, 255)


def wrap_lines(text, font, max_w):
    """按显式 \n 分段 + 超宽自动换行；空段保留为空行。"""
    out = []
    for para in (text or "").split("\n"):
        lines, cur = [], ""
        for ch in para:
            if font.getlength(cur + ch) <= max_w:
                cur += ch
            else:
                if cur:
                    lines.append(cur)
                cur = ch
        if cur:
            lines.append(cur)
        out.extend(lines or [""])
    return out


def render_mark_png(path, text, color="#ffd166", font="微软雅黑", fontsize=15, max_w=368, vw=368, ssaa=None, box=True):
    """渲染突出标注 PNG（RGBA 透明底）。
    默认样式=黄底黑字标签（box=True，用户指定，便利贴式）：黄色实底圆角矩形 + 黑色文字，任意背景清晰；
    box=False 则渲染纯文字 + 黑色描边（按 color/font 着色）。均不调整原素材背景。
    锚点=文字中心 (W/2, H/2)；目标字号 fontsize px（368 设计基准，再按 vw/368 缩放，vw=成片视频宽）。
    以 ssaa（默认 SSAA=3）倍高分辨率渲染后用 LANCZOS 缩回目标尺寸（超采样抗锯齿）。
    自动换行 ≤ max_w。返回 (W,H), (W//2,H//2)。"""
    from PIL import Image, ImageDraw, ImageFont
    s = max(1, int(ssaa if ssaa else SSAA))
    t_fs = max(10, int(round(float(fontsize or 15))))   # 目标字号 = fontsize 原样（所见即所得：预览字号/显示宽=成片字号/视频宽）
    BLACK = (18, 18, 18, 255)
    YELLOW = (255, 210, 0, 230)          # 黄底（略透明，贴合原画面）
    fill = color if not box else BLACK   # box 黄底黑字用黑字；纯文字用所选 color
    # 布局：字号 t_fs 判定换行；内置边距 pad（box 时容纳黄底，纯文字时容纳描边）
    tft = ImageFont.truetype(font_file(font, bold=True), t_fs)
    lines = wrap_lines((text or "").strip(), tft, max(40, int(max_w)))
    lh = int(round(t_fs * 1.3))
    pad_x, pad_y = int(round(t_fs * 0.35)), int(round(t_fs * 0.30))
    stroke = max(1, int(round(t_fs * 0.12)))          # 纯文字描边宽
    edge = 2 * (pad_x // 2 if box else stroke) + 2
    inner_w = max(int(tft.getlength(ln)) for ln in lines)
    W = inner_w + 2 * pad_x + edge
    H = lh * len(lines) + 2 * pad_y + edge
    # 超采样画布：字号、坐标、尺寸、圆角/描边全部 ×s
    fs = max(10, t_fs * s)
    fnt = ImageFont.truetype(font_file(font, bold=True), fs)
    radius_s = max(4, int(round(t_fs * 0.18 * s)))
    stroke_s = max(1, stroke * s)
    Ws, Hs = W * s, H * s
    dpx = pad_x * s + (0 if box else stroke_s)
    dpy = pad_y * s + (0 if box else stroke_s)
    dlh = lh * s
    img = Image.new("RGBA", (Ws, Hs), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    if box:
        # 纯黄底圆角矩形，无黑色描边（用户要求）
        dr.rounded_rectangle([0, 0, Ws - 1, Hs - 1], radius=radius_s, fill=YELLOW)
    for i, ln in enumerate(lines):
        tw = fnt.getlength(ln)
        if box:
            dr.text(((Ws - tw) // 2, dpy + i * dlh), ln, font=fnt, fill=BLACK)
        else:
            dr.text(((Ws - tw) // 2, dpy + i * dlh), ln, font=fnt, fill=fill,
                    stroke_width=stroke_s, stroke_fill=BLACK)
    img = img.resize((W, H), Image.LANCZOS)
    img.save(path)
    return (W, H), (W // 2, H // 2)


def render_sub_png(path, text, vw, color="#ffd166", font="微软雅黑", fontsize=15):
    """全宽字幕 PNG：整段文字全部显示、居中、半透明深底圆角条（无边框）。
    目标字号 fontsize × vw/368（368 设计基准宽）；以 SSAA 倍高分辨率渲染后 LANCZOS 缩回（超采样抗锯齿）。
    返回 (W, H)。"""
    from PIL import Image, ImageDraw, ImageFont
    s = max(1, int(SSAA))
    margin = max(10, int(round(vw * DESYNC_MARGIN)))   # 字幕文字进 desync 安全区（左右各留 18%）
    W = max(120, vw - margin * 2)
    t_fs = max(10, int(round(float(fontsize or 15))))   # 目标字号 = fontsize 原样（所见即所得）
    # 布局用目标字号在目标分辨率判定
    tft = ImageFont.truetype(font_file(font, bold=True), t_fs)
    rgb = hex_to_rgb(color)
    lines = wrap_lines((text or "").strip(), tft, W - 20)
    lh = int(round(t_fs * 1.4))
    pad_y = max(6, int(round(t_fs * 0.4)))
    H = lh * len(lines) + pad_y * 2 + 4
    # 超采样画布：字号、坐标、尺寸 ×s
    fs = max(10, t_fs * s)
    fnt = ImageFont.truetype(font_file(font, bold=True), fs)
    Ws, Hs = W * s, H * s
    img = Image.new("RGBA", (Ws, Hs), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    dr.rounded_rectangle([0, 0, Ws - 1, Hs - 1], radius=max(6, int(round(t_fs * 0.5 * s))),
                         fill=(8, 10, 16, 205))
    stroke_s = max(1, int(round(t_fs * 0.08)) * s)   # 黑色描边提升文字清晰度（不调整素材背景）
    for i, ln in enumerate(lines):
        tw = fnt.getlength(ln)
        dr.text(((Ws - tw) // 2, pad_y * s + i * lh * s), ln, font=fnt, fill=rgb,
                stroke_width=stroke_s, stroke_fill=(0, 0, 0, 255))
    img = img.resize((W, H), Image.LANCZOS)
    img.save(path)
    return (W, H)


def overlay_highlights(seg_in, seg_out, hls, b_start, vw, vh):
    """把人工突出标注叠加到视频段上。
    hls: [{start,end,x,y,text,color,font,fontsize}]（start/end 为原视频时间轴，b_start 为块起点秒）。
    - 有 x/y：纯文字定位（锚点=文字中心对准坐标，clamp 保证完整入画）
    - 无 x/y：全宽字幕（整段文字全部显示，底部从下往上依次排开不重叠）
    overlay enable 用段内相对时间。无标注时直接改名。"""
    bubbles = [h for h in hls if h.get("text") and h.get("x") is not None and h.get("y") is not None]
    subs = [h for h in hls if h.get("text") and (h.get("x") is None or h.get("y") is None)]
    if not bubbles and not subs:
        seg_in.replace(seg_out)
        return
    from pathlib import Path
    seg_in = Path(seg_in); seg_out = Path(seg_out)
    # 生成 PNG：先气泡（纯文字）后字幕，叠加顺序即输入顺序（字幕在上层）
    pngs = []
    for i, hl in enumerate(bubbles):
        p = seg_in.with_name(f"{seg_in.stem}.mk{i}.png")
        render_mark_png(p, hl.get("text"), hl.get("color"), hl.get("font"),
                        hl.get("fontsize"), max_w=int(vw * (1 - 2 * DESYNC_MARGIN)) - 8, vw=vw,
                        box=0 if hl.get("box") == 0 else 1)   # 默认黄底黑字（box 未设或=1 均黄底；仅显式 ==0 才纯文字）
        pngs.append(p)
    for i, hl in enumerate(sorted(subs, key=lambda h: h.get("start", 0))):
        p = seg_in.with_name(f"{seg_in.stem}.sub{i}.png")
        render_sub_png(p, hl.get("text"), vw, hl.get("color"), hl.get("font"), hl.get("fontsize"))
        pngs.append(p)
    from PIL import Image
    items = []   # (png, x, y, t1, t2)  段内相对时间窗
    for hl, p in zip(bubbles, pngs[:len(bubbles)]):
        t1 = max(0.0, hl["start"] - b_start)
        t2 = max(t1 + 0.2, min(probe_dur(seg_in), hl["end"] - b_start))
        if t2 <= t1:
            continue
        with Image.open(p) as im:
            pw, ph = im.size
        ax, ay = pw // 2, ph // 2   # 锚点=文字中心
        anchor_x = int(round(hl["x"] * vw))
        anchor_y = int(round(hl["y"] * vh))
        # clamp 进 desync 安全区（四周各留 18%），保证差异化裁切后文字完整
        sx, sy = int(vw * DESYNC_MARGIN), int(vh * DESYNC_MARGIN)
        x = int(round(max(sx, min(vw - sx - pw, anchor_x - ax))))
        y = int(round(max(sy, min(vh - sy - ph, anchor_y - ay))))
        items.append((p, x, y, t1, t2))
    # 字幕从安全区下界往上排、水平居中（原来贴画面底部，desync 下裁 17% 会切到）
    floor_y = int(vh * (1 - DESYNC_MARGIN))
    used = 0
    for hl, p in zip(sorted(subs, key=lambda h: h.get("start", 0)), pngs[len(bubbles):]):
        t1 = max(0.0, hl["start"] - b_start)
        t2 = max(t1 + 0.2, min(probe_dur(seg_in), hl["end"] - b_start))
        if t2 <= t1:
            continue
        with Image.open(p) as im:
            pw, ph = im.size
        y = floor_y - used - ph
        used += ph + 6
        items.append((p, (vw - pw) // 2, y, t1, t2))
    if not items:
        seg_in.replace(seg_out)
        for p in pngs:
            p.unlink(missing_ok=True)
        return
    fc = []
    prev = "[0:v]"
    for i, (p, x, y, t1, t2) in enumerate(items):
        tag = f"[hv{i}]"
        fc.append(f"{prev}[{i + 1}:v]overlay=x={x}:y={y}:"
                  f"enable=between(t\\,{t1:.3f}\\,{t2:.3f}){tag}")
        prev = tag
    run(FFMPEG, "-y", "-loglevel", "error",
        "-i", str(seg_in), *(sum((["-i", str(p)] for p, _, _, _, _ in items), [])),
        "-filter_complex", ";".join(fc),
        "-map", f"[hv{len(items) - 1}]", "-map", "0:a",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-pix_fmt", "yuv420p", "-r", "30",
        "-c:a", "aac", "-ar", "44100", str(seg_out))
    for p in pngs:
        p.unlink(missing_ok=True)
    print(f"  [compose] 突出标注叠加 {len(items)} 处（气泡 {len(bubbles)} / 字幕 {len(subs)}）-> {seg_out.name}")


# ---------------- P7 合成 9 成片 + 发布包 ----------------
def cmd_compose(video):
    d = workdir(video)
    bd = load_json(d / "blocks.json")
    blocks = {b["id"]: b for b in bd["blocks"]}
    overview = (bd.get("overview") or "").strip()   # 片头概述（人工填 blocks.json）
    variants = load_json(d / "variants.json")
    assets = d / "assets"
    assets.mkdir(exist_ok=True)
    rel = d / "release"
    rel.mkdir(exist_ok=True)
    vw, vh = probe_size(video)   # 做法B：成片保持源分辨率，标注文字用超采样渲染后缩回叠加（更清晰）
    # 免责 3 套（按手机号；人工修订 disclaimers/dN.txt 后重跑即生效）
    disc_dir = d / "disclaimers"
    if not disc_dir.exists():
        disc_dir.mkdir(exist_ok=True)
        defaults = [
            "本视频内容仅供个人记录分享，不构成任何借贷、还款或投资建议。所涉数据仅为演示，请以官方渠道为准。",
            "视频中的贷款与还款信息来自个人真实界面记录，仅供参考学习，不构成任何财务建议。据此操作风险自担。",
            "本内容仅作信息展示，不引导任何借贷行为。如有贷款疑问，请咨询正规金融机构。理性消费，谨慎负债。",
        ]
        for i, t in enumerate(defaults, 1):
            (disc_dir / f"d{i}.txt").write_text(t, encoding="utf-8")
    # 片头：只放封面页 1.2s（立即进正片，降低前2秒跳出率）；概述页移到片尾、免责声明之前
    oviews = bd.get("overview_versions") or []   # 概述每手机号一版（3 版）→ 每变体一版（9 版）
    covers_dir = d / "release" / "covers"
    for vd in variants:
        v = vd["variant"]
        phone_idx = (v - 1) // 3 + 1
        # 合成源：优先用 desync 前置基础镜头（src_diff），号3 的 src_diff = 原始画面
        src_diff = d / "src_diff" / f"variant{v}.mp4"
        block_src = str(src_diff) if src_diff.exists() else str(video)
        # 块顺序：号3 不重排（保持原始块顺序），号1/号2 用 variants.block_order
        if phone_idx == 3:
            order = [b["id"] for b in sorted(blocks.values(), key=lambda x: x["id"])]
        else:
            order = vd["block_order"]
        ov_text = (oviews[v - 1] if len(oviews) >= v
                   else (oviews[phone_idx - 1] if len(oviews) >= phone_idx else overview)).strip()
        items = []
        cover_png = covers_dir / f"variant{v}_cover_cover.png"
        if cover_png.exists():
            seg = d / f"_head_v{v}_cover.mp4"
            make_card_video(cover_png, seg, 1.2, vw, vh)
            items.append(seg)
        breaks = {tr.get("position"): tr for tr in vd.get("transitions", [])}
        # 块级切段 + 人工突出标注叠加 + 断点处插承转卡
        notes_path = d / "notes.json"
        notes = load_json(notes_path) if notes_path.exists() else []
        for k, bid in enumerate(order):
            b = blocks[bid]
            seg = d / f"_seg_v{v}_{bid}.mp4"
            run(FFMPEG, "-y", "-loglevel", "error",
                "-ss", f"{b['start']:.3f}", "-i", block_src,
                "-t", f"{b['duration_sec']:.3f}",
                "-vf", "setsar=1",
                "-c:v", "libx264", "-preset", "veryfast",
                "-pix_fmt", "yuv420p", "-r", "30",
                "-c:a", "aac", "-ar", "44100", str(seg))
            # 人工突出标注（kind=highlight）：默认按 blocks.note_ids 精确归属本块；
            # 2026-08-17 变体级差异化：variants 每变体可带 highlights=[标注索引...]，
            # 存在则按本变体指定（每手机号标注量可不同，空=本变体不叠字），再按时间窗交集过滤。
            if "highlights" in vd:
                nids = set(vd["highlights"] or [])
            else:
                nids = set(b.get("note_ids") or [])
            hls = [n for i, n in enumerate(notes)
                   if n.get("kind") == "highlight" and i in nids
                   and max(b["start"], n.get("start", 0)) < min(b["end"], n.get("end", 0))]
            if hls:
                segh = d / f"_segh_v{v}_{bid}.mp4"
                overlay_highlights(seg, segh, hls, b["start"], vw, vh)
                seg.unlink(missing_ok=True)
                seg = segh
            items.append(seg)
            if k in breaks:
                tr = breaks[k]
                card_png = assets / f"v{v}_card{k}.png"
                if not card_png.exists():
                    render_card(tr["text"], card_png, size=(vw * 2, vh * 2))
                card = d / f"_card_v{v}_{k}.mp4"
                make_card_video(card_png, card, CARD_SEC, vw, vh)
                items.append(card)
        # 概述卡（片尾：免责声明之前；变体级 overview_versions，回退 phone 版/全片概述）
        if ov_text:
            ov_png = assets / f"overview_{phone_idx}.png"
            render_card(ov_text, ov_png, size=(vw * 2, vh * 2))
            ov = d / f"_ov_v{v}.mp4"
            make_card_video(ov_png, ov, OV_SEC, vw, vh)
            items.append(ov)
        # 免责尾卡（变体1-3→号1, 4-6→号2, 7-9→号3）
        phone_idx = (v - 1) // 3
        dtext = (disc_dir / f"d{phone_idx + 1}.txt").read_text(encoding="utf-8").strip()
        d_png = assets / f"disclaimer_{phone_idx + 1}.png"
        render_card(dtext, d_png, size=(vw * 2, vh * 2), solid=(10, 10, 14))
        d_mp4 = d / f"_disc_v{v}.mp4"
        make_card_video(d_png, d_mp4, 3.5, vw, vh)
        items.append(d_mp4)
        # 拼接：concat filter 重编码（时间戳自动连续；-c copy demuxer 遇非零起始 pts 会丢段）
        out = rel / f"variant{v}.mp4"
        run(FFMPEG, "-y", "-loglevel", "error",
            *(sum((["-i", str(p)] for p in items), [])),
            "-filter_complex",
            "".join(f"[{i}:v][{i}:a]" for i in range(len(items))) +
            f"concat=n={len(items)}:v=1:a=1[v][a]",
            "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-preset", "veryfast",
            "-pix_fmt", "yuv420p", "-r", "30",
            "-c:a", "aac", "-ar", "44100", str(out))
        for p in items:
            p.unlink(missing_ok=True)
        print(f"  [compose] 变体#{v} -> release/{out.name} ({out.stat().st_size / 1e6:.1f}MB) [手机号{phone_idx + 1}]")
    # 发布包：每号文案（免责 = 对应手机号版本）
    for vd in variants:
        v = vd["variant"]
        phone_idx = (v - 1) // 3
        dtext = (disc_dir / f"d{phone_idx + 1}.txt").read_text(encoding="utf-8").strip()
        txt = (f"手机号: 号{phone_idx + 1}\n"
               f"标题: {vd['cover']['title']}\n"
               f"副标题: {vd['cover']['subtitle']}\n"
               f"话题: {' '.join(vd['topics'])}\n"
               f"免责声明(尾卡): {dtext}\n")
        (rel / f"variant{v}_发布文案.txt").write_text(txt, encoding="utf-8")
    print("[compose] 发布包已生成：release/ 下 9 成片（片头概述卡+画面标注+免责尾卡）+ 发布文案")
    print("[compose] 免责修订：编辑 out/<素材名>/disclaimers/d1..3.txt 后重跑 compose")


# ---------------- 画面标注服务（边看边标） ----------------
def cmd_annotate_web(video):
    """启动本地标注服务：浏览器里边看视频边记录画面标注（Ctrl+C 停止）。
    标注保存到 out/<素材名>/notes.json，供承转生成与画面叠加字幕使用。"""
    import http.server
    import socketserver
    import threading
    import webbrowser
    d = workdir(video)
    notes_path = d / "notes.json"
    blocks_path = d / "blocks.json"
    video_path = Path(video).resolve()
    html = (Path(__file__).resolve().parent / "annotate.html") \
        .read_text(encoding="utf-8").replace("__VNAME__", video_path.stem)

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, ctype, body, extra=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            if extra:
                for k, vv in extra.items():
                    self.send_header(k, vv)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                self._send(200, "text/html; charset=utf-8", html.encode("utf-8"),
                           extra={"Cache-Control": "no-store"})
            elif self.path == "/notes":
                body = notes_path.read_bytes() if notes_path.exists() else b"[]"
                self._send(200, "application/json; charset=utf-8", body)
            elif self.path == "/video":
                self._serve_video()
            else:
                self._send(404, "text/plain", b"not found")

        def _serve_video(self):
            size = video_path.stat().st_size
            rng = self.headers.get("Range")
            if rng:
                start, end = rng.replace("bytes=", "").split("-")
                start = int(start) if start else 0
                end = min(int(end) if end else size - 1, size - 1)
                length = end - start + 1
                self.send_response(206)
                self.send_header("Content-Type", "video/mp4")
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                self.send_header("Content-Length", str(length))
                self.end_headers()
                with open(video_path, "rb") as f:
                    f.seek(start)
                    self.wfile.write(f.read(length))
            else:
                self.send_response(200)
                self.send_header("Content-Type", "video/mp4")
                self.send_header("Content-Length", str(size))
                self.end_headers()
                with open(video_path, "rb") as f:
                    self.wfile.write(f.read())

        def do_POST(self):
            if self.path == "/notes":
                n = int(self.headers.get("Content-Length", 0))
                notes_path.write_bytes(self.rfile.read(n))
                self._send(200, "application/json; charset=utf-8", b'{"ok":true}')
            elif self.path == "/blocks":
                n = int(self.headers.get("Content-Length", 0))
                blocks_path.write_bytes(self.rfile.read(n))
                self._send(200, "application/json; charset=utf-8", b'{"ok":true}')
            else:
                self._send(404, "text/plain", b"not found")

    port = int(os.environ.get("ANNOTATE_PORT", "8765"))
    with socketserver.ThreadingTCPServer(("127.0.0.1", port), Handler) as srv:
        threading.Timer(0.5, lambda: webbrowser.open(f"http://127.0.0.1:{port}/")).start()
        print(f"[annotate-web] 标注页: http://127.0.0.1:{port}/")
        print(f"[annotate-web] 视频: {video_path.name}   标注文件: {notes_path}")
        print("[annotate-web] Ctrl+C 停止服务")
        srv.serve_forever()


# ---------------- 封面 + 概述页（9:16 PPTX + PNG） ----------------
# 封面背景差异化（按手机号 3 组）：封面差异=视觉差异(查重)+人工审核差异的必须，
# 用户底线"每个手机号至少一张独立封面"。查重只发生在同平台内（不同手机号互查），
# 故同手机号 3 平台共用一张背景（封面标题/话题文字本就每变体不同），3 手机号之间必须明显不同。
# (zoom, xr, yr, 亮度, 饱和度, r,g,b通道, 高斯模糊半径)：冷暗虚化 / 中性清晰 / 暖亮微虚错开。
# 只作用于背景图内部，PPTX 文字框已在 DESYNC_MARGIN 安全区；亮度 0.86~1.06 保证文字对比度。
COVER_BG_PLANS = {
    1: (1.00, 0.50, 0.50, 0.98, 1.00, 1.00, 1.00, 1.00, 0.0),  # 手机号1：原图 中性 清晰
    2: (0.85, 1.00, 0.00, 0.86, 0.82, 0.94, 1.00, 1.08, 3.5),  # 手机号2：右上取景 冷暗 虚化
    3: (0.85, 0.00, 1.00, 1.06, 1.15, 1.07, 1.00, 0.94, 1.5),  # 手机号3：左下取景 暖亮 微虚
}


def prepare_cover_bg(d, phone=0):
    """找封面背景图：优先素材级 out/<素材>/assets/cover_bg_p{手机号}.jpg（每手机号一张独立背景，
    可从免费图库下载放入，用户底线），其次 cover_bg.jpg，再回退流水线级 assets/cover_bg_night.jpg。
    居中裁 9:16 + 暗化渐变（上浅下深，保证文字可读）。
    phone=1..3：输出 cover_bg_916_p{phone}.jpg（专属图直接暗化；共用单图时叠加 COVER_BG_PLANS 差异化）；
    phone=0：输出基准 cover_bg_916.jpg。无背景图时返回 None。"""
    from PIL import Image, ImageDraw, ImageEnhance
    import numpy as np
    per_phone = bool(phone) and (d / "assets" / f"cover_bg_p{phone}.jpg").exists()
    cand = d / "assets" / f"cover_bg_p{phone}.jpg" if per_phone else None
    if not cand:
        cand = d / "assets" / "cover_bg.jpg"
    if not cand.exists():
        cand = ASSETS / "cover_bg_night.jpg"
    if not cand.exists():
        return None
    out = d / "assets" / (f"cover_bg_916_p{phone}.jpg" if phone else "cover_bg_916.jpg")
    out.parent.mkdir(parents=True, exist_ok=True)
    im = Image.open(cand).convert("RGB")
    W, H = im.size
    target_h = W * 16 / 9
    if target_h <= H:
        box = (0, (H - target_h) / 2, W, (H - target_h) / 2 + target_h)
    else:
        target_w = H * 9 / 16
        box = ((W - target_w) / 2, 0, (W + target_w) / 2, H)
    crop = im.crop(box).resize((900, 1600), Image.LANCZOS)
    ov = Image.new("L", (900, 1600), 0)
    od = ImageDraw.Draw(ov)
    for y in range(1600):
        od.line([(0, y), (900, y)], fill=int(90 + 120 * y / 1600))   # 顶部35% → 底部75% 暗化
    final = Image.composite(Image.new("RGB", (900, 1600), (6, 8, 14)), crop, ov)
    if phone and not per_phone:   # 有手机号专属图则图本身已不同；单图共用时才做变体差异化
        z, xr, yr, bright, sat, r_g, g_g, b_g, blur = COVER_BG_PLANS[phone]
        cw, ch = max(2, int(900 * z)), max(2, int(1600 * z))
        x, y = int((900 - cw) * xr), int((1600 - ch) * yr)
        final = final.crop((x, y, x + cw, y + ch)).resize((900, 1600), Image.LANCZOS)
        if blur > 0:
            from PIL import ImageFilter
            final = final.filter(ImageFilter.GaussianBlur(blur))
        final = ImageEnhance.Brightness(final).enhance(bright)
        final = ImageEnhance.Color(final).enhance(sat)
        arr = np.asarray(final).astype("float32")
        arr[..., 0] *= r_g
        arr[..., 1] *= g_g
        arr[..., 2] *= b_g
        final = Image.fromarray(np.clip(arr, 0, 255).astype("uint8"))
    final.save(out, quality=92)
    print(f"  [covers] 背景图 <- {cand.name} (9:16 暗化版{(' 手机号' + str(phone)) if phone else ''} -> {out.name})")
    return out


def make_cover_pptx(out, title, subtitle, topics, overview, disclaimer="", phone=0, vnum=0, bg=None):
    """生成 3 页 9:16 PPTX：封面 / 概述 / 发布文案页。
    v2 设计：深色层次 + 金色强调线 + 几何角标 + 胶囊话题标签（原生 PPTX 对象，可编辑）。"""
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
    from pptx.enum.shapes import MSO_SHAPE
    prs = Presentation()
    prs.slide_width = Inches(4.5)
    prs.slide_height = Inches(8)
    blank = prs.slide_layouts[6]
    BG = RGBColor(0x0D, 0x11, 0x17)
    ACC = RGBColor(0x2B, 0x6C, 0xFF)
    YEL = RGBColor(0xFF, 0xD1, 0x66)
    WHI = RGBColor(0xE8, 0xEA, 0xF0)
    GRY = RGBColor(0x8A, 0x90, 0xA0)
    DIM = RGBColor(0x26, 0x2E, 0x3D)

    def paint_bg(slide):
        sh = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
        sh.fill.solid(); sh.fill.fore_color.rgb = BG
        sh.line.fill.background()
        sh.shadow.inherit = False

    def rect(slide, x, y, w, h, color, rounded=False, outline=None):
        shp = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE, x, y, w, h)
        if color is None:
            shp.fill.background()
        else:
            shp.fill.solid(); shp.fill.fore_color.rgb = color
        if outline:
            shp.line.color.rgb = outline; shp.line.width = Pt(1)
        else:
            shp.line.fill.background()
        shp.shadow.inherit = False
        return shp

    def rule(slide, x, y, w, weight, color):
        ln = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, x, y, w, weight)
        ln.fill.solid(); ln.fill.fore_color.rgb = color
        ln.line.fill.background(); ln.shadow.inherit = False

    def txt(slide, x, y, w, h, text, size, color, bold=False, align=PP_ALIGN.CENTER,
            anchor=MSO_ANCHOR.TOP, spacing=None):
        tb = slide.shapes.add_textbox(x, y, w, h)
        tf = tb.text_frame
        tf.word_wrap = True
        tf.vertical_anchor = anchor
        p = tf.paragraphs[0]
        p.alignment = align
        if spacing:
            p.line_spacing = spacing
        r = p.add_run(); r.text = text
        f = r.font; f.size = Pt(size); f.color.rgb = color; f.bold = bold
        f.name = "Microsoft YaHei"
        return tb

    # ============ 第 1 页：封面（精简：标题+副标+话题，去除冗余层级，防重叠） ============
    s = prs.slides.add_slide(blank)
    if bg:
        s.shapes.add_picture(str(bg), 0, 0, width=prs.slide_width, height=prs.slide_height)
    else:
        paint_bg(s)
    # 顶部品牌行（唯一非内容辅助信息，缩小字号，右下角定位不干扰主标题）
    txt(s, Inches(0.81), Inches(0.55), Inches(2.88), Inches(0.3), "真实录屏 · 信息观察", 11, GRY,
        align=PP_ALIGN.LEFT)
    # 中央主标题（粗体大字号，纵向居中，完整显示为多行不截断）
    txt(s, Inches(0.55), Inches(2.5), Inches(3.4), Inches(2.2), title, 36, WHI,
        bold=True, anchor=MSO_ANCHOR.MIDDLE, spacing=1.1)
    # 标题下金色强调线
    rule(s, Inches(1.7), Inches(5.05), Inches(1.1), Pt(3), YEL)
    # 副标题（一句，最大3行）
    txt(s, Inches(0.55), Inches(5.3), Inches(3.4), Inches(1.1), subtitle, 17, YEL,
        anchor=MSO_ANCHOR.MIDDLE, spacing=1.2)
    # 话题标签（胶囊，最多 3 个，单行横排，超出用省略）
    tags = topics.split()[:3]
    tx, ty = Inches(0.81), Inches(6.55)
    for tg in tags:
        tw = Inches(0.34 + len(tg) * 0.20)
        if tx + tw > Inches(3.69):
            tx, ty = Inches(0.81), ty + Inches(0.5)
        rect(s, tx, ty, tw, Inches(0.36), DIM, rounded=True)
        txt(s, tx, ty + Inches(0.06), tw, Inches(0.26), tg, 12, WHI)
        tx += tw + Inches(0.12)
    # 底部角标（可读小提示，不承载主体信息）
    txt(s, Inches(0.81), Inches(7.55), Inches(2.88), Inches(0.3), "完整录屏 · 画面为准", 10, GRY)

    # ============ 第 2 页：概述页（精简，概述截断防超100字） ============
    s = prs.slides.add_slide(blank)
    if bg:
        s.shapes.add_picture(str(bg), 0, 0, width=prs.slide_width, height=prs.slide_height)
    else:
        paint_bg(s)
    rule(s, Inches(0.81), Inches(1.44), Inches(0.8), Pt(3), YEL)
    txt(s, Inches(0.81), Inches(1.5), Inches(2.88), Inches(0.35), "视频全貌 · 真实录屏", 12, GRY)
    # 概述截断到 ~60 字（一句结论，避免长文本淹没前 2 秒）
    ov_clean = " ".join(overview.split())
    if len(ov_clean) > 60:
        ov_clean = ov_clean[:60].rstrip("，。；：、 ") + "……"
    txt(s, Inches(0.81), Inches(2.1), Inches(2.88), Inches(3.5), ov_clean, 19, WHI,
        align=PP_ALIGN.LEFT, spacing=1.35, anchor=MSO_ANCHOR.TOP)
    rule(s, Inches(0.81), Inches(6.2), Inches(2.88), Pt(1), DIM)
    txt(s, Inches(0.81), Inches(6.3), Inches(2.88), Inches(0.3),
        "完整过程见视频画面 · 数据以画面为准", 10, GRY, align=PP_ALIGN.LEFT)
    # ============ 第 3 页：发布文案页（照此发布，可编辑） ============
    s = prs.slides.add_slide(blank); paint_bg(s)
    rule(s, Inches(0.3), Inches(0.62), Inches(0.8), Pt(3), YEL)
    txt(s, Inches(0.3), Inches(0.85), Inches(3.9), Inches(0.4),
        f"发布文案 · 手机号{phone}（变体#{vnum}）" if phone else "发布文案", 13, GRY)
    txt(s, Inches(0.35), Inches(1.6), Inches(3.8), Inches(1.2), title, 24, WHI,
        bold=True, align=PP_ALIGN.LEFT, spacing=1.15)
    txt(s, Inches(0.35), Inches(2.7), Inches(3.8), Inches(0.8), subtitle, 14, YEL,
        align=PP_ALIGN.LEFT, spacing=1.2)
    # 话题（单行可编辑）
    txt(s, Inches(0.35), Inches(3.7), Inches(3.8), Inches(0.5),
        " ".join(tags), 12, GRY, align=PP_ALIGN.LEFT)
    # 免责
    rule(s, Inches(0.35), Inches(4.5), Inches(3.8), Pt(1), DIM)
    txt(s, Inches(0.35), Inches(4.75), Inches(3.8), Inches(0.35), "免责声明（发布时附上）", 11, GRY,
        align=PP_ALIGN.LEFT)
    txt(s, Inches(0.35), Inches(5.15), Inches(3.8), Inches(2.0),
        disclaimer if disclaimer else "（免责声明文本）", 13, WHI, align=PP_ALIGN.LEFT, spacing=1.35)
    rule(s, Inches(0.3), Inches(7.35), Inches(3.9), Pt(1), DIM)
    txt(s, Inches(0.3), Inches(7.5), Inches(3.9), Inches(0.35),
        "发布时复制本页内容 · 可编辑", 10, GRY)
    prs.save(str(out))


def cmd_covers(video):
    """为每个变体生成 9:16 PPTX（封面+概述+发布文案页，release/covers/），并尝试用本机 PowerPoint 导出 PNG。
    导出 PNG 分辨率与素材同宽高（不再固定 450x800，避免放大糊）。"""
    d = workdir(video)
    variants = load_json(d / "variants.json")
    bd = load_json(d / "blocks.json")
    overview = (bd.get("overview") or "").strip()
    covers = d / "release" / "covers"
    covers.mkdir(parents=True, exist_ok=True)
    disc_dir = d / "disclaimers"
    cw, chh = probe_size(video)   # 素材分辨率，导出 PNG 与之相同（防放大模糊）
    cw = max(900, cw); chh = max(1600, chh)   # 兜底最低 900x1600，兼容 544/720 等低分辨率素材放大
    for vd in variants:
        v = vd["variant"]
        phone_idx = (v - 1) // 3 + 1
        ov_text = (((bd.get("overview_versions") or [])[v - 1])
                   if len(bd.get("overview_versions") or []) >= v
                   else (((bd.get("overview_versions") or [])[phone_idx - 1])
                         if len(bd.get("overview_versions") or []) >= phone_idx else overview)).strip()
        dtext = ""
        dp = disc_dir / f"d{phone_idx}.txt"
        if dp.exists():
            dtext = dp.read_text(encoding="utf-8").strip()
        bg = prepare_cover_bg(d, phone_idx)   # 封面背景按手机号差异化（每手机号一张独立封面）
        p = covers / f"variant{v}_cover.pptx"
        make_cover_pptx(p, vd["cover"]["title"], vd["cover"]["subtitle"],
                        " ".join(vd.get("topics", [])), ov_text,
                        disclaimer=dtext, phone=phone_idx, vnum=v, bg=bg)
        print(f"  [covers] 变体#{v} -> {p.name}")
    # 尝试 PowerPoint COM 导出 PNG（失败不影响 PPTX）
    ps = (
        "$ErrorActionPreference='Stop'\n"
        "try { $pp = New-Object -ComObject PowerPoint.Application } "
        "catch { Write-Output 'NO_POWERPOINT'; exit 0 }\n"
        f"Get-ChildItem '{covers}/*.pptx' | ForEach-Object {{\n"
        "  $pres = $pp.Presentations.Open($_.FullName, $true, $false, $false)\n"
        "  for ($i=1; $i -le $pres.Slides.Count; $i++) {\n"
        "    $suffix = if ($i -eq 1) { 'cover' } elseif ($i -eq 2) { 'overview' } else { 'pub' }\n"
        "    $pres.Slides.Item($i).Export((Join-Path $_.DirectoryName ($_.BaseName + '_' + $suffix + '.png')), 'PNG', " + str(cw) + ", " + str(chh) + ")\n"
        "  }\n"
        "  $pres.Close()\n"
        "}\n"
        "$pp.Quit()\n"
        "Write-Output 'DONE'\n"
    )
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    tail = (r.stdout or "").strip().splitlines()
    print(f"  [covers] PNG 导出: {tail[-1] if tail else r.stderr[-150:]}")
    print(f"[covers] 完成：release/covers/ 下 9 个 PPTX（封面+概述+发布文案页）及 PNG（如支持）")


# ---------------- BGM 混音（按手机号，可选） ----------------
def cmd_bgm(video):
    """按手机号混入 BGM：out/<素材名>/bgm/bgm1..3.mp3 对应手机号1..3
    （同号的 3 平台视频配同一首）。无 BGM 文件的手机号自动跳过（保持无 BGM）。
    音量默认 0.15（垫底不盖语音），可用环境变量 BGM_VOLUME 调整。
    产物在 release_bgm/，不覆盖无 BGM 原片。"""
    d = workdir(video)
    bgm_dir = d / "bgm"
    rel = d / "release"
    out_dir = d / "release_bgm"
    out_dir.mkdir(exist_ok=True)
    vol = float(os.environ.get("BGM_VOLUME", "0.15"))
    bgm_files = {i: bgm_dir / f"bgm{i}.mp3" for i in (1, 2, 3)}
    done = 0
    for v in range(1, N_VARIANTS + 1):
        phone_idx = (v - 1) // 3 + 1
        b = bgm_files[phone_idx]
        src = rel / f"variant{v}.mp4"
        dst = out_dir / f"variant{v}.mp4"
        if not b.exists():
            print(f"  变体#{v} [手机号{phone_idx}] 无 {b.name}，跳过（该号保持无 BGM）")
            continue
        dur = probe_dur(src)
        run(FFMPEG, "-y", "-loglevel", "error",
            "-i", str(src), "-i", str(b),
            "-filter_complex",
            f"[1:a]volume={vol},aloop=loop=-1:size=2e9,"
            f"atrim=duration={dur:.2f}[b];"
            f"[0:a][b]amix=inputs=2:duration=first:dropout_transition=0[a]",
            "-map", "0:v", "-map", "[a]",
            "-c:v", "copy", "-c:a", "aac", "-ar", "44100", "-shortest", str(dst))
        print(f"  变体#{v} [手机号{phone_idx}] <- {b.name} (音量 {vol})")
        done += 1
    print(f"[bgm] 完成：{done}/9 个变体混入 BGM，产物在 release_bgm/")
    print("[bgm] 用法：把 bgm1.mp3/bgm2.mp3/bgm3.mp3 放入 out/<素材名>/bgm/（每手机号一首），重跑本命令")


# ---------------- P12 成片差异化（防"高度相似"判定） ----------------
# 实测（2026-08-17，02 素材）：随机噪点对感知哈希无效（dhash 仅差 0-5/64 bit）；
# 有效的是"画面结构差异"：等比取景裁剪(zoom)+轻微调色，dhash 差 14-16/64 bit。
# 查重规则（用户 2026-08-17 确认）：每个手机号在同一平台只能一个账户，"高度相似"检查
# 只发生在同平台账户之间（视频号 v1/v4/v7、抖音 v2/v5/v8、快手 v3/v6/v9 互相查重）；
# 同一手机号跨平台（v1/v2/v3）不查重，可共用裁切。故裁切方案按手机号分 3 组，
# 同手机号 3 平台共用一组取景；噪点 seed 仍按变体（同手机号轻差异、无查重风险）。
def cmd_desync(video):
    """【前置差异化】对【源素材】按手机号取景/调色/噪点，生成 9 个差异化"合成基础镜头" src_diff/。
    作用在 render/compose 之前：compose 从 src_diff 切块+叠字，使封面/插页文字在差异化后画面居中，
    不再对含文字的成片 crop（消除标题偏移）。号3(v7-v9) **不做** desync（保持原始画面）。
    产物 src_diff/variantN.mp4，不覆盖 release/ 与 release_bgm/。"""
    d = workdir(video)
    out_dir = d / "src_diff"
    out_dir.mkdir(exist_ok=True)
    noise_strength = int(os.environ.get("NOISE_STRENGTH", "8"))
    # (zoom, xr, yr, 对比度, 饱和度, 亮度)；号1/号2 用，号3 不 desync
    plan = {
        1: (0.86, 0.50, 0.50, 1.05, 0.97, 0.01),
        2: (0.83, 1.00, 0.00, 1.09, 0.93, 0.03),
    }
    w0, h0 = probe_size(video)
    done = 0
    for v in range(1, N_VARIANTS + 1):
        phone = (v - 1) // 3 + 1
        dst = out_dir / f"variant{v}.mp4"
        if phone == 3:
            # 号3 不 desync：直接编码源画面（保持原始）
            run(FFMPEG, "-y", "-loglevel", "error", "-i", str(video),
                "-c:v", "libx264", "-preset", "veryfast",
                "-pix_fmt", "yuv420p", "-r", "30",
                "-c:a", "aac", "-ar", "44100", str(dst))
            print(f"  变体#{v} [手机号3] 不 desync（原始画面）-> {dst.name}")
            done += 1
            continue
        zoom, xr, yr, contrast, sat, bright = plan[phone]
        cw, ch = max(2, int(w0 * zoom)), max(2, int(h0 * zoom))
        x, y = int((w0 - cw) * xr), int((h0 - ch) * yr)
        seed = 900 + v * 137
        vf = (f"crop={cw}:{ch}:{x}:{y},scale={w0}:{h0},"
              f"eq=contrast={contrast}:saturation={sat}:brightness={bright},"
              f"noise=alls={noise_strength}:allf=t+u:all_seed={seed}")
        run(FFMPEG, "-y", "-loglevel", "error", "-i", str(video),
            "-vf", vf, "-c:v", "libx264", "-preset", "veryfast",
            "-pix_fmt", "yuv420p", "-r", "30",
            "-c:a", "aac", "-ar", "44100", str(dst))
        print(f"  变体#{v} [手机号{phone}] zoom={zoom:.2f} 位置=({xr:.0%},{yr:.0%}) "
              f"eq=({contrast},{sat},{bright}) seed={seed} -> {dst.name}")
        done += 1
    print(f"[desync前置] 完成：{done}/{N_VARIANTS} 个差异化基础镜头 -> src_diff/")
    print("[desync前置] 号3不desync；compose 将从此切块叠字，封面/插页文字居中。")


# ---------------- AI 生成 BGM（MusicGen，本地） ----------------
def cmd_bgm_gen(video):
    """用 MusicGen 按手机号生成 3 首 BGM（bgm/bgm1..3.mp3）。
    prompt 在 out/<素材名>/bgm/prompts.json（可编辑），默认 3 个风格模板。
    模型 facebook/musicgen-small 缓存到 D 盘（HF_HOME 强制，须在 import 前设置）。
    CPU 生成 30s 音乐约 5-15 分钟/首；生成后运行 bgm 命令混入成片。"""
    os.environ["HF_HOME"] = r"D:\Workspace\operation\ZGM\hf"          # 强制 D 盘
    os.environ["HF_HUB_CACHE"] = os.path.join(os.environ["HF_HOME"], "hub")
    from transformers import MusicgenForConditionalGeneration, AutoProcessor
    import soundfile as sf
    d = workdir(video)
    bgm_dir = d / "bgm"
    bgm_dir.mkdir(exist_ok=True)
    prompts_path = bgm_dir / "prompts.json"
    defaults = {
        "1": "Chinese guzheng solo, pentatonic scale, serene and gentle, slow tempo, instrumental background music（古筝，宫调式，宁静）",
        "2": "Chinese bamboo flute and pipa duet, pentatonic scale, bright and gentle, instrumental（竹笛与琵琶，徵调式，明快）",
        "3": "Chinese guqin solo, pentatonic scale, ethereal and minimalist, quiet ambient（古琴，羽调式，空灵淡雅）",
    }
    if not prompts_path.exists():
        prompts_path.write_text(json.dumps(defaults, ensure_ascii=False, indent=2),
                                encoding="utf-8")
        prompts = defaults
    else:
        prompts = load_json(prompts_path)
    print("[bgm-gen] 加载 musicgen-small（首次下载约 2GB 到 D 盘）…")
    processor = AutoProcessor.from_pretrained("facebook/musicgen-small")
    model = MusicgenForConditionalGeneration.from_pretrained("facebook/musicgen-small")
    sr = model.config.audio_encoder.sampling_rate
    tokens = int(os.environ.get("BGM_TOKENS", "1500"))   # 1500≈30s；测试可调小
    for i in (1, 2, 3):
        text = prompts.get(str(i)) or defaults[str(i)]
        print(f"[bgm-gen] 手机号{i}: 「{text}」 生成中（{tokens} tokens, CPU 需数分钟）…")
        inputs = processor(text=[text], padding=True, return_tensors="pt")
        audio = model.generate(**inputs, max_new_tokens=tokens)
        wav = audio[0].cpu().numpy()
        wav_path = bgm_dir / f"_bgm{i}.wav"
        sf.write(str(wav_path), wav[0], sr)
        mp3 = bgm_dir / f"bgm{i}.mp3"
        run(FFMPEG, "-y", "-loglevel", "error", "-i", str(wav_path),
            "-c:a", "libmp3lame", "-q:a", "4", str(mp3))
        wav_path.unlink()
        print(f"[bgm-gen] 手机号{i} -> {mp3.name} ({mp3.stat().st_size / 1e6:.1f}MB)")
    print("[bgm-gen] 完成。运行 python pipeline.py bgm <video> 混入成片；prompt 可改 bgm/prompts.json")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    act, video = sys.argv[1], sys.argv[2]
    if act == "blocks":
        cmd_blocks(video, float(sys.argv[3]) if len(sys.argv) > 3 else 2.5)
    else:
        {"transcribe": cmd_transcribe, "chapters": cmd_chapters, "merge": cmd_merge,
         "annotate": cmd_annotate, "generate": cmd_generate, "render": cmd_render,
         "compose": cmd_compose, "annotate-web": cmd_annotate_web,
         "covers": cmd_covers, "bgm": cmd_bgm, "desync": cmd_desync,
         "bgm-gen": cmd_bgm_gen}[act](video)
