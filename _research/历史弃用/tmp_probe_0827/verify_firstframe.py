# -*- coding: utf-8 -*-
import subprocess, os, sys
sys.stdout.reconfigure(encoding='utf-8')
from PIL import Image
import numpy as np
v = r'C:/Users/rocky/AppData/Roaming/reasonix/global-workspace/RealRecordMatrix/out/20260827_1/release/variant1.mp4'
out = r'C:/Users/rocky/AppData/Roaming/reasonix/global-workspace/_tmp_probe/new_firstframe.jpg'
subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-ss', '0.4', '-i', v, '-frames:v', '1', out], check=True)
im = Image.open(out).convert('L')
arr = np.asarray(im).astype(float)
ov = arr.mean()
mid = arr[int(len(arr) * 0.38):int(len(arr) * 0.58)].mean()
print('size:', Image.open(out).size)
print('overall_brightness:', round(ov, 1))
print('title_area_brightness:', round(mid, 1))
print('pass(>50):', ov > 50)
