# 短视频矩阵管理页 · 已部署到 47.121.29.133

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
