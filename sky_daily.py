#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""光遇每日播报（国服）
数据来源（主源 2 个 + 兜底）：
  1. skydaily.nankki.com  —— 每日任务 + 分段步骤 + 任务配图
     数据取自游戏内「小精灵」官方图文（版权归原权利人）；接口文档
     https://skydaily.nankki.com/api.html
     开源项目：https://github.com/GuNanOvO/skydaily (MIT) —— 感谢作者 GuNanOvO
  2. 网易大神（今天游离翻车了吗）当日帖 —— 季蜡图 + 季蜡地图 + 大蜡地图（多地图/周末也有）
  兜底 1. 游侠手游专题页 https://app.ali213.net/zt/skygy/ —— 季蜡 4 张点位图（拼成一张）+ 任务页
     注意：游侠周末不更新
  兜底 2. 好游快爆（旧源）      —— 2026-12-29 起停更，仅最后兜底
"""
import os
import re
import sys
import io
import json
import datetime
import urllib.request

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

IMG_DIR = r"E:\hermes\cache\sky"
NANKKI_URL = "https://skydaily.nankki.com/v1/daily"
YX_ZT = "https://app.ali213.net/zt/skygy/"
DS_USER = "https://m.ds.163.com/user/24dbc317bc1742ab9f89c31a2e1a7b64"
OLD_URL = "https://www.onebiji.com/hykb_tools/guangyu/rwgl/index.php?imm=2"

UA_PC = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
         "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
UA_MB = ("Mozilla/5.0 (Linux; Android 10; Mobile) AppleWebKit/537.36 "
         "(KHTML, like Gecko) Chrome/120 Mobile Safari/537.36")

# 微信播报里这些任务只发文字、不发位置图（用户指定，2026-10-26）。
NO_IMG_TASKS = [
    "向一位朋友招手", "向一位朋友做个动作", "和朋友击掌", "向一位玩家鞠躬",
    "和好友牵手", "与四位玩家牵手组队", "和陌生人一起坐在长凳上",
    "与一名玩家在长椅上听歌", "点亮一位玩家", "给一位好友送礼",
    "接受一位朋友的礼物", "二人合力开门",
    "点燃20根蜡烛", "收集30点烛光", "净化10株黑暗植物", "掀翻5只螃蟹",
    "拾起一只螃蟹", "面对冥龙", "拯救一只被黑暗藤蔓困住的遥鲲",
    "在水母上恢复能量", "在荧光小菇旁恢复能量",
]

_PUNCT = re.compile(r"[\s\u3000，。、,.:：;；!！?？'\"“”‘’()（）\[\]【】·—\-]+")

# 各数据源任务措辞不统一（水母上「回复/恢复」能量、烛「火/光」、玩家/朋友）：
# 归一化时抹平这些差异，避免同名任务漏进 NO_IMG_TASKS 之外。
_SYN = (("回复能量", "恢复能量"), ("回复", "恢复"), ("烛火", "烛光"))


def norm_name(s):
    s = _PUNCT.sub("", s or "")
    for a, b in _SYN:
        s = s.replace(a, b)
    return s


def needs_image(name):
    n = norm_name(name)
    if any(norm_name(x) and norm_name(x) in n for x in NO_IMG_TASKS):
        return False
    # 兜底匹配：措辞变体（向一位玩家招手/做个动作、恢复能量、收集烛光、烧花/螃蟹等）
    if n.startswith("向一位") and any(k in n for k in
                                    ("招手", "鞠躬", "做个动作", "做动作", "击掌", "送礼")):
        return False
    if any(k in n for k in ("恢复能量", "烛光", "黑暗植物", "螃蟹", "冥龙", "遥鲲")):
        return False
    return True


def http_get(url, ua=UA_PC, referer=None, timeout=30):
    headers = {"User-Agent": ua, "Accept-Encoding": "identity"}
    if referer:
        headers["Referer"] = referer
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "ignore")


def http_bytes(url, referer=None, timeout=30):
    headers = {"User-Agent": UA_PC}
    if referer:
        headers["Referer"] = referer
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def strip_html(s):
    import html as _html
    s = re.sub(r"<script.*?</script>|<style.*?</style>", "", s, flags=re.S)
    s = re.sub(r"<[^>]+>", " ", s)
    s = _html.unescape(s.replace("&nbsp;", " "))
    return re.sub(r"\s+", " ", s).strip()


# ---------------------------------------------------------------- 1. 小精灵 API
def _pick_variant(detail, task_name):
    """帮助类任务有两个分支，取「xxx在xxx需要帮助」那条的图和步骤。"""
    variants = detail.get("variants") or []
    if not variants:
        return detail, False
    for v in variants:
        if "需要帮助" in (v.get("label") or ""):
            return v, True
    for v in variants:
        lab = v.get("label") or ""
        if lab and lab in (task_name or ""):
            return v, True
    return variants[0], True


def _desc_of(entry):
    secs = [(s.get("label") or "", (s.get("text") or "").replace("\n", " ").strip())
            for s in entry.get("sections", []) if (s.get("text") or "").strip()]
    pick = []
    for want in ("位置", "先祖位置", "步骤", "任务流程"):
        for lab, txt in secs:
            if lab == want and txt not in pick:
                pick.append(txt)
    if not pick:
        pick = [txt for _, txt in secs[:2]]
    return "；".join(pick)[:200]


def nankki_daily():
    j = json.loads(http_get(NANKKI_URL))
    data = j.get("data") or {}
    raw_tasks = data.get("tasks") or []
    if not raw_tasks:
        raise RuntimeError("nankki: 无任务")
    by_kw = {}
    for d in data.get("taskDetails") or []:
        kw = d.get("keyword")
        if kw:
            by_kw[kw] = d
    tasks = []
    for t in raw_tasks:
        name = (t.get("text") or "").strip()
        detail = by_kw.get(t.get("keyword")) if t.get("keyword") else None
        imgs, desc = [], ""
        if detail:
            entry, is_variant = _pick_variant(detail, name)
            imgs = list(entry.get("images") or detail.get("images") or [])
            desc = _desc_of(entry)
            if is_variant:
                lab = (entry.get("label") or "").strip()
                if lab and "需要帮助" in lab:
                    name = lab
        tasks.append({"num": t.get("number") or len(tasks) + 1,
                      "name": name, "desc": desc, "images": imgs})
    return {"date": j.get("date") or "", "tasks": tasks,
            "season_map": (data.get("seasonCandleMap") or "").strip()}


# ---------------------------------------------------------------- 2. 游侠
def yx_today_articles(today):
    html = http_get(YX_ZT)
    md = "%d月%d日" % (today.month, today.day)
    md2 = "%d月%02d日" % (today.month, today.day)
    out = {}
    for href, text in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>([^<]+)</a>', html):
        t = text.strip()
        if md not in t and md2 not in t:
            continue
        url = href if href.startswith("http") else "https://app.ali213.net" + href
        if "每日任务" in t:
            out["tasks"] = url
        elif "季节蜡烛" in t:
            out["season"] = url
        elif "大蜡烛" in t:
            out["big"] = url
    return out


def yx_article(url):
    html = http_get(url)
    title = ""
    m = re.search(r"<title>(.*?)</title>", html, re.S)
    if m:
        title = m.group(1).strip()
    imgs = []
    for i in re.findall(r'<img[^>]+src="([^"]+)"', html):
        if "glpic" in i:
            imgs.append(i if i.startswith("http") else "https:" + i)
    return {"title": title, "text": strip_html(html), "images": imgs}


def yx_season(url):
    """季蜡：4 个点位文字 + 4 张点位图（合并为一张）。"""
    art = yx_article(url)
    txt = art["text"]
    i = txt.find("季节蜡烛在哪")
    seg = txt[i:] if i >= 0 else txt
    j = seg.find("热门攻略")
    if j > 0:
        seg = seg[:j]
    points = [p.strip(" 。") for p in re.findall(r"\d、\s*([^。]+)", seg)][:4]
    return {"points": points, "images": art["images"][:4], "url": url}


def yx_tasks(url):
    """游侠每日任务页兜底：4 条任务 + 每条的配图（按顺序）。"""
    art = yx_article(url)
    txt = art["text"]
    i = txt.find("怎么过")
    seg = txt[i:] if i >= 0 else txt
    j = seg.find("热门攻略")
    if j > 0:
        seg = seg[:j]
    out = []
    for k, part in enumerate(re.split(r"(?=\d、)", seg)[1:6]):
        part = re.sub(r"^\d、\s*", "", part).strip()
        m = re.match(r"([^：:]+)[：:](.*)", part)
        name = (m.group(1) if m else part).strip()
        desc = (m.group(2) if m else "").strip()
        if not name:
            continue
        img = art["images"][k] if k < len(art["images"]) else ""
        out.append({"num": k + 1, "name": name, "desc": desc,
                    "images": [img] if img else []})
    return out[:4]


def yx_big_map(url):
    art = yx_article(url)
    m = re.search(r"需要前往(.+?)地图", art["text"])
    if not m:
        return []
    return [x.strip() for x in re.split(r"[、,，/\s]+", m.group(1)) if x.strip()]


# ---------------------------------------------------------------- 3. 网易大神
def ds_post(today):
    """大神用户「今天游离翻车了吗」当日帖：季蜡地图+季蜡图、大蜡地图（支持多张图）。"""
    feed = http_get(DS_USER, ua=UA_MB)
    ids = re.findall(r'/article/([0-9a-f]{24})/', feed)[:3]
    keys = ["%d.%d每日任务" % (today.month, today.day),
            "%d.%02d每日任务" % (today.month, today.day)]
    for aid in ids:
        html = http_get("https://m.ds.163.com/article/%s/" % aid, ua=UA_MB)
        title_m = re.search(r"<title>(.*?)</title>", html, re.S)
        title = title_m.group(1) if title_m else ""
        if not any(k in title for k in keys):
            continue
        txt = strip_html(html)
        m_big = re.search(r"『今日大蜡烛位置』(.+?)『", txt)
        m_sea = re.search(r"『今日季节蜡烛位置』(.+?)『", txt)
        big_maps = ([x.strip() for x in re.split(r"[、,，/\s]+", m_big.group(1)) if x.strip()]
                    if m_big else [])
        season_map = m_sea.group(1).strip() if m_sea else ""
        # 季蜡图：正文里「『今日季节蜡烛位置』」之后紧跟着的第一张 166.net 图片
        season_img = ""
        start = 0
        while True:
            i = html.find("『今日季节蜡烛位置』", start)
            if i < 0:
                break
            chunk = html[i:i + 3000]
            m_img = re.search(r'<img[^>]+src="([^"]+166\.net[^"]+)"', chunk)
            if m_img:
                season_img = m_img.group(1)
                break
            start = i + 1
        return {"big_maps": big_maps, "season_map": season_map,
                "season_img": season_img, "title": title}
    return {}


# ---------------------------------------------------------------- 4. 旧源兜底
def old_parse():
    html = http_get(OLD_URL)
    def block(marker):
        i = html.find("<!-- " + marker + " -->")
        if i < 0:
            i = html.find(marker)
        return html[i:i + 300000] if i >= 0 else ""
    def selected(blk, cls):
        out = []
        for p in blk.split(cls)[1:]:
            seg = p[:1200]
            if "avtive" in seg:
                span = re.search(r"<span[^>]*>([^<]*)</span>", seg)
                attr = re.search(r'attr="([^"]*)"', seg)
                srcrel = re.search(r'lz_src="([^"]*)"', seg)
                out.append({"name": (span.group(1).strip() if span else ""),
                            "attr": (attr.group(1).strip() if attr else ""),
                            "img": ("https:" + srcrel.group(1)
                                    if srcrel and srcrel.group(1).startswith("//")
                                    else (srcrel.group(1) if srcrel else ""))})
        return out
    tasks = [t for t in selected(block("每日任务"), "daily_task_div") if t["name"]]
    seasons = [s for s in selected(block("季节蜡烛"), "season_candle_div") if s["name"]]
    bigs = [b for b in selected(block("大蜡烛"), "big_candle_div") if b["name"]]
    details = {}
    blk = block("任务")
    for p in blk.split("task-con-item")[1:]:
        seg = p[:4000]
        tm = re.search(r'<span class="con-item-title">([^<]*)</span>', seg)
        cm = re.search(r'<span class="con-item-cont"[^>]*>(.*?)</span>', seg, re.S)
        im = re.search(r'<img class="con-item-img" src="([^"]+)"', seg)
        if not tm:
            continue
        details[tm.group(1).strip()] = {
            "desc": strip_html(cm.group(1)) if cm else "",
            "img": ("https:" + im.group(1) if im and im.group(1).startswith("//")
                    else (im.group(1) if im else ""))}
    for t in tasks:
        d = details.get(t["name"]) or {}
        t["desc"] = d.get("desc", "")
        t["img"] = d.get("img", "")
    return {"season": seasons[0]["name"] if seasons else "",
            "season_img": seasons[0]["img"] if seasons else "",
            "big_maps": list(dict.fromkeys(re.sub(r"(路线|组).*$", "", b["name"]) for b in bigs)),
            "tasks": tasks}


# ---------------------------------------------------------------- 图片落盘
def save_bytes(data, path):
    with open(path, "wb") as f:
        f.write(data)
    return os.path.getsize(path) > 2000


def merge_vertical(urls, path, referer="https://app.ali213.net/"):
    from PIL import Image
    ims = []
    for u in urls:
        try:
            im = Image.open(io.BytesIO(http_bytes(u, referer=referer))).convert("RGB")
            ims.append(im)
        except Exception as e:
            print("季蜡图下载失败 %s: %s" % (u, e), file=sys.stderr)
    if not ims:
        return ""
    w = max(i.width for i in ims)
    gap = 8
    h = sum(i.height for i in ims) + gap * (len(ims) - 1)
    canvas = Image.new("RGB", (w, h), (255, 255, 255))
    y = 0
    for im in ims:
        canvas.paste(im, (0, y))
        y += im.height + gap
    canvas.save(path, "JPEG", quality=88)
    return path


def collect(download_images=True):
    """抓当天全部数据。返回 dict（供 stdout 播报与局域网服务共用）。"""
    today = datetime.date.today()
    stamp = today.strftime("%Y%m%d")
    os.makedirs(IMG_DIR, exist_ok=True)

    tasks, season_map, page_date = [], "", ""
    try:
        n = nankki_daily()
        tasks = n["tasks"]
        season_map = n["season_map"]
        page_date = n.get("date") or ""
    except Exception as e:
        print("nankki 失败: %s" % e, file=sys.stderr)

    # ---- 主源 B：网易大神当日帖（季蜡图 / 季蜡地图 / 大蜡地图，周末也有）
    ds = {}
    try:
        ds = ds_post(today)
    except Exception as e:
        print("大神帖失败: %s" % e, file=sys.stderr)

    big_maps = list(ds.get("big_maps") or [])
    if not season_map:
        season_map = ds.get("season_map") or ""

    season_points, season_img_path = [], ""
    if download_images and ds.get("season_img"):
        p = os.path.join(IMG_DIR, "%s_季蜡.jpg" % stamp)
        try:
            if save_bytes(http_bytes(ds["season_img"]), p):
                season_img_path = p
        except Exception as e:
            print("大神季蜡图下载失败: %s" % e, file=sys.stderr)

    # ---- 兜底 1：游侠（只在主源缺东西时才抓，周末游侠不发）
    yx = {}
    if not tasks or not big_maps or not season_img_path or not season_map:
        try:
            yx = yx_today_articles(today)
        except Exception as e:
            print("游侠专题页失败: %s" % e, file=sys.stderr)
        if yx.get("season"):
            try:
                s = yx_season(yx["season"])
                season_points = s["points"]
                if not season_map and season_points:
                    joined = "".join(season_points)
                    for mp in ("晨岛", "云野", "雨林", "霞谷", "暮土", "禁阁"):
                        if mp in joined:
                            season_map = mp
                            break
                if download_images and not season_img_path and s["images"]:
                    season_img_path = merge_vertical(
                        s["images"], os.path.join(IMG_DIR, "%s_季蜡.jpg" % stamp))
            except Exception as e:
                print("游侠季蜡失败: %s" % e, file=sys.stderr)
        if not big_maps and yx.get("big"):
            try:
                big_maps = yx_big_map(yx["big"])
            except Exception as e:
                print("游侠大蜡失败: %s" % e, file=sys.stderr)
        if not tasks and yx.get("tasks"):
            try:
                tasks = yx_tasks(yx["tasks"])
            except Exception as e:
                print("游侠任务失败: %s" % e, file=sys.stderr)

    # 旧源（好游快爆）兜底
    if not tasks or not big_maps or not season_img_path or not season_map:
        try:
            o = old_parse()
            if not tasks and o["tasks"]:
                tasks = [{"num": i, "name": t["name"], "desc": t.get("desc", ""),
                          "images": [t["img"]] if t.get("img") else []}
                         for i, t in enumerate(o["tasks"], 1)]
            if not season_map:
                season_map = o["season"]
            if download_images and not season_img_path and o["season_img"]:
                p = os.path.join(IMG_DIR, "%s_季蜡.jpg" % stamp)
                try:
                    if save_bytes(http_bytes(o["season_img"],
                                             referer="https://www.onebiji.com/"), p):
                        season_img_path = p
                except Exception as e:
                    print("季蜡图(旧源)下载失败: %s" % e, file=sys.stderr)
            if not big_maps:
                big_maps = o["big_maps"]
        except Exception as e:
            print("旧源失败: %s" % e, file=sys.stderr)

    # ---- 任务配图（遵守 NO_IMG_TASKS）
    task_img_paths = []
    for t in tasks:
        name = t["name"]
        t["img"] = (t.get("images") or [""])[0]
        t.pop("images", None)
        t.pop("img_path", None)
        if not download_images or not needs_image(name):
            continue
        num = t.get("num") or 1
        path = os.path.join(IMG_DIR, "%s_任务%d.jpg" % (stamp, num))
        saved = ""
        urls = [t["img"]] if t.get("img") else []
        for u in urls:
            try:
                if save_bytes(http_bytes(u), path):
                    saved = path
                    break
            except Exception as e:
                print("任务图下载失败 %s: %s" % (name, e), file=sys.stderr)
        if saved:
            t["img_path"] = saved
            task_img_paths.append(saved)

    return {
        "date": today.strftime("%Y-%m-%d"),
        "page_date": page_date,
        "season": season_map,
        "season_points": season_points,
        "big_maps": big_maps,
        "big_groups": [],
        "tasks": tasks,
        "season_img": season_img_path,
        "task_imgs": task_img_paths,
    }


def build_report(download_images=True):
    """兼容旧接口（sky_server.py 调用）。"""
    return collect(download_images=download_images)


def main():
    r = collect(download_images=True)
    tasks = r["tasks"]
    print("日期: " + r["date"])
    print("季蜡: " + (r["season"] or "未知"))
    if r["season_points"]:
        print("季蜡点位: " + "；".join(r["season_points"]))
    print("大蜡: " + ("/".join(r["big_maps"]) if r["big_maps"] else "未知"))
    print("每日任务:")
    if tasks:
        for t in tasks:
            d = (t.get("desc") or "").strip()
            print("- " + t["name"] + ("｜" + d if d else ""))
    else:
        print("- 未解析到")

    media = []
    if r.get("season_img"):
        media.append(r["season_img"])
    media.extend(r.get("task_imgs") or [])
    for p in media:
        print("MEDIA:" + p.replace("\\", "/"))


if __name__ == "__main__":
    main()
