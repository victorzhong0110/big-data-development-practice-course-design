#!/usr/bin/env python3
"""Build the deterministic synthetic fixture used only for public UI tests.

All titles, users, ratings, model scores, timings and experiment numbers are
invented for layout/state verification. This file never reads private data.
"""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "fixtures" / "synthetic-snapshot.json"


def prefix_size(history_count):
    if history_count <= 20:
        return 10
    return 6 if history_count <= 50 else 7


def compose(fixed, learned, history_count):
    front = list(learned[:prefix_size(history_count)])
    selected = set(front)
    return (front + [mid for mid in fixed if mid not in selected])[:10]


MOVIES = [
    ("M001", "雨夜窗边", "Rainlit Window", 2000, ["剧情", "爱情"], 98, "一位录音师在雨夜重听旧磁带，循着窗边的灯光找回一段没有寄出的告白。", "林岚", [("沈禾", "录音师"), ("陈屿", "旧友"), ("顾南", "店长")], ["warm-duo", "warm-still-1", "warm-still-2", "warm-still-3"], "rain-window", "warm-duo", True),
    ("M002", "海边夏日", "Summer by the Sea", 2019, ["剧情", "青春"], 112, "三个少年在海边小镇度过最后一个夏天，潮水退去时他们决定各自出发。", "周潮", [("许麦", "阿远"), ("林栗", "小满"), ("贺川", "船长")], ["sea-summer", "poster-2", "poster-3"], "sea-summer", "sea-summer", False),
    ("M003", "城市夜行", "Night Transit", 2021, ["惊悚", "犯罪"], 124, "一名夜班司机接到无法取消的订单，穿过霓虹与高架，驶向城市未曾亮灯的角落。", "宋觉", [("季衡", "司机"), ("白露", "乘客"), ("冯远", "调度")], ["city-night", "poster-4", "poster-5"], "city-night", "city-night", False),
    ("M004", "霓虹港湾", "Neon Harbour", 2024, ["科幻", "爱情"], None, "港口城市以灯光为语言，一名维修工与一段旧式人工智能共同寻找消失的潮汐信号。", "叶蓝", [("苏禾", "维修工"), ("零号", "人工智能")], [], "poster-4", "poster-4", False),
    ("M005", "雾中车站", "Station in Fog", 2017, ["悬疑", "剧情"], 101, "清晨的支线车站被大雾封住，候车的人各自守着一个不能说的目的地。", "顾原", [("沈岚", "站务员"), ("陆行", "旅客")], ["poster-6", "poster-7", "poster-8"], None, None, False),
    ("M006", "夏日回声", "Echoes of Summer", 2018, ["爱情", "音乐"], 106, "旧琴房里总有人弹同一段旋律，两个错过彼此的人用一首歌重新对上了拍子。", "许声", [("荷风", "钢琴师"), ("江晚", "歌者")], ["poster-9", "poster-10", "poster-11"], "poster-9", "poster-9", False),
    ("M007", "夜班电台", "Night Shift Radio", 2020, ["剧情", "音乐"], 94, "凌晨两点的电台只播听众点给陌生人的歌，主播在来电里听见了自己的过去。", "程野", [("闻声", "主播"), ("阿洛", "导播")], ["poster-12", "poster-13"], "poster-12", "poster-12", False),
    ("M008", "山城来信", "Letters from the Hill", 2016, ["剧情", "家庭"], 115, "一封寄错地址的信，把分散在山城各处的家人重新叫回同一张饭桌。", "何山", [("周棠", "女儿"), ("老周", "父亲")], ["poster-14", "poster-15"], "poster-14", "poster-14", False),
    ("M009", "蓝色时刻", "Blue Hour", 2015, ["剧情", "爱情"], 100, "日落之后天完全黑之前的那二十分钟，两个人约定只在这一刻见面。", "林岚", [("沈禾", "摄影师"), ("季青", "编辑")], ["poster-16", "poster-17"], "poster-16", "poster-16", False),
    ("M010", "逆光旅人", "Traveller Against Light", 2022, ["冒险", "剧情"], 119, "一名地图测绘员带着旧相机徒步穿越高原，在逆光里记录正在消失的村庄。", "宋觉", [("陆原", "测绘员"), ("格桑", "向导")], ["poster-18", "poster-19"], "poster-18", "poster-18", False),
    ("M011", "木星之子", "Child of Jupiter", 2023, ["科幻", "冒险"], 132, "空间站最后一批少年在木星风暴来临前，决定把观测日志送回地球。", "叶蓝", [("岑星", "站长"), ("小岚", "学员")], ["poster-20", "poster-21"], "poster-20", "poster-20", False),
    ("M012", "慢车北行", "Northbound Slow Train", 2014, ["剧情", "公路"], 108, "一列逢站必停的慢车，载着刚辞职的年轻人穿过整片北方平原。", "何山", [("程北", "旅客"), ("列车长", "老郑")], ["poster-22", "poster-23"], "poster-22", "poster-22", False),
    ("M013", "猫与旧书", "The Cat and the Old Books", 2019, ["喜剧", "家庭"], 96, "旧书店老板收留了一只总把书签叼走的猫，也收留了整条街的故事。", "周潮", [("蓝姨", "店主"), ("小满", "常客")], ["poster-24", "poster-25"], "poster-24", "poster-24", False),
    ("M014", "无声剧场", "The Silent Theatre", 2013, ["悬疑", "惊悚"], 110, "废弃剧场夜里仍会亮起脚灯，守夜人发现每一场演出都少一个观众。", "顾原", [("白露", "守夜人"), ("季衡", "导演")], ["poster-26", "poster-27"], "poster-26", "poster-26", False),
    ("M015", "潮汐之间", "Between Tides", 2018, ["剧情", "爱情"], 104, "修船厂的女儿与远洋水手在潮汐表里约定归期，却总被季风改写。", "周潮", [("林栗", "船厂女儿"), ("贺川", "水手")], ["poster-28", "poster-29"], "poster-28", "poster-28", False),
    ("M016", "白昼梦境", "Daytime Reverie", 2021, ["奇幻", "剧情"], 117, "失眠者开始在白昼里看见别人的梦，她决定逐一归还。", "叶蓝", [("荷风", "失眠者"), ("陆行", "医生")], ["poster-30", "poster-31"], "poster-30", "poster-30", False),
    ("M017", "冬泳", "Winter Swim", 2020, ["剧情", "运动"], 99, "严寒的清晨，一群普通人跳进冰河，只为确认自己仍然能够向前。", "程野", [("苏禾", "教练"), ("老周", "队员")], ["poster-32", "poster-33"], "poster-32", "poster-32", False),
    ("M018", "星期天厨房", "Sunday Kitchen", 2017, ["喜剧", "家庭"], 103, "一家只在星期天营业的小馆子，每位客人只能点一道关于家的菜。", "何山", [("蓝姨", "主厨"), ("小满", "帮厨")], ["poster-34", "poster-35"], "poster-34", "poster-34", False),
    ("M019", "远山诊所", "Clinic in the Hills", 2022, ["剧情", "医疗"], 111, "年轻医生来到只有一班车的山乡诊所，在停电的夜里第一次独立完成手术。", "宋觉", [("沈岚", "医生"), ("格桑", "村民")], ["poster-36", "poster-37"], "poster-36", "poster-36", False),
    ("M020", "同名片", "Same Title A", 2015, ["剧情"], 92, "一部关于名字与记忆的合成示例影片，用于核对同名不同 ID 的榜单连线。", "林岚", [("沈禾", "主角")], ["poster-38"], "poster-38", "poster-38", False),
    ("M021", "同名片", "Same Title B", 2022, ["惊悚"], 105, "另一部同名但 ID 不同的合成示例影片，用于核对按 movieId 连线。", "顾原", [("白露", "主角")], ["poster-39"], "poster-39", "poster-39", False),
    ("M022", "角落的星", "Star in the Corner", 2024, ["动画", "家庭"], 88, "一只住在城市角落的小猫，把每夜最亮的一颗星留给路过的人。", None, [], [], "poster-40", "poster-40", False),
]

