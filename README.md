# Bilibili SponsorBlock 服务器列表

本仓库以 [`data/servers.json`](data/servers.json) 保存服务器列表，结构定义见 [`schema/server-list.schema.json`](schema/server-list.schema.json)。

## 获取数据

- Raw JSON：<https://raw.githubusercontent.com/BilibiliSponsorBlock/server_list/main/data/servers.json>

## 收录标准

本目录仅收录**官方主服务器**及**同步官方数据的镜像节点**：

- 不收录独立数据库、分叉网络或使用本地独立写入源（如 `/api/capabilities` 返回 `role: "primary"`、`dataSource: "authoritative"` 或 `writePolicy: "local"`）的第三方后端实现；纯透明反向代理官方主服（`/api/capabilities` 与官方主服完全一致且通过一致性校验）的节点可作为 `mirror` 收录。
- 社区提交的节点默认必须为 `role: "mirror"`，且 `upstreamUrl` 必须填写已在目录中登记的上游服务器地址。
- 镜像节点不得篡改、伪造或注入非官方上游的片段数据；一旦在 PR 检查或定期巡检中发现数据不一致或掺假行为，将被拒绝或移出目录。

## 提交服务器

修改 `data/servers.json` 并提交 PR。每条记录以 `url` 作为唯一标识，包含上游地址 `upstreamUrl`、节点类型 `role`、地区 `region`、读写模式 `mode`、可选 IP 协议栈 `ipStack`、记录所有者 `owner` 和提供者信息 `provider`。

新增记录时，`owner` 填写提交者的 GitHub 用户名。社区成员只能修改或删除自己所有的记录。

`role` 填写 `mirror` 或 `primary`。默认使用 `mirror`；只有明确知道该节点承担主服务器角色时才填写 `primary`。

### 完整参考注释

以下 JSONC 示例列出单条服务器记录的全部字段及填写说明。注释仅供参考，**提交到 `servers.json` 时请删除注释**；正式数据文件使用标准 JSON。

```jsonc
{
  "owner": "your-github-username", // 记录所有者，请填写提交者自己的 GitHub 用户名
  "url": "https://your-server.example", // 客户端访问的 HTTPS 地址，也是记录的唯一键，请确保填写正确
  "upstreamUrl": "", // 上游服务器地址；没有上游时或不想填写时留空
  "role": "mirror", // 节点类型：mirror（镜像）或 primary（主）；默认请用 mirror，确认自己为主节点时才用 primary
  "region": "", // 节点地区或网络类型（如 CN、HK、JP、SG、Global-CDN）；允许留空
  "mode": "", // 读写模式：read-write、upstream-first、read-only；未知时留空
  "ipStack": "", // 可选，支持的 IP 协议栈：IPv4、IPv6、All（双栈）；未知时留空或省略
  "provider": {
    "name": "", // 提供者名称；允许留空
    "url": "" // 提供者主页或公开项目地址；允许留空
  }
}
```

`role` 填写 `mirror` 或 `primary`。默认使用 `mirror`；除非明确知道自己在做什么并确认该节点承担主服务器角色，否则不要填写 `primary`。

## 校验

```sh
python scripts/catalog.py
python -m unittest discover -s tests -v
python scripts/check_availability.py
```

目录单文件 PR 会由 Actions 校验 JSON 结构、记录所有权、DNS/`ipStack`、`/api/ready`、`/api/capabilities` 以及随机抽样 `/api/skipSegments` 与官方上游的数据一致性。仅当变更全部满足 `role: "mirror"` 且 `upstreamUrl` 指向目录内已知上游时，检查通过后才会自动批准并 squash 合并；提交 `role: "primary"`、`upstreamUrl` 留空或不在目录内、修改其他文件或变更记录所有者的 PR 一律由维护者人工审核。

此外，仓库每 12 小时会自动执行一次定时巡检（`patrol` workflow），对目录内所有节点的可用性与上游数据一致性进行抽查。

## 贡献者

<a href="https://github.com/BilibiliSponsorBlock/server_list/graphs/contributors">
<img src="https://contrib.rocks/image?repo=BilibiliSponsorBlock/server_list" alt="contributors" />
</a>

## 许可

项目代码和文档采用 MIT 许可证。
