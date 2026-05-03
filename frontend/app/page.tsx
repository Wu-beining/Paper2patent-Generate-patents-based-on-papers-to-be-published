"use client";

import { useCallback, useMemo, useRef, useState, type ReactNode } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
    AlertTriangle,
    Bot,
    CheckCircle2,
    Cpu,
    FileText,
    FileUp,
    Key,
    Layers,
    Package,
    Server,
    Settings2,
    ShieldCheck,
    Sparkles,
    Terminal,
    Upload,
} from "lucide-react";
import DownloadCenter from "@/components/DownloadCenter";
import LogPanel from "@/components/LogPanel";
import StatusCard from "@/components/StatusCard";
import WorkflowPipeline, { StepData } from "@/components/WorkflowPipeline";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE || "http://localhost:8000/api";

type Phase = "workspace" | "generating" | "done";
type ImageMode = "images_generations" | "chat_completions";

interface ProviderPreset {
    id: string;
    label: string;
    help: string;
    baseUrl: string;
    textModel: string;
    visualModel: string;
    imageModel: string;
    imageMode: ImageMode;
}

const PROVIDERS: ProviderPreset[] = [
    {
        id: "dmxapi-cn",
        label: "DMXAPI 国内线路",
        help: "默认推荐，OpenAI 兼容格式",
        baseUrl: "https://www.dmxapi.cn/v1",
        textModel: "gpt-5.4",
        visualModel: "gpt-4o-mini",
        imageModel: "gpt-image-1",
        imageMode: "images_generations",
    },
    {
        id: "dmxapi-com",
        label: "DMXAPI 国际线路",
        help: "海外网络可尝试",
        baseUrl: "https://www.dmxapi.com/v1",
        textModel: "gpt-5.4",
        visualModel: "gpt-4o-mini",
        imageModel: "gpt-image-1",
        imageMode: "images_generations",
    },
    {
        id: "openrouter",
        label: "OpenRouter",
        help: "兼容当前旧版模型链路",
        baseUrl: "https://openrouter.ai/api/v1",
        textModel: "google/gemini-3-pro-preview",
        visualModel: "openai/gpt-5.2",
        imageModel: "google/gemini-3-pro-image-preview",
        imageMode: "chat_completions",
    },
    {
        id: "openai",
        label: "OpenAI 官方",
        help: "直接使用 OpenAI API",
        baseUrl: "https://api.openai.com/v1",
        textModel: "gpt-5.4",
        visualModel: "gpt-4o-mini",
        imageModel: "gpt-image-1",
        imageMode: "images_generations",
    },
    {
        id: "custom",
        label: "自定义 OpenAI 兼容源",
        help: "适配本地网关或其他兼容服务",
        baseUrl: "",
        textModel: "",
        visualModel: "",
        imageModel: "",
        imageMode: "images_generations",
    },
];

const BASE_STEPS: StepData[] = [
    { id: "0", label: "PDF 预处理", status: "pending" },
    { id: "1", label: "基础构建", status: "pending" },
    { id: "2", label: "实施例撰写", status: "pending" },
    { id: "3", label: "权利要求书", status: "pending" },
    { id: "4", label: "说明书摘要", status: "pending" },
];

const FIGURE_STEPS: StepData[] = [
    { id: "5", label: "附图提示词", status: "pending" },
    { id: "6", label: "附图生成", status: "pending" },
];

function buildSteps(enableFigures: boolean): StepData[] {
    const steps = enableFigures ? [...BASE_STEPS, ...FIGURE_STEPS] : BASE_STEPS;
    return steps.map((step) => ({ ...step, status: "pending" as const }));
}

function providerById(id: string) {
    return PROVIDERS.find((provider) => provider.id === id) || PROVIDERS[0];
}

async function readError(res: Response) {
    try {
        const data = await res.json();
        return data.detail || data.message || `请求失败：${res.status}`;
    } catch {
        return `请求失败：${res.status}`;
    }
}