movies = []
for (mid, title, title_en, year, genres, duration, synopsis, director, cast, stills, art, detail, featured) in MOVIES:
    movies.append({
        "movieId": mid,
        "title": title,
        "titleEn": title_en,
        "year": year,
        "genres": genres,
        "durationMin": duration,
        "synopsis": synopsis,
        "director": director,
        "cast": [{"name": name, "role": role} for name, role in cast],
        "stills": stills,
        "art": art,
        "heroArt": art,
        "detailArt": detail,
        "featured": featured,
    })

GENRES = ["剧情", "爱情", "悬疑", "科幻", "喜剧", "惊悚", "冒险", "家庭", "音乐", "动画", "运动", "医疗", "犯罪", "青春", "公路"]
RATING_VALUES = [5.0, 4.5, 4.0, 4.0, 3.5, 4.5, 3.0, 5.0, 4.0, 2.5, 4.5, 3.5]
USER_SPECS = [("U1001", "观众 A", 12), ("U1002", "观众 B", 21), ("U1003", "观众 C", 50), ("U1004", "观众 D", 51), ("U1005", "观众 E", 60), ("U1006", "观众 F", 20)]
months = ["2025-01", "2025-02", "2025-03", "2025-04", "2025-05", "2025-06"]
users = []
for ui, (uid, name, count) in enumerate(USER_SPECS):
    ratings = []
    for k in range(count):
        mid = f"M{(k * 5 + ui * 3) % 22 + 1:03d}"
        month = months[(k + ui) % 6]
        day = (k * 7 + ui * 3) % 27 + 1
        value = RATING_VALUES[(k * 2 + ui) % len(RATING_VALUES)]
        ratings.append({"movieId": mid, "date": f"{month}-{day:02d}", "rating": value})
    total = sum(r["rating"] for r in ratings)
    users.append({
        "uid": uid,
        "name": name,
        "historyCount": count,
        "summary": {
            "ratingCount": count,
            "avgRating": round(total / count, 2),
            "highScoreRatio": round(sum(1 for r in ratings if r["rating"] >= 4) / count, 2),
        },
        "ratings": ratings,
    })
