# SamePage 即聊即记 Demo

SamePage 黑客松项目中「即聊即记」模块的本地原型。主流程是：阅读原创演示短文或搜索知乎真实文章/回答 → 将内容放入纸感阅读区 → 右侧 DeepSeek 书友围绕当前内容和选中文本陪伴交流 → 保存原话随记并关联知乎内容 ID 与对话消息。顶部「随记 N」入口可以查看保存原话及来源文章。演示文是为原型创作的虚构示例，明确标注为非知乎内容。

## 本地启动

需要 Python 3.9 或更新版本。在本目录运行：

```sh
python3 server.py
```

然后打开 http://127.0.0.1:4173 。本地数据库默认为 `work/samepage.sqlite3`。

页面顶部“搜索知乎文章”可检索、将搜索摘录放入阅读区，或跳转知乎原文。每位访客需自行配置 DeepSeek API Key；如需搜索知乎，还需填写自己的知乎开放平台 Access Secret。两项密钥仅保存在当前浏览器标签的 `sessionStorage`，按请求发送到本服务后仅用于转发至对应官方 API，不写入数据库、项目或服务器日志。关闭浏览器会话后需要重新输入。

顶部“个人 API 凭据”按钮用于配置 DeepSeek 和知乎 Access Secret。DeepSeek 可选 `DEEPSEEK_MODEL`、`DEEPSEEK_BASE_URL` 环境变量。缺少密钥、密钥无效、额度耗尽或 API 失败时会显示相应提示，不使用固定回复假装模型回答。

公开部署使用签名的 HttpOnly 匿名会话 Cookie 为访客隔离偏好、聊天、决策和随记；不需要账号注册。每位访客自己的 API Key 不写入服务器数据库。SQLite 应挂载在持久化目录，`APP_SESSION_SECRET` 应配置为稳定随机密钥，以便服务重启后保留匿名会话。访客可以在偏好中撤销记忆权限，也可从随记入口管理删除数据。

## 当前实现边界

- 知乎搜索需每位访客配置自己的 Access Secret；接口返回搜索结果中的 `ContentText` 摘录，完整文章仍通过知乎原文链接阅读。
- 每次陪伴回复会调用 DeepSeek API；真实调用费用和额度按 DeepSeek 账户规则执行。
- 数据库为 SQLite；公共部署按签名匿名会话隔离访客数据，但不提供账号登录或跨设备同步。
- 对话历史按当前浏览会话隔离，不会把另一篇文章的聊天串进模型上下文。
- 辅助记录卡片需用户在偏好中主动授权；授权后仅对较长表达展示待确认卡片，不会自动保存。
- 调试面板记录每轮多意图、策略、回复长度、追问决策、记忆/检索/保存状态和模型结果。
- 撤销记忆授权时，会同步将既有 Notes 与 Memories 的 memory_permission 关闭；删除随记会从共享素材表中移除该条。

所有聊天中的保存操作在成功写入 SQLite 后才显示成功提示。直接触发“帮我记一下”时，保存原始用户输入；消息旁保存则保存被选中的消息原文。记忆授权关闭后，不会从随记检索内容。

## 关键接口

- `GET /api/state`：阅读上下文、偏好、消息和随记
- `POST /api/chat`：提交消息并返回陪伴决策、回复及工具执行状态
- `POST /api/notes`：保存指定原文
- `DELETE /api/notes/{note_id}`：删除随记并从记忆检索素材中移除
- `POST /api/preferences`：更新交流偏好和记忆授权
- `POST /api/zhihu/search`：通过访客提供的开放平台凭据搜索真实内容；本地开发环境也可使用官方 CLI
- `GET /api/model-config`：返回模型提供方和部署默认配置状态，不返回 API Key
- `/api/chat` 使用请求头 `X-DeepSeek-API-Key`；`/api/zhihu/search` 使用 `X-Zhihu-Access-Secret`

## 公共部署

项目包含 Dockerfile 和 Railway 配置。SQLite 文件与会话签名密钥应放在 Railway 持久化卷中；示例容器默认使用 `/data/samepage.sqlite3`，部署时设置 `APP_SESSION_SECRET` 并将卷挂载到 `/data`。不要把 `.env`、API Key、SQLite 数据库或本地会话密钥提交到 GitHub。

Agent 提示词分别维护在 `agent/prompts/`；DeepSeek 调用封装在 `agent/companion.py`。