export default function Home() {
    const defaultProvider = PROVIDERS[0];
    const [phase, setPhase] = useState<Phase>("workspace");
    const [providerId, setProviderId] = useState(defaultProvider.id);
    const [apiKey, setApiKey] = useState("");
    const [baseUrl, setBaseUrl] = useState(defaultProvider.baseUrl);
    const [textModel, setTextModel] = useState(defaultProvider.textModel);
    const [visualModel, setVisualModel] = useState(defaultProvider.visualModel);
    const [enableFigures, setEnableFigures] = useState(false);
    const [imageModel, setImageModel] = useState(defaultProvider.imageModel);
    const [imageMode, setImageMode] = useState<ImageMode>(defaultProvider.imageMode);

    const [pdfFile, setPdfFile] = useState<File | null>(null);
    const [specSample, setSpecSample] = useState<File | null>(null);
    const [claimsSample, setClaimsSample] = useState<File | null>(null);
    const [abstractSample, setAbstractSample] = useState<File | null>(null);
    const [uploading, setUploading] = useState(false);

    const [taskId, setTaskId] = useState<string | null>(null);
    const [steps, setSteps] = useState<StepData[]>(buildSteps(false));
    const [currentContent, setCurrentContent] = useState("");
    const [currentStepLabel, setCurrentStepLabel] = useState("等待开始");
    const [isStreaming, setIsStreaming] = useState(false);
    const [files, setFiles] = useState<Record<string, string>>({});
    const [figureCount, setFigureCount] = useState(0);
    const [error, setError] = useState("");
    const [warnings, setWarnings] = useState<string[]>([]);
    const [logs, setLogs] = useState<string[]>([]);
    const [showLog, setShowLog] = useState(false);

    const contentRef = useRef("");
    const eventSourceRef = useRef<EventSource | null>(null);

    const selectedProvider = useMemo(() => providerById(providerId), [providerId]);
    const selectedFilesCount = [pdfFile, specSample, claimsSample, abstractSample].filter(Boolean).length;
    const readyItems = [
        { label: "模型来源", ready: Boolean(providerId) },
        { label: "API Key", ready: Boolean(apiKey.trim()) },
        { label: "文书模型", ready: Boolean(textModel.trim()) },
        { label: "论文 PDF", ready: Boolean(pdfFile) },
        { label: "附图配置", ready: !enableFigures || (Boolean(visualModel.trim()) && Boolean(imageModel.trim())) },
    ];

    const canStart =
        Boolean(apiKey.trim()) &&
        Boolean(pdfFile) &&
        Boolean(textModel.trim()) &&
        (providerId !== "custom" || Boolean(baseUrl.trim())) &&
        (!enableFigures || (Boolean(visualModel.trim()) && Boolean(imageModel.trim())));

    const handleProviderChange = (id: string) => {
        const provider = providerById(id);
        setProviderId(provider.id);
        setBaseUrl(provider.baseUrl);
        setTextModel(provider.textModel);
        setVisualModel(provider.visualModel);
        setImageModel(provider.imageModel);
        setImageMode(provider.imageMode);
    };

    const resetTaskState = (nextSteps = buildSteps(enableFigures)) => {
        setSteps(nextSteps);
        setCurrentContent("");
        setCurrentStepLabel("等待开始");
        setFiles({});
        setFigureCount(0);
        setWarnings([]);
        setLogs([]);
        setError("");
        contentRef.current = "";
    };

    const connectSSE = useCallback((tid: string) => {
        eventSourceRef.current?.close();
        const es = new EventSource(`${API_BASE}/stream/${tid}`);
        eventSourceRef.current = es;

        es.onmessage = (event) => {
            try {
                const msg = JSON.parse(event.data);

                if (msg.type === "step") {
                    setCurrentStepLabel(msg.label);
                    setSteps((prev) =>
                        prev.map((step) => {
                            if (step.id === msg.step) return { ...step, status: "processing" as const };
                            if (Number(step.id) < Number(msg.step)) return { ...step, status: "completed" as const };
                            return step;
                        }),
                    );
                    contentRef.current = "";
                    setCurrentContent("");
                }

                if (msg.type === "content") {
                    contentRef.current += msg.text;
                    setCurrentContent(contentRef.current);
                }

                if (msg.type === "file_ready") {
                    setFiles((prev) => ({ ...prev, [msg.doc_type]: msg.doc_type }));
                }

                if (msg.type === "figure_ready") {
                    setFigureCount(msg.index + 1);
                }

                if (msg.type === "warning") {
                    setWarnings((prev) => [...prev, msg.message]);
                }

                if (msg.type === "log") {
                    const ts = new Date().toLocaleTimeString("zh-CN", { hour12: false });
                    setLogs((prev) => [...prev, `[${ts}] ${msg.message}`]);
                }

                if (msg.type === "error") {
                    setError(msg.message);
                    setIsStreaming(false);
                    setSteps((prev) =>
                        prev.map((step) =>
                            step.status === "processing" ? { ...step, status: "failed" as const } : step,
                        ),
                    );
                    es.close();
                }

                if (msg.type === "done") {
                    setIsStreaming(false);
                    setWarnings(msg.warnings || []);
                    if (msg.status === "completed") {
                        setSteps((prev) => prev.map((step) => ({ ...step, status: "completed" as const })));
                        setFiles(msg.files || {});
                        setFigureCount(msg.figures || 0);
                        setPhase("done");
                    } else {
                        setError(msg.error || "任务失败，请查看运行日志。");
                    }
                    es.close();
                }
            } catch (e) {
                console.error("SSE parse error:", e);
            }
        };

        es.onerror = () => {
            setIsStreaming(false);
            setError("SSE 连接已断开。请确认后端仍在运行，并在日志中查看任务是否继续执行。");
            es.close();
        };
    }, []);

    const handleStart = async () => {
        if (!canStart || !pdfFile) return;
        const nextSteps = buildSteps(enableFigures);
        resetTaskState(nextSteps);
        setUploading(true);

        const formData = new FormData();
        formData.append("file", pdfFile);
        if (specSample) formData.append("spec_sample", specSample);
        if (claimsSample) formData.append("claims_sample", claimsSample);
        if (abstractSample) formData.append("abstract_sample", abstractSample);
        formData.append("provider_id", providerId);
        formData.append("api_key", apiKey);
        formData.append("base_url", baseUrl);
        formData.append("text_model", textModel);
        formData.append("visual_model", visualModel);
        formData.append("enable_figures", String(enableFigures));
        formData.append("image_model", imageModel);
        formData.append("image_mode", imageMode);

        try {
            const res = await fetch(`${API_BASE}/upload`, { method: "POST", body: formData });
            if (!res.ok) throw new Error(await readError(res));
            const data = await res.json();
            setTaskId(data.task_id);
            setIsStreaming(true);
            setPhase("generating");
            connectSSE(data.task_id);
        } catch (e) {
            setError(e instanceof Error ? e.message : String(e));
        } finally {
            setUploading(false);
        }
    };

    const startNewTask = () => {
        eventSourceRef.current?.close();
        setPhase("workspace");
        setTaskId(null);
        resetTaskState(buildSteps(enableFigures));
        setPdfFile(null);
        setSpecSample(null);
        setClaimsSample(null);
        setAbstractSample(null);
    };

    return (
        <main className="relative min-h-screen px-4 py-6 sm:px-6 lg:px-8">
            <div className="gradient-bg" />

            {(phase === "generating" || phase === "done") && (
                <motion.button
                    initial={{ scale: 0 }}
                    animate={{ scale: 1 }}
                    transition={{ type: "spring", stiffness: 300, damping: 20 }}
                    onClick={() => setShowLog((v) => !v)}
                    className={`fixed bottom-5 right-5 z-50 flex h-12 w-12 items-center justify-center rounded-full shadow-lg transition-colors ${
                        showLog
                            ? "bg-[var(--accent)] text-white"
                            : "border border-[var(--border-subtle)] bg-white/80 text-[var(--text-secondary)] backdrop-blur-xl dark:bg-zinc-800/80"
                    }`}
                    title="查看运行日志"
                >
                    <Terminal className="h-5 w-5" />
                    {logs.length > 0 && !showLog && (
                        <span className="absolute -right-1 -top-1 flex h-5 w-5 items-center justify-center rounded-full bg-red-500 text-[10px] font-medium text-white">
                            {logs.length > 99 ? "99+" : logs.length}
                        </span>
                    )}
                </motion.button>
            )}

            <AnimatePresence>{showLog && <LogPanel logs={logs} onClose={() => setShowLog(false)} />}</AnimatePresence>

            <AnimatePresence mode="wait">
                {phase === "workspace" && (
                    <section
                        key="workspace"
                        className="mx-auto flex w-full max-w-7xl flex-col gap-6"
                    >
                        <header className="workspace-header">
                            <div className="flex min-w-0 flex-col gap-5">
                                <div className="flex flex-wrap items-center gap-2">
                                    <div className="inline-flex items-center gap-2 rounded-full border border-white/55 bg-white/70 px-3 py-1 text-xs font-medium text-[var(--text-secondary)] backdrop-blur dark:border-white/10 dark:bg-zinc-900/50">
                                        <Package className="h-3.5 w-3.5" />
                                        开源本地版
                                    </div>
                                    <div className="inline-flex items-center gap-2 rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-700 dark:border-emerald-900/70 dark:bg-emerald-950/40 dark:text-emerald-300">
                                        <ShieldCheck className="h-3.5 w-3.5" />
                                        Key 仅在本机任务内存中使用
                                    </div>
                                </div>
                                <div>
                                    <h1 className="text-4xl font-bold tracking-tight sm:text-5xl">Paper2Patent 工作台</h1>
                                    <p className="mt-3 max-w-3xl text-sm leading-6 text-[var(--text-secondary)]">
                                        将论文 PDF 转换为专利说明书、权利要求书和摘要。默认使用 DMXAPI + GPT-5.4，也可以接入 OpenRouter、OpenAI 或自定义兼容网关。
                                    </p>
                                </div>
                                <div className="grid gap-3 sm:grid-cols-3">
                                    <MetricCard icon={<Cpu className="h-4 w-4" />} label="文书模型" value={textModel || "未设置"} />
                                    <MetricCard icon={<Server className="h-4 w-4" />} label="模型来源" value={selectedProvider.label} />
                                    <MetricCard icon={<FileText className="h-4 w-4" />} label="已选文件" value={`${selectedFilesCount}/4`} />
                                </div>
                            </div>
                            <div className="backend-card">
                                <div className="flex items-center gap-2 text-xs font-semibold text-[var(--text-primary)]">
                                    <Server className="h-4 w-4 text-[var(--accent)]" />
                                    后端连接
                                </div>
                                <p className="mt-2 break-all font-mono text-xs text-[var(--text-secondary)]">{API_BASE}</p>
                            </div>
                        </header>

                        <div className="grid gap-6 lg:grid-cols-[minmax(0,1.12fr)_minmax(340px,0.88fr)]">
                            <section className="panel-surface p-5 sm:p-6">
                                <PanelTitle
                                    icon={<Settings2 className="h-5 w-5 text-white" />}
                                    title="模型与凭证"
                                    subtitle="选择兼容服务、填入 API Key，并按需启用附图"
                                    color="from-blue-500 to-cyan-400"
                                />

                                <div className="mt-5 space-y-5">
                                    <div>
                                        <div className="mb-2 flex items-center justify-between gap-3">
                                            <p className="text-xs font-semibold text-[var(--text-secondary)]">模型来源</p>
                                            <span className="rounded-full bg-[var(--accent-glow)] px-2.5 py-1 text-[11px] font-medium text-[var(--accent)]">
                                                {selectedProvider.help}
                                            </span>
                                        </div>
                                        <div className="provider-grid">
                                            {PROVIDERS.map((provider) => {
                                                const active = providerId === provider.id;
                                                return (
                                                    <button
                                                        key={provider.id}
                                                        type="button"
                                                        onClick={() => handleProviderChange(provider.id)}
                                                        className={`provider-card ${active ? "provider-card-active" : ""}`}
                                                    >
                                                        <span className="flex items-center gap-2 text-sm font-semibold">
                                                            <Bot className="h-4 w-4" />
                                                            {provider.label}
                                                        </span>
                                                        <span className="mt-2 block truncate font-mono text-[11px] text-[var(--text-secondary)]">
                                                            {provider.baseUrl || "自定义 Base URL"}
                                                        </span>
                                                    </button>
                                                );
                                            })}
                                        </div>
                                    </div>

                                    <div className="grid gap-4 md:grid-cols-[1fr_1.2fr]">
                                        <label className="field-label">
                                            API Key
                                            <div className="relative">
                                                <Key className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--text-tertiary)]" />
                                                <input
                                                    type="password"
                                                    value={apiKey}
                                                    onChange={(e) => setApiKey(e.target.value)}
                                                    placeholder="输入模型服务 API Key"
                                                    className="field-input pl-10"
                                                />
                                            </div>
                                        </label>

                                        {(providerId === "custom" || baseUrl) && (
                                            <label className="field-label">
                                                Base URL
                                                <input
                                                    value={baseUrl}
                                                    onChange={(e) => setBaseUrl(e.target.value)}
                                                    placeholder="https://www.dmxapi.cn/v1"
                                                    className="field-input font-mono"
                                                />
                                            </label>
                                        )}
                                    </div>

                                    <div className="grid gap-4 sm:grid-cols-2">
                                        <label className="field-label">
                                            文书模型
                                            <input
                                                value={textModel}
                                                onChange={(e) => setTextModel(e.target.value)}
                                                placeholder="gpt-5.4"
                                                className="field-input font-mono"
                                            />
                                        </label>
                                        <label className="field-label">
                                            附图提示词模型
                                            <input
                                                value={visualModel}
                                                onChange={(e) => setVisualModel(e.target.value)}
                                                placeholder="gpt-4o-mini"
                                                className="field-input font-mono"
                                                disabled={!enableFigures}
                                            />
                                        </label>
                                    </div>

                                    <label className="feature-toggle">
                                        <span className="flex items-center gap-3">
                                            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-white/75 text-[var(--accent)] shadow-sm dark:bg-white/10">
                                                <Sparkles className="h-5 w-5" />
                                            </span>
                                            <span>
                                                <span className="block text-sm font-semibold">启用 AI 附图生成</span>
                                                <span className="mt-1 block text-xs text-[var(--text-secondary)]">
                                                    关闭时只生成三份文书，速度更快、依赖更少
                                                </span>
                                            </span>
                                        </span>
                                        <input
                                            type="checkbox"
                                            checked={enableFigures}
                                            onChange={(e) => {
                                                setEnableFigures(e.target.checked);
                                                setSteps(buildSteps(e.target.checked));
                                            }}
                                            className="h-5 w-5 accent-[var(--accent)]"
                                        />
                                    </label>

                                    {enableFigures && (
                                        <div className="subpanel-grid">
                                            <label className="field-label">
                                                图片模型
                                                <input
                                                    value={imageModel}
                                                    onChange={(e) => setImageModel(e.target.value)}
                                                    placeholder="gpt-image-1"
                                                    className="field-input font-mono"
                                                />
                                            </label>
                                            <label className="field-label">
                                                图片接口模式
                                                <select
                                                    value={imageMode}
                                                    onChange={(e) => setImageMode(e.target.value as ImageMode)}
                                                    className="field-input"
                                                >
                                                    <option value="images_generations">/v1/images/generations</option>
                                                    <option value="chat_completions">/v1/chat/completions 返回图片</option>
                                                </select>
                                            </label>
                                        </div>
                                    )}
                                </div>
                            </section>

                            <section className="panel-surface p-5 sm:p-6">
                                <PanelTitle
                                    icon={<Upload className="h-5 w-5 text-white" />}
                                    title="上传资源"
                                    subtitle="论文 PDF 必填，专利范本可选"
                                    color="from-violet-500 to-fuchsia-400"
                                />

                                <div className="mt-5 grid gap-4">
                                    <UploadCard
                                        label="论文原文"
                                        accept=".pdf"
                                        hint="必填，PDF 格式"
                                        file={pdfFile}
                                        onFile={setPdfFile}
                                        primary
                                    />
                                    <div className="grid gap-4 sm:grid-cols-2">
                                        <UploadCard
                                            label="说明书范本"
                                            accept=".docx,.doc,.pdf,.txt"
                                            hint="可选"
                                            file={specSample}
                                            onFile={setSpecSample}
                                        />
                                        <UploadCard
                                            label="权利要求书范本"
                                            accept=".docx,.doc,.pdf,.txt"
                                            hint="可选"
                                            file={claimsSample}
                                            onFile={setClaimsSample}
                                        />
                                    </div>
                                    <UploadCard
                                        label="说明书摘要范本"
                                        accept=".docx,.doc,.pdf,.txt"
                                        hint="可选"
                                        file={abstractSample}
                                        onFile={setAbstractSample}
                                    />
                                </div>
                            </section>
                        </div>

                        {error && <Notice tone="error" messages={[error]} />}

                        <div className="launch-bar">
                            <div className="grid min-w-0 flex-1 gap-2 sm:grid-cols-5">
                                {readyItems.map((item) => (
                                    <div key={item.label} className="ready-pill">
                                        <span className={`ready-dot ${item.ready ? "ready-dot-on" : ""}`} />
                                        <span className="truncate">{item.label}</span>
                                    </div>
                                ))}
                            </div>
                            <button
                                onClick={handleStart}
                                disabled={!canStart || uploading}
                                className="btn-primary flex items-center justify-center gap-3 px-8 py-4"
                            >
                                {uploading ? (
                                    <span className="h-5 w-5 animate-spin rounded-full border-2 border-white border-t-transparent" />
                                ) : (
                                    <>
                                        <Sparkles className="h-5 w-5" />
                                        开始生成专利文书
                                    </>
                                )}
                            </button>
                        </div>
                    </section>
                )}
                {phase === "generating" && (
                    <motion.section
                        key="generating"
                        initial={{ opacity: 0, y: 20 }}
                        animate={{ opacity: 1, y: 0 }}
                        exit={{ opacity: 0 }}
                        transition={{ duration: 0.35 }}
                        className="mx-auto flex min-h-screen w-full max-w-5xl flex-col items-center py-6"
                    >
                        <div className="mb-8 mt-2 text-center">
                            <h2 className="text-2xl font-bold tracking-tight">生成看板</h2>
                            <p className="mt-2 text-sm text-[var(--text-secondary)]">
                                {isStreaming ? "模型正在逐步生成文书，日志按钮可查看完整执行过程。" : "处理完成"}
                            </p>
                        </div>

                        <div className="mb-6 w-full">
                            <WorkflowPipeline steps={steps} />
                        </div>

                        <div className="mb-6 w-full">
                            <StatusCard title={currentStepLabel} content={currentContent} isStreaming={isStreaming} />
                        </div>

                        {warnings.length > 0 && <Notice tone="warning" messages={warnings} />}
                        {error && <Notice tone="error" messages={[error]} />}
                    </motion.section>
                )}

                {phase === "done" && taskId && (
                    <motion.section
                        key="done"
                        initial={{ opacity: 0, scale: 0.98 }}
                        animate={{ opacity: 1, scale: 1 }}
                        transition={{ duration: 0.4 }}
                        className="mx-auto flex min-h-screen w-full max-w-5xl flex-col items-center py-8"
                    >
                        <div className="mb-8 text-center">
                            <div className="mx-auto mb-4 flex h-16 w-16 items-center justify-center rounded-full bg-[var(--success-glow)]">
                                <CheckCircle2 className="h-8 w-8 text-[var(--success)]" />
                            </div>
                            <h2 className="text-3xl font-bold tracking-tight">文书生成完毕</h2>
                            <p className="mt-2 text-sm text-[var(--text-secondary)]">
                                已生成的文件可以单独下载，也可以打包下载。
                            </p>
                        </div>

                        <div className="mb-6 w-full">
                            <WorkflowPipeline steps={steps} />
                        </div>

                        {warnings.length > 0 && <Notice tone="warning" messages={warnings} />}

                        <div className="mt-2 w-full max-w-3xl">
                            <DownloadCenter taskId={taskId} files={files} figureCount={figureCount} figuresEnabled={enableFigures} />
                        </div>

                        <button onClick={startNewTask} className="btn-secondary mt-10">
                            生成新的专利文书
                        </button>
                    </motion.section>
                )}
            </AnimatePresence>
        </main>
    );
}

