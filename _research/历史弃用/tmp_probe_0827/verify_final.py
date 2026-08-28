# -*- coding: utf-8 -*-
import subprocess, os, sys
sys.stdout.reconfigure(encoding='utf-8')
from PIL import Image
import numpy as np
v = r'C:/Users/rocky/AppData/Roaming/reasonix/global-workspace/RealRecordMatrix/out/20260827_1/release_diff/variant1.mp4'
out = r'C:/Users/rocky/AppData/Roaming/reasonix/global-workspace/_tmp_probe/final_firstframe.jpg'
subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-ss', '0.4', '-i', v, '-frames:v', '1', out], check=True)
im = Image.open(out).convert('L')
arr = np.asarray(im).astype(float)
print('release_diff final first frame:')
print('  overall:', round(arr.mean(), 1))
mid = arr[int(len(arr) * 0.38):int(len(arr) * 0.58)].mean()
print('  title_area:', round(mid, 1))
# audio check
r = subprocess.run(['ffprobe', '-v', 'error', '-show_streams', '-of', 'json', v], capture_output=True, text=True)
import json
j = json.loads(r.stdout)
for s in j['streams']:
    if s['codec_type'] == 'audio':
        print('  audio:', s['codec_name'], 'channels', s.get('channels'), 'rate', s.get('sample_rate'))
