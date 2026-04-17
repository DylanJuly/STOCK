**当前已完成的工作**

目前已经完成的主线，不是“模型训练”，而是**后端最小可运行闭环 + 单股票数据采集与中间数据构建**。围绕固定股票 `000001 平安银行`，已经做过并实际落地的内容有：

- FastAPI 后端最小骨架
- 历史行情采集原型
- 新闻接口采集原型
- 新闻日级聚合原型
- 行情特征工程原型
- 行情与新闻特征融合原型
- 东方财富股吧“热门”帖子历史原始库构建器
- 东方财富股吧“全部”帖子历史原始库构建器的第一版

要特别提醒下一个 AI：  
**当前仓库文档与最新项目方向不完全一致。** 仓库里的 [AGENTS.md](C:\Users\M7DI\Desktop\F\Stock\AGENTS.md)、[PROJECT_SPEC.md](C:\Users\M7DI\Desktop\F\Stock\PROJECT_SPEC.md)、[TODO_PHASE1](C:\Users\M7DI\Desktop\F\Stock\TODO_PHASE1) 还没有完全同步到“东方财富股吧热门/全部帖子是第一阶段主文本源”的最新方向。  
但用户当前真实要求已经明确转向：

- 主文本源优先股吧帖子，不是资讯页
- 当前重点是“全部”帖子历史抓取
- 目标时间窗口尽量覆盖到 `2021-01-01`
- 评论先不抓

**已完成的代码与数据，按模块说明**

1. **项目协作与配置**
- [AGENTS.md](C:\Users\M7DI\Desktop\F\Stock\AGENTS.md)
  已存在，约束是：
  - 编码前必须先给“理解 / 计划文件 / 步骤 / 风险点”
  - 默认中文
  - 不要擅自扩范围
  - 每个代码文件要有注释
- [config.py](C:\Users\M7DI\Desktop\F\Stock\backend\app\core\config.py)
  现在已经被我重写成可读版本，集中管理当前所有原型配置。
  里面保留了三类关键配置：
  - 行情/新闻/特征/融合 CSV 路径
  - 热门帖子爬虫配置
  - 全部帖子爬虫配置

当前新增且重要的“全部帖子”配置有：
- `eastmoney_all_page_url = "https://guba.eastmoney.com/list,000001.html"`
- `all_posts_raw_csv_path = backend/data/news/000001_all_posts_raw.csv`
- `all_posts_since_2021_csv_path = backend/data/news/000001_all_posts_since_2021.csv`
- `all_crawler_cutoff_date = "2021-01-01"`
- `all_crawler_start_page = 1`
- `all_crawler_max_pages_per_run = 20`
- `all_crawler_max_consecutive_anomaly_pages = 3`
- `all_crawler_retry_times = 2`
- `all_list_page_sleep_seconds = 0.6`
- `all_detail_page_sleep_seconds = 0.8`

2. **后端骨架**
- [main.py](C:\Users\M7DI\Desktop\F\Stock\backend\app\main.py)
- [routes.py](C:\Users\M7DI\Desktop\F\Stock\backend\app\api\routes.py)
- [requirements.txt](C:\Users\M7DI\Desktop\F\Stock\backend\requirements.txt)

这些已经是可运行状态。已有接口包括：
- `/health`
- 行情采集 / 读取
- 新闻接口采集 / 读取
- 新闻日级读取
- 行情特征读取
- 融合特征读取

3. **行情链路**
- [market_collector.py](C:\Users\M7DI\Desktop\F\Stock\backend\app\services\collector\market_collector.py)
  功能：
  - 用 AKShare 抓 `000001` 历史日线
  - 保存到 CSV
- 产物：
  - [000001_daily_history.csv](C:\Users\M7DI\Desktop\F\Stock\backend\data\market\000001_daily_history.csv)

- [market_feature_engineering.py](C:\Users\M7DI\Desktop\F\Stock\backend\app\services\market_feature_engineering.py)
  功能：
  - 从原始行情生成基础特征
  - 包含 `return_1d`、`ma5`、`ma10`
- 产物：
  - [000001_market_features.csv](C:\Users\M7DI\Desktop\F\Stock\backend\data\features\000001_market_features.csv)

4. **新闻接口链路**
- [news_collector.py](C:\Users\M7DI\Desktop\F\Stock\backend\app\services\collector\news_collector.py)
  功能：
  - 采 AKShare 新闻接口
  - 目前只适合原型验证，不适合长期历史训练集
- 产物：
  - [000001_news.csv](C:\Users\M7DI\Desktop\F\Stock\backend\data\news\000001_news.csv)

- [news_daily_aggregator.py](C:\Users\M7DI\Desktop\F\Stock\backend\app\services\news_daily_aggregator.py)
  功能：
  - 清洗新闻 CSV
  - 聚合成日级新闻统计
