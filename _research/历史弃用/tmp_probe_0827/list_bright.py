# -*- coding: utf-8 -*-
import os, sys
from PIL import Image
import numpy as np
sys.stdout.reconfigure(encoding='utf-8')
d = r'D:/Workspace/operation/ZGM/cover'
used = {'suju-foto-sunflowe.jpg', 'engin_akyurt-ocean-4346631.jpg', 'R-C1233.jpg'}
for f in sorted(os.listdir(d)):
    if not f.lower().endswith(('.jpg', '.png', '.jpeg')):
        continue
    if f in used or f.startswith('cover_bg'):
        continue
    p = os.path.join(d, f)
    try:
        im = Image.open(p).convert('L')
        lum = float(np.asarray(im).mean())
        if lum > 95:
            print(f'{lum:.0f}  {f}  {Image.open(p).size}')
    except Exception:
        pass