users.append({"uid": "U9999", "name": "未知观众", "unknown": True, "historyCount": None, "summary": None, "ratings": []})

timing = lambda total, stages: {"totalMs": total, "stages": [{"name": n, "ms": v} for n, v in stages]}

def candidates(raw, dedup, channels, after):
    return {"raw": raw, "dedup": dedup, "afterDisplay": after,
            "channels": [{"key": k, "count": c} for k, c in channels]}

EVIDENCE_R1 = {
    "M002": {"recallRanks": {"EASE": 3, "ItemCF": 2, "ALS": 7, "Tags": 12}, "features": ["f_ease_score", "f_itemcf_score", "f_lambda_score"]},
    "M004": {"recallRanks": {"EASE": None, "ItemCF": 4, "ALS": 1, "Tags": None}, "features": ["f_itemcf_score", "f_als_score", "f_lambda_score"]},
    "M003": {"recallRanks": {"EASE": 5, "ItemCF": None, "ALS": 3, "Tags": 8}, "features": ["f_ease_score", "f_als_score", "f_lambda_score"]},
    "M006": {"recallRanks": {"EASE": 2, "ItemCF": 6, "ALS": None, "Tags": 4}, "features": ["f_ease_score", "f_tag_sim"]},
}

def req(rid, uid, window, edition, source, execution, history, a, b, c, *, hidden=0, blocked_info=None, timing_value=None, cand=None, evidence=None, routes=None):
    return {
        "requestId": rid,
        "requestIdOrigin": "fixture",
        "uid": uid,
        "window": window,
        "edition": edition,
        "source": source,
        "execution": execution,
        "historyCount": history,
        "hiddenCount": hidden,
        "blockedInfoAvailable": blocked_info,
        "profileAvailable": source != "archive",
        "trialAvailable": source != "archive" and history is not None,
        "routes": routes if routes is not None else ({} if source == "archive" else {"W": "base", "D": "base", "S": "base", "T": "base"}),
        "a": a, "b": b, "c": c,
        "candidates": cand,
        "timing": timing_value,
        "evidence": evidence or {},
    }

requests = []
# RQ-001
a1 = ["M001", "M002", "M003", "M004", "M005", "M006", "M007", "M008", "M009", "M010"]
b1 = ["M002", "M004", "M003", "M006", "M005"]
c1 = compose(a1, b1, 12)
requests.append(req("RQ-001", "U1001", 80, "ml32-display-1", "live", "base", 12, a1, b1, c1,
    timing_value=timing(86.4, [("召回", 22.1), ("精排", 31.5), ("组榜", 8.2), ("封装", 24.6)]),
    cand=candidates(412, 268, [("EASE", 120), ("ItemCF", 96), ("ALS", 104), ("Tags", 88)], len(c1)),
    evidence=EVIDENCE_R1))
# RQ-002
a2 = ["M003", "M005", "M001", "M007", "M009", "M011", "M002", "M004", "M006", "M008"]
b2 = ["M005", "M003", "M009", "M007", "M001", "M011", "M002", "M012"]
c2 = compose(a2, b2, 12)
requests.append(req("RQ-002", "U1001", 70, "ml32-display-1", "live", "base", 12, a2, b2, c2,
    timing_value=timing(79.8, [("召回", 20.3), ("精排", 28.4), ("组榜", 7.5), ("封装", 23.6)]),
    cand=candidates(388, 251, [("EASE", 112), ("ItemCF", 90), ("ALS", 97), ("Tags", 81)], len(c2)),
    evidence={"M005": {"recallRanks": {"EASE": 1, "ItemCF": 3, "ALS": None, "Tags": 6}, "features": ["f_ease_score", "f_lambda_score"]}}))
