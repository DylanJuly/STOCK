# 东方财富股吧帖子采集器

这个脚本用于低频采集东方财富股吧“全部 / 最新发帖”列表中的帖子，并抓取详情正文。默认目标是 `000001` 平安银行，按近五年、每天最多 5 条输出 `JSONL` 和 `CSV`。

## 安装

```powershell
python -m pip install -r requirements.txt
```

## 运行

按固定时间窗口运行：

```powershell
python .\eastmoney_guba_crawler.py `
  --symbol 000001 `
  --stock-name 平安银行 `
  --keyword 平安银行 `
  --start-date 2021-04-16 `
  --end-date 2026-04-16 `
  --per-day 5 `
  --output-dir data
```

输出文件：

- `data/eastmoney_guba_000001_20210416_20260416.jsonl`
- `data/eastmoney_guba_000001_20210416_20260416.csv`
- `data/eastmoney_guba_000001_20210416_20260416.errors.jsonl`

主 `JSONL` 和 `CSV` 只保存详情校验成功的记录，并且每个自然日最多保留 `--per-day` 条。`mismatch`、`parse_error`、`http_error` 等失败记录会写入 `.errors.jsonl`，用于排查反爬或错页问题，不进入训练数据。

脚本默认启用断点续爬：同一个输出文件里已经成功抓取过的 `post_id` 不会重复抓。需要从头运行时，换一个输出目录，或使用 `--no-resume` 并自行处理旧文件。

## 关键行为

- 列表使用东方财富前端的 CDN 数据源 `gbcdn.dfcfw.com/gbapi/webarticlelist_api_Article_Articlelist.js`，参数 `sorttype=0` 对应“最新发帖”。静态分页 HTML 可能返回重复页，不再作为主列表源。
- 详情优先使用移动端 JSON 接口 `mguba.eastmoney.com/api/getArticle?postid=...` 获取正文。这个接口按 `postid` 返回结构化数据，比 PC 详情 HTML 更不容易出现错帖。
- 如果移动端接口失败，会兜底请求普通 PC 详情页 `guba.eastmoney.com/news,{bar_code},{post_id}.html` 或财富号详情页。
- 每条详情都会校验返回的 `post_id` 是否等于列表 `post_id`；不一致会标记为 `mismatch` 并重试，不会写入主训练数据。
- 详情页必须解析出正文和发布时间；空正文或空发布时间会标记为失败。
- 默认详情请求随机等待 `1-3` 秒，列表请求随机等待 `0.5-1.5` 秒。
- 连续失败达到阈值会自动暂停，避免继续触发反爬。

## 测试

```powershell
python -m unittest discover -s tests
```
