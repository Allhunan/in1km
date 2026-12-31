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
CITIES = {  # 城市 -> slug。2026-12-31 用户定：可加其他城市，有产品落地就新开城市页。
    # 广东21 + 福建9 + 广西14 + 海南 + 江西11 + 湖南13 + 全国主要城市。
    # 不在表内的城市产品会被 report 标「新城市待补slug」，补一行重跑即开城，不静默丢弃。
    "广州": "guangzhou", "深圳": "shenzhen", "珠海": "zhuhai", "汕头": "shantou",
    "佛山": "foshan", "韶关": "shaoguan", "湛江": "zhanjiang", "肇庆": "zhaoqing",
    "江门": "jiangmen", "茂名": "maoming", "惠州": "huizhou", "梅州": "meizhou",
    "汕尾": "shanwei", "河源": "heyuan", "阳江": "yangjiang", "清远": "qingyuan",
    "东莞": "dongguan", "中山": "zhongshan", "潮州": "chaozhou", "揭阳": "jieyang",
    "云浮": "yunfu",
    "福州": "fuzhou", "厦门": "xiamen", "莆田": "putian", "三明": "sanming",
    "泉州": "quanzhou", "漳州": "zhangzhou", "南平": "nanping", "龙岩": "longyan",
    "宁德": "ningde",
    "南宁": "nanning", "柳州": "liuzhou", "桂林": "guilin", "梧州": "wuzhou",
    "北海": "beihai", "防城港": "fangchenggang", "钦州": "qinzhou", "贵港": "guigang",
    "玉林": "yulin", "百色": "baise", "贺州": "hezhou", "河池": "hechi",
    "来宾": "laibin", "崇左": "chongzuo",
    "海口": "haikou", "三亚": "sanya", "三沙": "sansha", "儋州": "danzhou",
    "南昌": "nanchang", "景德镇": "jingdezhen", "萍乡": "pingxiang", "九江": "jiujiang",
    "新余": "xinyu", "鹰潭": "yingtan", "赣州": "ganzhou", "吉安": "jian",
    "宜春": "yichun", "抚州": "fuzhou-jiangxi", "上饶": "shangrao",
    "长沙": "changsha", "株洲": "zhuzhou", "湘潭": "xiangtan", "衡阳": "hengyang",
    "邵阳": "shaoyang", "岳阳": "yueyang", "常德": "changde", "张家界": "zhangjiajie",
    "益阳": "yiyang", "郴州": "chenzhou", "永州": "yongzhou", "怀化": "huaihua",
    "娄底": "loudi",
    "北京": "beijing", "上海": "shanghai", "天津": "tianjin", "重庆": "chongqing",
    "杭州": "hangzhou", "宁波": "ningbo", "温州": "wenzhou", "嘉兴": "jiaxing",
    "绍兴": "shaoxing", "金华": "jinhua", "南京": "nanjing", "苏州": "suzhou",
    "无锡": "wuxi", "常州": "changzhou", "徐州": "xuzhou", "合肥": "hefei",
    "武汉": "wuhan", "郑州": "zhengzhou", "西安": "xian", "成都": "chengdu",
    "绵阳": "mianyang", "昆明": "kunming", "贵阳": "guiyang", "济南": "jinan",
    "青岛": "qingdao", "烟台": "yantai", "大连": "dalian", "沈阳": "shenyang",
    "长春": "changchun", "哈尔滨": "haerbin", "石家庄": "shijiazhuang",
    "太原": "taiyuan", "呼和浩特": "huhehaote", "乌鲁木齐": "wulumuqi",
    "兰州": "lanzhou", "银川": "yinchuan", "西宁": "xining", "拉萨": "lasa",
    # 其余省份地级市（产品先落地、城市页后开，映射先备齐）
    "湖州": "huzhou", "衢州": "quzhou", "舟山": "zhoushan", "台州": "taizhou",
    "丽水": "lishui",
    "芜湖": "wuhu", "蚌埠": "bengbu", "淮南": "huainan", "马鞍山": "maanshan",
    "淮北": "huaibei", "铜陵": "tongling", "安庆": "anqing", "黄山": "huangshan",
    "滁州": "chuzhou", "阜阳": "fuyang", "宿州": "suzhou-anhui", "六安": "luan",
    "亳州": "bozhou", "池州": "chizhou", "宣城": "xuancheng",
    "淄博": "zibo", "枣庄": "zaozhuang", "东营": "dongying", "潍坊": "weifang",
    "济宁": "jining", "泰安": "taian", "威海": "weihai", "日照": "rizhao",
    "临沂": "linyi", "德州": "dezhou", "聊城": "liaocheng", "滨州": "binzhou",
    "菏泽": "heze",
    "唐山": "tangshan", "秦皇岛": "qinhuangdao", "邯郸": "handan", "邢台": "xingtai",
    "保定": "baoding", "张家口": "zhangjiakou", "承德": "chengde", "沧州": "cangzhou",
    "廊坊": "langfang", "衡水": "hengshui",
    "大同": "datong", "阳泉": "yangquan", "长治": "changzhi", "晋城": "jincheng",
    "朔州": "shuozhou", "晋中": "jinzhong", "运城": "yuncheng", "忻州": "xinzhou",
    "临汾": "linfen", "吕梁": "lvliang",
    "鞍山": "anshan", "抚顺": "fushun", "本溪": "benxi", "丹东": "dandong",
    "锦州": "jinzhou", "营口": "yingkou", "阜新": "fuxin", "辽阳": "liaoyang",
    "盘锦": "panjin", "铁岭": "tieling", "朝阳": "chaoyang-liaoning", "葫芦岛": "huludao",
    "吉林": "jilin", "四平": "siping", "辽源": "liaoyuan", "通化": "tonghua",
    "白山": "baishan", "松原": "songyuan", "白城": "baicheng", "延边": "yanbian",
    "齐齐哈尔": "qiqihaer", "鸡西": "jixi", "鹤岗": "hegang", "双鸭山": "shuangyashan",
    "大庆": "daqing", "伊春": "yichun", "佳木斯": "jiamusi", "七台河": "qitaihe",
    "牡丹江": "mudanjiang", "黑河": "heihe", "绥化": "suihua",
    "黄石": "huangshi", "十堰": "shiyan", "宜昌": "yichang", "襄阳": "xiangyang",
    "鄂州": "ezhou", "荆门": "jingmen", "孝感": "xiaogan", "荆州": "jingzhou",
    "黄冈": "huanggang", "咸宁": "xianning", "随州": "suizhou", "恩施": "enshi",
    "开封": "kaifeng", "洛阳": "luoyang", "平顶山": "pingdingshan", "安阳": "anyang",
    "鹤壁": "hebi", "新乡": "xinxiang", "焦作": "jiaozuo", "濮阳": "puyang",
    "许昌": "xuchang", "漯河": "luohe", "三门峡": "sanmenxia", "南阳": "nanyang",
    "商丘": "shangqiu", "信阳": "xinyang", "周口": "zhoukou", "驻马店": "zhumadian",
    "自贡": "zigong", "攀枝花": "panzhihua", "泸州": "luzhou", "德阳": "deyang",
    "广元": "guangyuan", "遂宁": "suining", "内江": "neijiang", "乐山": "leshan",
    "南充": "nanchong", "眉山": "meishan", "宜宾": "yibin", "广安": "guangan",
    "达州": "dazhou", "雅安": "yaan", "巴中": "bazhong", "资阳": "ziyang",
    "遵义": "zunyi", "六盘水": "liupanshui", "安顺": "anshun", "毕节": "bijie",
    "铜仁": "tongren",
    "曲靖": "qujing", "玉溪": "yuxi", "保山": "baoshan", "昭通": "zhaotong",
    "丽江": "lijiang", "普洱": "puer", "临沧": "lincang", "大理": "dali",
    "宝鸡": "baoji", "咸阳": "xianyang", "渭南": "weinan", "延安": "yanan",
    "汉中": "hanzhong", "榆林": "yulin-shaanxi", "安康": "ankang", "商洛": "shangluo",
    "天水": "tianshui", "武威": "wuwei", "张掖": "zhangye", "平凉": "pingliang",
    "酒泉": "jiuquan", "庆阳": "qingyang", "定西": "dingxi", "陇南": "longnan",
    "包头": "baotou", "乌海": "wuhai", "赤峰": "chifeng", "通辽": "tongliao",
    "鄂尔多斯": "eerduosi", "呼伦贝尔": "hulunbeier", "巴彦淖尔": "bayannaoer",
    "乌兰察布": "wulanchabu",
    "克拉玛依": "kelamayi", "吐鲁番": "tulufan", "哈密": "hami", "喀什": "kashi",
    "阿克苏": "akesu", "和田": "hetian", "伊犁": "yili",
    "石嘴山": "shizuishan", "吴忠": "wuzhong", "固原": "guyuan", "中卫": "zhongwei",
    "海东": "haidong", "日喀则": "rikaze", "林芝": "linzhi", "山南": "shannan",
}

def parse_city(addr, fallback=""):
    """从地址解析地级市：直辖市 / 省·自治区+市 / 地址以市开头。解析不到用候选城市。"""
    addr = addr or ""
    m = re.match(r"(北京|上海|天津|重庆)市", addr)
    if m:
        return m.group(1)
    m = re.search(r"(?:省|自治区)(.+?)市", addr)
    if m:
        return m.group(1)
    m = re.match(r"(.+?)市", addr)
    if m and m.group(1) in CITIES:
        return m.group(1)
    return fallback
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
        # 2026-12-31 起不再限厦门+大湾区：产品落到哪个城市就开哪个城市页。
        # 地址解析出的城市为准（防候选城市误标）；表外城市不静默丢，标待补slug。
        city = parse_city(addr, c.get("city") or "")
        if city not in CITIES:
            dropped.append({"id": pid, "reason": f"新城市待补slug:{city}（在build_data.py的CITIES补一行后重跑即开城）"}); continue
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
