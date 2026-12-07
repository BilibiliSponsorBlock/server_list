# Bilibili SponsorBlock 服务器列表

## 说明

本项目不提供任何可用服务器，一切数据均由社区提交维护。

数据源为 [`data/servers.json`](data/servers.json)，结构定义见 [`schema/server-list.schema.json`](schema/server-list.schema.json)。使用者可自行读取 JSON 并按自己的需要处理。

## 获取数据

- Raw JSON：<https://raw.githubusercontent.com/BilibiliSponsorBlock/server_list/main/data/servers.json>

## 提交服务器

修改 `data/servers.json` 并提交 PR。每条记录以 `url` 标识服务器，并包含 `owner`、可留空的 `upstreamUrl` 和提供者信息 `provider.name`、`provider.url`。这些字段以外不要求服务器编号、地区、运营者或描述。社区新增记录的 `owner` 应为提交者的 GitHub 用户名；仓库维护者可以使用仓库所属组织名 `BilibiliSponsorBlock`。社区成员只能修改或删除自己所有的记录。

本地校验：

```sh
python scripts/catalog.py
python scripts/check_availability.py
```

`main` 分支要求 `validate` 和 `approve` 状态检查及 PR 批准。目录 PR 会校验 JSON 结构、记录所有权和主地址的 `/api/ready`；仅修改目录文件且全部通过时才由 Actions 自动批准。包含其他文件的 PR 需人工批准。仓库维护者可绕过分支规则直接推送，其他人必须通过 PR。

## 许可

项目代码和文档采用 MIT 许可证。