- 产物：
  - [000001_news_daily.csv](C:\Users\M7DI\Desktop\F\Stock\backend\data\news\000001_news_daily.csv)

5. **融合链路**
- [feature_fusion.py](C:\Users\M7DI\Desktop\F\Stock\backend\app\services\feature_fusion.py)
  功能：
  - 以行情特征为主表
  - 左连接新闻日级聚合
  - 无新闻日期补 `0`
- 产物：
  - [000001_fused_features.csv](C:\Users\M7DI\Desktop\F\Stock\backend\data\features\000001_fused_features.csv)

6. **东方财富“热门”帖子历史原始库**
- [eastmoney_hot_crawler.py](C:\Users\M7DI\Desktop\F\Stock\backend\app\services\crawler\eastmoney_hot_crawler.py)

这份文件我已经重写成新的版本，当前状态是：

- 列表抓取：
  - 不再依赖深分页静态 HTML
  - 改成在 Selenium 浏览器上下文里执行热门列表接口 XHR
- 详情抓取：
  - Selenium 抓正文和完整发布时间
- 原始库：
  - [000001_hot_posts_raw.csv](C:\Users\M7DI\Desktop\F\Stock\backend\data\news\000001_hot_posts_raw.csv)
- 子集：
  - [000001_hot_posts_since_2020.csv](C:\Users\M7DI\Desktop\F\Stock\backend\data\news\000001_hot_posts_since_2020.csv)

当前热门链路的重要结论：
- “热门”接口真实可用页数大约只到 `49` 页左右
- 最早大约只到 `2021-11`
- 所以“热门”**不足以单独支撑近五年高密度文本库**
- 但它仍然是一个可用的高质量讨论样本源

7. **东方财富“全部”帖子历史原始库**
- [eastmoney_all_crawler.py](C:\Users\M7DI\Desktop\F\Stock\backend\app\services\crawler\eastmoney_all_crawler.py)

这是这次最后重点在做的文件。当前已经落地第一版，重要说明如下：

- 当前版本的列表抓取已经确认：
  - **不能**依赖 `list,000001_N.html` 的静态 HTML 深分页
  - 因为深页静态 HTML 基本返回同一批近期内容
- 当前版本的列表抓取现在已经改成：
  - 用 Selenium 浏览器上下文执行“全部”列表接口
  - 接口路径是：
    `webarticlelist/api/Article/Articlelist`
- 当前版本的详情抓取仍然是：
  - `requests + BeautifulSoup`
- 当前版本的主要问题是：
  - 历史详情页虽然静态能打开，但很容易“串页/重定向到错误内容”
  - 我已经加了**标题一致性校验**
  - 所以现在宁可把正文判失败，也不会把错正文写进库

当前“全部”爬虫的字段设计已经包含：
- `symbol`
- `stock_name`
- `keyword`
- `title`
- `content`
- `merged_text`
- `publish_time`
- `author`
- `read_count`
- `comment_count`
- `url`
- `post_id`
- `crawl_time`
- `list_page_url`
- `raw_update_text`
- `detail_fetch_status`
- `detail_fetch_error`

对应产物：
- [000001_all_posts_raw.csv](C:\Users\M7DI\Desktop\F\Stock\backend\data\news\000001_all_posts_raw.csv)
- [000001_all_posts_since_2021.csv](C:\Users\M7DI\Desktop\F\Stock\backend\data\news\000001_all_posts_since_2021.csv)

**这次“全部”爬虫已经验证出的关键事实**

1. **列表接口是通的**
通过 Selenium 上下文调用接口，已经验证：
- `p=1980` 落到 `2021-03` 区间
- `p=2000` 落到 `2021-03-11` 左右
这和用户手工观察一致，说明“全部”接口确实可以支撑近五年文本库。

2. **当前最大瓶颈不是列表，而是正文**
我最后一次实际跑的是：
- `start_page = 1980`
- `max_pages_per_run = 10`

结果：
- 抓取页码范围：`1980-1989`
- `pages_crawled = 10`
- 原始库：`800` 条
- `2021` 后子集：`798` 条
- 原始库最早时间：`2020-08-07 10:28:24`
- `2021` 后子集最早时间：`2021-02-03 20:37:12`

但是正文覆盖率很差：
- 原始库 `content` 非空只有 `5` 条
- `content` 为空比例约 `0.9938`

根因不是列表抓不到，而是：
- 历史详情页静态抓取大量“串页”
- 我加了标题校验后，大多数被标为：
  - `failed_detail_mismatch`
  - 或类似“内容与列表标题不一致，疑似串页或重定向”

换句话说：

- **列表历史页已经打通**
- **发布时间已经可用**
- **阅读量/评论量已经可用**
- **正文暂时没有打通**

**当前文件里的具体实现状态，供下一个 AI 接手**

