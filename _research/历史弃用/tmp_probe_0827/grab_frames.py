# -*- coding: utf-8 -*-
import subprocess, os, sys
sys.stdout.reconfigure(encoding='utf-8')
v = r'C:/Users/rocky/AppData/Roaming/reasonix/global-workspace/RealRecordMatrix/out/20260827_1/release_diff/variant1.mp4'
tmp = r'C:/Users/rocky/AppData/Roaming/reasonix/global-workspace/_tmp_probe'
for t, name in [(0.5, 'c_cover'), (3.0, 'c_3s'), (8.0, 'c_trans')]:
    out = os.path.join(tmp, name + '.jpg')
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-ss', str(t), '-i', v, '-frames:v', '1', out], check=True)
    print('saved', name)