# RQ-003 boundary 21 -> prefix 6
a3 = ["M012", "M020", "M021", "M015", "M013", "M011", "M014", "M016", "M017", "M018"]
b3 = ["M020", "M012", "M021", "M015", "M022", "M013", "M011", "M019"]
c3 = compose(a3, b3, 21)
requests.append(req("RQ-003", "U1002", 80, "ml32-display-1", "live", "base", 21, a3, b3, c3,
    timing_value=timing(92.1, [("召回", 24.0), ("精排", 33.2), ("组榜", 8.9), ("封装", 26.0)]),
    cand=candidates(430, 284, [("EASE", 128), ("ItemCF", 102), ("ALS", 110), ("Tags", 90)], len(c3)),
    evidence={
        "M020": {"recallRanks": {"EASE": 2, "ItemCF": 1, "ALS": 4, "Tags": None}, "features": ["f_ease_score", "f_itemcf_score", "f_lambda_score"]},
        "M022": {"recallRanks": {"EASE": 9, "ItemCF": 8, "ALS": 6, "Tags": 5}, "features": ["f_als_score", "f_tag_sim", "f_lambda_score"]},
        "M011": {"recallRanks": {"EASE": 4, "ItemCF": 7, "ALS": 2, "Tags": 9}, "features": ["f_ease_score", "f_als_score", "f_lambda_score"]},
        "M013": {"recallRanks": {"EASE": 6, "ItemCF": 5, "ALS": 8, "Tags": 3}, "features": ["f_genre_affinity", "f_tag_sim", "f_lambda_score"]},
    }))
# RQ-004 boundary 50 -> prefix 6
a4 = ["M006", "M004", "M008", "M010", "M015", "M001", "M009", "M002", "M007", "M003"]
b4 = ["M015", "M010", "M001", "M008", "M006", "M004", "M009", "M003", "M002"]
c4 = compose(a4, b4, 50)
requests.append(req("RQ-004", "U1003", 80, "ml32-display-1", "live", "base", 50, a4, b4, c4,
    timing_value=timing(95.3, [("召回", 25.2), ("精排", 34.1), ("组榜", 9.3), ("封装", 26.7)]),
    cand=candidates(441, 291, [("EASE", 131), ("ItemCF", 105), ("ALS", 113), ("Tags", 92)], len(c4))))
# RQ-005 boundary 51 -> prefix 7 rebuild
a5 = ["M011", "M012", "M016", "M017", "M019", "M020", "M021", "M022", "M013", "M018"]
b5 = ["M016", "M012", "M011", "M017", "M022", "M013", "M019", "M014", "M015"]
c5 = compose(a5, b5, 51)
requests.append(req("RQ-005", "U1004", 80, "ml32-mac-rebuild-1", "rebuild", "base", 51, a5, b5, c5,
    timing_value=timing(88.7, [("召回", 23.4), ("精排", 31.0), ("组榜", 8.4), ("封装", 25.9)]),
    cand=candidates(418, 276, [("EASE", 124), ("ItemCF", 99), ("ALS", 102), ("Tags", 86)], len(c5)),
    evidence={"M019": {"recallRanks": {"EASE": 7, "ItemCF": 6, "ALS": 3, "Tags": 2}, "features": ["f_ease_score", "f_als_score", "f_tag_sim", "f_lambda_score"]}}))
# RQ-006 hidden M009, execution all, A truncated 12->11 visible
full_a6 = ["M001", "M002", "M003", "M004", "M005", "M006", "M007", "M008", "M009", "M010", "M011", "M012"]
full_b6 = ["M004", "M002", "M006", "M008", "M003", "M005", "M001", "M009", "M007", "M010"]
full_c6 = compose(full_a6, full_b6, 60)
blocked = "M009"
a6 = [m for m in full_a6 if m != blocked]
b6 = [m for m in full_b6 if m != blocked]
c6 = [m for m in full_c6 if m != blocked]
requests.append(req("RQ-006", "U1005", 80, "ml32-display-1", "live", "all", 60, a6, b6, c6,
    hidden=1, blocked_info=False,
    timing_value=timing(121.5, [("召回", 35.1), ("精排", 44.2), ("组榜", 11.8), ("封装", 30.4)]),
    cand=candidates(472, 304, [("EASE", 140), ("ItemCF", 108), ("ALS", 117), ("Tags", 95)], len(c6)),
    evidence={"M010": {"recallRanks": {"EASE": 8, "ItemCF": 9, "ALS": 5, "Tags": 7}, "features": ["f_ease_score", "f_lambda_score"]}},
    routes={"W": "all", "D": "base", "S": "base", "T": "base"}))
# RQ-007 archive
requests.append(req("RQ-007", "U1001", 80, "p4-round2", "archive", "cached", None,
    ["M001", "M003", "M005", "M007", "M009", "M011", "M013", "M015", "M017", "M019"],
    ["M002", "M004", "M006", "M008", "M010", "M012", "M014", "M016", "M018", "M020"],
    ["M002", "M004", "M001", "M003", "M006", "M008", "M005", "M007", "M010", "M012"],
    timing_value=None, cand=None, evidence={}, routes={}))
