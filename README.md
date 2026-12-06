# Bilibili SponsorBlock 服务器列表

## 说明

本项目不提供任何可用服务器，一切数据均由社区提交维护。

数据源为 [`data/servers.json`](data/servers.json)，结构定义见 [`schema/server-list.schema.json`](schema/server-list.schema.json)。使用者可自行读取 JSON 并按自己的需要处理。

## 获取数据

- Raw JSON：<https://raw.githubusercontent.com/BilibiliSponsorBlock/server_list/main/data/servers.json>

## 提交服务器

修改 `data/servers.json` 并提交 PR。每条记录包含客户端访问地址 `url`、记录所有者 `owner`（提交者的 GitHub 用户名）、可留空的上游地址 `upstreamUrl`，以及可留空的提供者名称和链接 `provider.name`、`provider.url`。镜像提供者示例为 GitHub，链接可填写对应的公开代码仓库或托管项目。PR 必须通过主服务器 `GET /api/ready` 检查；已有记录仅允许其 `owner` 更新或删除。记录的 `owner` 创建后不能通过社区 PR 转移。

本地校验：

```sh
python scripts/catalog.py
python scripts/check_availability.py
```

`main` 分支规则要求 `validate` 和 `approve` 状态检查、至少一项 PR 批准，并禁止直接推送和强制推送。目录 PR 会在受信任的工作流中校验记录所有权和 `/api/ready`；仅修改目录文件且全部通过时才由 Actions 自动批准。包含其他文件的 PR 需人工批准。

## 许可

项目代码和文档采用 MIT 许可证。
