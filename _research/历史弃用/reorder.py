#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
章节化 + 章节重排 半自动流水线（最小可用版）
用法:
  python reorder.py init                    # CSV -> chapters.json + 每章预览图
  python reorder.py plan                    # 打印 3 个候选重排方案
  python reorder.py reorder 2 5 1 4 3 7 6   # 按新顺序重排 -> reordered.mp4
说明:
  章节切分由 PySceneDetect 完成（场景/镜头边界），本脚本只做
  “CSV -> 文本清单(JSON) -> 人工标注 -> ffmpeg 切段 -> 按新顺序拼接”。
"""
import csv
import json
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
INPUT = Path(r"D:\Workspace\operation\ZGM\20260812\8月12日.mp4")
CSV = BASE / "8月12日-Scenes.csv"
CHAPTERS_JSON = BASE / "chapters.json"
PREVIEW_DIR = BASE / "preview"
FFMPEG = "ffmpeg"


def load_chapters():
    """读取 chapters.json；不存在则从 CSV 生成（label/tags 留空待人工填写）。"""
    if CHAPTERS_JSON.exists():
        return json.loads(CHAPTERS_JSON.read_text(encoding="utf-8"))
    # PySceneDetect 的 CSV 第一行是 "Timecode List,..." 摘要，真正表头在第二行，
    # 所以不能直接用 DictReader 首行当表头，需先定位 "Scene Number" 表头行。
    lines = [ln.strip() for ln in CSV.read_text(encoding="utf-8-sig").splitlines() if ln.strip()]
    header_idx = next(i for i, ln in enumerate(lines) if ln.startswith("Scene Number"))
    header = [h.strip() for h in lines[header_idx].split(",")]
    rows = [dict(zip(header, [c.strip() for c in ln.split(",")])) for ln in lines[header_idx + 1:]]
    chapters = [{
        "id": int(r["Scene Number"]),
        "start_tc": r["Start Timecode"],
        "end_tc": r["End Timecode"],
        "start_sec": float(r["Start Time (seconds)"]),
        "end_sec": float(r["End Time (seconds)"]),
        "duration_sec": float(r["Length (seconds)"]),
        "label": "",          # 人工填写：这一章讲了什么
        "tags": [],           # 人工填写：如 ["hook","案例","金句"]
        "keep": True,         # 人工可标记 False 跳过该章
    } for r in rows]
    return {"video": str(INPUT), "detector": "pyscenedetect", "chapters": chapters}


def save_chapters(data):
    CHAPTERS_JSON.write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def cmd(*args, **kw):
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", **kw)
    if r.returncode != 0:
        print(r.stderr[-2000:])
        sys.exit(r.returncode)
    return r


def cmd_init():
    data = load_chapters()
    if not data["chapters"]:
        sys.exit("[init] 未解析到章节，检查 CSV 是否由 PySceneDetect 生成")
    PREVIEW_DIR.mkdir(exist_ok=True)
    # 每章取中间帧抽缩略图，供人工"看图命名"
    thumbs = []
    for ch in data["chapters"]:
        mid = (ch["start_sec"] + ch["end_sec"]) / 2
        p = PREVIEW_DIR / f"ch{ch['id']:02d}.jpg"
        cmd(FFMPEG, "-y", "-loglevel", "error",
            "-ss", f"{mid:.3f}", "-i", str(INPUT), "-frames:v", "1",
            "-vf", "scale=184:320", "-q:v", "3", str(p))
        thumbs.append(str(p))
    # 拼成一行 contact sheet
    contact = BASE / "chapters-preview.jpg"
    cmd(FFMPEG, "-y", "-loglevel", "error",
        *(sum((["-i", t] for t in thumbs), [])),
        "-filter_complex", f"hstack={len(thumbs)}", str(contact))
    # 预览图都成功后再落盘章节清单，避免半途写空
    save_chapters(data)
    print(f"[init] 已生成 {CHAPTERS_JSON.name} 和预览图 chapters-preview.jpg")
    for ch in data["chapters"]:
        print(f"  #{ch['id']}  {ch['start_tc']} -> {ch['end_tc']}"
              f"  ({ch['duration_sec']:.1f}s)")


def cmd_plan():
    data = load_chapters()
    ids = [c["id"] for c in data["chapters"] if c.get("keep", True)]
    print("候选重排方案（都是叙事结构层面的改编）:")
    print("  方案A 倒序(制造悬念/反转):", " ".join(map(str, reversed(ids))))
    print("  方案B 首尾呼应(高潮前置): ", " ".join(map(str, ids[-1:] + ids[:-1])))
    short = sorted(ids, key=lambda i: next(c["duration_sec"] for c in data["chapters"] if c["id"] == i))
    print("  方案C 按章节时长升序:", " ".join(map(str, short)))
    print("  自定义: python reorder.py reorder <新顺序，空格分隔>")


def cmd_reorder(order):
    data = load_chapters()
    chapters = {c["id"]: c for c in data["chapters"]}
    ids = [int(x) for x in order if int(x) in chapters and chapters[int(x)].get("keep", True)]
    if not ids:
        sys.exit("顺序无效，请参考 plan 输出")
    # 1) 切段（重编码保证切点精确；生产可换 -c copy 提速但切点取最近关键帧）
    segs, lst = [], []
    for n, cid in enumerate(ids, 1):
        ch = chapters[cid]
        seg = BASE / f"_seg{n:02d}_ch{cid}.mp4"
        cmd(FFMPEG, "-y", "-loglevel", "error",
            "-ss", f"{ch['start_sec']:.3f}", "-i", str(INPUT),
            "-t", f"{ch['duration_sec']:.3f}",
            "-c:v", "libx264", "-preset", "veryfast",
            "-c:a", "aac", "-ar", "44100", str(seg))
        segs.append(seg)
        lst.append(f"file '{seg.name}'")
    # 2) 按新顺序拼接
    lst_file = BASE / "order.txt"
    lst_file.write_text("\n".join(lst) + "\n", encoding="utf-8")
    out = BASE / "reordered.mp4"
    cmd(FFMPEG, "-y", "-loglevel", "error",
        "-f", "concat", "-safe", "0", "-i", str(lst_file),
        "-c", "copy", str(out))
    for s in segs:
        s.unlink()
    lst_file.unlink()
    print(f"[reorder] 新顺序: {' -> '.join(map(str, ids))}")
    print(f"[reorder] 成片: {out.name} ({out.stat().st_size/1e6:.1f} MB)")


def cmd_export():
    """把 keep=true 的章节各导出为独立片段 chNN.mp4，并生成成片章节序表 reorder-map.txt，
    供人工逐段核对切分是否正确。修正边界后改 chapters.json 再重跑即可。"""
    data = load_chapters()
    out = BASE / "chapters_export"
    out.mkdir(exist_ok=True)
    map_lines = ["原片时间轴 -> 章节片段（切分核对，导出顺序即原片顺序）", "=" * 50]
    t = 0.0
    for ch in data["chapters"]:
        if not ch.get("keep", True):
            continue
        seg = out / f"ch{ch['id']:02d}.mp4"
        cmd(FFMPEG, "-y", "-loglevel", "error",
            "-ss", f"{ch['start_sec']:.3f}", "-i", str(INPUT),
            "-t", f"{ch['duration_sec']:.3f}",
            "-c:v", "libx264", "-preset", "veryfast",
            "-c:a", "aac", "-ar", "44100", str(seg))
        map_lines.append(f"[{t:7.2f}s - {t + ch['duration_sec']:7.2f}s]  <- 原片 #{ch['id']}  {ch['start_tc']}->{ch['end_tc']}  {seg.name}")
        t += ch["duration_sec"]
    (BASE / "reorder-map.txt").write_text("\n".join(map_lines) + "\n", encoding="utf-8")
    print(f"[export] 章节片段已导出到 {out.name}/ ，章节序表见 reorder-map.txt")


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "init"
    if action == "init":
        cmd_init()
    elif action == "plan":
        cmd_plan()
    elif action == "reorder":
        cmd_reorder(sys.argv[2:])
    elif action == "export":
        cmd_export()
    else:
        sys.exit(__doc__)
