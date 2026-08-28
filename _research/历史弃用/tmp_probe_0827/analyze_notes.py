# -*- coding: utf-8 -*-
"""分析：20260821_2 现有 notes.json / blocks.json 的结构，供全自动编排脚本参照生成。"""
import json, sys, os, glob
sys.stdout.reconfigure(encoding='utf-8')
base = r'C:/Users/rocky/AppData/Roaming/reasonix/global-workspace/RealRecordMatrix/out'
# 找有 notes.json 的素材
for mat in os.listdir(base):
    np = os.path.join(base, mat, 'notes.json')
    bp = os.path.join(base, mat, 'blocks.json')
    if os.path.exists(np):
        print('==== 素材:', mat, '====')
        with open(np, encoding='utf-8') as f:
            notes = json.load(f)
        print(f'  notes.json: {len(notes)} 条')
        if notes:
            print('  第1条结构:', json.dumps(notes[0], ensure_ascii=False)[:300])
            # 打印所有 kind 分类
            kinds = {}
            for n in notes:
                k = n.get('kind', 'normal')
                kinds[k] = kinds.get(k, 0) + 1
            print('  kind 分布:', kinds)
        if os.path.exists(bp):
            with open(bp, encoding='utf-8') as f:
                b = json.load(f)
            blks = b.get('blocks', [])
            print(f'  blocks.json: {len(blks)} 块, 字段={list(blks[0].keys()) if blks else []}')
            print('  第1块:', json.dumps(blks[0], ensure_ascii=False)[:300] if blks else '空')
