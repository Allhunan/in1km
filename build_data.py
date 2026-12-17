#!/usr/bin/env python3
"""in1km 数据管线：侠侣抓取 JSON -> Hugo content + data/products.json。

可复跑、幂等。输入：data/candidates.json（候选 ID+城市+旧抓取日期），
抓取文件优先读 ~/workspace/bin/xialv-mitm/cdp_item_<id>.json（重抓后为新鲜），
读不到/解析失败时回退 data/old/ 并在 report 里标记 stale。
过滤：shelf_status==2 且至少一个套餐 is_saleds_finish 为假（注意是字符串 'False'）。
电话号码零出现：所有文本过 strip_phones。
"""
import json, os, re, shutil, time, html

ROOT = os.path.dirname(os.path.abspath(__file__))
CAP_DIR = os.path.expanduser("~/workspace/bin/xialv-mitm")
OLD_DIR = os.path.join(ROOT, "pipeline", "old")
CITIES = {  # 城市 -> slug（厦门 + 大湾区）
    "厦门": "xiamen", "广州": "guangzhou", "深圳": "shenzhen", "东莞": "dongguan",
    "佛山": "foshan", "珠海": "zhuhai", "中山": "zhongshan", "惠州": "huizhou",
    "江门": "jiangmen", "肇庆": "zhaoqing", "清远": "qingyuan",
}
AFF = "a=union/b8v537pf"

PHONE_RE = re.compile(
    r"(?:\+?86[-\s]?)?1[3-9]\d{9}"          # 手机
    r"|0\d{2,3}[- ]?\d{7,8}"                # 座机
    r"|400[- ]?\d{3}[- ]?\d{4}")            # 400

def strip_phones(s):
    return PHONE_RE.sub("", s or "").strip()

def classify(title, poi):
    """品类规则（按标题关键词，顺序即优先级）：
    1. 含住宿类词（住宿/入住/客房/房/晚/民宿）且像住宿套餐 -> 酒店套餐
       （酒店自助餐+住宿归酒店套餐；纯自助餐无住宿词归自助餐）
    2. 含自助类词 -> 自助餐
    3. 含亲子/乐园/景区类词 -> 亲子乐园
    4. 兜底：商户名含酒店/宾馆/度假村 -> 酒店套餐，否则亲子乐园
    """
    t = title
    stay = re.search(r"住宿|入住|客房|园林房|亲子房|大床房|双床房|套房|民宿|1晚|一晚|两天一夜|2天1夜|含房", t)
    buffet = re.search(r"自助|放题|任吃|任点", t)
    if stay:
        return "酒店套餐"
    if buffet:
        return "自助餐"
    if re.search(r"亲子|儿童|乐园|马戏|动物|水世界|水上|温泉|景区|门票|观光|游船|滑雪|冰雪|采摘|农场|博物馆|科技馆|海洋", t):
        return "亲子乐园"
    if re.search(r"酒店|宾馆|度假村|客栈", poi or ""):
        return "酒店套餐"
    return "亲子乐园"

def validity(pkg_html):
    """从 package_notice_html 提取「使用有效期」文本；提取不到返回 ''。"""
    if not pkg_html:
        return ""
    txt = html.unescape(re.sub(r"<[^>]+>", " ", pkg_html))
    txt = re.sub(r"\s+", " ", txt)
    m = re.search(r"使用有效期[:：]?\s*([^。]{4,80})", txt)
    return strip_phones(m.group(1).strip(" ，,;；")) if m else ""

def num(x):
    try:
        v = float(x)
        return int(v) if v == int(v) else v
    except (TypeError, ValueError):
        return None

def load_capture(pid):
    """返回 (result, stale, capture_date)。新鲜抓取优先。"""
    for path, stale in [(os.path.join(CAP_DIR, f"cdp_item_{pid}.json"), False),
                        (os.path.join(OLD_DIR, f"cdp_item_{pid}.json"), True)]:
        try:
            with open(path) as f:
                d = json.load(f)
            r = d.get("result") or {}
            if r.get("item"):
                date = time.strftime("%Y-%m-%d", time.localtime(os.path.getmtime(path)))
                return r, stale, date
        except Exception:
            continue
    return None, True, ""

