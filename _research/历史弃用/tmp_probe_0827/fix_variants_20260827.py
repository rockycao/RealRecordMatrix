# -*- coding: utf-8 -*-
"""20260827_1 保意修复：按 yuwen-publish-precheck repair.md 流程，保钩子/数字/悬念，换掉越线框架（F05征信修复/G11神秘谁干的/涉政）。"""
import json, sys
sys.stdout.reconfigure(encoding='utf-8')

BASE = r'C:/Users/rocky/AppData/Roaming/reasonix/global-workspace/RealRecordMatrix/out/20260827_1'
V = BASE + '/variants.json'
with open(V, encoding='utf-8') as f:
    variants = json.load(f)

# 免责 3 套按手机号（金融模板）
DISCLAIMERS = {
    1: '本视频内容仅为个人经历分享，不构成任何借贷、还款或投资建议。',
    2: '视频中的贷款与还款信息来自个人真实界面记录，仅供参考学习，不构成任何财务建议。据此操作风险自担。',
    3: '本内容仅作信息展示，不引导任何还贷行为。如有贷款疑问，请咨询正规金融机构。理性消费，谨慎负债。',
}

# 每变体修复稿：保数字钩子 + 过程记录式框架，去掉 F05/G11/涉政
FIX = {
    1: {
        'title': '130万逾期记录，说没就没了？',
        'subtitle': '山东大哥征信实拍，逾期记录全平了',
        'topics': ['#征信报告', '#逾期记录', '#信用卡销户', '#真实录屏'],
        'transitions': {
            0: '查了下征信，好家伙，全是逾期！',
            1: '记录更新后，咋全平了？',
            4: '信用卡呆账，说没就没了',
            5: '5000块的也没了',
            6: '各银行记录，都干净了',
        },
    },
    2: {
        'title': '87万房贷逾期，记录真没了？',
        'subtitle': '信用卡销户、网贷平了，实拍记录',
        'topics': ['#征信报告', '#房贷', '#信用卡销户', '#网贷', '#真实记录'],
        'transitions': {
            0: '这征信报告，真够长的！',
            2: '信用卡逾期，后面全平了',
        },
    },
    3: {
        'title': '逾期记录全没了？我信了！',
        'subtitle': '20年征信，说更新就更新',
        'topics': ['#征信报告', '#逾期记录', '#个人信用', '#真实录屏'],
        'transitions': {
            0: '全是逾期？别急，往下看',
            3: '信用卡也中招，继续看',
        },
    },
    4: {
        'title': '130万逾期，真平了！',
        'subtitle': '点开征信一页页看，记录都在更新',
        'topics': ['#征信报告', '#逾期记录', '#金融知识', '#真实记录'],
        'transitions': {
            0: '这征信报告，看得人心里一紧',
            4: '全是逾期？后面全平了',
        },
    },
    5: {
        'title': '查征信，130万逾期全平了',
        'subtitle': '5000块小户也没了，记录更新实拍',
        'topics': ['#征信报告', '#逾期记录', '#个人记录', '#金融知识'],
        'transitions': {
            0: '查征信发现一堆逾期？',
            5: '5000块小户也没了',
        },
    },
    6: {
        'title': '信用卡逾期，说没就没了',
        'subtitle': '年交两万多，记录一页页平了',
        'topics': ['#征信报告', '#信用卡', '#逾期记录', '#真实录屏'],
        'transitions': {
            0: '年交两万多的信用卡，还在吗？',
            6: '房贷记录，也更新了',
        },
    },
    7: {
        'title': '20年征信记录，说更新就更新',
        'subtitle': '130万逾期，全平了！',
        'topics': ['#征信报告', '#逾期记录', '#个人财务', '#真实记录'],
        'transitions': {
            0: '这征信记录，确实够长',
            7: '年交两万多，记录更新了',
        },
    },
    8: {
        'title': '逾期全平了，记录更新实拍',
        'subtitle': '信用卡销户、网贷清零',
        'topics': ['#征信报告', '#信用卡销户', '#网贷', '#真实记录'],
        'transitions': {
            0: '这征信记录，信息量不小',
            1: '别急，看看具体咋回事',
            2: '单位栏，看看就好',
            8: '日期对不上？记录更新中',
        },
    },
    9: {
        'title': '130万逾期，说没就没了',
        'subtitle': '山东大哥征信实拍，全平了',
        'topics': ['#征信报告', '#逾期记录', '#个人信用', '#真实录屏'],
        'transitions': {
            0: '这征信报告，看得人揪心',
            9: '房贷逾期？后面对上了',
            11: '记录看着乱？再看一遍',
            12: '时间对不上，是更新中',
            13: '逾期记录，说没就没了',
        },
    },
}

for v in variants:
    n = v['variant']
    fix = FIX[n]
    c = v['cover']
    c['title'] = fix['title']
    c['subtitle'] = fix['subtitle']
    v['topics'] = fix['topics']
    phone = (n - 1) // 3 + 1
    v['disclaimer'] = DISCLAIMERS[phone]
    for t in v['transitions']:
        pos = t['position']
        if pos in fix['transitions']:
            t['text'] = fix['transitions'][pos]

with open(V, 'w', encoding='utf-8') as f:
    json.dump(variants, f, ensure_ascii=False, indent=2)
print('variants.json 已修复写回:', len(variants), '变体')

# 校验标题不重复
titles = [v['cover']['title'] for v in variants]
dup = [t for t in titles if titles.count(t) > 1]
print('标题重复:', dup if dup else '无')
