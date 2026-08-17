# -*- coding: utf-8 -*-
"""
build_matrix.py — 扫描 out/*/ 生成/更新 videos.json（短视频矩阵发布管理数据）

用法:
    python build_matrix.py            # 扫描 out/ 下所有素材，增量合并进 videos.json
    python build_matrix.py --dry      # 只打印将收录的素材清单，不写文件

数据模型（videos.json）:
    meta.accounts[]     {id:"号1", phone:"", platforms:[视频号,抖音,快手]}
    meta.schedule_rules {same_period_spread_days, per_account_per_day, same_day_same_period_accounts}
    periods[]           {id, source, title, created, variants[]}
    variants[]          {id, account, platform, status, title, subtitle, topics,
                         file, cover, release_text, scheduled_at, published_at, url}

增量合并规则: 已存在的 (period_id, variant_id) 保留页面里人工维护的字段
(status/platform/scheduled_at/published_at/url)，新素材用默认值追加。
"""
import json
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "out")
DATA_FILE = os.path.join(ROOT, "videos.json")

PLATFORMS = ["视频号", "抖音", "快手"]
ACCOUNT_IDS = ["号1", "号2", "号3"]
STATUS_DEFAULT = "未发布"
STATUSES = ["未发布", "完成", "下架", "删除"]

DEFAULT_RULES = {
    "same_period_platform_spread_days": 2,  # 同一素材在同一平台内，两变体最小间隔天数
    "per_platform_per_day": 3,              # 同一平台一天最多发布条数（同素材同日不限、同手机号同日不限）
}


def default_platform_for(index: int) -> str:
    """变体 index(0-based) → 平台。3×3 映射: 变体1-3→号1, 4-6→号2, 7-9→号3。"""
    return PLATFORMS[index % len(PLATFORMS)]


def default_account_for(index: int) -> str:
    return ACCOUNT_IDS[index // len(PLATFORMS)] if index // len(PLATFORMS) < len(ACCOUNT_IDS) else ACCOUNT_IDS[-1]


def load_variants(period_dir: str):
    """读 out/<素材>/variants.json，返回 9 个变体的元数据列表。"""
    with open(os.path.join(period_dir, "variants.json"), encoding="utf-8") as f:
        raw = json.load(f)
    # 成片优先级：release_diff/(差异化防查重) > release_bgm/ > release/
    base = "release"
    for cand in ("release_diff", "release_bgm", "release"):
        if os.path.isdir(os.path.join(period_dir, cand)):
            base = cand
            break
    variants = []
    for v in raw:
        idx = int(v.get("variant", len(variants) + 1)) - 1
        cover = v.get("cover", {})
        video_file = os.path.join(base, f"variant{idx + 1}.mp4")
        cover_file = os.path.join("release", "covers", f"variant{idx + 1}_cover_cover.png")
        text_file = os.path.join("release", f"variant{idx + 1}_发布文案.txt")
        # 发布文案全文（嵌入 json，页面可直接展示/复制，无需读本地 txt）
        text_content = ""
        tf = os.path.join(period_dir, "release", f"variant{idx + 1}_发布文案.txt")
        if os.path.isfile(tf):
            try:
                text_content = open(tf, encoding="utf-8").read().strip()
            except Exception:  # noqa: BLE001
                text_content = ""
        variants.append({
            "id": f"variant{idx + 1}",
            "account": default_account_for(idx),
            "platform": default_platform_for(idx),
            "status": STATUS_DEFAULT,
            "title": cover.get("title", ""),
            "subtitle": cover.get("subtitle", ""),
            "topics": v.get("topics", []),
            "file": video_file,
            "cover": cover_file,
            "release_text": text_file,
            "release_text_content": text_content,
            "scheduled_at": "",
            "published_at": "",
            "url": "",
        })
    return variants


def scan_periods():
    periods = []
    if not os.path.isdir(OUT):
        return periods
    for name in sorted(os.listdir(OUT)):
        pdir = os.path.join(OUT, name)
        if not os.path.isdir(pdir):
            continue
        variants_path = os.path.join(pdir, "variants.json")
        has_release = (
            os.path.isdir(os.path.join(pdir, "release_diff"))
            or os.path.isdir(os.path.join(pdir, "release_bgm"))
            or os.path.isdir(os.path.join(pdir, "release"))
        )
        if not (os.path.isfile(variants_path) and has_release):
            continue  # 不是流水线产出目录
        try:
            variants = load_variants(pdir)
        except Exception as e:  # noqa: BLE001
            print(f"[skip] {name}: 解析 variants.json 失败 - {e}", file=sys.stderr)
            continue
        created = datetime.fromtimestamp(os.path.getmtime(variants_path)).strftime("%Y-%m-%d")
        title = variants[0]["title"] if variants else name
        periods.append({
            "id": name,
            "source": name + ".mp4",
            "title": title,
            "created": created,
            "variants": variants,
        })
    return periods


def load_existing():
    if os.path.isfile(DATA_FILE):
        try:
            with open(DATA_FILE, encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:  # noqa: BLE001
            print(f"[warn] 读取既有 videos.json 失败，将重建: {e}", file=sys.stderr)
    return None


def merge(existing, periods):
    """增量合并: 已存在变体保留人工维护字段，新变体用默认。"""
    if not existing:
        return {
            "meta": {
                "name": "短视频矩阵发布管理",
                "updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "accounts": [
                    {"id": aid, "phone": "", "platforms": list(PLATFORMS)}
                    for aid in ACCOUNT_IDS
                ],
                "schedule_rules": dict(DEFAULT_RULES),
            },
            "periods": periods,
        }

    old_by_period = {p["id"]: p for p in existing.get("periods", [])}
    for p in periods:
        old = old_by_period.get(p["id"])
        if not old:
            continue
        old_by_var = {v["id"]: v for v in old.get("variants", [])}
        for v in p["variants"]:
            ov = old_by_var.get(v["id"])
            if not ov:
                continue
            for field in ("status", "platform", "scheduled_at", "published_at", "url"):
                if ov.get(field):
                    v[field] = ov[field]

    meta = existing.get("meta", {})
    meta["updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    # 账号列表: 补齐新增账号字段(如 phone)，保留页面改过的手机号
    old_accounts = {a["id"]: a for a in meta.get("accounts", [])}
    accounts = []
    for aid in ACCOUNT_IDS:
        oa = old_accounts.get(aid, {})
        accounts.append({
            "id": aid,
            "phone": oa.get("phone", ""),
            "platforms": oa.get("platforms") or list(PLATFORMS),
        })
    meta["accounts"] = accounts
    # 只保留新规则 key（旧 key 自动丢弃），页面/算法读新 key
    meta["schedule_rules"] = {k: (meta.get("schedule_rules", {}).get(k) or v)
                              for k, v in DEFAULT_RULES.items()}
    return {"meta": meta, "periods": periods}


def main():
    dry = "--dry" in sys.argv
    periods = scan_periods()
    if not periods:
        print("未在 out/ 下发现任何流水线产出素材目录（需含 variants.json + release_diff/ 或 release_bgm/ 或 release/）")
        return 1
    existing = None if dry else load_existing()
    data = merge(existing, periods)

    print(f"发现 {len(periods)} 期素材: {', '.join(p['id'] for p in periods)}")
    total = sum(len(p["variants"]) for p in periods)
    print(f"变体总数: {total}（每期 {total // len(periods) if periods else 0} 个）")
    if dry:
        print("(dry-run，未写文件)")
        return 0
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"已写入 {DATA_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
