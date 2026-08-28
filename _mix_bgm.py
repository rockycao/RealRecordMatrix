# -*- coding: utf-8 -*-
"""BGM 混音（人工定稿，长期采用）：
- BGM 源：BGM_摆动版_4.5s（左右摆动已内置）。
- 从「高光片段」切入：用 ../bgm_highlight.json 的 start 秒，`-ss start -stream_loop -1` 起步；
  无高光条目的 BGM 从头开始。
- 极简混音：原声100% + BGM(vol 0.5, 淡入0.8s) 直接 amix，NO aeval、NO sidechaincompress。
输入：release/（desync 前置后 compose 产出的差异化净片）→ 输出 release_diff/（最终发布版）。"""
import os, sys, json, shutil, subprocess
sys.stdout.reconfigure(encoding='utf-8')
FF = "ffmpeg"
ws = os.path.dirname(os.path.abspath(__file__))
d = os.path.join(ws, 'out', '20260828')
rel_dir = os.path.join(d, 'release')       # 差异化净片（desync前置+compose产出）
diffd = os.path.join(d, 'release_diff')    # 最终发布版
bgmdir = os.path.join(os.path.dirname(ws), 'BGM_摆动版_4.5s')
hlpath = os.path.join(os.path.dirname(ws), 'bgm_highlight.json')

BGM_LEVEL = 0.5     # 摆动版BGM 垫底音量
FADE_IN = 0.8

# 高光起点：键=原始BGM basename -> start 秒
HL = {}
if os.path.exists(hlpath):
    try:
        raw = json.load(open(hlpath, encoding='utf-8'))
        HL = {os.path.basename(str(k)): v.get('start', 0.0) for k, v in raw.items()}
    except Exception as e:
        print('高光载入失败:', e)

bgms = sorted([f for f in os.listdir(bgmdir) if f.endswith('_摆动4s.m4a')])
if not bgms:
    sys.exit('无摆动版 BGM')
print('摆动版 BGM:', len(bgms), '首；高光条目:', len(HL))

def high_start(f):
    orig = f.replace('_摆动4s.m4a', '.m4a')   # 还原原始BGM basename
    return float(HL.get(orig, 0.0) or 0.0)

def build_fc():
    return (
        "[0:a]aformat=channel_layouts=stereo,volume=1.0[orig];"
        f"[1:a]aformat=channel_layouts=stereo,volume={BGM_LEVEL},afade=in:st=0:d={FADE_IN}[bgm];"
        "[orig][bgm]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[out]"
    )

def probe_dur(p):
    r = subprocess.run(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",p], capture_output=True, text=True)
    try: return float(r.stdout.strip())
    except: return None

def mix_one(src, bgm_ascii, start, dst, dur):
    cmd = [FF,'-hide_banner','-y','-i', src]
    if start and start > 0.1:
        cmd += ['-ss', f'{start}', '-stream_loop', '-1', '-i', bgm_ascii]
    else:
        cmd += ['-stream_loop', '-1', '-i', bgm_ascii]
    cmd += ['-filter_complex', build_fc(),
            '-map','0:v','-map','[out]','-c:v','copy','-c:a','aac','-b:a','192k','-ar','44100']
    if dur: cmd += ['-t', '%.2f' % dur]
    cmd += [dst]
    r = subprocess.run(cmd, capture_output=True)
    return r.returncode, (r.stderr or b'')[-400:].decode('utf-8','ignore')

# 源 = release/（差异化净片）；输出 diffd（release_diff 最终发布版）
os.makedirs(diffd, exist_ok=True)
variants = sorted(f for f in os.listdir(rel_dir) if f.startswith('variant') and f.endswith('.mp4'))
rel_files = variants

# 预复制 BGM 为 ASCII 名，规避 Windows 下 ffmpeg/文件路径对中文名的编码问题
ascii_dir = os.path.join(d, '_bgm_ascii')
os.makedirs(ascii_dir, exist_ok=True)
ascii_pool = []
for k, name in enumerate(bgms):
    dst_a = os.path.join(ascii_dir, f'bgm{k+1}.m4a')
    shutil.copy2(os.path.join(bgmdir, name), dst_a)
    ascii_pool.append(dst_a)
print('已准备 ASCII BGM 池:', len(ascii_pool))

for i, f in enumerate(variants):
    bgm = ascii_pool[i % len(ascii_pool)]
    bgm_name = bgms[i % len(bgms)]
    start = high_start(bgm_name)
    src = os.path.join(rel_dir, f) if rel_files else os.path.join(diffd, f)
    if not os.path.exists(src):
        print(f'  !! 缺源 {f}'); continue
    dur = probe_dur(src)
    dst = os.path.join(diffd, f)
    tmp = dst + '.tmp.mp4'
    rc, err = mix_one(src, bgm, start, tmp, dur)
    if rc != 0:
        print(f'  [{i+1}/{len(variants)}] {f} 失败: {err[-300:]}')
        if os.path.exists(tmp): os.remove(tmp)
        continue
    os.replace(tmp, dst)
    print(f'  [{i+1}/{len(variants)}] {f} <- {bgm_name} 高光@{start:g}s')
print('BGM 混音完成（高光切入 + 极简叠加，release_diff/ = 最终发布版）')
