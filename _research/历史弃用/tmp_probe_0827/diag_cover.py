# -*- coding: utf-8 -*-
"""对比 20260827_1 与 20260826_1 封面 PNG：文字可读性诊断。
检测：封面图尺寸、文字区域对比度、是否存在文字贴边/截断风险。
用图像分辨率 + 亮度分布 + 四周边缘是否被背景吞没来辅助判。"""
import sys, os
from PIL import Image
import numpy as np
sys.stdout.reconfigure(encoding='utf-8')

base = r'C:/Users/rocky/AppData/Roaming/reasonix/global-workspace/RealRecordMatrix/out'
cases = [
    ('20260827_1(本次-默认夜景降级)', '20260827_1/release/covers/variant1_cover_cover.png'),
    ('20260826_1(上一单-独立背景)', '20260826_1/release/covers/variant1_cover_cover.png'),
]

def analyze(path):
    im = Image.open(path).convert('RGB')
    w, h = im.size
    arr = np.asarray(im).astype('float32')
    # 全局亮度
    lum = arr.mean(axis=2)
    # 分块亮度（中央文字区 vs 四边背景）
    H = lum.shape[0]
    top = lum[:int(H*0.2)].mean()
    mid = lum[int(H*0.35):int(H*0.65)].mean()
    bottom = lum[int(H*0.75):].mean()
    # 是否有纯黑/深色块（文字暗化区）
    dark_ratio = (lum < 40).mean()
    # 四周边缘亮度（判断背景是否吞字）
    edge = float(np.concatenate([lum[0], lum[-1], lum[:,0], lum[:,-1]]).mean())
    return dict(size=(w,h), top=round(top,1), mid=round(mid,1), bottom=round(bottom,1),
                dark_ratio=round(dark_ratio,3), edge=round(edge,1))

for name, rel in cases:
    p = os.path.join(base, rel)
    if not os.path.exists(p):
        print(f'[{name}] 缺失 {rel}'); continue
    print(f'=== {name} ===  {rel}')
    a = analyze(p)
    for k, v in a.items():
        print(f'  {k}: {v}')
