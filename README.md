# Bilibili SponsorBlock 服务器列表

本仓库以 [`data/servers.json`](data/servers.json) 保存服务器列表，结构定义见 [`schema/server-list.schema.json`](schema/server-list.schema.json)。

## 获取数据

- Raw JSON：<https://raw.githubusercontent.com/BilibiliSponsorBlock/server_list/main/data/servers.json>

## 服务器地址

#### primary

- https://bsb.prts.cc
- https://bsb.mugendaimewtype.com

#### mirror

- https://120-25-171-215.sslip.io
- https://bsb.nkbe.top
- https://bsb.958008.xyz
- https://bsb.nekoha149.dpdns.org
- https://bsbvc.nekoha149.dpdns.org
- https://bsb.yqu.moe
- https://bsb.9612306.xyz
- https://eo.bsb.9612306.xyz
- https://bsb.moemc.eu.org
- https://bili.vps-hz2-ali.wzjer.com
- https://bsb.0doo.dev
- https://bsb.konfan.cn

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
python scripts/check_availability.py
```

目录单文件 PR 会由 Actions 校验 JSON 结构、记录所有权和本次新增或修改服务器的 `/api/ready`。检查通过后自动批准并 squash 合并；其他文件变更以及需要调整记录所有者的 PR 由维护者审核。

## 贡献者

<a href="https://github.com/BilibiliSponsorBlock/server_list/graphs/contributors">
<img src="https://contrib.rocks/image?repo=BilibiliSponsorBlock/server_list" alt="contributors" />
</a>

## 许可

项目代码和文档采用 MIT 许可证。
