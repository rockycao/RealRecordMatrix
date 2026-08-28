# -*- coding: utf-8 -*-
"""诊断 20260827_1（1080x1920 默认夜景降级） vs 20260826_1（544x960 独立背景）的封面排版/可读性差异。
抓首帧 + 封面 PNG 分析亮度分布与文字区域。"""
import sys, os, subprocess
from PIL import Image
import numpy as np
sys.stdout.reconfigure(encoding='utf-8')
base = r'C:/Users/rocky/AppData/Roaming/reasonix/global-workspace/RealRecordMatrix/out'
tmp = r'C:/Users/rocky/AppData/Roaming/reasonix/global-workspace/_tmp_probe'

def grab(video, name):
    out = os.path.join(tmp, name + '.jpg')
    subprocess.run(['ffmpeg','-y','-loglevel','error','-ss','0.4','-i',video,'-frames:v','1',out],check=True)
    return out

def stats(name, path):
    im = Image.open(path).convert('L').resize((120,214))
    a = np.asarray(im).astype(float)
    # 中央主标题区（约垂直40-55%）
    mid = a[int(214*0.38):int(214*0.58)].mean()
    # 整体
    return round(a.mean(),1), round(mid,1)

cases = [
    ('20260827_1 首帧(1080x1920默认夜景)', base+'/20260827_1/release_diff/variant1.mp4'),
    ('20260826_1 首帧(544x960独立背景)',   base+'/20260826_1/release_diff/variant1.mp4'),
]
for name, v in cases:
    if not os.path.exists(v):
        print(f'[missing] {v}'); continue
    p = grab(v, name[:12])
    ov, mid = stats(name, p)
    im = Image.open(p)
    print(f'=== {name}')
    print(f'  尺寸={im.size}, 整体亮度={ov}, 标题区亮度={mid}')