def main():
    cand = json.load(open(os.path.join(ROOT, "pipeline", "candidates.json")))
    # 跨平台真实评价（2026-12-17 试点）：pipeline/reviews.json，键 "城市|POI"，
    # 只含名称+地址双核对的同一酒店评分/条数/短摘录+来源；无则不写字段。
    try:
        ext_reviews = json.load(open(os.path.join(ROOT, "pipeline", "reviews.json")))
    except Exception:
        ext_reviews = {}
    products, dropped, stale_ids = [], [], []
    for c in cand:
        pid = c["id"]
        r, stale, cap_date = load_capture(pid)
        if r is None:
            dropped.append({"id": pid, "reason": "无可用抓取"}); continue
        it = r["item"]
        if it.get("shelf_status") != 2:
            dropped.append({"id": pid, "reason": f"shelf_status={it.get('shelf_status')}"}); continue
        pkgs = []
        for p in r.get("package_list") or []:
            if str(p.get("is_saleds_finish")).lower() == "true":
                continue
            pkgs.append({
                "name": strip_phones(p.get("package_name") or ""),
                "price": num(p.get("shop_price")),
                "was": num(p.get("origin_price")),
                "validity": validity(p.get("package_notice_html")),
            })
        pkgs = [p for p in pkgs if p["name"] and p["price"] is not None]
        if not pkgs:
            dropped.append({"id": pid, "reason": "无可售套餐"}); continue
        # 过期下架：全部套餐有效期都有截止日且都早于今天（Asia/Shanghai）
        today = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 8 * 3600))
        ends = []
        for p in pkgs:
            ds = re.findall(r"20\d{2}-\d{2}-\d{2}", p["validity"])
            ends.append(max(ds) if ds else None)
        if ends and all(e and e < today for e in ends):
            dropped.append({"id": pid, "reason": f"已过期(截止{max(ends)})"}); continue
        store = r.get("item_store") or {}
        addr = strip_phones(store.get("address") or "")
        m = re.search(r"省(.+?)市", addr)
        if m and m.group(1) not in CITIES:
            # 地址城市不在厦门+大湾区范围（全国闪购混入），下架
            dropped.append({"id": pid, "reason": f"城市不在范围:{m.group(1)}"}); continue
        city = m.group(1) if m else c["city"]
        if city not in CITIES:
            dropped.append({"id": pid, "reason": f"城市不在范围:{city}"}); continue
        lat, lng = num(store.get("lat")), num(store.get("long"))
        if lat is None or lng is None:
            a = r.get("address") or {}
            lat, lng = num(a.get("lat")), num(a.get("long"))
        title = strip_phones(it.get("item_title") or "")
        poi = strip_phones(store.get("poi_name") or it.get("short_title") or "")
        ci = r.get("comment_info") or {}
        comments = ((ci.get("merchant_comment") or {}).get("comment_total") or 0) \
                 + ((ci.get("item_comment") or {}).get("comment_total") or 0)
        pics = [u for u in (it.get("item_pic") or []) if isinstance(u, str) and u.startswith("https://img.xialv.com/")]
        if stale:
            stale_ids.append({"id": pid, "capture_date": cap_date})
        products.append({
            "id": pid, "title": title, "poi": poi, "city": city,
            "city_slug": CITIES[city], "category": classify(title, poi),
            "price": num(it.get("shop_price")) or min(p["price"] for p in pkgs),
            "was": num(it.get("origin_price")),
            "address": addr, "lat": lat, "lng": lng,
            "pics": pics[:8], "packages": pkgs,
            "validity": next((p["validity"] for p in pkgs if p["validity"]), ""),
            "comments": comments, "stale": stale, "capture_date": cap_date,
            **({"ext_reviews": ext_reviews[f"{city}|{poi}"]}
               if f"{city}|{poi}" in ext_reviews else {}),
        })

    products.sort(key=lambda p: (p["city"], p["price"]))
    # ---- 写 Hugo content（先清旧的生成目录，保证幂等）----
    for sub in ("content/p", "content/go", "content/city"):
        d = os.path.join(ROOT, sub)
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d)
    os.makedirs(os.path.join(ROOT, "data"), exist_ok=True)
    with open(os.path.join(ROOT, "data", "products.json"), "w") as f:
        json.dump(products, f, ensure_ascii=False)

    def fm(params):
        return "---\n" + json.dumps(params, ensure_ascii=False, indent=1) + "\n---\n"
    # Hugo 支持 JSON front matter（--- 包裹 JSON 对象）
    for p in products:
        with open(os.path.join(ROOT, "content", "p", p["id"] + ".md"), "w") as f:
            f.write(fm({"title": f"{p['poi']} {p['category']}团购优惠 ¥{p['price']}起" if p["poi"] else p["title"][:30],
                        "description": f"{p['city']}{p['poi']}{p['category']}团购：{p['title'][:60]} ¥{p['price']}起，千米之内按距离找附近优惠。",
                        "layout": "product", "product": p}))
        with open(os.path.join(ROOT, "content", "go", p["id"] + ".md"), "w") as f:
            f.write(fm({"title": p["poi"] or p["title"][:30], "layout": "go",
                        "target_url": f"https://m.xialv.com/xianlu/{p['id']}?{AFF}", "sitemap": {"disable": True}}))
    by_city = {}
    for p in products:
        by_city.setdefault(p["city"], []).append(p)
    for city, slug in CITIES.items():
        if city not in by_city:
            continue
        with open(os.path.join(ROOT, "content", "city", slug + ".md"), "w") as f:
            f.write(fm({"title": f"{city}自助餐·亲子乐园·酒店套餐团购优惠",
                        "description": f"{city}本地吃喝玩乐团购优惠：自助餐、亲子乐园、酒店套餐共{len(by_city[city])}个，按距离找你附近的优惠，千米之内 in1km.com。",
                        "layout": "city",
                        "city": city, "city_slug": slug,
                        "count": len(by_city[city])}))

    report = {
        "candidates": len(cand), "selected": len(products),
        "by_city": {k: len(v) for k, v in sorted(by_city.items(), key=lambda x: -len(x[1]))},
        "by_category": {k: sum(1 for p in products if p["category"] == k)
                        for k in ("自助餐", "亲子乐园", "酒店套餐")},
        "dropped": dropped, "stale": stale_ids,
        "no_coords": [p["id"] for p in products if p["lat"] is None],
        "no_validity": [p["id"] for p in products if not p["validity"]],
        "generated_at": time.strftime("%Y-%m-%d %H:%M"),
    }
    with open(os.path.join(ROOT, "pipeline", "report.json"), "w") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print(json.dumps(report, ensure_ascii=False, indent=1))

if __name__ == "__main__":
    main()
