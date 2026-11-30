# baotuo-teacher-video · 宝拓讲解视频

把一个主题或一份素材，做成「手绘会动」的讲解视频的 Web 应用：导演（大模型）写分镜，你确认后自动写口播、配音、逐页画画面、机器质检 + 看图审片、渲染成片。一条 Docker 命令部署。

基于 [liangdabiao/whiteboard-teacher-video](https://github.com/liangdabiao/whiteboard-teacher-video) 的思路和 [Frametell](https://github.com/sitor-ai/frametell) 渲染引擎：画面是代码逐笔画出来的（rough.js），不是生图，所以零生图成本、可重渲、可精修。

## 功能

- **五步流水线**：素材 → 分镜（需你确认）→ 口播 → 配音 → 画面 → 成片，每步都能手动改、让模型按意见改、或重来；也可以「一键成片」
- **素材**：粘贴文字、上传 txt / md / pdf / html、读取网页或 GitHub 仓库（README）、上传截图图片（导演会把图原样放进合适的页）
- **41 种风格**：白板、黑板、书卷、暖色插画、科技深色，以及引擎自带的蓝图、霓虹、水彩、浮世绘、像素、3D 等；29 份样片可一键打开
- **配音**：Edge 朗读（免费，无需 Key）、任何 OpenAI 兼容的语音接口（硅基流动 CosyVoice、OpenAI 等）、逐句上传或浏览器里直接录音；按句缓存，改一句只重配一句
- **免费 SVG 素材**：上传自备 SVG，用 `P.vector()` 逐笔绘制，无需生图 API；本地清洗、内容感知缓存，旧项目不自动启用
- **画面**：每页由模型写绘图代码 → 浏览器里机器检查（出界、压字幕、重叠、字太小、运行出错）→ 视觉模型看截图审片 → 退回修改，最多 N 轮；单页可按一句话修改、重画、手改代码
- **预览**：引擎自带播放器嵌在页面里（带声音、可拖动、幻灯片模式），和成片同一套代码
- **成片**：分段并行渲染 + 缓存（改一页只重渲那一段），有字幕 / 无字幕两版，SRT 字幕、口播稿、各平台发布文案（B 站、YouTube、抖音、视频号、小红书，自动带章节时间戳）
- **成片检查**：导出后用本地 FFmpeg 完整解码，检查时长、分辨率和预期音轨，通过后生成「成片检查.md」
- **其他**：背景音乐（讲话时自动压低）、封面页、项目导出 / 导入 zip、访问密码、模型用量统计
- **模型**：Anthropic 接口或任意 OpenAI 兼容接口（DeepSeek、通义、Kimi、GLM、OpenRouter、各类中转）；设置页可读取接口的模型列表，搜索并填入创作/审片模型，也支持手动填写；不依赖工具调用，纯文本输入输出

## 获取模型与弹窗操作

在「设置 → 大模型」填写接口格式、地址和 API Key，点击「获取可用模型」。弹窗会读取当前填写的配置，无需先保存；搜索模型后，选择「用于创作」或「用于审片」，点击「使用此模型」，最后保存设置。

- OpenAI 兼容接口读取所填地址下的 `/models`；Anthropic 读取 `/v1/models`（地址已包含 `/v1` 时不重复添加），支持分页及两种鉴权方式。
- 同一地址可以使用已保存的 Key；更换地址后需要重新填写 Key。获取列表不修改服务器设置，也不发起模型生成请求。
- 列表来自服务商，不保证每个模型都支持本应用的文本生成接口或看图能力。选定后可分别使用「测试主模型」「测试审片模型」和「测试审片看图」。审片模型留空时回退到主模型；看图测试使用随机色块图核对回答，不会自动修改「模型能看图」开关。测试会调用模型，可能产生少量费用，结果只代表本次样例。
- 不提供模型列表的接口仍可手动填写。弹窗提供刷新、搜索、空列表和失败提示。
- 新建视频、页面代码编辑在有未保存内容时关闭会提示确认；创建/保存期间禁止重复提交和关闭。弹窗支持 Escape、键盘焦点约束及关闭后的焦点恢复，小屏幕下内容滚动、底部操作保持可见。

项目结构评估和后续建议见 [`docs/project-review.md`](docs/project-review.md)。

## 草稿恢复与任务配置

- **浏览器草稿**：设置、分镜（表单 / JSON）、口播（句子表格 / script.js）编辑后会暂存在当前浏览器。切换页面和刷新会提示未保存修改；回来后可选择恢复或丢弃。恢复只回填编辑区，点击保存后才应用到项目。设置的两个 API Key 字段不会写入草稿，未保存的 Key 离开后需重新输入。
- **冲突与失败**：恢复时若服务端内容已变化，会提示核对；保存失败保留草稿，成功保存或明确取消后清除。浏览器存储不可用、空间不足或单份草稿超过约 2MB 时会提示。草稿只在同一浏览器、同一站点可用，清理站点数据会删除它们；它不是项目备份。
- **固定制作配置**：每个任务开始时固定模型、接口与凭证、创作偏好、配音、检查轮数和渲染参数；后续阶段、子任务及重试沿用该配置。修改全局设置作用于新任务，全局画面 / 检查并发限制仍可实时调节；项目自身的风格、配音等设置需等当前任务结束后再保存。
- **查看配置**：展开工作区底部的任务日志（刷新页面后可点击侧栏「查看最近任务」），再展开「本次制作配置」，可查看模型、有效配音设置、制作参数和提示词版本。任务启动与完成时均记录不含 API Key 字段的配置；凭证和提示词正文只保存在运行内存中，记录提示词指纹用于追踪版本。该功能不提供服务重启后的自动续跑，也不冻结部署中的引擎程序文件。

## 制作前检查与版本恢复

工作区左侧有「制作前检查」，可检查当前模型配置、分镜/口播前置条件、Node、引擎工具、提示词、浏览器和配音/渲染所需的 FFmpeg。启动制作步骤时也会按该步骤检查；缺少必要条件会阻止启动，提示项可在确认后继续。检查只读取本地配置和环境，不会请求模型服务，因此不验证账户额度、远端网络或实际看图能力。

设置保存时，后端会校验接口格式、地址、字段类型和参数范围；错误配置不会写盘。单次最长输出允许 128～262144，超时 5～3600 秒；画面并行数 1～10、检查并行数 1～8、检查轮数 1～6、配音并行数 1～8、渲染并行数 1～16，帧率支持 24/30/60。本次渲染传入的参数也会单独检查。

- **分镜、口播**：页面工具栏点击「版本记录」，对比当前内容与历史版本，点击「恢复这个版本」并确认。
- **单页画面代码**：在「画面 → 代码」弹窗中打开「版本记录」。请先保存或取消正在编辑的内容。
- 自动记录生成和保存过程中的内容变化；每份分镜、口播以及每页代码分别保留最近 20 次内容变更，连续相同的内容不重复记录，单份内容最多 2MB。旧项目首次被覆盖时会保留原内容；尚未发生过保存或生成的旧项目不会凭空出现历史。
- 恢复前会保留当前内容，恢复后也能从记录中找回。任务运行、保存或恢复期间，不允许同时恢复或启动新任务。
- 恢复分镜后需要重新确认；恢复口播后需检查配音和画面，恢复页面代码后需重新质检和生成缩略图，相关成片需重新渲染。恢复操作本身不自动发起配音、绘画或渲染。
- 版本保存在项目的 `.studio/history/`，随项目删除。目前导出的项目 zip 只携带当前内容，不携带版本记录；恢复只处理所选内容，不是整部视频的完整备份。

短暂网络错误会保留当前工作区，下一次加载成功后自动清除提示，也可点击「重试」。服务重启会将遗留的绘制、审片等进行中状态标为失败；这不代表任务会自动续跑。

## 免费增强：SVG 素材与成片检查

### 上传 SVG 逐笔绘制

在项目的「素材 → 图片」中上传 SVG，补充它是什么、想用在哪一页，然后生成分镜/画面，或对已有页面提出修改意见。上传不会自动重画旧页面，也不会调用素材生成服务。可以先用仓库里的 [`docs/assets/vector-demo.svg`](docs/assets/vector-demo.svg) 体验。

手动编辑页面也可以直接使用（组件由服务端注册，不需要写 `@extras`）：

```js
P.vector('vector-demo.svg', 500, 200, 800, 600, { at: P.c(0), dur: 2 });
```

- 文件名使用上传后显示的实际名称（包括 `.svg`）。描边按元素顺序绘制，填充和文字渐显，可用返回值的 `.hide(t, duration)` 隐藏。
- 每个 SVG 最多 2MB、2000 个元素，每项目最多 50 个。支持基础路径、几何、文字和分组；建议把复杂插图转换成路径，并提供 `viewBox`。
- 为安全和确定性，清洗会去掉脚本、事件、外链、内嵌图片、动画、样式表、`use`、滤镜和渐变等不支持的内容；复杂 SVG 可能简化，请先检查上传后的缩略图。
- 新 SVG 的内容随项目写入扩展文件，参与引擎缓存计算。旧项目不会自动扫描或迁移 SVG；新项目导出 zip 后可重新导入继续使用。
- 正在生成/渲染时不允许添加或删除 SVG；仍被页面代码引用的 SVG 不允许删除。

### 成片完整性检查

每次渲染后检查**本次应该生成的文件**，不会把历史 MP4 当成本次产物。检查包含完整解码、有效视频轨、与时间轴一致的时长、1920×1080 分辨率，以及有配音/背景音乐时的音轨存在性。无声项目允许没有音轨。

检查通过后，「成片 → 文件」提供 `成片检查.md`；失败则任务报错，不记为成功渲染。完整解码会增加少量本地耗时，报告不代表画面美观、内容准确或音画语义同步。

这批增强不需要新的 API Key、不新增付费服务、不升级 Frametell。原有大模型调用仍按你配置的接口计费。GIF 拆帧动效、竖屏制作入口和批量进度统计不包含在本批实现中。

## 部署到其他电脑（用现成镜像，推荐）

每次推送到 `main`，GitHub Actions 会自动构建镜像（amd64 + arm64：x86 服务器、Intel 和 Apple Silicon Mac 都能用），发布到 `ghcr.io/<GitHub 用户名>/baotuo-teacher-video`。目标机器只需要装 Docker，不用源码、不用构建：

```bash
mkdir baotuo-teacher-video && cd baotuo-teacher-video
# 从仓库下载 deploy/ 里的两个文件
curl -fLO https://raw.githubusercontent.com/<用户名>/baotuo-teacher-video/main/deploy/docker-compose.yml
curl -fL https://raw.githubusercontent.com/<用户名>/baotuo-teacher-video/main/deploy/.env.example -o .env
# 编辑 .env：IMAGE 改成你的用户名，设置 APP_PASSWORD
docker compose pull && docker compose up -d
```

更新到新版本：同一目录里再执行 `docker compose pull && docker compose up -d`，数据都在 `./data`，不受影响。想固定版本就把 `IMAGE` 写成 `…:1.0.0`（给仓库打 `v1.0.0` 标签即生成）。

- **仓库是私有的**：镜像默认也是私有，目标机器先 `docker login ghcr.io`（用户名 + 一个有 `read:packages` 权限的 Token）。公开仓库可以在 GitHub 的 Packages 页面把镜像设为 Public，免登录拉取
- **国内拉 ghcr.io 慢**：在仓库 Settings → Secrets and variables → Actions 里配置阿里云容器镜像服务（变量 `ACR_IMAGE`，密钥 `ACR_USERNAME` / `ACR_PASSWORD`，说明在 `.github/workflows/docker.yml` 开头），之后每次构建会同时推一份到阿里云，`.env` 里的 `IMAGE` 换成阿里云地址即可
- **完全离线**：在一台能用的机器上 `docker save baotuo-teacher-video:latest | gzip > btv.tar.gz`，拷过去 `docker load < btv.tar.gz`

## 从源码构建（Docker）

```bash
git clone <this repo> baotuo-teacher-video && cd baotuo-teacher-video
cp .env.example .env          # 至少设置 APP_PASSWORD；国内构建把镜像源那几行取消注释
docker compose up -d --build
```

打开 `http://<服务器>:8000`，在「设置」里填大模型的接口地址、Key 和模型名，点「测试连接」，然后新建视频。

数据（项目、配音、成片、设置）都在 `./data`，备份这个目录即可。

### 国内网络

`.env.example` 末尾有一组镜像源（daocloud 镜像、清华 apt / pypi、npmmirror），取消注释即可。

渲染引擎在构建时从 GitHub 拉取（固定版本）。GitHub 慢的话，先在宿主机上拉好再构建，构建时会直接用：

```bash
scripts/fetch-engine.sh vendor     # 或：FRAMETELL_SRC=/path/to/frametell scripts/fetch-engine.sh vendor
docker compose build
```

### 资源

一个 Chrome 大约占 1 核 CPU、400MB 内存。默认渲染 3 路并行、质检 2 路并行，在「设置 → 制作」里按机器调。实测 4 核 8G：1 分钟的片子 30fps 渲染约 2–3 分钟；改一页后重渲约 1 分钟。

带纹理滤镜的风格（黑板粉笔颗粒、水彩等）每帧更费 CPU：实测同一台机器上黑板风比白板风慢约 3 倍。3D 风格（宇宙、地球、微观、微缩城市、爆炸图）用 WebGL，容器里没有 GPU 时走软件渲染，会更慢。

## 配置

| 环境变量 | 说明 |
|---|---|
| `APP_PASSWORD` | 访问密码。不设置则不需要登录，**只在可信内网这样用** |
| `PORT` | 对外端口，默认 8000 |
| `LLM_PROVIDER` / `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` / `LLM_AUTH` | 模型的默认配置（设置页保存后以设置页为准） |
| `TTS_API_KEY` | OpenAI 兼容语音接口的 Key |
| `APP_SECRET` | 签名会话用的密钥，不设则自动生成在 `data/.secret` |
| `MAX_UPLOAD_MB` | 单次上传的上限，默认 2048（导入项目 zip 时最大） |
| `ALLOW_PRIVATE_URLS` | 设为 `1` 才允许读取本机 / 内网网址作素材，默认拒绝 |

模型选择：画面代码对模型要求较高，强模型（Claude、GPT、通义 Max 等）一次通过率高、修改轮数少。模型不能看图时，在设置里关掉「模型能看图」，只靠机器检查。

一条 30 秒、3 页的片子实测约 14 次模型调用、13 万 tokens（其中大部分是可缓存的系统提示词）。

## 本地开发

需要 Node ≥ 22.19、Python ≥ 3.10、Chrome、ffmpeg。

```bash
python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt
(mkdir -p vendor/deps && cp engine/package*.json vendor/deps/ && cd vendor/deps && npm ci --ignore-scripts)
scripts/fetch-engine.sh vendor
scripts/dev-server.sh                     # 后端 :8765，数据在 /tmp/btv-data
cd frontend && npm install && npm run dev # 前端 :5173，代理到后端
```

测试（CI 里每次构建镜像前都会跑，不通过就不发布镜像）：

```bash
.venv/bin/pip install -r backend/requirements-dev.txt
(cd backend && ../.venv/bin/python -m pytest -q)
(cd frontend && npm run typecheck)
# 可选：本地已安装引擎和 Chrome 后，在仓库根目录验证 SVG 动画与反向跳转一致性
node scripts/check-vector.mjs
```

## 结构

```
backend/app/
  main.py            FastAPI：API、项目文件、沙箱预览、前端
  plan.py            分镜、口播（模型输出 JSON，服务端写文件并检查、退回修改）
  draw.py            画面：写代码 → check.mjs（lint + 截图）→ 视觉审片 → 修改
  produce.py         配音、渲染、发布文案、一键成片
  voice.py           Edge / OpenAI 兼容 TTS、自录、voice.js
  film.py            script.js 的 META（风格、配音、组件、音乐）由服务端统一维护
  prompts.py         读取 Frametell 的导演 / 画师 / 审片提示词与风格语法卡，加上本应用的「无工具」约定
  llm.py             Anthropic / OpenAI 兼容两种接口，流式、重试、用量统计
  jobs.py            后台任务（每个项目同一时间一个），日志
frontend/src/        React 界面
engine/package.json  引擎需要的浏览器库和字体（引擎本身由 scripts/fetch-engine.sh 获取）
```

一个视频就是 `data/projects/<id>/` 下的一个 Frametell 工程目录（`script.js`、`pages/pNN.js`、`voice.js`、`audio/`、`out/`），可以导出后用 Frametell 或 whiteboard-teacher-video 的脚本继续处理。

## 安全说明

- 页面代码是模型写的 JavaScript：渲染和质检在容器里的无头 Chromium 中运行（`--no-sandbox`，容器是隔离边界）；浏览器里的预览放在不同源的沙箱 iframe 中，拿不到应用的 Cookie 和接口
- 设置里的 API Key 保存在 `data/settings.json`（权限 600），接口返回时只显示首尾几位；改了接口地址就要重新填 Key，已保存的 Key 不会发往新地址
- 引擎工具（质检、截图、渲染）运行时拿不到任何 Key 和密码；导入的项目 zip 里的 `script.js`、`voice.js` 只在受限的 node 进程中（Node 权限模型：只能读这一个文件，不能写文件、不能起子进程）当数据读出，再由服务端重新写出
- 读网页素材只读公网地址，每次跳转都重新检查，单页最多 20MB
- 只导入来源可信的项目 zip：其中的页面代码会在 Chromium 里运行，而容器里的 Chromium 不带沙箱
- 对公网开放时务必设置 `APP_PASSWORD`，最好再在前面加一层 HTTPS 反向代理（浏览器里录音也需要 HTTPS 或 localhost）

## 许可

本项目以 **AGPL-3.0** 发布（见 `LICENSE`）：它在运行时使用 Frametell 引擎和提示词（AGPL-3.0-only，Sitor Team），流水线逻辑也参考了 Frametell 的 director。用它做出来的视频不受 AGPL 约束；但如果你修改本项目并作为网络服务提供给他人使用，需要向这些用户提供修改后的源码。

- Frametell · Sitor Team · AGPL-3.0-only · https://github.com/sitor-ai/frametell
- whiteboard-teacher-video · liangdabiao · MIT（Edge 新域名的做法、示例片《相对论入门》，见 `backend/examples/NOTICE.md`）
- 字体：霞鹜文楷 LXGW WenKai（SIL OFL-1.1）