# RQ-008 short/empty B, same titles
a8 = ["M020", "M021", "M022"]
b8 = []
c8 = compose(a8, b8, 21)
requests.append(req("RQ-008", "U1002", 80, "ml32-mac-rebuild-1", "rebuild", "base", 21, a8, b8, c8,
    timing_value=timing(77.2, [("召回", 19.8), ("精排", 26.7), ("组榜", 7.1), ("封装", 23.6)]),
    cand=candidates(351, 221, [("EASE", 101), ("ItemCF", 84), ("ALS", 79), ("Tags", 71)], len(c8))))
# RQ-009 empty lists
requests.append(req("RQ-009", "U1005", 70, "ml32-display-1", "live", "base", 60, [], [], [],
    timing_value=timing(12.0, []),
    cand=candidates(0, 0, [("EASE", 0), ("ItemCF", 0), ("ALS", 0), ("Tags", 0)], 0)))
# RQ-010 boundary 20 -> prefix 10
a10 = ["M013", "M018", "M022", "M016", "M020", "M021"]
b10 = ["M018", "M013", "M022", "M016", "M020", "M021"]
c10 = compose(a10, b10, 20)
requests.append(req("RQ-010", "U1006", 80, "ml32-display-1", "live", "base", 20, a10, b10, c10,
    timing_value=timing(81.0, [("召回", 21.1), ("精排", 29.0), ("组榜", 7.8), ("封装", 23.1)]),
    cand=candidates(365, 232, [("EASE", 104), ("ItemCF", 88), ("ALS", 86), ("Tags", 73)], len(c10))))
# RQ-011 same user U1001 same window t80 rebuild
a11 = ["M014", "M016", "M018", "M020", "M022", "M011", "M013", "M015", "M017", "M019"]
b11 = ["M014", "M018", "M020", "M016", "M022", "M011"]
c11 = compose(a11, b11, 12)
requests.append(req("RQ-011", "U1001", 80, "ml32-mac-rebuild-1", "rebuild", "base", 12, a11, b11, c11,
    timing_value=timing(90.5, [("召回", 23.8), ("精排", 32.3), ("组榜", 8.7), ("封装", 25.7)]),
    cand=candidates(402, 259, [("EASE", 118), ("ItemCF", 93), ("ALS", 99), ("Tags", 85)], len(c11)),
    evidence={"M014": {"recallRanks": {"EASE": 4, "ItemCF": 2, "ALS": 6, "Tags": None}, "features": ["f_ease_score", "f_itemcf_score", "f_lambda_score"]}}))

# Monitoring aggregates (not a single request)
series = []
for i in range(12):
    series.append({
        "ts": f"2025-06-01T{i + 8:02d}:00:00+08:00",
        "label": f"{i + 8:02d}:00",
        "p50Ms": round(66.0 + (i % 4) * 2.6 + (0.8 if i > 6 else 0), 1),
        "p95Ms": round(112.0 + (i % 5) * 4.1 + (3.0 if i in (7, 8) else 0), 1),
        "requests": 96 + i * 7,
    })
resources = [{"ts": f"2025-06-01T{i + 8:02d}:00:00+08:00", "label": f"{i + 8:02d}:00", "cpuPct": round(38 + i * 2.1, 1), "memMb": round(412 + i * 3.4, 1)} for i in range(8)]
jobs = [
    {"jobId": "J-01", "name": "夜间特征刷新", "status": "成功", "durationMs": 48200, "finishedAt": "2025-06-01 02:15", "window": 80},
    {"jobId": "J-02", "name": "两窗一致性检查", "status": "成功", "durationMs": 15300, "finishedAt": "2025-06-01 03:05", "window": 70},
    {"jobId": "J-03", "name": "本机重建索引", "status": "跳过", "durationMs": 0, "finishedAt": "未执行", "window": 80},
]

