# 小黑盒请求契约核对记录

本文件记录插件当前隔离出的请求边界。小黑盒未提供稳定的公开自动化 API，线上写入仍以 dry-run 和读回核验为准。

## 已固定的评论写入边界

- 地址：`https://api.xiaoheihe.cn/bbs/app/comment/create`
- 方法：`POST`
- Content-Type：`application/x-www-form-urlencoded;charset=utf-8`
- 表单：`is_cy`、`link_id`、`reply_id`、`root_id`、`text`
- 主评论使用 `reply_id=-1`、`root_id=-1`。
- 楼中楼使用收到评论的真实 `reply_id` 和 `root_id`。
- 网页端查询字段使用 `web_version=3.0`、`version=999.0.4`、`client_type=web`、`x_app=heybox_website`。
- 评论写入保留当前网页账号身份 `heybox_id` 和 `device_id`，并移除读取接口专用的 `device_info` / `_notip`。
- `_time`、`nonce`、`hkey` 和 v16 `_rnd` 在限流后、请求边界统一生成；`_rnd` 使用 AES-256-GCM，明文绑定时间、nonce 和端点路径。
- v15 HMAC `_rnd` 已被小黑盒服务端拒收；写请求必须使用 v16。

## 帖子点赞边界（0.5.0）

- 地址：`https://api.xiaoheihe.cn/bbs/app/profile/award/link`
- 方法：`POST`，表单 `link_id`、`award_type`；`award_type=1` 点赞，`0` 取消。插件只发送 `1`，重复发送不会叠加。
- 读回：帖子详情里的 `is_award_link` 从 `0` 变成 `1`。
- 来源：参考 `lumingfei004/dph-heybox` 的抓包记录，不是小黑盒公开文档；每天的点赞数量由 `likes_per_day` 限制。

## 私信发送边界（0.6.0）

- 会话列表：`GET /bbs/app/user/message?list_type=2`，返回和我有私信往来的人。
- 单会话：`GET /chatroom/v2/msg/user?to_user_id=<对方UID>`，缺 `to_user_id` 时读不到任何会话内容。
- 发送：`POST /chatroom/v2/msg/user`，查询 `to_user_id`，表单 `heybox_ack_id`、`img`、`msg`、`msg_type=6`。
- 发送请求使用网页聊天面板的 User-Agent，Cookie 只带登录字段（`user_pkey`、`user_heybox_id`、`heybox_id`、`avatar`、`level`、`nickname`、`x_xhh_tokenid`），不带评论写入用的 `_rnd`。
- 确认：响应至少包含 `heychat_ack_id` / `msg_id` / `msg_seq` 之一才算发送成功；缺失时记 `send_unknown`，不重发。
- `heybox_ack_id` 为进程内单调递增的确认号，避免网页端把重复提交当成同一条消息。
- 限制信号：`禁止发送消息`、`禁止私信`、`私信功能已被限制` 触发 30 分钟暂停；`web_auth` / `name_verify` 协议提示触发 6 小时暂停并要求先在 App 完成认证。
- 来源：参考 `Whereis-Alice/astrbot_plugin_xhhrobot` 的公开实现交叉核对，本项目独立实现，未复制其代码。

## 结果与幂等边界

写请求超时、连接中断或响应形状无法确认时记录为 `send_unknown`，不自动重发。真实发送前先把动作标记为 `sending`；重启后只读帖子树核验，不根据未知结果再次写入。通知事件和动作键使用 SQLite 唯一键，已尝试的通知不会重复回复。

## 参考来源

请求契约交叉参考 `SengokuCola/xiaoheihe_adapter`、`Insect-rippler/XIAOHEIHE_MCP`、`674537331/astrbot_plugin_xiaoheihe_adapter`、`AaronZ345/xiaoheihe-cli`、`lumingfei004/dph-heybox`、`Whereis-Alice/astrbot_plugin_xhhrobot`、`fbbDirge/dsh-xhh` 和 `k1m0206/better-XiaoHeiHe`。具体固定提交和许可证记录见 `work/reference-audit/`（仅用于本地审计，不随插件发布）。
