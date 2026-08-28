# -*- coding: utf-8 -*-
"""以正确 UTF-8 unicode 路径调用 pipeline 命令（Windows shell GBK 编码问题规避）。
用法: python _run_material.py <动作> [blocks_gap]   素材固定 20260828
"""
import sys, os
sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")
WS = os.path.dirname(os.path.abspath(__file__))
os.chdir(WS)
sys.path.insert(0, WS)
import pipeline

ACT = sys.argv[1]
VIDEO = r"D:\Workspace\operation\ZGM\_work\20260828.mp4"
print('目标素材:', VIDEO)

if ACT == 'transcribe':
    pipeline.cmd_transcribe(VIDEO)
elif ACT == 'chapters':
    pipeline.cmd_chapters(VIDEO)
elif ACT == 'merge':
    pipeline.cmd_merge(VIDEO)
elif ACT == 'blocks':
    pipeline.cmd_blocks(VIDEO, float(sys.argv[2]) if len(sys.argv) > 2 else 2.5)
elif ACT == 'generate':
    pipeline.cmd_generate(VIDEO)
elif ACT == 'render':
    pipeline.cmd_render(VIDEO)
elif ACT == 'compose':
    pipeline.cmd_compose(VIDEO)
elif ACT == 'covers':
    pipeline.cmd_covers(VIDEO)
elif ACT == 'desync':
    pipeline.cmd_desync(VIDEO)
elif ACT == 'annotate-web':
    pipeline.cmd_annotate_web(VIDEO)
else:
    print('未知动作:', ACT); sys.exit(2)
