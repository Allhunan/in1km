# in1km.com 一公里本地团购导航（MVP，2026-12-15 构建，未部署）

## 结构
- `build_data.py` 数据管线：侠侣抓取 JSON -> Hugo content + `data/products.json`，可复跑幂等
- `pipeline/candidates.json` 候选产品 ID 137 个（厦门+大湾区，含 11 个 shelf_status=1 预约未开售厦门新品，开售后复跑自动入选）；`pipeline/old/` 重抓前的旧抓取备份；`pipeline/report.json` 最近一次生成统计
- `layouts/` 自写极简模板（无外部主题/字体/CDN，系统字体栈，大陆可达优先）
- `public/` 构建产物（1.5MB，193 页；入选 91 个：厦门51/广州21/佛山5/深圳5/东莞4/惠州3/江门2；自助餐46/酒店套餐31/亲子乐园14）

## 日常更新（将来每日同步的打法，本次未建 cron）
1. 用 xialv-mitm 工具链重抓候选 ID（proxy.js 18080 + headless Chrome 9224 + `node batch_cdp.js 9224 <ids...>`，见 AGENTS.md）
2. `python3 build_data.py`（过滤 shelf_status==2 且有可售套餐；品类按标题关键词规则分类；电话号码剔除）
3. `~/workspace/bin/hugo --cleanDestinationDir` 后部署 public/

## 页面
- 首页：附近优惠（geolocation + haversine 距离排序最近 20 个，失败回退选城）、城市入口、品类筛选、今日推荐
- 城市页 `/city/<slug>/`：品类前端筛选
- 产品页 `/p/<id>/`：图集（热链 img.xialv.com，referrerpolicy=no-referrer）、套餐表、地址、有效期、评价数
- 中转页 `/go/<id>/`：微信内自动跳侠侣推广链接（a=union/b8v537pf），微信外二维码+复制链接

## 待定
- 托管未定（国内 OSS/CDN 或现有服务器，用户定），未部署、未改 DNS
- 图片热链协议是否覆盖中文站，待用户确认
- 珠海/中山/肇庆暂无在售候选产品，未生成城市页
- 扩量至 100–150 个待补抓大湾区新品（2026-12-15 后台会话 egress 限制挡住 CDP 抓取，须在主对话重跑 proxy+Chrome+batch_cdp 抓城市页新 ID；城市页探针 `pipeline/probe_city.js` 已备）
