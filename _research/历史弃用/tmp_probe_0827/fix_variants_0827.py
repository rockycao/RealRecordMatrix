# -*- coding: utf-8 -*-
"""按 yuwen-publish-precheck 结论修复 20260827_1 variants.json。
素材事实：山东大哥逾期后，信用卡销户、网贷平了、征信记录更新，正向记录（感谢）。
越界词全面清除：征信修复/信用修复(F05)、神秘操作/谁还的/背后/真相/震惊/黑幕/大起底(G11)、
国家机关/感谢党(涉政)、信用卡诈骗/欠款维权(敏感)。
保意修复：保留"逾期/销户/网贷平了/记录更新/呆账数字"事实钩子，去掉捏造悬念与未证实归因。
标题去重。"""
import json, sys
sys.stdout.reconfigure(encoding="utf-8")

P = r"C:/Users/rocky/AppData/Roaming/reasonix/global-workspace/RealRecordMatrix/out/20260827_1/variants.json"
with open(P, encoding="utf-8") as f:
    vs = json.load(f)
by = {x["variant"]: x for x in vs}

# v1（号1·正向）
v1 = by[1]
v1["cover"] = {"title": "逾期后销户，网贷也平了！", "subtitle": "记录一笔真实的还款清算"}
v1["topics"] = ["#逾期处理", "#网贷清零", "#信用卡销户", "#真实记录", "#个人经历"]
v1["transitions"] = [
    {"position": 0, "text": "来，看看这份征信记录"},
    {"position": 1, "text": "2026年最新版，接着往下看"},
    {"position": 4, "text": "全是呆账？别急，往下有反转"},
    {"position": 5, "text": "小额也平了，记录在更新"},
    {"position": 6, "text": "各行情况不同，但都在清"},
]
v1["disclaimer"] = "本视频为个人真实界面记录分享，不构成任何借贷、还款或投资建议。所涉数据以官方渠道为准。"

# v2（号1·陈述）
v2 = by[2]
v2["cover"] = {"title": "信用卡销户，网贷一笔清了", "subtitle": "逾期后的真实记录"}
v2["topics"] = ["#信用卡销户", "#网贷结清", "#逾期处理", "#真实记录"]
v2["transitions"] = [
    {"position": 0, "text": "这份征信报告，有点长"},
    {"position": 2, "text": "信用卡呆账，看怎么处理的"},
]
v2["disclaimer"] = "本视频为个人真实界面记录分享，不构成任何借贷、还款或投资建议。所涉数据以官方渠道为准。"

# v3（号1·正向，去征信修复）
v3 = by[3]
v3["cover"] = {"title": "呆账130万，记录却更新了", "subtitle": "逾期销户后，网贷也平了"}
v3["topics"] = ["#呆账处理", "#网贷清零", "#信用卡销户", "#真实记录", "#个人经历"]
v3["transitions"] = [
    {"position": 0, "text": "全是呆账？看，记录在更新"},
    {"position": 3, "text": "信用卡也处理了，继续看"},
]
v3["disclaimer"] = "本视频为个人真实界面记录分享，不构成任何借贷、还款或投资建议。所涉数据以官方渠道为准。"

# v4（号2·去神秘/谁还的）
v4 = by[4]
v4["cover"] = {"title": "征信百万呆账，怎么处理的", "subtitle": "逾期后销户清账的真实界面"}
v4["topics"] = ["#征信报告", "#呆账处理", "#信用卡销户", "#信用记录", "#真实记录"]
v4["transitions"] = [
    {"position": 0, "text": "这份征信报告，信息量不小"},
    {"position": 4, "text": "呆账这么多，看怎么清的"},
]
v4["disclaimer"] = "本视频为个人真实界面记录分享，不构成任何借贷、还款或投资建议。如有贷款疑问，请咨询正规金融机构。"

