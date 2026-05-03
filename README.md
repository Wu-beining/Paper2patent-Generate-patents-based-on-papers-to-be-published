# Paper2Patent

Paper2Patent 是一个本地运行的论文到专利文书生成工具。你上传学术论文 PDF，选择一个 OpenAI 兼容的模型服务，系统会生成发明专利说明书、权利要求书、说明书摘要；附图提示词和 AI 附图可以按需开启。

这个版本的目标是让别人从 GitHub 拉下来就能在本地跑起来，不包含登录、数据库、队列或生产级多用户部署。

> 重要声明：生成内容只是专利草稿，不构成法律意见。正式提交前请由专利代理师或具备相关经验的人进行人工审核。

## 功能

- PDF 论文解析：默认使用 PyMuPDF，适合电子版学术论文。
- 专利文书生成：说明书、权利要求书、说明书摘要均输出为 `.docx`。
- 模型来源可选：默认 DMXAPI，兼容 OpenRouter、OpenAI 官方和自定义 OpenAI 格式 Base URL。
- 附图生成可选：关闭附图时只生成文书；开启后会先生成附图提示词，再调用图片模型。
- SSE 实时进度：前端可以看到步骤、流式内容、运行日志和 warning。
- 打包下载：生成完成后可下载单个文件，也可一键下载 zip。
- 本地隐私：API Key 仅随任务发送到本机后端内存，不写入磁盘。

## 界面预览

<p align="center">
  <img src="Fig1.png" alt="Paper2Patent 首页截图" width="90%" />
</p>
<p align="center">
  <img src="Fig2.png" alt="Paper2Patent 生成看板截图" width="90%" />
</p>

## 技术栈

- Backend：Python 3.10+、FastAPI、PyMuPDF、OpenAI Python SDK、python-docx
- Frontend：Next.js 14、React 18、Tailwind CSS、Framer Motion、Lucide React
- 通信：REST + Server-Sent Events

## 快速开始

### 1. 克隆项目

```bash
git clone https://github.com/Wu-beining/Paper2patent-Generate-patents-based-on-papers-to-be-published.git
cd Paper2patent-Generate-patents-based-on-papers-to-be-published
```

### 2. 启动后端

```bash
cd backend
python -m venv venv

# Windows PowerShell
.\venv\Scripts\activate

# macOS / Linux
# source venv/bin/activate

pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

后端地址默认是 `http://localhost:8000`。

### 3. 启动前端

```bash
cd frontend
npm install
npm run dev
```

打开 `http://localhost:3000`。

如果后端不是默认地址，复制前端示例环境文件：

```bash
cp frontend/.env.local.example frontend/.env.local
```

然后修改：

```env
NEXT_PUBLIC_API_BASE=http://localhost:8000/api
```

## 模型配置

前端工作台会在每次上传任务时携带模型配置。默认推荐：

- 模型来源：`DMXAPI 国内线路`
- Base URL：`https://www.dmxapi.cn/v1`
- 文书模型：`gpt-4o-mini`
- 附图提示词模型：`gpt-4o-mini`
- 图片接口模式：`/v1/images/generations`

也可以选择：

| Provider | Base URL | 适用情况 |
| --- | --- | --- |
| DMXAPI 国内线路 | `https://www.dmxapi.cn/v1` | 默认推荐 |
| DMXAPI 国际线路 | `https://www.dmxapi.com/v1` | 海外网络可尝试 |
| OpenRouter | `https://openrouter.ai/api/v1` | 兼容旧版 OpenRouter 模型链路 |
| OpenAI 官方 | `https://api.openai.com/v1` | 直接使用 OpenAI API |
| 自定义 OpenAI 兼容源 | 自行填写 | 本地网关或其他兼容服务 |

附图生成默认关闭。开启后需要填写图片模型，并选择图片接口模式：

- `images_generations`：调用 `/v1/images/generations`，适合 DMXAPI 和 OpenAI 官方兼容图片接口。
- `chat_completions`：调用 `/v1/chat/completions` 并从返回消息里提取图片，适合 OpenRouter 部分图片模型。

## 环境变量

项目提供了两个示例：

- `.env.example`：后端脚本和上传限制示例。
- `frontend/.env.local.example`：前端 API 地址示例。

真实 API Key 不要提交到 Git。后端也支持从环境变量读取备用 Key：

```bash
DMXAPI_API_KEY=your-key
OPENAI_API_KEY=your-key
OPENROUTER_API_KEY=your-key
```

上传文件大小默认限制为 50MB，可通过 `MAX_UPLOAD_MB` 调整。

## 使用流程

1. 启动后端和前端。
2. 在工作台选择模型来源，输入 API Key。
3. 上传论文 PDF。
4. 可选上传说明书、权利要求书、说明书摘要范本。
5. 按需开启 AI 附图。
6. 点击“开始生成专利文书”。
7. 生成完成后下载单个文件或 zip 打包文件。

## 手动烟测

确保后端已启动，然后在 `backend` 目录运行：

```bash
python test_e2e.py --paper path/to/paper.pdf --api-key your-key
```

启用附图：

```bash
python test_e2e.py --paper path/to/paper.pdf --api-key your-key --enable-figures
```

指定自定义网关：

```bash
python test_e2e.py \
  --paper path/to/paper.pdf \
  --provider custom \
  --base-url http://localhost:1234/v1 \
  --text-model local-model \
  --api-key local-key
```

测试图片模型：

```bash
python test_image_model.py --api-key your-key
```

## 自动测试

无需真实 API Key 的基础测试：

```bash
python -m py_compile backend/main.py backend/api/routes.py backend/services/*.py
python -m unittest discover -s backend/tests -v
```

如果还没有安装后端依赖，路由层测试会跳过；安装 `backend/requirements.txt` 后会执行上传校验、SSE chunk 和 bundle 下载测试。

前端构建：

```bash
cd frontend
npm install
npm run build
```

## 常见问题

### 无法连接后端

确认后端正在运行：

```bash
cd backend
uvicorn main:app --reload --port 8000
```

如果端口或地址不同，修改 `frontend/.env.local` 的 `NEXT_PUBLIC_API_BASE`。

### 提示 API Key 未配置

在前端工作台输入模型服务 API Key。也可以在运行后端前设置 `DMXAPI_API_KEY`、`OPENAI_API_KEY` 或 `OPENROUTER_API_KEY` 作为备用。

### 图片生成失败但文书成功

这是预期行为。附图是可选步骤，图片模型失败时系统会保留说明书、权利要求书、摘要和附图提示词，并显示 warning。

### 扫描版 PDF 解析失败

默认依赖只安装 PyMuPDF，主要面向电子版论文。扫描版 PDF 需要 OCR，可以按需安装并改造 `backend/services/pdf_parser.py` 中的 marker-pdf 回退逻辑。

## 项目结构

```text
backend/
  api/routes.py              # 上传、SSE、下载和 pipeline
  services/model_config.py   # Provider 预设和任务模型配置
  services/llm_engine.py     # OpenAI 兼容文本/图片调用
  services/pdf_parser.py     # PDF 文本解析
  services/doc_generator.py  # DOCX 生成
frontend/
  app/page.tsx               # 工作台、上传和 SSE 状态
  components/                # 进度、日志、下载中心
```

## License

MIT
