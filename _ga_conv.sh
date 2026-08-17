#!/bin/bash
# 短视频矩阵站点访问统计（goaccess docker，每小时 cron 触发）· 中文界面
# 流程：conv.py 转 Apache combined（标准时间）-> goaccess %x 格式 + dbip GeoIP + zh_CN
python3 /root/_conv.py < /var/log/caddy/access.log > /var/lib/goaccess/conv.log 2>/dev/null
mkdir -p /var/www/goaccess
docker run --rm --entrypoint sh \
  -e LANG=zh_CN.UTF-8 \
  -v /var/lib/goaccess/conv.log:/srv/log/conv.log:ro \
  -v /etc/goaccess:/geo:ro \
  -v /var/www/goaccess:/out \
  allinurl/goaccess -c 'goaccess -f /srv/log/conv.log \
    --datetime-format="%d/%b/%Y:%H:%M:%S %z" \
    --log-format="%h - - [%x] \"%m %U %H\" %s %b \"%R\" \"%u\"" \
    --geoip-database=/geo/dbip-city-lite.mmdb \
    -o /out/index.html 2>&1 | tail -2'
cp -f /var/www/goaccess/index.html /var/www/goaccess/report.html
# 校验：Geo 定位条目数 + 中文界面
python3 - << 'PYEOF'
import re
d = open('/var/www/goaccess/index.html', encoding='utf-8', errors='replace').read()
m = re.findall(r'"country": "([A-Z]{2}) [^"]*"', d)
zh = "操作系统" in d or "访客" in d
print("GeoIP 定位条目:", len(m), "| 中文界面:", "是" if zh else "否")
PYEOF