function PanelTitle({
    icon,
    title,
    subtitle,
    color,
}: {
    icon: ReactNode;
    title: string;
    subtitle: string;
    color: string;
}) {
    return (
        <div className="flex items-center gap-3">
            <div className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br ${color}`}>
                {icon}
            </div>
            <div>
                <h2 className="text-base font-semibold">{title}</h2>
                <p className="mt-1 text-xs leading-5 text-[var(--text-secondary)]">{subtitle}</p>
            </div>
        </div>
    );
}

function MetricCard({ icon, label, value }: { icon: ReactNode; label: string; value: string }) {
    return (
        <div className="metric-card">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-white/80 text-[var(--accent)] shadow-sm dark:bg-white/10">
                {icon}
            </div>
            <div className="min-w-0">
                <p className="text-[11px] font-medium text-[var(--text-tertiary)]">{label}</p>
                <p className="truncate text-sm font-semibold text-[var(--text-primary)]">{value}</p>
            </div>
        </div>
    );
}

function Notice({ tone, messages }: { tone: "warning" | "error"; messages: string[] }) {
    const isError = tone === "error";
    return (
        <div
            className={`w-full rounded-2xl border p-4 text-sm ${
                isError
                    ? "border-red-200 bg-red-50 text-red-700 dark:border-red-800 dark:bg-red-950/30 dark:text-red-300"
                    : "border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-300"
            }`}
        >
            <div className="flex items-start gap-3">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                <div className="space-y-1">
                    {messages.map((message, index) => (
                        <p key={`${message}-${index}`}>{message}</p>
                    ))}
                </div>
            </div>
        </div>
    );
}

interface UploadCardProps {
    label: string;
    accept: string;
    hint: string;
    file: File | null;
    onFile: (f: File | null) => void;
    primary?: boolean;
}

function UploadCard({ label, accept, hint, file, onFile, primary }: UploadCardProps) {
    return (
        <label
            className={`upload-zone ${file ? "has-file" : ""} group flex cursor-pointer flex-col items-center justify-center gap-3 px-4 text-center transition-all ${
                primary ? "min-h-[150px] py-8" : "min-h-[118px] py-6"
            }`}
        >
            <div
                className={`rounded-xl p-3 transition-colors group-hover:scale-105 ${
                    file ? "bg-green-100 dark:bg-green-900/20" : "bg-gray-100 dark:bg-zinc-800"
                }`}
            >
                {file ? (
                    <FileText className={`${primary ? "h-7 w-7" : "h-5 w-5"} text-[var(--success)]`} />
                ) : primary ? (
                    <FileUp className="h-7 w-7 text-[var(--text-secondary)]" />
                ) : (
                    <Layers className="h-5 w-5 text-[var(--text-secondary)]" />
                )}
            </div>
            <div className="min-w-0">
                <p className={`break-words text-sm font-medium ${file ? "text-[var(--success)]" : "text-[var(--text-primary)]"}`}>
                    {file ? file.name : label}
                </p>
                <p className="mt-1 text-xs text-[var(--text-tertiary)]">{hint}</p>
            </div>
            <input type="file" className="hidden" accept={accept} onChange={(e) => onFile(e.target.files?.[0] || null)} />
        </label>
    );
}