features = [
    {"id": "f_rating_count", "name": "评分次数", "type": "整数", "granularity": "用户", "source": "ratings.csv", "missingRate": 0.0, "distribution": [{"bin": "0-10", "count": 2}, {"bin": "11-20", "count": 2}, {"bin": "21-50", "count": 1}, {"bin": "51+", "count": 1}], "logic": "按观众统计时间截断后的历史评分条数，排除未来评分。", "lineageNode": "n_count"},
    {"id": "f_recent30", "name": "近30日评分", "type": "整数", "granularity": "用户", "source": "ratings.csv", "missingRate": 0.02, "distribution": [{"bin": "0", "count": 1}, {"bin": "1-3", "count": 2}, {"bin": "4-6", "count": 2}, {"bin": "7+", "count": 1}], "logic": "截断时刻前 30 日内的评分数，缺失时记 0 并在质量页提示。", "lineageNode": "n_agg"},
    {"id": "f_genre_affinity", "name": "类型偏好", "type": "浮点", "granularity": "用户-类型", "source": "ratings.csv + movies.csv", "missingRate": 0.05, "distribution": [{"bin": "0-0.2", "count": 3}, {"bin": "0.2-0.4", "count": 4}, {"bin": "0.4-0.6", "count": 4}, {"bin": "0.6-1.0", "count": 3}], "logic": "观众对每个类型的正向评分占比；一部电影可同时计入多个类型。", "lineageNode": "n_agg"},
    {"id": "f_ease_score", "name": "EASE 分数", "type": "浮点", "granularity": "用户-电影", "source": "ease 矩阵", "missingRate": 0.0, "distribution": [{"bin": "0-1", "count": 6}, {"bin": "1-2", "count": 5}, {"bin": "2-3", "count": 4}, {"bin": "3+", "count": 3}], "logic": "由 EASE 召回分数投影得到的只读值，用于排序特征。", "lineageNode": "n_agg"},
    {"id": "f_itemcf_score", "name": "ItemCF 分数", "type": "浮点", "granularity": "用户-电影", "source": "近邻索引", "missingRate": 0.0, "distribution": [{"bin": "0-1", "count": 7}, {"bin": "1-2", "count": 5}, {"bin": "2-3", "count": 3}, {"bin": "3+", "count": 3}], "logic": "物品近邻召回分数；不在该通道候选时为空。", "lineageNode": "n_agg"},
    {"id": "f_als_score", "name": "ALS 分数", "type": "浮点", "granularity": "用户-电影", "source": "隐因子索引", "missingRate": 0.0, "distribution": [{"bin": "0-1", "count": 8}, {"bin": "1-2", "count": 4}, {"bin": "2-3", "count": 3}, {"bin": "3+", "count": 3}], "logic": "矩阵分解召回分数；不在该通道候选时为空。", "lineageNode": "n_agg"},
    {"id": "f_tag_sim", "name": "标签相似度", "type": "浮点", "granularity": "用户-电影", "source": "标签向量", "missingRate": 0.0, "distribution": [{"bin": "0-0.25", "count": 7}, {"bin": "0.25-0.5", "count": 5}, {"bin": "0.5-0.75", "count": 4}, {"bin": "0.75-1", "count": 2}], "logic": "观众标签画像与电影标签的余弦相似度（合成示例）。", "lineageNode": "n_agg"},
    {"id": "f_lambda_score", "name": "精排分数", "type": "浮点", "granularity": "用户-电影", "source": "排序特征", "missingRate": 0.0, "distribution": [{"bin": "0-0.2", "count": 5}, {"bin": "0.2-0.4", "count": 5}, {"bin": "0.4-0.6", "count": 4}, {"bin": "0.6-0.8", "count": 3}, {"bin": "0.8-1", "count": 1}], "logic": "学习精排模型的只读输出；用于 B 榜排序，不用于 A 固定融合。", "lineageNode": "n_agg"},
]
feature_lineage = {
    "nodes": [
        {"id": "n_ratings", "label": "ratings.csv", "kind": "source", "featureId": None},
        {"id": "n_cut", "label": "时间截断", "kind": "transform", "featureId": None},
        {"id": "n_agg", "label": "按用户聚合", "kind": "transform", "featureId": None},
        {"id": "n_count", "label": "评分次数", "kind": "feature", "featureId": "f_rating_count"},
        {"id": "n_future", "label": "排除的未来评分", "kind": "excluded", "featureId": None},
    ],
    "edges": [["n_ratings", "n_cut"], ["n_cut", "n_agg"], ["n_agg", "n_count"]],
    "excludedEdges": [["n_cut", "n_future"]],
    "previewColumns": ["uid", "historyCount", "f_rating_count", "f_recent30", "f_genre_affinity", "f_ease_score", "f_lambda_score"],
    "previewRows": [
        {"uid": "U1001", "historyCount": 12, "f_rating_count": 12, "f_recent30": 5, "f_genre_affinity": 0.62, "f_ease_score": 2.84, "f_lambda_score": 0.71},
        {"uid": "U1002", "historyCount": 21, "f_rating_count": 21, "f_recent30": 3, "f_genre_affinity": 0.48, "f_ease_score": 2.31, "f_lambda_score": 0.64},
        {"uid": "U1003", "historyCount": 50, "f_rating_count": 50, "f_recent30": 0, "f_genre_affinity": 0.55, "f_ease_score": 2.02, "f_lambda_score": 0.58},
        {"uid": "U1004", "historyCount": 51, "f_rating_count": 51, "f_recent30": 6, "f_genre_affinity": 0.41, "f_ease_score": 1.87, "f_lambda_score": 0.52},
        {"uid": "U1005", "historyCount": 60, "f_rating_count": 60, "f_recent30": 9, "f_genre_affinity": 0.67, "f_ease_score": 2.65, "f_lambda_score": 0.69},
        {"uid": "U1006", "historyCount": 20, "f_rating_count": 20, "f_recent30": 2, "f_genre_affinity": 0.36, "f_ease_score": 1.47, "f_lambda_score": 0.44},
    ],
}

