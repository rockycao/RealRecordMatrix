#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""最近访问城市表：解析 conv.log（combined）-> dbip 城市库 -> 按城市聚合 -> cities.html
用法: python3 /root/gen_cities.py
输出: /var/www/goaccess/cities.html（stats.cyberverses.cn/cities.html）
"""
import os
import re
import datetime
import maxminddb

LOG = "/var/lib/goaccess/conv.log"
MMDB = "/etc/goaccess/dbip-city-lite.mmdb"
OUT = "/var/www/goaccess/cities.html"
MAX_ROWS = 50

LINE_RE = re.compile(r'^([\d\.:a-fA-F]+) - - \[([^\]]+)\] "([^"]*)" (\d{3}) (\d+)')

def fmt_last(tstr):
    """31/May/2026:14:44:12 +0800 -> 2026-05-31 14:44"""
    m = re.match(r'(\d{2})/(\w{3})/(\d{4}):(\d{2}):(\d{2})', tstr)
    if not m:
        return tstr[:16]
    dd, mon, yy, hh, mm = m.groups()
    monmap = {"Jan": "01", "Feb": "02", "Mar": "03", "Apr": "04", "May": "05", "Jun": "06",
              "Jul": "07", "Aug": "08", "Sep": "09", "Oct": "10", "Nov": "11", "Dec": "12"}
    return f"{yy}-{monmap.get(mon, '??')}-{dd} {hh}:{mm}"

def city_of(reader, ip):
    try:
        rec = reader.get(ip)
    except Exception:
        return "", ""
    if not rec:
        return "", ""
    # 兼容多种 schema
    country = city = ""
    c = rec.get("country") or {}
    if isinstance(c, dict):
        iso = c.get("iso_code") or c.get("iso") or ""
        names = c.get("names") or {}
        country = iso or (names.get("zh-CN") or names.get("en") or "" if isinstance(names, dict) else "")
    elif isinstance(c, str):
        country = c
    ci = rec.get("city") or {}
    if isinstance(ci, dict):
        names = ci.get("names") or {}
        city = names.get("zh-CN") or names.get("en") or "" if isinstance(names, dict) else ""
        if not city:
            city = ci.get("name") or ""
    elif isinstance(ci, str):
        city = ci
    return country, city


def main():
    if not os.path.isfile(LOG) or not os.path.isfile(MMDB):
        print("缺日志或 mmdb")
        return 1
    reader = maxminddb.open_database(MMDB)
    cities = {}  # (city, country) -> {"hits":, "ips":set, "last":ts}
    with open(LOG, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = LINE_RE.match(line.strip())
            if not m:
                continue
            ip = m.group(1)
            tstr = m.group(2)
            country, city = city_of(reader, ip)
            if not city:
                continue
            key = (city, country)
            item = cities.setdefault(key, {"hits": 0, "ips": set(), "last": ""})
            item["hits"] += 1
            item["ips"].add(ip)
            item["last"] = max(item["last"], tstr) if item["last"] else tstr
    reader.close()

    rows = sorted(cities.items(), key=lambda kv: -kv[1]["hits"])[:MAX_ROWS]
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    trs = []
    for i, ((city, country), st) in enumerate(rows, 1):
        trs.append(
            f"<tr><td>{i}</td><td>{city}</td><td>{country}</td>"
            f"<td>{st['hits']}</td><td>{len(st['ips'])}</td>"
            f"<td>{fmt_last(st['last'])}</td></tr>"
        )
    html = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>最近访问城市 · 访问统计</title>
<style>
body{{background:#14161b;color:#e8eaf0;font-family:"Microsoft YaHei",system-ui,sans-serif;margin:0;padding:24px}}
h1{{color:#d4af37;font-size:20px;margin:0 0 6px}}
.sub{{color:#8b93a5;font-size:12px;margin-bottom:16px}}
table{{width:100%;border-collapse:collapse;font-size:13px;background:#1a1e26;border-radius:8px;overflow:hidden}}
th,td{{padding:9px 12px;text-align:left;border-bottom:1px solid #2a2f3b}}
th{{color:#8b93a5;font-weight:normal;font-size:12px;background:#222733}}
tr:hover td{{background:#232836}}
.num{{color:#d4af37}}
a{{color:#4f8cff;text-decoration:none;font-size:12px}}
</style></head><body>
<h1>🌏 最近访问城市</h1>
<div class="sub">生成时间 {now} · 按访问量排名 · 数据源 dbip-city-lite + Caddy 访问日志（每小时更新）</div>
<table>
<tr><th>#</th><th>城市</th><th>国家</th><th>访问量</th><th>独立 IP</th><th>最近访问</th></tr>
{''.join(trs)}
</table>
<p><a href="./">← 返回完整统计报告</a></p>
</body></html>"""
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"cities.html 已生成: {len(rows)} 个城市")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