1. [eastmoney_all_crawler.py](C:\Users\M7DI\Desktop\F\Stock\backend\app\services\crawler\eastmoney_all_crawler.py)
当前入口函数：
- `crawl_eastmoney_all_posts(start_page: int | None = None, max_pages_per_run: int | None = None)`

当前实现结构：
- `_AllListApiFetcher`
  - 用 Selenium 打开 [全部页入口](https://guba.eastmoney.com/list,000001.html)
  - 在页面上下文中执行：
    `webarticlelist/api/Article/Articlelist`
  - 参数是：
    - `code=000001`
    - `type=0`
    - `p=<page>`
    - `ps=80`
    - `sorttype=1`
- `_parse_all_list_payload`
  - 把接口 `re` 数组转成统一记录
  - 这里已经能拿到：
    - `post_title`
    - `user_nickname`
    - `post_click_count`
    - `post_comment_count`
    - `post_publish_time`
    - `post_last_time`
    - `post_id`
    - `post_source_id`
- `_fetch_detail_payload`
  - 当前仍是静态请求详情页
  - 先抓正文和完整发布时间
  - 再用 `_is_matching_detail_page` 做标题一致性校验
  - 不一致就返回失败状态，不污染库

2. 当前 `eastmoney_all_crawler.py` 的风险
- 列表端已经对
- 详情端目前不够对
- 需要下一步重点改成：
  - **详情页也改用浏览器抓取**
  - 或者先定位历史详情页的真实正文接口

**建议下一个 AI 的第一优先任务**

不要再改列表页。  
列表页现在已经够用了。  
下一步应该只做：

**“全部帖子历史详情页正文补抓增强”**

最合理的方向是：

1. 保持 [eastmoney_all_crawler.py](C:\Users\M7DI\Desktop\F\Stock\backend\app\services\crawler\eastmoney_all_crawler.py) 的列表接口逻辑不动
2. 只替换 `_fetch_detail_payload`
3. 优先尝试：
- Selenium 打开历史详情页
- 抓真正正文 DOM
- 抓详情页完整发布时间
4. 如果站点弹身份验证：
- 用户已经明确说了“他会在电脑前，可以配合做人机验证”
- 所以下一个 AI 可以明确告诉用户：
  - “现在需要你处理验证码/身份验证”
  - 然后继续跑

**建议的推进顺序**

1. 先保留当前 `1980-1989` 这段验证结果，不删
2. 下一步只改详情页正文抓取
3. 先在 `1980-1982` 这样的小页段上验证正文成功率
4. 验证通过后，再按区间续爬：
- `1990-1999`
- `2000-2009`
- 再逐步往前推进
5. 最后再考虑从 `1500` 左右一路补到 `2021-01-01`

**当前最重要的命令**

1. 跑“全部”帖子某个区间：
```powershell
python -c "import sys, json; sys.path.insert(0, r'C:\Users\M7DI\Desktop\F\Stock\backend'); from app.services.crawler.eastmoney_all_crawler import crawl_eastmoney_all_posts; result = crawl_eastmoney_all_posts(start_page=1980, max_pages_per_run=10); print(json.dumps(result, ensure_ascii=False, indent=2))"
```

2. 跑“热门”帖子某个区间：
```powershell
python -c "import sys, json; sys.path.insert(0, r'C:\Users\M7DI\Desktop\F\Stock\backend'); from app.services.crawler.eastmoney_hot_crawler import crawl_eastmoney_hot_posts; result = crawl_eastmoney_hot_posts(start_page=1, max_pages_per_run=60); print(json.dumps(result, ensure_ascii=False, indent=2))"
```

3. 当前“全部”数据文件：
- [000001_all_posts_raw.csv](C:\Users\M7DI\Desktop\F\Stock\backend\data\news\000001_all_posts_raw.csv)
- [000001_all_posts_since_2021.csv](C:\Users\M7DI\Desktop\F\Stock\backend\data\news\000001_all_posts_since_2021.csv)

4. 当前“热门”数据文件：
- [000001_hot_posts_raw.csv](C:\Users\M7DI\Desktop\F\Stock\backend\data\news\000001_hot_posts_raw.csv)
- [000001_hot_posts_since_2020.csv](C:\Users\M7DI\Desktop\F\Stock\backend\data\news\000001_hot_posts_since_2020.csv)

**一句话总结给下一个 AI**

现在真正已经打通的是：

- `000001` 东方财富股吧“全部”帖子 **历史列表接口**
- 并且已经能按页码落到 `2021-03` 附近
- `publish_time / author / read_count / comment_count / title / url / post_id` 已经可用

现在真正还没打通的是：

- **历史详情页正文**
- 因为静态详情页会串页，当前标题一致性校验把大部分正文拦掉了

所以下一个 AI 不要再重做列表，不要再纠缠深分页 URL。  
**直接把“全部”帖子详情页正文抓取改成浏览器方案，才是下一步最关键的工作。**