strategies = [
    {"id": "S0", "name": "冻结基线", "baseline": True, "window": 80, "edition": "ml32-display-1", "mode": "base", "measurement": "paired", "paired": True, "ndcg10": 0.2471, "recall10": 0.1182, "recall100": 0.4123, "cpuMs": 71.4, "wallMs": 91.2, "params": {"recall_weights": [4, 1, 1, 1], "lambda_lr": 0.05, "display": "C"}, "records": ["E-001"]},
    {"id": "S1", "name": "w-only 选择器", "baseline": False, "window": 80, "edition": "ml32-display-1", "mode": "w-only", "measurement": "paired", "paired": True, "ndcg10": 0.2520, "recall10": 0.1210, "recall100": 0.4188, "cpuMs": 64.2, "wallMs": 84.1, "params": {"recall_weights": [4, 1, 1, 1], "lambda_lr": 0.05, "selector": "w-only"}, "records": ["E-002"]},
    {"id": "S2", "name": "all 选择器", "baseline": False, "window": 80, "edition": "ml32-display-1", "mode": "all", "measurement": "paired", "paired": True, "ndcg10": 0.2498, "recall10": 0.1198, "recall100": 0.4144, "cpuMs": 74.9, "wallMs": 95.0, "params": {"recall_weights": [4, 1, 1, 1], "lambda_lr": 0.05, "selector": "all"}, "records": ["E-003"]},
    {"id": "S3", "name": "窗口70对照", "baseline": False, "window": 70, "edition": "ml32-display-1", "mode": "base", "measurement": "paired", "paired": True, "ndcg10": 0.2402, "recall10": 0.1139, "recall100": 0.4021, "cpuMs": 58.0, "wallMs": 80.0, "params": {"recall_weights": [4, 1, 1, 1], "lambda_lr": 0.05, "window": 70}, "records": ["E-004"]},
    {"id": "S4", "name": "标签权重实验", "baseline": False, "window": 80, "edition": "ml32-display-1", "mode": "base", "measurement": "aggregate", "paired": False, "ndcg10": 0.2450, "recall10": 0.1165, "recall100": 0.4088, "cpuMs": None, "wallMs": None, "params": {"recall_weights": [3, 1, 1, 2], "lambda_lr": 0.05}, "records": ["E-005"]},
    {"id": "S5", "name": "重建版校准", "baseline": False, "window": 80, "edition": "ml32-mac-rebuild-1", "mode": "base", "measurement": "paired", "paired": True, "ndcg10": 0.2515, "recall10": 0.1201, "recall100": 0.4150, "cpuMs": 69.0, "wallMs": 89.0, "params": {"recall_weights": [4, 1, 1, 1], "lambda_lr": 0.05, "edition": "ml32-mac-rebuild-1"}, "records": ["E-006"]},
]
experiment_records = [
    {"id": "E-001", "strategyId": "S0", "window": 80, "edition": "ml32-display-1", "mode": "base", "measurement": "paired", "paired": True, "startedAt": "2025-06-01", "ndcg10": 0.2471, "recall10": 0.1182, "recall100": 0.4123, "cpuMs": 71.4, "wallMs": 91.2, "note": "同口径配对测量（合成示例）", "requestId": "RQ-001"},
    {"id": "E-002", "strategyId": "S1", "window": 80, "edition": "ml32-display-1", "mode": "w-only", "measurement": "paired", "paired": True, "startedAt": "2025-06-01", "ndcg10": 0.2520, "recall10": 0.1210, "recall100": 0.4188, "cpuMs": 64.2, "wallMs": 84.1, "note": "同口径配对测量（合成示例）", "requestId": "RQ-001"},
    {"id": "E-003", "strategyId": "S2", "window": 80, "edition": "ml32-display-1", "mode": "all", "measurement": "paired", "paired": True, "startedAt": "2025-06-01", "ndcg10": 0.2498, "recall10": 0.1198, "recall100": 0.4144, "cpuMs": 74.9, "wallMs": 95.0, "note": "同口径配对测量（合成示例）", "requestId": "RQ-003"},
    {"id": "E-004", "strategyId": "S3", "window": 70, "edition": "ml32-display-1", "mode": "base", "measurement": "paired", "paired": True, "startedAt": "2025-05-30", "ndcg10": 0.2402, "recall10": 0.1139, "recall100": 0.4021, "cpuMs": 58.0, "wallMs": 80.0, "note": "窗口 70 配对测量（合成示例）", "requestId": "RQ-002"},
    {"id": "E-005", "strategyId": "S4", "window": 80, "edition": "ml32-display-1", "mode": "base", "measurement": "aggregate", "paired": False, "startedAt": "2025-05-29", "ndcg10": 0.2450, "recall10": 0.1165, "recall100": 0.4088, "cpuMs": None, "wallMs": None, "note": "仅有聚合指标，无配对成本（合成示例）", "requestId": None},
    {"id": "E-006", "strategyId": "S5", "window": 80, "edition": "ml32-mac-rebuild-1", "mode": "base", "measurement": "paired", "paired": True, "startedAt": "2025-06-01", "ndcg10": 0.2515, "recall10": 0.1201, "recall100": 0.4150, "cpuMs": 69.0, "wallMs": 89.0, "note": "重建版本配对测量（合成示例）", "requestId": "RQ-005"},
]

