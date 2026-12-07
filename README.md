# Bilibili SponsorBlock 服务器列表

本仓库以 [`data/servers.json`](data/servers.json) 保存服务器列表，结构定义见 [`schema/server-list.schema.json`](schema/server-list.schema.json)。使用者可以通过 GitHub Contents API 获取 JSON，再按自己的需要处理。

## 获取数据

- Raw JSON：<https://raw.githubusercontent.com/BilibiliSponsorBlock/server_list/main/data/servers.json>

## 提交服务器

修改 `data/servers.json` 并提交 PR。每条记录以 `url` 作为唯一标识，包含上游地址 `upstreamUrl`、节点类型 `role`、记录所有者 `owner` 和提供者信息 `provider`。

新增记录时，`owner` 填写提交者的 GitHub 用户名。仓库维护者可以使用仓库所属组织名 `BilibiliSponsorBlock`；其他提交者不能使用该组织名，也不能修改或删除组织名下的记录。社区成员只能修改或删除自己所有的记录。

`role` 填写 `mirror` 或 `primary`。默认使用 `mirror`；只有明确知道该节点承担主服务器角色时才填写 `primary`。

### 完整参考记录

以下示例展示了所有字段的填写方式：

```json
{
  "owner": "BilibiliSponsorBlock",
  "url": "https://bsb.prts.cc",
  "upstreamUrl": "",
  "role": "mirror",
  "provider": {
    "name": "BilibiliSponsorBlock",
    "url": ""
  }
}
```

- `owner`：记录所有者的 GitHub 用户名。仓库维护者可使用 `BilibiliSponsorBlock`。
- `url`：客户端访问的服务器地址，也是去重和更新记录时使用的唯一键。
- `upstreamUrl`：上游服务器地址；没有上游时填写空字符串。
- `role`：节点类型，取值为 `mirror` 或 `primary`，默认建议 `mirror`。
- `provider.name`：提供者名称，可留空。
- `provider.url`：提供者主页或公开项目地址，可留空。

## 校验

```sh
python scripts/catalog.py
python scripts/check_availability.py
```

## 许可

项目代码和文档采用 MIT 许可证。
