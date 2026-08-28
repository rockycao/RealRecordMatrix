# -*- coding: utf-8 -*-
"""
make_deploy_package.py — 生成"短视频矩阵管理页"部署包，上传到 47.121.29.133 Caddy 静态站

用法:
    python make_deploy_package.py              # 生成 deploy/ 部署包（页面+数据+封面，不含成片）
    python make_deploy_package.py --with-videos  # 额外把 file 指向的成片 mp4 复制进包（首次全量/换素材）
    python make_deploy_package.py --zip        # 额外打一个 deploy/matrix-site.zip

产物:
    deploy/matrix-site/matrix.html             # 管理页
    deploy/matrix-site/videos.json             # 发布数据（含文案全文）
    deploy/matrix-site/out/<素材>/release/covers/*.png   # 封面缩略图（按原相对路径）
    deploy/matrix-site/out/<素材>/<release_diff|release>/*.mp4  # 成片（仅 --with-videos）
    deploy/Caddyfile.matrix                    # Caddy 配置片段（basic_auth 密码访问）
    deploy/README.md                           # 部署/更新步骤

日常更新（改状态/排期）传页面+数据即可；成片内容不变，无需重传。
"""
import json
import os
import shutil
import sys
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
DEPLOY = os.path.join(ROOT, "deploy")
SITE = os.path.join(DEPLOY, "matrix-site")


def main():
    make_zip = "--zip" in sys.argv
    with_videos = "--with-videos" in sys.argv
    if os.path.isdir(SITE):
        shutil.rmtree(SITE)
    os.makedirs(SITE, exist_ok=True)

    # 1) 页面 + 数据
    shutil.copy2(os.path.join(ROOT, "matrix.html"), os.path.join(SITE, "matrix.html"))
    shutil.copy2(os.path.join(ROOT, "videos.json"), os.path.join(SITE, "videos.json"))

    # 2) 封面（保留 out/<素材>/release/covers/ 相对路径，页面缩略图可用）
    data = json.load(open(os.path.join(ROOT, "videos.json"), encoding="utf-8"))
    covers = 0
    for p in data["periods"]:
        for v in p["variants"]:
            rel = v.get("cover", "")
            if not rel:
                continue
            src = os.path.join(ROOT, "out", p["id"], rel)  # cover 路径相对 out/<素材>/
            if os.path.isfile(src):
                dst = os.path.join(SITE, "out", p["id"], rel)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst)
                covers += 1

    # 2b) 成片（可选 --with-videos：把 file 指向的 mp4 也复制进包，供首次全量部署/换素材）
    videos = 0
    if with_videos:
        for p in data["periods"]:
            for v in p["variants"]:
                rel = v.get("file", "")
                if not rel:
                    continue
                src = os.path.join(ROOT, "out", p["id"], rel)  # file 路径相对 out/<素材>/
                if os.path.isfile(src):
                    dst = os.path.join(SITE, "out", p["id"], rel)
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    shutil.copy2(src, dst)
                    videos += 1

    # 3) Caddyfile 配置片段（basic_auth + browse 目录浏览，与已部署到 s.cyberverses.cn 的版本一致）
    caddy = """# —— Caddy 配置片段（已部署到 47.121.29.133 /etc/caddy/Caddyfile，2026-08-16）——
# 在 s.cyberverses.cn 站点块内（root /var/www 之后）插入：
#
    @matrix {
        path /matrix/*
    }
    handle @matrix {
        basic_auth {
            rocky $2a$14$IvhSGsiUurXl.JGhmWhvyeKDgOHxZblPNkdC99s6CZ4td03EQLA42
        }
        file_server browse
    }
#
# browse = 目录浏览模式：登录后访问 https://s.cyberverses.cn/matrix/out/ 可层层点进目录下载视频；
# 未登录一律 401（已验证）。
# 改密码：服务器上执行 caddy hash-password --plaintext '新密码'，替换上面的 $2a$... 后
#   caddy validate --config /etc/caddy/Caddyfile && systemctl reload caddy
"""
    with open(os.path.join(DEPLOY, "Caddyfile.matrix"), "w", encoding="utf-8") as f:
        f.write(caddy)

    # 4) README
    readme = """# 短视频矩阵管理页 · 已部署到 47.121.29.133

## 访问
- 地址：https://s.cyberverses.cn/matrix/matrix.html
- 用户名：rocky
- 密码：见本地记录（部署时生成，改密码见 Caddyfile.matrix 说明）
- 服务器文件位置：/var/www/matrix/（matrix.html + videos.json + out/*/release/covers/）

## 更新（每次改完状态/排期后）
1. 本地：`python make_deploy_package.py` 重新生成 deploy/matrix-site/
2. 上传：WinSCP（133.ppk）把 deploy/matrix-site/ 下所有内容覆盖上传到 /var/www/matrix/
3. 手机/电脑访问上面地址即可看到最新排期与文案

注意：本地 videos.json 是唯一数据源；页面改完先「导出 videos.json」保存，再打包上传。

## 成片分享（PicoShare）
- 每期差异化成片在本地 out/<素材>/release_diff/*.mp4
- 用 PicoShare 上传得分享链接，填到管理页对应变体「链接」列，手机下载后发布

## 隐私
videos.json 含手机号，/matrix/* 子路径已加 basic_auth 密码保护；公网必须保留该保护。
"""
    with open(os.path.join(DEPLOY, "README.md"), "w", encoding="utf-8") as f:
        f.write(readme)

    total_mb = 0
    for root_dir, _, files in os.walk(SITE):
        for fn in files:
            total_mb += os.path.getsize(os.path.join(root_dir, fn))
    print(f"部署包已生成：deploy/（{total_mb / 1e6:.1f}MB，{covers} 张封面" +
          (f"，{videos} 个成片" if with_videos else "") + ")")
    print("  matrix-site/matrix.html + videos.json + out/*/release/covers/")
    print("  Caddyfile.matrix（basic_auth 配置片段）+ README.md（部署/更新步骤）")

    if make_zip:
        zpath = os.path.join(DEPLOY, "matrix-site.zip")
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
            for root_dir, _, files in os.walk(SITE):
                for fn in files:
                    full = os.path.join(root_dir, fn)
                    z.write(full, os.path.relpath(full, SITE))
        print(f"  已打包: matrix-site.zip")
    return 0


if __name__ == "__main__":
    sys.exit(main())