def version_users(rows):
    return [{"uid": u, "baseline": b, "candidate": c, "delta": round(c - b, 4), "requestId": r} for u, b, c, r in rows]

versions = {
    "currentEdition": "ml32-display-1",
    "items": [
        {"id": "v0", "name": "冻结基线", "edition": "ml32-display-1", "role": "baseline"},
        {"id": "v1", "name": "重训候选", "edition": "ml32-candidate-2", "role": "candidate"},
        {"id": "v2", "name": "本机重建", "edition": "ml32-mac-rebuild-1", "role": "candidate"},
    ],
    "comparisons": [
        {"baseline": "ml32-display-1", "candidate": "ml32-candidate-2", "window": 80, "top10Overlap": 0.82,
         "checks": [
             {"name": "固定摘要", "status": "通过", "detail": "输入摘要与基线一致（合成示例）"},
             {"name": "两窗隔离", "status": "通过", "detail": "t70 与 t80 分开检查（合成示例）"},
             {"name": "缺失率", "status": "警告", "detail": "候选版本部分特征缺失率 0.02"},
             {"name": "发布审批", "status": "未执行", "detail": "只读视图，无发布动作"},
         ],
         "users": version_users([("U1001", 0.2510, 0.2630, "RQ-001"), ("U1002", 0.2380, 0.2300, None), ("U1003", 0.2440, 0.2440, None), ("U1004", 0.2360, 0.2550, None), ("U1005", 0.2420, 0.2270, None), ("U1006", 0.2390, 0.2410, "RQ-010")])},
        {"baseline": "ml32-display-1", "candidate": "ml32-mac-rebuild-1", "window": 80, "top10Overlap": 0.87,
         "checks": [
             {"name": "固定摘要", "status": "通过", "detail": "本机重建文件齐全（合成示例）"},
             {"name": "两窗隔离", "status": "通过", "detail": "t70 与 t80 分开检查（合成示例）"},
             {"name": "缺失率", "status": "通过", "detail": "关键特征缺失率均为 0（合成示例）"},
             {"name": "发布审批", "status": "未执行", "detail": "只读视图，无发布动作"},
         ],
         "users": version_users([("U1001", 0.2510, 0.2570, "RQ-011"), ("U1002", 0.2380, 0.2410, "RQ-008"), ("U1003", 0.2440, 0.2490, None), ("U1004", 0.2360, 0.2520, "RQ-005"), ("U1005", 0.2420, 0.2290, None), ("U1006", 0.2390, 0.2370, None)])},
    ],
}

snapshot = {
    "schema": 1,
    "synthetic": True,
    "label": "合成示例（非真实模型输出）",
    "viewer": "U1001",
    "users": users,
    "movies": movies,
    "themes": [
        {"id": "sea", "title": "海边的夏天", "movieId": "M002", "art": "sea-summer", "movieIds": ["M002", "M015", "M006"]},
        {"id": "city", "title": "城市夜行", "movieId": "M003", "art": "city-night", "movieIds": ["M003", "M014", "M007"]},
    ],
    "explore": {"tasteTitle": "换换口味", "movieIds": ["M010", "M011", "M012", "M013", "M016", "M022"]},
    "requests": requests,
    "monitoring": {"series": series, "resources": resources, "jobs": jobs, "note": "时间序列为聚合分位数，不代表任何单次请求耗时（合成示例）"},
    "features": features,
    "featureLineage": feature_lineage,
    "strategies": strategies,
    "experimentRecords": experiment_records,
    "versions": versions,
    "editions": ["ml32-display-1", "ml32-mac-rebuild-1", "ml32-candidate-2", "p4-round2"],
    "windows": [70, 80],
    "contextDefaults": {"uid": "U1001", "requestId": "RQ-001", "window": 80, "edition": "ml32-display-1", "source": "live"},
    "limits": {
        "windows": [70, 80],
        "archive": {"window": 80, "execution": "cached", "maxPerList": 10, "profile": False, "trial": False},
        "live": {"aMax": 100, "bMax": 100, "cMax": 10, "noBackfill": True},
        "note": "全部为合成示例，不代表真实模型、真实用户或真实性能。",
    },
}

OUT.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(f"wrote {OUT} ({OUT.stat().st_size} bytes)")
for r in requests:
    print(r["requestId"], r["uid"], r["window"], r["edition"], r["source"], r["execution"], "A", len(r["a"]), "B", len(r["b"]), "C", len(r["c"]))
