# Bilibili SponsorBlock 服务器列表

## 说明

本项目不提供任何可用服务器，一切数据均由社区提交维护。

数据源为 [`data/servers.json`](data/servers.json)，结构定义见 [`schema/server-list.schema.json`](schema/server-list.schema.json)。使用者可自行读取 JSON 并按自己的需要处理。

## 获取数据

- Raw JSON：<https://raw.githubusercontent.com/BilibiliSponsorBlock/server_list/main/data/servers.json>

## 提交服务器

修改 `data/servers.json` 并提交 PR。每条记录包含客户端访问地址 `url`、记录所有者 `owner`（提交者的 GitHub 用户名）、可留空的上游地址 `upstreamUrl`，以及可留空的提供者名称和链接 `provider.name`、`provider.url`。镜像提供者示例为 GitHub，链接可填写对应的公开代码仓库或托管项目。PR 必须通过主服务器 `GET /api/ready` 检查；已有记录仅允许其 `owner` 更新或删除。记录所有者变更需由仓库维护者审核处理。

本地校验：

```sh
python scripts/catalog.py
python scripts/check_availability.py
```

保护 `main` 分支时，配置为仅允许 PR 合并，要求 `校验服务器目录 / approve` 状态检查及至少一项批准，并禁止强制推送和规则绕过。这样其他贡献者不能直接覆盖已合并记录；记录的 `owner` 规则限制社区 PR 修改权限。

## 许可

项目代码和文档采用 MIT 许可证。
