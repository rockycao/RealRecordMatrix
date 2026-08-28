# -*- coding: utf-8 -*-
"""提取 20260827_1 修复后 variants.json 全部发布文案为 scan 稿件，并复检。"""
import json, sys, os, subprocess
sys.stdout.reconfigure(encoding='utf-8')

BASE = r'C:/Users/rocky/AppData/Roaming/reasonix/global-workspace/RealRecordMatrix/out/20260827_1'
with open(BASE + '/variants.json', encoding='utf-8') as f:
    variants = json.load(f)

lines = []
for v in variants:
    n = v['variant']
    c = v['cover']
    lines.append(f"[v{n} 标题] {c['title']}")
    lines.append(f"[v{n} 副标题] {c['subtitle']}")
    lines.append(f"[v{n} 话题] {' '.join(v['topics'])}")
    for t in v['transitions']:
        lines.append(f"[v{n} 承转] {t['text']}")
    lines.append(f"[v{n} 免责] {v['disclaimer']}")
    lines.append('')
draft = BASE + '/precheck_draft_fixed.txt'
open(draft, 'w', encoding='utf-8').write('\n'.join(lines))
print('written', draft)

exe = r'C:/Users/rocky/AppData/Roaming/reasonix/global-workspace/.reasonix/skills/yuwen-publish-precheck/scripts/scan.py'
r = subprocess.run([sys.executable, exe, '--file', draft, '--industry', 'finance'],
                   capture_output=True, text=True, encoding='utf-8', errors='replace')
print('===== scan 复检输出 =====')
print((r.stdout or r.stderr)[-2000:])
