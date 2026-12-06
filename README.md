# Bilibili SponsorBlock 服务器列表

## 说明

本项目不提供任何可用服务器，一切数据均由社区提交维护。

数据源为 [`data/servers.json`](data/servers.json)，结构定义见 [`schema/server-list.schema.json`](schema/server-list.schema.json)。使用者可自行读取 JSON 并按自己的需要处理。

## 获取数据

- Raw JSON：<https://raw.githubusercontent.com/BilibiliSponsorBlock/server_list/main/data/servers.json>
- GitHub Contents API：<https://api.github.com/repos/BilibiliSponsorBlock/server_list/contents/data/servers.json>

以上地址读取 `main` 分支中的当前文件内容。Contents API 返回 GitHub 文件对象，其中 `content` 字段为 Base64 编码；Raw 地址直接返回 JSON 文件。

## 提交服务器

修改 `data/servers.json` 并提交 PR。每条记录包含客户端访问地址 `url`、可留空的上游地址 `upstreamUrl`，以及可留空的提供者名称和链接 `provider.name`、`provider.url`。镜像提供者示例为 GitHub，链接可填写对应的公开代码仓库或托管项目。

PR 工作流会按 Schema 和目录校验规则检查 JSON。仅修改 `data/servers.json` 且通过校验的非草稿 PR 会自动批准。自动批准不会自动合并 PR。仓库管理员可在 GitHub Actions 设置中允许 Actions 创建和批准 PR，并按需设置分支保护规则。

本地校验：

```sh
python scripts/catalog.py
```

## 许可

项目代码和文档采用 MIT 许可证。