# v5（号2·去神秘操作/谁干的）
v5 = by[5]
v5["cover"] = {"title": "130万呆账，记录在更新", "subtitle": "网贷平了、信用卡销户的实录"}
v5["topics"] = ["#呆账处理", "#网贷清零", "#信用卡销户", "#真实记录", "#个人经历"]
v5["transitions"] = [
    {"position": 0, "text": "查征信，看到记录在变"},
    {"position": 5, "text": "小额呆账也在清，接着看"},
]
v5["disclaimer"] = "本视频为个人真实界面记录分享，不构成任何借贷、还款或投资建议。如有贷款疑问，请咨询正规金融机构。"

# v6（号2·去真相震惊/偷偷用/诈骗）
v6 = by[6]
v6["cover"] = {"title": "130万呆账怎么清的？", "subtitle": "逾期销户后的征信记录实录"}
v6["topics"] = ["#呆账处理", "#网贷清零", "#信用卡销户", "#真实记录", "#个人经历"]
v6["transitions"] = [
    {"position": 0, "text": "年交两万多的卡，看处理结果"},
    {"position": 6, "text": "房贷记录也在变，接着看"},
]
v6["disclaimer"] = "本视频为个人真实界面记录分享，不构成任何借贷、还款或投资建议。如有贷款疑问，请咨询正规金融机构。"

# v7（号3·去细思极恐/钱去哪）
v7 = by[7]
v7["cover"] = {"title": "130万呆账，清账实录", "subtitle": "一个人20年的征信记录更新"}
v7["topics"] = ["#征信呆账", "#信用记录", "#呆账处理", "#个人经历", "#真实记录"]
v7["transitions"] = [
    {"position": 0, "text": "这份征信记录，内容不少"},
    {"position": 7, "text": "年交两万多，看记录怎么变"},
]
v7["disclaimer"] = "本视频为个人真实界面记录分享，不构成任何借贷、还款或投资建议。所涉数据以官方渠道为准。"

# v8（号3·去国家机关玩笑/信用修复/欠款维权）
v8 = by[8]
v8["cover"] = {"title": "130万呆账，记录一笔笔在更新", "subtitle": "逾期销户后的真实征信界面"}
v8["topics"] = ["#征信呆账", "#信用记录", "#呆账处理", "#真实记录", "#个人经历"]
v8["transitions"] = [
    {"position": 0, "text": "这份征信记录，看着信息不少"},
    {"position": 1, "text": "别急，看看具体怎么处理的"},
    {"position": 2, "text": "记录在更新，往下看"},
    {"position": 8, "text": "日期对不上？看记录怎么变的"},
]
v8["disclaimer"] = "本视频为个人真实界面记录分享，不构成任何借贷、还款或投资建议。所涉数据以官方渠道为准。"

# v9（号3·去黑幕大起底/金融风险）
v9 = by[9]
v9["cover"] = {"title": "130万呆账怎么清的？实录", "subtitle": "逾期销户后网贷平了的真实记录"}
v9["topics"] = ["#征信", "#呆账处理", "#网贷清零", "#个人信用", "#真实记录"]
v9["transitions"] = [
    {"position": 0, "text": "这份征信报告，信息量不小"},
    {"position": 9, "text": "房贷记录也变了，接着看"},
    {"position": 11, "text": "记录在变，往下看"},
    {"position": 12, "text": "时间对不上？看记录更新"},
    {"position": 13, "text": "逾期这么多，看怎么清的"},
]
v9["disclaimer"] = "本视频为个人真实界面记录分享，不构成任何借贷、还款或投资建议。所涉数据以官方渠道为准。"

with open(P, "w", encoding="utf-8") as f:
    json.dump(vs, f, ensure_ascii=False, indent=2)

# 标题去重检查
titles = [(x["variant"], x["cover"]["title"]) for x in vs]
seen = {}
for n, t in titles:
    seen.setdefault(t, []).append(n)
print("=== 修复后 9 标题 ===")
for n, t in titles:
    print(f"  v{n}: {t}")
print("=== 重复 ===")
dup = False
for t, ns in seen.items():
    if len(ns) > 1:
        dup = True
        print(f"  DUPLICATE [{t}]: v{','.join(map(str, ns))}")
if not dup:
    print("  无重复")
