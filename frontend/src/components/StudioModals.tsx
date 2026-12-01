import React, { useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import {
  Check,
  Copy,
  Download,
  Eye,
  EyeOff,
  HardDrive,
  KeyRound,
  Loader2,
  Mic,
  Play,
  Plus,
  Search,
  Sparkles,
  Trash2,
  Upload,
  Wand2,
  X,
  Zap,
} from 'lucide-react';
import {
  AnalysisTrack,
  BackgroundTaskItem,
  HotwordRule,
  LlmSettingsPayload,
  MemoryCitation,
  PromptTemplate,
  RoutedAudioItem,
  Segment,
  Speaker,
  VoiceTrigger,
} from '../types';
import { apiFetch, formatDurationClock, isGlobalDemoMode, notifyExclusiveAudioPlay, subscribeExclusiveAudio } from '../api';
import { CustomSelect } from './CustomSelect';

/* ---------- Shared Framer Motion Modal Shell ---------- */
interface ModalShellProps {
  open: boolean;
  onClose: () => void;
  title: string;
  subtitle?: string;
  wide?: boolean;
  children: React.ReactNode;
}

const OPEN_MODAL_STACK: (() => void)[] = [];

export const ModalShell: React.FC<ModalShellProps> = ({
  open,
  onClose,
  title,
  subtitle,
  wide = false,
  children,
}) => {
  const closeRef = useRef(onClose);
  closeRef.current = onClose;

  useEffect(() => {
    if (!open) return;
    const closer = () => closeRef.current();
    OPEN_MODAL_STACK.push(closer);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && OPEN_MODAL_STACK[OPEN_MODAL_STACK.length - 1] === closer) {
        e.preventDefault();
        e.stopImmediatePropagation();
        closer();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('keydown', onKey);
      const idx = OPEN_MODAL_STACK.lastIndexOf(closer);
      if (idx >= 0) OPEN_MODAL_STACK.splice(idx, 1);
    };
  }, [open]);

  return (
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center p-0 sm:p-6">
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.16 }}
            onClick={onClose}
            className="fixed inset-0 bg-black/30 backdrop-blur-[4px]"
          />
          <motion.div
            role="dialog"
            aria-modal="true"
            aria-label={title}
            initial={{ opacity: 0, scale: 0.98, y: 12 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.98, y: 10 }}
            transition={{ type: 'spring', stiffness: 460, damping: 34 }}
            className={`relative z-10 w-full ${
              wide ? 'max-w-3xl' : 'max-w-xl'
            } max-h-[90dvh] sm:max-h-[86dvh] flex flex-col rounded-t-3xl sm:rounded-3xl apple-popover overflow-hidden`}
          >
            <div className="flex items-start justify-between gap-4 px-5 sm:px-6 py-4 border-b border-[var(--border-hairline)]">
              <div>
                <h2 className="text-[16px] font-semibold text-[var(--ink-primary)]">{title}</h2>
                {subtitle && <p className="mt-0.5 text-xs text-[var(--ink-secondary)]">{subtitle}</p>}
              </div>
              <button
                type="button"
                onClick={onClose}
                aria-label="关闭弹窗"
                className="p-1.5 rounded-full text-[var(--ink-tertiary)] hover:text-[var(--ink-primary)] hover:bg-[var(--surface-subtle)] transition-colors cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="p-5 sm:p-6 pb-[calc(1.25rem+env(safe-area-inset-bottom))] sm:pb-6 overflow-y-auto thin-scroll">
              {children}
            </div>
          </motion.div>
        </div>
      )}
    </AnimatePresence>
  );
};

/* ---------- 1. Import & Live Mic Recorder Modal ---------- */
interface ImportModalProps {
  open: boolean;
  onClose: () => void;
  templates: PromptTemplate[];
  inboxWatchDir: string;
  defaultTrack?: AnalysisTrack;
  defaultSubject?: string;
  defaultTemplate?: string;
  knownSubjects?: string[];
  onImported: (sessionId: string, track: AnalysisTrack) => void;
  onQueuedTasks?: (tasks: BackgroundTaskItem[]) => void;
  onToast: (msg: string) => void;
}

export const ImportModal: React.FC<ImportModalProps> = ({
  open,
  onClose,
  templates,
  inboxWatchDir,
  defaultTrack = 'general',
  defaultSubject = '',
  defaultTemplate = '',
  knownSubjects = [],
  onImported,
  onQueuedTasks,
  onToast,
}) => {
  const [files, setFiles] = useState<File[]>([]);
  const [localPath, setLocalPath] = useState('');
  const [title, setTitle] = useState('');
  const [manualStart, setManualStart] = useState('');
  const [analysisTrack, setAnalysisTrack] = useState<AnalysisTrack>(defaultTrack);
  const [subjectName, setSubjectName] = useState(defaultSubject);
  const [subjectTemplate, setSubjectTemplate] = useState(defaultTemplate);
  const [routedPreview, setRoutedPreview] = useState<RoutedAudioItem[]>([]);
  const [previewingRoute, setPreviewingRoute] = useState(false);
  const [mode, setMode] = useState('standard');
  const [engine, setEngine] = useState('qwen3_asr');
  const [scene, setScene] = useState('auto');
  const [deleteOriginals, setDeleteOriginals] = useState(false);
  const [skipLlm, setSkipLlm] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [recording, setRecording] = useState(false);
  const [recMs, setRecMs] = useState(0);
  const [liveBlob, setLiveBlob] = useState<Blob | null>(null);
  const [deviceNotice, setDeviceNotice] = useState('');

  const canvasRef = useRef<HTMLCanvasElement>(null);
  const recRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    if (open) {
      const initTrack: AnalysisTrack =
        defaultSubject && defaultTrack === 'study' ? 'both' : defaultTrack;
      setAnalysisTrack(initTrack);
      setSubjectName(defaultSubject);
      setSubjectTemplate(defaultTemplate);
      setRoutedPreview([]);
      if (initTrack === 'study' || initTrack === 'both' || Boolean(defaultSubject)) {
        setMode('classroom');
      }
    } else {
      if (recRef.current?.state === 'recording') recRef.current.stop();
      streamRef.current?.getTracks().forEach((t) => t.stop());
      if (timerRef.current) window.clearInterval(timerRef.current);
      setRecording(false);
    }
  }, [open, defaultTrack, defaultSubject, defaultTemplate]);

  const toggleLiveRecord = async () => {
    if (recording && recRef.current) {
      recRef.current.stop();
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;
      const chunks: BlobPart[] = [];
      const mime = MediaRecorder.isTypeSupported('audio/webm;codecs=opus') ? 'audio/webm;codecs=opus' : '';
      const rec = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
      recRef.current = rec;
      setLiveBlob(null);
      setRecording(true);
      const t0 = Date.now();
      timerRef.current = window.setInterval(() => setRecMs(Date.now() - t0), 200);

      // Live WebAudio Spectrum
      const audioCtx = new AudioContext();
      const src = audioCtx.createMediaStreamSource(stream);
      const analyser = audioCtx.createAnalyser();
      analyser.fftSize = 64;
      src.connect(analyser);
      const data = new Uint8Array(analyser.frequencyBinCount);

      const draw = () => {
        if (!streamRef.current || !canvasRef.current) {
          audioCtx.close().catch(() => {});
          return;
        }
        analyser.getByteFrequencyData(data);
        const c = canvasRef.current;
        const ctx = c.getContext('2d');
        if (ctx) {
          ctx.clearRect(0, 0, c.width, c.height);
          for (let i = 0; i < 28; i++) {
            const v = data[i % data.length] / 255;
            const h = Math.max(4, v * (c.height - 8));
            ctx.fillStyle = v > 0.6 ? '#2563EB' : '#94A3B8';
            ctx.beginPath();
            ctx.roundRect(i * 8, (c.height - h) / 2, 4.5, h, 2);
            ctx.fill();
          }
        }
        requestAnimationFrame(draw);
      };
      draw();

      rec.ondataavailable = (e) => {
        if (e.data.size > 0) chunks.push(e.data);
      };
      rec.onstop = () => {
        const blob = new Blob(chunks, { type: rec.mimeType || 'audio/webm' });
        setLiveBlob(blob);
        setRecording(false);
        stream.getTracks().forEach((t) => t.stop());
        streamRef.current = null;
        if (timerRef.current) window.clearInterval(timerRef.current);
      };
      rec.start();
    } catch (err: any) {
      onToast(`无法调用麦克风：${err.message}`);
    }
  };

  const scanUsbDevice = async () => {
    const data = await apiFetch<{ devices: any[] }>('/api/devices/scan');
    if (!data.devices.length) {
      setDeviceNotice('未检测到外接录音盘（本机固定盘已自动受保护排除）。插上影石 Mic Pro 开启 USB 存储模式即可识别，也可在下方填任意本地文件夹点「按课表智能分拣」。');
    } else {
      const d = data.devices[0];
      setLocalPath(d.drive);
      if (d.routed_files?.length) {
        setRoutedPreview(d.routed_files);
      }
      setDeviceNotice(`已识别设备 ${d.drive}（共 ${d.file_count} 个音频片段），已按课表自动匹配归属轨道！`);
    }
  };

  const previewLocalRoute = async () => {
    if (!localPath.trim()) {
      onToast('请先输入文件夹或音频路径');
      return;
    }
    setPreviewingRoute(true);
    try {
      const res = await apiFetch<{ items: RoutedAudioItem[] }>('/api/devices/preview-route', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ paths: [localPath.trim()] }),
      });
      setRoutedPreview(res.items || []);
      if (!res.items?.length) onToast('该路径下未找到音频文件');
    } catch (err: any) {
      onToast(`预分拣失败：${err.message}`);
    } finally {
      setPreviewingRoute(false);
    }
  };

  const submitSmartBatch = async () => {
    if (!routedPreview.length) return;
    setSubmitting(true);
    try {
      const res = await apiFetch<{ queued_count: number; tasks: BackgroundTaskItem[] }>('/api/tasks/ingest-batch', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          delete_device_originals: deleteOriginals,
          skip_llm: skipLlm,
          items: routedPreview.map((r) => ({
            path: r.path,
            title: r.suggested_title,
            mode: r.recommended_mode,
            asr_engine: engine,
            analysis_track: r.recommended_track,
            subject_name: r.subject_name,
            subject_template: r.subject_template,
          })),
        }),
      });
      onQueuedTasks?.(res.tasks);
      onToast(`已将 ${res.queued_count} 段音频按课表分流加入后台队列，左下角可看实时进度`);
      onClose();
    } catch (err: any) {
      onToast(`入队失败：${err.message}`);
    } finally {
      setSubmitting(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!files.length && !localPath.trim() && !liveBlob) {
      onToast('请拖入音频文件、填入路径或使用右侧麦克风试录一段');
      return;
    }
    setSubmitting(true);
    try {
      if (localPath.trim() && !files.length && !liveBlob) {
        const res = await apiFetch<{ queued?: boolean; tasks?: BackgroundTaskItem[]; session?: { id: string } }>(
          '/api/sessions/import-local',
          {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              paths: [localPath.trim()],
              title,
              manual_start_time: manualStart,
              mode,
              asr_engine: engine,
              scene_hint: scene,
              analysis_track: analysisTrack,
              subject_name: subjectName.trim(),
              subject_template: subjectTemplate,
              delete_device_originals: deleteOriginals,
              skip_llm: skipLlm,
              async_mode: Boolean(onQueuedTasks),
            }),
          }
        );
        if (res.queued && res.tasks) {
          onQueuedTasks?.(res.tasks);
          onToast('已加入后台处理队列，弹窗关闭不影响继续浏览笔记');
          onClose();
          return;
        }
        if (res.session) onImported(res.session.id, analysisTrack);
      } else {
        const fd = new FormData();
        if (liveBlob) fd.append('files', liveBlob, `live_${Date.now()}.webm`);
        else files.forEach((f) => fd.append('files', f));
        fd.append('title', title);
        fd.append('manual_start_time', manualStart);
        fd.append('mode', mode);
        fd.append('asr_engine', engine);
        fd.append('scene_hint', scene);
        fd.append('analysis_track', analysisTrack);
        fd.append('subject_name', subjectName.trim());
        fd.append('subject_template', subjectTemplate);
        fd.append('skip_llm', skipLlm ? 'true' : 'false');
        fd.append('async_mode', onQueuedTasks ? 'true' : 'false');
        const res = await apiFetch<{ queued?: boolean; tasks?: BackgroundTaskItem[]; session?: { id: string } }>(
          '/api/sessions/upload',
          { method: 'POST', body: fd }
        );
        if (res.queued && res.tasks) {
          onQueuedTasks?.(res.tasks);
          onToast('音频已加入后台队列处理，左下角实时显示转写与提炼进度');
          onClose();
          return;
        }
        if (res.session) onImported(res.session.id, analysisTrack);
      }
      onClose();
    } catch (err: any) {
      onToast(`处理失败：${err.message}`);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <ModalShell
      open={open}
      onClose={onClose}
      wide
      title="导入随身音频或在线试录"
      subtitle="支持多段暂停文件自动按硬件时间戳拼接，转写完成后立即释放全部显存"
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        {/* 3-Way Analysis Track Selector (General / Study Only / Both) */}
        <div className="space-y-2">
          <label className="block text-xs font-semibold text-[var(--ink-2)]">
            选择纪要提炼模式
          </label>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
            {[
              {
                id: 'both' as AnalysisTrack,
                title: '纪要 + 讲义（课程默认）',
                desc: '同时产出结构化课堂纪要、待办与学科考点公式讲义（默认交外部 Agent 精修）',
              },
              {
                id: 'general' as AnalysisTrack,
                title: '仅通用纪要',
                desc: '日常对话、业务访谈、团队沟通与行动待办（进入单日复盘）',
              },
              {
                id: 'study' as AnalysisTrack,
                title: '仅学科讲义',
                desc: '只保留考点/公式/词汇讲义（不生成通用纪要）',
              },
            ].map((opt) => {
              const active = analysisTrack === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => {
                    setAnalysisTrack(opt.id);
                    if (opt.id === 'study' || opt.id === 'both') setMode('classroom');
                    else if (opt.id === 'general' && mode === 'classroom') setMode('standard');
                  }}
                  className={`text-left rounded-2xl border p-3 transition-all cursor-pointer ${
                    active
                      ? opt.id === 'study'
                        ? 'border-[var(--accent)] bg-[var(--accent-tint)] ring-1 ring-[var(--accent)]'
                        : 'border-[var(--line)] bg-[var(--accent-tint)] ring-1 ring-[var(--accent)]'
                      : 'border-[var(--line)] bg-[var(--surface-raised)] hover:border-[var(--line-strong)]'
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold text-[var(--ink-1)]">{opt.title}</span>
                    <span
                      className={`w-2 h-2 rounded-full ${
                        active ? (opt.id === 'study' ? 'bg-[var(--accent)]' : 'bg-[var(--accent)]') : 'bg-[var(--line-strong)]'
                      }`}
                    />
                  </div>
                  <p className="mt-1 text-[11px] text-[var(--ink-3)] leading-snug">{opt.desc}</p>
                </button>
              );
            })}
          </div>

          {(analysisTrack === 'study' || analysisTrack === 'both') && (
            <div className="rounded-xl border border-[var(--line)] bg-[var(--accent-tint)] p-3 flex flex-col sm:flex-row sm:items-center gap-2.5">
              <div className="shrink-0 text-xs font-semibold text-[var(--accent-ink)]">
                课程归属科目：
              </div>
              <div className="flex-1 flex flex-wrap items-center gap-1.5">
                {Array.from(new Set([...knownSubjects, '线性代数', '大学英语四级', '工程力学', '机械制图']))
                  .slice(0, 5)
                  .map((sb) => (
                    <button
                      key={sb}
                      type="button"
                      onClick={() => setSubjectName(subjectName === sb ? '' : sb)}
                      className={`rounded-lg px-2 py-0.5 text-[11px] cursor-pointer transition-colors ${
                        subjectName === sb
                          ? 'bg-[var(--accent)] text-white font-semibold'
                          : 'bg-[var(--surface-raised)] border border-[var(--line)] text-[var(--ink-2)]'
                      }`}
                    >
                      {sb}
                    </button>
                  ))}
                <input
                  type="text"
                  value={subjectName}
                  onChange={(e) => setSubjectName(e.target.value)}
                  placeholder="留空由 AI 按课表与内容自动识别科目"
                  className="flex-1 min-w-[180px] rounded-lg border border-[var(--line)] bg-[var(--surface-raised)] px-2.5 py-1 text-xs"
                />
              </div>
            </div>
          )}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-5 gap-3">
          <label className="sm:col-span-3 flex flex-col items-center justify-center rounded-2xl border border-dashed border-[var(--line-strong)] bg-[var(--surface-1)] hover:border-[var(--accent)] p-5 text-center cursor-pointer transition-colors">
            <Upload className="w-5 h-5 text-[var(--accent-ink)] mb-2" />
            <span className="text-xs font-semibold text-[var(--ink-1)]">
              {liveBlob
                ? `已就绪：在线试录音频 (${(liveBlob.size / 1024).toFixed(0)} KB)`
                : files.length
                  ? `已选 ${files.length} 个音频片段`
                  : '点击或拖入 WAV / MP3 / M4A / OGG 文件'}
            </span>
            <span className="mt-1 text-[11px] text-[var(--ink-3)]">支持单次选入全天多段文件自动对齐时间</span>
            <input
              type="file"
              accept="audio/*,.wav,.mp3,.m4a,.flac,.ogg,.opus,.webm"
              multiple
              onChange={(e) => {
                if (e.target.files?.length) {
                  setLiveBlob(null);
                  setFiles(Array.from(e.target.files));
                }
              }}
              className="sr-only"
            />
          </label>

          <div className="sm:col-span-2 flex flex-col justify-between rounded-2xl border border-[var(--line)] bg-[var(--surface-1)] p-4">
            <div className="flex items-center justify-between text-xs">
              <span className="font-medium text-[var(--ink-2)]">麦克风即录即测</span>
              <span className="font-mono-tabular text-[var(--accent-ink)]">
                {formatDurationClock(recMs)}
              </span>
            </div>
            <canvas ref={canvasRef} width={224} height={42} className="w-full h-10 my-2" />
            <button
              type="button"
              onClick={toggleLiveRecord}
              className={`w-full inline-flex items-center justify-center gap-1.5 rounded-xl py-1.5 text-xs font-medium transition-colors cursor-pointer ${
                recording
                  ? 'bg-[var(--danger)] text-white'
                  : 'bg-[var(--surface-raised)] border border-[var(--line)] text-[var(--ink-1)]'
              }`}
            >
              <Mic className="w-3.5 h-3.5" />
              {recording ? '停止录制' : liveBlob ? '重新试录' : '直接录一段体验'}
            </button>
          </div>
        </div>

        {/* USB Recorder Path */}
        <div>
          <div className="flex items-center justify-between mb-1">
            <label className="text-xs font-medium text-[var(--ink-2)]">
              或直接读取影石 Mic Pro 盘符 / 本地目录
            </label>
            <button
              type="button"
              onClick={scanUsbDevice}
              className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--accent-ink)] hover:underline cursor-pointer"
            >
              <HardDrive className="w-3 h-3" />
              扫描外接录音设备
            </button>
          </div>
          <div className="flex gap-2">
            <input
              type="text"
              value={localPath}
              onChange={(e) => setLocalPath(e.target.value)}
              placeholder="例如 /path/to/Insta360MicPro/REC_20261130（支持多段 WAV 按课表自动分流）"
              className="flex-1 rounded-xl border border-[var(--line)] bg-[var(--surface-raised)] px-3.5 py-2 text-xs"
            />
            {localPath.trim() && (
              <button
                type="button"
                disabled={previewingRoute}
                onClick={previewLocalRoute}
                className="shrink-0 rounded-xl border border-[var(--line)] bg-[var(--accent-tint)] hover:bg-[var(--accent-tint)] text-[var(--accent-ink)] px-3 py-2 text-xs font-semibold cursor-pointer"
              >
                {previewingRoute ? '匹配课表中…' : '按课表智能预分拣'}
              </button>
            )}
          </div>
          {routedPreview.length > 0 && (
            <div className="mt-2 rounded-2xl border border-[var(--line)] bg-[var(--accent-tint)] p-3 space-y-2">
              <div className="flex items-center justify-between text-xs">
                <span className="font-bold text-[var(--accent-ink)]">
                  已按课表预分拣 {routedPreview.length} 段音频（上课时段自动归入学习纪要，其余归入通用复盘）
                </span>
                <button
                  type="button"
                  disabled={submitting}
                  onClick={submitSmartBatch}
                  className="rounded-lg bg-[var(--accent)] hover:opacity-90 text-white px-3 py-1 text-[11px] font-semibold cursor-pointer"
                >
                  一键全部按分流结果入队
                </button>
              </div>
              <div className="space-y-1 max-h-36 overflow-y-auto thin-scroll pr-1">
                {routedPreview.map((r, idx) => (
                  <div key={idx} className="rounded-lg bg-[var(--surface-raised)] px-2.5 py-1.5 flex items-center justify-between gap-2 text-[11px]">
                    <div className="truncate">
                      <span className="font-mono-tabular text-[var(--ink-3)] mr-1.5">{r.record_date} {r.wall_start}</span>
                      <span className="font-semibold text-[var(--ink-1)]">{r.name}</span>
                      <span className="text-[var(--ink-3)] ml-1.5">· {r.route_reason}</span>
                    </div>
                    <span
                      className={`shrink-0 rounded px-1.5 py-0.5 font-semibold ${
                        r.recommended_track === 'study'
                          ? 'bg-[var(--accent-tint)] text-[var(--accent-ink)]'
                          : 'bg-[var(--accent-tint)] text-[var(--accent-ink)]'
                      }`}
                    >
                      {r.recommended_track === 'study' ? `学习 · ${r.subject_name}` : '通用复盘'}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
          {deviceNotice && <p className="mt-1 text-[11px] text-[var(--accent-ink)]">{deviceNotice}</p>}
          {inboxWatchDir && (
            <p className="mt-1 text-[11px] text-[var(--ink-3)]">
              自动收件箱监听中：日常直接把录音拖入 <code className="font-mono-tabular">{inboxWatchDir}</code> 也会静默入库。
            </p>
          )}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-medium text-[var(--ink-2)] mb-1">批次标题（可选）</label>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="留空按日期时段自动命名"
              className="w-full rounded-xl border border-[var(--line)] bg-[var(--surface-raised)] px-3.5 py-2 text-xs"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-[var(--ink-2)] mb-1">首段起始时间覆盖（可选）</label>
            <input
              type="text"
              value={manualStart}
              onChange={(e) => setManualStart(e.target.value)}
              placeholder="如 14:30:00（默认读取音频元数据自动推算）"
              className="w-full rounded-xl border border-[var(--line)] bg-[var(--surface-raised)] px-3.5 py-2 text-xs"
            />
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div>
            <label className="block text-xs font-medium text-[var(--ink-2)] mb-1">分轨模式</label>
            <CustomSelect
              value={mode}
              onChange={setMode}
              className="w-full"
              options={[
                { value: 'standard', label: '日常多人声纹分轨' },
                { value: 'classroom', label: '课堂单讲极速模式' },
                { value: 'intense_overlap', label: '抢话叠音分离模式' },
              ]}
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-[var(--ink-2)] mb-1">本地转写引擎</label>
            <CustomSelect
              value={engine}
              onChange={setEngine}
              className="w-full"
              options={[
                { value: 'qwen3_asr', label: 'Qwen3-ASR-1.7B (远场抗模糊·推荐)' },
                { value: 'funasr', label: 'FunASR Paraformer (近讲 50×)' },
                { value: 'glm_asr', label: 'GLM-ASR-Nano (智谱语音大模型)' },
                { value: 'sensevoice', label: 'SenseVoice (多语+情绪)' },
                { value: 'firered', label: 'FireRedASR2-AED (重口音)' },
              ]}
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-[var(--ink-2)] mb-1">复盘场景</label>
            <CustomSelect
              value={scene}
              onChange={setScene}
              className="w-full"
              options={[
                { value: 'auto', label: '按课表与口令自动判断' },
                ...templates.map((t) => ({ value: t.key, label: t.name })),
              ]}
            />
          </div>
        </div>

        <div className="space-y-2 pt-1">
          <label className="flex items-center gap-2 text-xs text-[var(--ink-2)] font-medium cursor-pointer">
            <input
              type="checkbox"
              checked={skipLlm}
              onChange={(e) => setSkipLlm(e.target.checked)}
              className="rounded accent-[var(--accent)]"
            />
            <span>默认由外部高阶 Agent 接管精修与产出（仅跑本地 GPU 转写与分轨，不自动调用内置 DeepSeek）</span>
          </label>

          <label className="flex items-center gap-2 text-xs text-[var(--ink-3)] cursor-pointer">
            <input
              type="checkbox"
              checked={deleteOriginals}
              onChange={(e) => setDeleteOriginals(e.target.checked)}
              className="rounded accent-[var(--accent)]"
            />
            <span>SHA256 校验一致后自动清理外接录音设备源文件（本机 C/D/E/F 盘受保护永不删除）</span>
          </label>
        </div>

        <div className="flex items-center justify-end gap-2 pt-3 border-t border-[var(--line)]">
          <button
            type="button"
            onClick={onClose}
            className="rounded-xl px-4 py-2 text-xs font-medium text-[var(--ink-3)] hover:bg-[var(--surface-hover)] cursor-pointer"
          >
            取消
          </button>
          <button
            type="submit"
            disabled={submitting}
            className="inline-flex items-center gap-2 rounded-xl bg-[var(--ink-1)] text-[var(--bg-canvas)] px-5 py-2 text-xs font-semibold hover:opacity-90 disabled:opacity-50 cursor-pointer"
          >
            {submitting && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
            {submitting ? '正在提交后台队列…' : '加入后台队列处理（不卡界面）'}
          </button>
        </div>
      </form>
    </ModalShell>
  );
};

/* ---------- 2. Instant Cross-Day Transcript Search (⌘K) ---------- */
interface GlobalSearchHit {
  session_id: string;
  session_title: string;
  record_date: string;
  seg_id: number;
  rel_time: string;
  wall_start: string;
  start_ms: number;
  end_ms: number;
  speaker_name: string;
  text: string;
  voice_tag: string;
  context_prev: string;
  context_next: string;
  clip_url: string;
}

interface AskMemoryModalProps {
  open: boolean;
  onClose: () => void;
  speakers?: Speaker[];
  initialQuery?: string;
  onJumpCitation: (sessionId: string, segmentId: number, startMs: number) => void;
}

function highlightMatch(text: string, rawQuery: string): React.ReactNode {
  const tokens = rawQuery
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (!tokens.length) return text;
  const escaped = tokens.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  const re = new RegExp(`(${escaped.join('|')})`, 'gi');
  const parts = text.split(re);
  return parts.map((part, idx) =>
    tokens.some((t) => t.toLowerCase() === part.toLowerCase()) ? (
      <mark key={idx} className="rounded bg-[var(--warn-tint)] text-inherit px-0.5 font-medium">
        {part}
      </mark>
    ) : (
      part
    )
  );
}

export const AskMemoryModal: React.FC<AskMemoryModalProps> = ({
  open,
  onClose,
  speakers = [],
  initialQuery = '',
  onJumpCitation,
}) => {
  const [query, setQuery] = useState('');
  const [speakerFilter, setSpeakerFilter] = useState('');
  const [loading, setLoading] = useState(false);
  const [hits, setHits] = useState<GlobalSearchHit[]>([]);
  const [searched, setSearched] = useState(false);
  const [previewSegId, setPreviewSegId] = useState<number | null>(null);
  const previewAudioRef = useRef<HTMLAudioElement | null>(null);

  useEffect(() => {
    if (!open) {
      previewAudioRef.current?.pause();
      setPreviewSegId(null);
      return;
    }
    if (initialQuery.trim()) {
      const spkMatch = speakers.find((s) => s.name === initialQuery.trim());
      if (spkMatch) {
        setSpeakerFilter(spkMatch.name);
        setQuery('');
      } else {
        setSpeakerFilter('');
        setQuery(initialQuery.trim());
      }
    }
  }, [open, initialQuery, speakers]);

  useEffect(() => {
    if (!open) return;
    const qTrim = query.trim();
    if (!qTrim && !speakerFilter) {
      setHits([]);
      setSearched(false);
      setLoading(false);
      return;
    }

    let cancelled = false;
    setLoading(true);
    const timer = window.setTimeout(async () => {
      try {
        const params = new URLSearchParams();
        if (qTrim) params.set('q', qTrim);
        if (speakerFilter) params.set('speaker', speakerFilter);
        params.set('exact', 'true');
        params.set('limit', '35');
        const res = await apiFetch<{ hits: GlobalSearchHit[] }>(`/api/agent/search?${params.toString()}`);
        if (!cancelled) {
          setHits(res.hits || []);
          setSearched(true);
        }
      } catch {
        if (!cancelled) {
          setHits([]);
          setSearched(true);
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }, 120);

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [open, query, speakerFilter]);

  useEffect(() => {
    return subscribeExclusiveAudio('ask-modal', () => {
      previewAudioRef.current?.pause();
      setPreviewSegId(null);
    });
  }, []);

  const togglePreviewClip = (e: React.MouseEvent, hit: GlobalSearchHit) => {
    e.stopPropagation();
    if (!previewAudioRef.current) {
      previewAudioRef.current = new Audio();
      previewAudioRef.current.onended = () => setPreviewSegId(null);
    }
    const a = previewAudioRef.current;
    if (previewSegId === hit.seg_id && !a.paused) {
      a.pause();
      setPreviewSegId(null);
      return;
    }
    notifyExclusiveAudioPlay('ask-modal');
    a.src = hit.clip_url || `/api/segments/${hit.seg_id}/audio`;
    setPreviewSegId(hit.seg_id);
    a.play().catch(() => setPreviewSegId(null));
  };

  return (
    <ModalShell
      open={open}
      onClose={onClose}
      wide
      title="跨天原话秒搜 (⌘K)"
      subtitle="毫秒级检索全部日期录音原话与说话人，点左侧小按钮试听单句，点整行直接跳进对应时刻"
    >
      <div className="space-y-3.5">
        <div className="relative">
          <Search className="w-4 h-4 text-[var(--ink-3)] absolute left-3.5 top-1/2 -translate-y-1/2" />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="输入人名、型号、课程术语或原话词（支持空格多词组合，如：林工 传感器）…"
            autoFocus
            className="w-full rounded-2xl border border-[var(--line)] bg-[var(--surface-1)] pl-10 pr-9 py-2.5 text-xs focus:outline-none focus:border-[var(--accent)]"
          />
          {loading && (
            <Loader2 className="w-3.5 h-3.5 text-[var(--accent-ink)] animate-spin absolute right-3.5 top-1/2 -translate-y-1/2" />
          )}
        </div>

        {speakers.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => setSpeakerFilter('')}
              className={`rounded-full px-2.5 py-1 text-[11px] font-medium cursor-pointer transition-colors ${
                speakerFilter === ''
                  ? 'bg-[var(--ink-1)] text-[var(--bg-canvas)]'
                  : 'bg-[var(--surface-1)] text-[var(--ink-2)] hover:bg-[var(--surface-selected)]'
              }`}
            >
              全部说话人
            </button>
            {speakers.map((sp) => (
              <button
                key={sp.id}
                type="button"
                onClick={() => setSpeakerFilter((cur) => (cur === sp.name ? '' : sp.name))}
                className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-medium cursor-pointer transition-colors ${
                  speakerFilter === sp.name
                    ? 'bg-[var(--accent)] text-white'
                    : 'bg-[var(--surface-1)] text-[var(--ink-2)] hover:bg-[var(--surface-selected)]'
                }`}
              >
                <span
                  className="w-2 h-2 rounded-full"
                  style={{ backgroundColor: speakerFilter === sp.name ? '#fff' : sp.color }}
                />
                <span>{sp.name}</span>
              </button>
            ))}
          </div>
        )}

        {!searched ? (
          <div className="py-10 text-center text-xs text-[var(--ink-3)]">
            输入任意字词或点选上方说话人立即检索（复杂跨库分析请在 Antigravity 中直接调用 <code>daytrace</code> MCP）
          </div>
        ) : hits.length === 0 ? (
          <div className="py-10 text-center text-xs text-[var(--ink-3)]">
            未找到匹配「{query.trim() || speakerFilter}」的录音原话
          </div>
        ) : (
          <div className="space-y-1.5 max-h-[54dvh] overflow-y-auto thin-scroll pr-1">
            <div className="text-[11px] text-[var(--ink-3)] px-1">
              共命中 <strong className="font-mono-tabular text-[var(--ink-2)]">{hits.length}</strong> 处原话：
            </div>
            {hits.map((h) => {
              const spkObj = speakers.find((s) => s.name === h.speaker_name);
              const isPrevPlaying = previewSegId === h.seg_id;
              return (
                <div
                  key={`${h.session_id}-${h.seg_id}`}
                  onClick={() => {
                    previewAudioRef.current?.pause();
                    setPreviewSegId(null);
                    onClose();
                    onJumpCitation(h.session_id, h.seg_id, h.start_ms);
                  }}
                  className="group rounded-2xl border border-[var(--line)] bg-[var(--surface-raised)] hover:border-[var(--accent)] p-3 cursor-pointer transition-colors"
                >
                  <div className="flex items-center justify-between gap-2 text-[11px] mb-1">
                    <div className="flex items-center gap-2 min-w-0">
                      <button
                        type="button"
                        onClick={(e) => togglePreviewClip(e, h)}
                        title="在弹窗内直接试听本句原声"
                        className={`w-6 h-6 rounded-full flex items-center justify-center shrink-0 cursor-pointer transition-colors ${
                          isPrevPlaying
                            ? 'bg-[var(--accent)] text-white'
                            : 'bg-[var(--surface-1)] text-[var(--accent-ink)] hover:bg-[var(--accent-tint)]'
                        }`}
                      >
                        <Play className="w-3 h-3 fill-current ml-0.5" />
                      </button>
                      <span className="inline-flex items-center gap-1 font-semibold text-[var(--ink-1)] shrink-0">
                        <span
                          className="w-2 h-2 rounded-full"
                          style={{ backgroundColor: spkObj?.color || '#3B82F6' }}
                        />
                        {h.speaker_name}
                      </span>
                      <span className="font-mono-tabular text-[var(--accent-ink)] shrink-0">
                        {h.record_date} · {h.rel_time}
                      </span>
                    </div>
                    <span className="text-[var(--ink-3)] truncate max-w-[220px]">{h.session_title}</span>
                  </div>

                  <p className="pl-8 text-[13px] leading-relaxed text-[var(--ink-1)]">
                    {highlightMatch(h.text, query)}
                  </p>

                  {(h.context_prev || h.context_next) && (
                    <div className="pl-8 mt-1 space-y-0.5 text-[11px] text-[var(--ink-3)] truncate">
                      {h.context_prev && <div className="truncate">↑ {h.context_prev}</div>}
                      {h.context_next && <div className="truncate">↓ {h.context_next}</div>}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </ModalShell>
  );
};

/* ---------- 3. Voiceprint Bank Modal ---------- */
interface SpeakersModalProps {
  open: boolean;
  onClose: () => void;
  speakers: Speaker[];
  onUpdated: (speakers: Speaker[]) => void;
  onToast: (msg: string) => void;
  onUndoableAction?: (msg: string, undoToken?: string | null) => void;
}

export const SpeakersModal: React.FC<SpeakersModalProps> = ({
  open,
  onClose,
  speakers,
  onUpdated,
  onToast,
  onUndoableAction,
}) => {
  const [name, setName] = useState('');
  const [role, setRole] = useState('');
  const [note, setNote] = useState('');
  const [wearer, setWearer] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [recBlob, setRecBlob] = useState<Blob | null>(null);
  const [recording, setRecording] = useState(false);
  const [saving, setSaving] = useState(false);
  const recRef = useRef<MediaRecorder | null>(null);

  const toggleMic = async () => {
    if (recording && recRef.current) {
      recRef.current.stop();
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const chunks: BlobPart[] = [];
      const rec = new MediaRecorder(stream);
      recRef.current = rec;
      setRecording(true);
      rec.ondataavailable = (e) => e.data.size > 0 && chunks.push(e.data);
      rec.onstop = () => {
        setRecBlob(new Blob(chunks, { type: rec.mimeType || 'audio/webm' }));
        setRecording(false);
        stream.getTracks().forEach((t) => t.stop());
      };
      rec.start();
    } catch (err: any) {
      onToast(`麦克风不可用：${err.message}`);
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    setSaving(true);
    try {
      const fd = new FormData();
      fd.append('name', name.trim());
      fd.append('role', role.trim());
      fd.append('comm_note', note.trim());
      fd.append('is_wearer', wearer ? '1' : '0');
      if (recBlob) fd.append('sample_file', recBlob, `enroll_${Date.now()}.webm`);
      else if (file) fd.append('sample_file', file);
      const res = await apiFetch<{ speakers: Speaker[] }>('/api/speakers', { method: 'POST', body: fd });
      onUpdated(res.speakers);
      setName('');
      setRole('');
      setNote('');
      setFile(null);
      setRecBlob(null);
      onToast('声纹档案已保存');
    } catch (err: any) {
      onToast(`保存失败：${err.message}`);
    } finally {
      setSaving(false);
    }
  };

  const removeSpeaker = async (spk: Speaker) => {
    const res = await apiFetch<{ speakers: Speaker[]; undo_token?: string }>(
      `/api/speakers/${encodeURIComponent(spk.id)}`,
      { method: 'DELETE' }
    );
    onUpdated(res.speakers);
    if (onUndoableAction) {
      onUndoableAction(`已删除声纹档案「${spk.name}」`, res.undo_token);
    }
  };

  return (
    <ModalShell
      open={open}
      onClose={onClose}
      wide
      title="长期声纹库 (ERes2NetV2 多原型引擎)"
      subtitle="自动为每位熟人聚类保留多达 4 个声学子中心（近讲常态 / 教室混响 / 小声备注），按 1–9 拨正持续进化"
    >
      <div className="space-y-5">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {speakers.map((s, idx) => (
            <div
              key={s.id}
              className="flex items-start justify-between gap-3 rounded-2xl border border-[var(--line)] bg-[var(--surface-1)] p-3.5"
            >
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: s.color }} />
                  <span className="text-sm font-semibold text-[var(--ink-1)]">{s.name}</span>
                  {s.is_wearer === 1 && (
                    <span className="rounded-full bg-[var(--accent-tint)] text-[var(--accent-ink)] px-2 py-0.2 text-[11px] font-medium">
                      佩戴者本人
                    </span>
                  )}
                  {s.sv_model === 'eres2netv2' && s.has_voiceprint && (
                    <span className="rounded-md bg-[var(--accent-tint)] text-[var(--accent-ink)] px-1.5 py-0.2 text-[11px] font-medium">
                      ERes2NetV2 · {s.prototype_count || 1} 原型
                    </span>
                  )}
                  {idx < 9 && (
                    <span className="font-mono-tabular text-[11px] text-[var(--ink-3)]">快捷键 {idx + 1}</span>
                  )}
                </div>
                <p className="mt-1 text-xs text-[var(--ink-3)]">
                  {s.role || '常交涉人物'} · 正样本 {s.sample_count} · 排斥样本 {s.negative_count}
                </p>
                {s.comm_note && <p className="mt-0.5 text-[11px] text-[var(--ink-3)]">备忘：{s.comm_note}</p>}
              </div>
              <button
                type="button"
                onClick={() => removeSpeaker(s)}
                className="p-1 text-[var(--ink-3)] hover:text-[var(--danger)] cursor-pointer"
                title="移除声纹档案"
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            </div>
          ))}
        </div>

        <form onSubmit={handleSave} className="pt-4 border-t border-[var(--line)] space-y-3">
          <div className="text-xs font-semibold text-[var(--ink-2)]">新增或更新声纹人物</div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
            <input
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="姓名（如：本人 / 林教授 / 陈工）"
              className="rounded-xl border border-[var(--line)] bg-[var(--surface-raised)] px-3 py-2 text-xs"
            />
            <input
              type="text"
              value={role}
              onChange={(e) => setRole(e.target.value)}
              placeholder="角色（如：本人 / 实验室搭档）"
              className="rounded-xl border border-[var(--line)] bg-[var(--surface-raised)] px-3 py-2 text-xs"
            />
            <input
              type="text"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="沟通偏好（如：汇报只报现象）"
              className="rounded-xl border border-[var(--line)] bg-[var(--surface-raised)] px-3 py-2 text-xs"
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={toggleMic}
                className={`inline-flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-medium cursor-pointer ${
                  recording
                    ? 'bg-[var(--danger)] text-white'
                    : 'border border-[var(--line)] bg-[var(--surface-1)] text-[var(--ink-2)]'
                }`}
              >
                <Mic className="w-3.5 h-3.5" />
                {recording ? '停止录制' : recBlob ? '已录 5 秒样本（重录）' : '麦克风读 5 秒建档'}
              </button>
              <label className="rounded-xl border border-[var(--line)] px-3 py-1.5 text-xs text-[var(--ink-2)] cursor-pointer hover:bg-[var(--surface-hover)]">
                {file ? file.name : '或选择音频文件'}
                <input
                  type="file"
                  accept="audio/*"
                  onChange={(e) => setFile(e.target.files?.[0] || null)}
                  className="sr-only"
                />
              </label>
              <label className="inline-flex items-center gap-1.5 text-xs text-[var(--ink-3)] cursor-pointer ml-1">
                <input
                  type="checkbox"
                  checked={wearer}
                  onChange={(e) => setWearer(e.target.checked)}
                  className="rounded accent-[var(--accent)]"
                />
                设为设备佩戴者本人
              </label>
            </div>

            <button
              type="submit"
              disabled={saving}
              className="rounded-xl bg-[var(--ink-1)] text-[var(--bg-canvas)] px-4 py-2 text-xs font-semibold cursor-pointer"
            >
              {saving ? '提取声纹中…' : '保存人物'}
            </button>
          </div>
        </form>
      </div>
    </ModalShell>
  );
};

/* ---------- 4. Phonetic Hotwords & Voice Triggers Modal ---------- */
interface LexiconModalProps {
  open: boolean;
  onClose: () => void;
  hotwords: HotwordRule[];
  triggers: VoiceTrigger[];
  activeSessionId: string | null;
  onHotwordsUpdated: (rules: HotwordRule[]) => void;
  onTriggersUpdated: (trigs: VoiceTrigger[]) => void;
  onRetroHotwordsApplied: (changed: number) => void;
  onUndoableAction?: (msg: string, undoToken?: string | null) => void;
}

export const LexiconModal: React.FC<LexiconModalProps> = ({
  open,
  onClose,
  hotwords,
  triggers,
  activeSessionId,
  onHotwordsUpdated,
  onTriggersUpdated,
  onRetroHotwordsApplied,
  onUndoableAction,
}) => {
  const [tab, setTab] = useState<'hotwords' | 'triggers'>('hotwords');
  const [hwLine, setHwLine] = useState('');
  const [hwNote, setHwNote] = useState('');
  const [trigPhrase, setTrigPhrase] = useState('');
  const [trigType, setTrigType] = useState('highlight');
  const [trigLabel, setTrigLabel] = useState('');

  const addHotword = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!hwLine.trim()) return;
    const res = await apiFetch<{ hotword_rules: HotwordRule[] }>('/api/hotwords', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ rule_line: hwLine.trim(), note: hwNote.trim() }),
    });
    onHotwordsUpdated(res.hotword_rules);
    setHwLine('');
    setHwNote('');
  };

  const addTrigger = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!trigPhrase.trim() || !trigLabel.trim()) return;
    const res = await apiFetch<{ triggers: VoiceTrigger[] }>('/api/triggers', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ phrase: trigPhrase.trim(), tag_type: trigType, label: trigLabel.trim() }),
    });
    onTriggersUpdated(res.triggers);
    setTrigPhrase('');
    setTrigLabel('');
  };

  const runRetroFix = async () => {
    if (!activeSessionId) return;
    const res = await apiFetch<{ changed_segments: number }>(
      `/api/sessions/${encodeURIComponent(activeSessionId)}/apply-hotwords`,
      { method: 'POST' }
    );
    onRetroHotwordsApplied(res.changed_segments);
  };

  return (
    <ModalShell
      open={open}
      onClose={onClose}
      wide
      title="拼音模糊热词与语音口令库"
      subtitle="自动修正平翘舌与前后鼻音同音错词，并配置日常随口触发的标记口令"
    >
      <div className="space-y-4">
        <div className="inline-flex p-1 rounded-xl bg-[var(--surface-1)]">
          <button
            type="button"
            onClick={() => setTab('hotwords')}
            className={`px-3.5 py-1.5 rounded-lg text-xs font-medium cursor-pointer ${
              tab === 'hotwords' ? 'bg-[var(--surface-raised)] shadow-xs text-[var(--ink-1)]' : 'text-[var(--ink-3)]'
            }`}
          >
            模糊拼音热词 ({hotwords.length})
          </button>
          <button
            type="button"
            onClick={() => setTab('triggers')}
            className={`px-3.5 py-1.5 rounded-lg text-xs font-medium cursor-pointer ${
              tab === 'triggers' ? 'bg-[var(--surface-raised)] shadow-xs text-[var(--ink-1)]' : 'text-[var(--ink-3)]'
            }`}
          >
            语音动作口令 ({triggers.length})
          </button>
        </div>

        {tab === 'hotwords' ? (
          <div className="space-y-4">
            <div className="rounded-xl bg-[var(--surface-1)] p-3 text-xs text-[var(--ink-3)] leading-relaxed">
              语法支持 <code className="font-mono-tabular text-[var(--ink-1)]">标准词 | 同音别名 ~~~ 邻近防误伤词</code>
              （例如 <code className="font-mono-tabular">阻值 ~~~ 学生 | 架构</code> 不会误伤「学生组织」）。
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {hotwords.map((r) => (
                <div
                  key={r.id}
                  className="flex items-center justify-between gap-2 rounded-xl border border-[var(--line)] px-3 py-2"
                >
                  <div className="min-w-0">
                    <div className="text-xs font-semibold text-[var(--ink-1)] truncate">{r.rule_line}</div>
                    {r.note && <div className="text-[11px] text-[var(--ink-3)] truncate">{r.note}</div>}
                  </div>
                  <button
                    type="button"
                    onClick={async () => {
                      const res = await apiFetch<{ hotword_rules: HotwordRule[]; undo_token?: string }>(
                        `/api/hotwords/${r.id}`,
                        { method: 'DELETE' }
                      );
                      onHotwordsUpdated(res.hotword_rules);
                      onUndoableAction?.(`已删除热词规则「${r.rule_line.slice(0, 18)}」`, res.undo_token);
                    }}
                    className="p-1 text-[var(--ink-3)] hover:text-[var(--danger)] cursor-pointer"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))}
            </div>

            <form onSubmit={addHotword} className="flex flex-col sm:flex-row gap-2 pt-2">
              <input
                type="text"
                required
                value={hwLine}
                onChange={(e) => setHwLine(e.target.value)}
                placeholder="如：存图导航  或  掌中宝 | 测试架"
                className="flex-1 rounded-xl border border-[var(--line)] px-3 py-2 text-xs"
              />
              <input
                type="text"
                value={hwNote}
                onChange={(e) => setHwNote(e.target.value)}
                placeholder="备注说明（可选）"
                className="sm:w-44 rounded-xl border border-[var(--line)] px-3 py-2 text-xs"
              />
              <button
                type="submit"
                className="rounded-xl bg-[var(--ink-1)] text-[var(--bg-canvas)] px-4 py-2 text-xs font-semibold cursor-pointer"
              >
                添加
              </button>
            </form>

            {activeSessionId && (
              <div className="flex items-center justify-between pt-3 border-t border-[var(--line)]">
                <span className="text-xs text-[var(--ink-3)]">无需重跑 GPU，一键修正当前打开批次的同音错字：</span>
                <button
                  type="button"
                  onClick={runRetroFix}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-[var(--accent)] text-white px-3.5 py-1.5 text-xs font-medium cursor-pointer"
                >
                  <Wand2 className="w-3.5 h-3.5" />
                  对当前文稿立即执行纠错
                </button>
              </div>
            )}
          </div>
        ) : (
          <div className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {triggers.map((t) => (
                <div
                  key={t.id}
                  className="flex items-center justify-between gap-2 rounded-xl border border-[var(--line)] px-3 py-2"
                >
                  <div className="flex items-center gap-2 text-xs">
                    <span className="font-semibold text-[var(--ink-1)]">「{t.phrase}」</span>
                    <span className="rounded-full bg-[var(--warn-tint)] text-[var(--warn)] px-2 py-0.5 text-[11px]">
                      {t.label}
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={async () => {
                      const res = await apiFetch<{ triggers: VoiceTrigger[]; undo_token?: string }>(
                        `/api/triggers/${t.id}`,
                        { method: 'DELETE' }
                      );
                      onTriggersUpdated(res.triggers);
                      onUndoableAction?.(`已删除语音口令「${t.phrase}」`, res.undo_token);
                    }}
                    className="p-1 text-[var(--ink-3)] hover:text-[var(--danger)] cursor-pointer"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))}
            </div>

            <form onSubmit={addTrigger} className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-2">
              <input
                type="text"
                required
                value={trigPhrase}
                onChange={(e) => setTrigPhrase(e.target.value)}
                placeholder="触发短语（如：记一笔）"
                className="rounded-xl border border-[var(--line)] px-3 py-2 text-xs"
              />
              <CustomSelect
                value={trigType}
                onChange={setTrigType}
                options={[
                  { value: 'highlight', label: '重点高亮 (highlight)' },
                  { value: 'todo', label: '待办提取 (todo)' },
                  { value: 'agent_task', label: 'AI 夜间工单 (agent_task)' },
                  { value: 'scene_classroom', label: '课堂模式 (scene_classroom)' },
                  { value: 'scene_fde', label: '企业访谈核验 (scene_fde)' },
                  { value: 'idea', label: '灵感选题 (idea)' },
                ]}
              />
              <div className="flex gap-2">
                <input
                  type="text"
                  required
                  value={trigLabel}
                  onChange={(e) => setTrigLabel(e.target.value)}
                  placeholder="标签名（如：重点标记）"
                  className="flex-1 rounded-xl border border-[var(--line)] px-3 py-2 text-xs"
                />
                <button
                  type="submit"
                  className="rounded-xl bg-[var(--ink-1)] text-[var(--bg-canvas)] px-4 py-2 text-xs font-semibold cursor-pointer"
                >
                  添加
                </button>
              </div>
            </form>
          </div>
        )}
      </div>
    </ModalShell>
  );
};

/* ---------- 5. Visual Word-Gap Split & Proofread Modal ---------- */
interface SplitModalProps {
  seg: Segment | null;
  speakers?: Speaker[];
  onClose: () => void;
  onSaved: () => void;
  onToast: (msg: string) => void;
}

export const SplitModal: React.FC<SplitModalProps> = ({ seg, speakers = [], onClose, onSaved, onToast }) => {
  const [text, setText] = useState('');
  const [cutIdx, setCutIdx] = useState<number | null>(null);
  const [spkA, setSpkA] = useState('');
  const [spkB, setSpkB] = useState('');
  const [wrongTerm, setWrongTerm] = useState('');
  const [rightTerm, setRightTerm] = useState('');
  const [splitting, setSplitting] = useState(false);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  useEffect(() => {
    if (seg) {
      setText(seg.text);
      setCutIdx(null);
      setSpkA(seg.speaker_id || '');
      setSpkB('');
      setWrongTerm('');
      setRightTerm('');
    }
  }, [seg]);

  const chars = Array.from(text);

  const previewHalf = (half: 'A' | 'B') => {
    if (!seg || !cutIdx) return;
    if (!audioRef.current) audioRef.current = new Audio();
    const a = audioRef.current;
    const ratio = Math.min(Math.max(cutIdx / Math.max(chars.length, 1), 0.2), 0.8);
    const clipName = seg.clip_rel_path?.split('/').pop();

    if (clipName) {
      a.src = `/api/clips/${encodeURIComponent(seg.session_id)}/${encodeURIComponent(clipName)}`;
    } else {
      a.src = `/api/segments/${seg.id}/audio`;
    }
    a.onloadedmetadata = () => {
      const mid = (a.duration || Math.max((seg.end_ms - seg.start_ms) / 1000, 1)) * ratio;
      if (half === 'A') {
        a.currentTime = 0;
        a.ontimeupdate = () => {
          if (a.currentTime >= mid) {
            a.pause();
            a.ontimeupdate = null;
          }
        };
      } else {
        a.ontimeupdate = null;
        a.currentTime = mid;
      }
      a.play().catch(() => {});
    };
  };

  const commitSplit = async () => {
    if (!seg || !cutIdx) return;
    setSplitting(true);
    try {
      const sliceLen = chars.slice(0, cutIdx).join('').length;
      await apiFetch(`/api/segments/${seg.id}/split`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          split_char_index: sliceLen,
          updated_text: text,
          speaker_id_a: spkA || null,
          speaker_id_b: spkB || null,
        }),
      });
      onSaved();
      onClose();
      onToast('已切分为两句并更新各自声纹归属');
    } catch (err: any) {
      onToast(`切分失败：${err.message}`);
    } finally {
      setSplitting(false);
    }
  };

  const saveEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!seg) return;
    if (isGlobalDemoMode()) {
      onClose();
      onToast('演示模式：文稿校对仅作交互预览，不会改动真实数据库');
      return;
    }
    try {
      await apiFetch(`/api/segments/${seg.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          text: text.trim(),
          save_term_wrong: wrongTerm.trim(),
          save_term_right: rightTerm.trim(),
        }),
      });
      onSaved();
      onClose();
      onToast('文稿修订已保存');
    } catch (err: any) {
      onToast(`保存失败：${err.message}`);
    }
  };

  return (
    <ModalShell
      open={Boolean(seg)}
      onClose={onClose}
      wide
      title="校对文本与可视化双轨切句"
      subtitle="两人抢话粘连时，点击字间缝隙插入切分线，可先分别试听前后半段原声再拆轨"
    >
      <form onSubmit={saveEdit} className="space-y-4">
        <div className="rounded-2xl border border-[var(--line)] bg-[var(--surface-1)] p-4 space-y-3">
          <div className="flex items-center justify-between text-xs">
            <span className="font-medium text-[var(--ink-2)]">点击任意两字之间放置红色切分线：</span>
            <div className="flex gap-1.5">
              <button
                type="button"
                disabled={!cutIdx}
                onClick={() => previewHalf('A')}
                className="rounded-lg border border-[var(--line)] bg-[var(--surface-raised)] disabled:opacity-40 px-2.5 py-1 text-[11px] font-medium cursor-pointer"
              >
                试听前半句
              </button>
              <button
                type="button"
                disabled={!cutIdx}
                onClick={() => previewHalf('B')}
                className="rounded-lg border border-[var(--line)] bg-[var(--surface-raised)] disabled:opacity-40 px-2.5 py-1 text-[11px] font-medium cursor-pointer"
              >
                试听后半句
              </button>
            </div>
          </div>

          <div className="flex flex-wrap items-center rounded-xl bg-[var(--surface-raised)] border border-[var(--line)] p-3 leading-loose">
            {chars.map((ch, idx) => (
              <React.Fragment key={idx}>
                <span className="text-[15px] text-[var(--ink-1)] px-0.5">{ch}</span>
                {idx < chars.length - 1 && (
                  <button
                    type="button"
                    aria-label={`在第 ${idx + 1} 字后切分`}
                    onClick={() => setCutIdx(cutIdx === idx + 1 ? null : idx + 1)}
                    className={`h-7 px-1 transition-all cursor-col-resize flex items-center justify-center ${
                      cutIdx === idx + 1 ? 'w-5' : 'w-3 hover:w-4 group'
                    }`}
                  >
                    <span
                      className={`h-5 rounded-full ${
                        cutIdx === idx + 1
                          ? 'w-0.5 bg-[var(--danger)] shadow-[0_0_0_2px_rgba(244,63,94,0.2)]'
                          : 'w-0.5 bg-[var(--surface-selected)] group-hover:bg-[var(--accent)]'
                      }`}
                    />
                  </button>
                )}
              </React.Fragment>
            ))}
          </div>

          {cutIdx && (
            <div className="space-y-2.5 pt-1">
              <div className="text-xs text-[var(--ink-3)]">
                前半段：「{chars.slice(0, cutIdx).join('')}」 ｜ 后半段：「{chars.slice(cutIdx).join('')}」
              </div>
              {speakers.length > 0 && (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  <CustomSelect
                    value={spkA}
                    onChange={setSpkA}
                    options={[
                      { value: '', label: '前半句：自动声纹识别' },
                      ...speakers.map((s) => ({ value: s.id, label: `前半句归入：${s.name}` })),
                    ]}
                  />
                  <CustomSelect
                    value={spkB}
                    onChange={setSpkB}
                    options={[
                      { value: '', label: '后半句：自动声纹识别' },
                      ...speakers.map((s) => ({ value: s.id, label: `后半句归入：${s.name}` })),
                    ]}
                  />
                </div>
              )}
            </div>
          )}
        </div>

        <div>
          <label className="block text-xs font-medium text-[var(--ink-2)] mb-1">修订本句文字</label>
          <textarea
            rows={2}
            value={text}
            onChange={(e) => {
              setText(e.target.value);
              setCutIdx(null);
            }}
            className="w-full rounded-xl border border-[var(--line)] bg-[var(--surface-raised)] px-3.5 py-2 text-xs leading-relaxed"
          />
        </div>

        <div className="grid grid-cols-2 gap-3">
          <input
            type="text"
            value={wrongTerm}
            onChange={(e) => setWrongTerm(e.target.value)}
            placeholder="顺手记录原错词（可选）"
            className="rounded-xl border border-[var(--line)] px-3 py-1.5 text-xs"
          />
          <input
            type="text"
            value={rightTerm}
            onChange={(e) => setRightTerm(e.target.value)}
            placeholder="对应正确词（自动加入词典）"
            className="rounded-xl border border-[var(--line)] px-3 py-1.5 text-xs"
          />
        </div>

        <div className="flex justify-end gap-2 pt-2 border-t border-[var(--line)]">
          <button
            type="button"
            disabled={!cutIdx || splitting}
            onClick={commitSplit}
            className="rounded-xl border border-[var(--line)] bg-[var(--surface-1)] disabled:opacity-40 px-4 py-2 text-xs font-medium cursor-pointer"
          >
            {splitting ? '切分重算中…' : '按切分线拆成两句'}
          </button>
          <button
            type="submit"
            className="rounded-xl bg-[var(--ink-1)] text-[var(--bg-canvas)] px-4 py-2 text-xs font-semibold cursor-pointer"
          >
            保存文字修订
          </button>
        </div>
      </form>
    </ModalShell>
  );
};

/* ---------- 6. Templates, Manual Card & Export Preview Modals ---------- */
export const TemplatesModal: React.FC<{
  open: boolean;
  onClose: () => void;
  templates: PromptTemplate[];
  onSaved: (tpls: PromptTemplate[]) => void;
}> = ({ open, onClose, templates, onSaved }) => {
  const [selectedKey, setSelectedKey] = useState(templates[0]?.key || 'daily_review');
  const [key, setKey] = useState('');
  const [name, setName] = useState('');
  const [desc, setDesc] = useState('');
  const [inst, setInst] = useState('');

  useEffect(() => {
    const found = templates.find((t) => t.key === selectedKey);
    if (found) {
      setKey(found.key);
      setName(found.name);
      setDesc(found.description);
      setInst(found.instruction);
    } else if (selectedKey === '__new__') {
      setKey('');
      setName('');
      setDesc('');
      setInst("请重点提炼：\n1) 核心事实结论（category='daily_review'）\n2) 下一步行动项（category='todo'）");
    }
  }, [selectedKey, templates, open]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    const res = await apiFetch<{ prompt_templates: PromptTemplate[] }>('/api/templates', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ key, name, description: desc, instruction: inst }),
    });
    onSaved(res.prompt_templates);
    onClose();
  };

  return (
    <ModalShell open={open} onClose={onClose} wide title="自定义复盘场景模板" subtitle="自由调整或新增场景提取提示词">
      <form onSubmit={handleSave} className="space-y-3">
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
          <CustomSelect
            value={selectedKey}
            onChange={setSelectedKey}
            options={[
              ...templates.map((t) => ({ value: t.key, label: t.name })),
              { value: '__new__', label: '+ 新建场景模板…' },
            ]}
          />
          <input
            type="text"
            required
            value={key}
            onChange={(e) => setKey(e.target.value)}
            placeholder="英文代号（如 creator_topic）"
            className="rounded-xl border border-[var(--line)] px-3 py-2 text-xs"
          />
          <input
            type="text"
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="场景名称"
            className="rounded-xl border border-[var(--line)] px-3 py-2 text-xs"
          />
        </div>
        <input
          type="text"
          value={desc}
          onChange={(e) => setDesc(e.target.value)}
          placeholder="用途简述"
          className="w-full rounded-xl border border-[var(--line)] px-3 py-2 text-xs"
        />
        <textarea
          rows={7}
          required
          value={inst}
          onChange={(e) => setInst(e.target.value)}
          className="w-full rounded-xl border border-[var(--line)] bg-[var(--surface-1)] p-3 text-xs font-mono-tabular leading-relaxed"
        />
        <div className="flex justify-end gap-2 pt-2">
          <button type="submit" className="rounded-xl bg-[var(--ink-1)] text-[var(--bg-canvas)] px-4 py-2 text-xs font-semibold cursor-pointer">
            保存模板
          </button>
        </div>
      </form>
    </ModalShell>
  );
};

export const ExportModal: React.FC<{
  open: boolean;
  onClose: () => void;
  savedPath: string;
  markdown: string;
  onCopy: () => void;
}> = ({ open, onClose, savedPath, markdown, onCopy }) => {
  const downloadMd = () => {
    const blob = new Blob([markdown], { type: 'text/markdown;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = savedPath.split(/[\\/]/).pop() || 'daytrace_export.md';
    a.click();
    URL.revokeObjectURL(a.href);
  };

  return (
    <ModalShell
      open={open}
      onClose={onClose}
      wide
      title="Obsidian Markdown 报告预览"
      subtitle={savedPath.startsWith('demo_exports/') ? '演示模式实时生成预览（不写入宿主机磁盘）' : `已写入本地：${savedPath}`}
    >
      <div className="space-y-3">
        <textarea
          readOnly
          rows={15}
          value={markdown}
          className="w-full rounded-2xl border border-[var(--line)] bg-[var(--surface-1)] p-4 text-xs font-mono-tabular leading-relaxed"
        />
        <div className="flex justify-end gap-2">
          <button
            type="button"
            onClick={onCopy}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--line)] px-4 py-2 text-xs font-medium cursor-pointer"
          >
            <Copy className="w-3.5 h-3.5" />
            复制全文
          </button>
          <button
            type="button"
            onClick={downloadMd}
            className="inline-flex items-center gap-1.5 rounded-xl bg-[var(--ink-1)] text-[var(--bg-canvas)] px-4 py-2 text-xs font-semibold cursor-pointer"
          >
            <Download className="w-3.5 h-3.5" />
            下载 .md 文件
          </button>
        </div>
      </div>
    </ModalShell>
  );
};

/* ---------- 8. Multi-Vendor LLM API & One-Click Agent Handoff Modal ---------- */
export const AgentConnectModal: React.FC<{
  open: boolean;
  onClose: () => void;
  onToast: (msg: string) => void;
  onLlmSaved?: () => void;
}> = ({ open, onClose, onToast, onLlmSaved }) => {
  const [tab, setTab] = useState<'llm' | 'agent'>('llm');
  const [llmState, setLlmState] = useState<LlmSettingsPayload | null>(null);
  const [providerId, setProviderId] = useState<string>('deepseek');
  const [baseUrl, setBaseUrl] = useState<string>('https://api.deepseek.com');
  const [protocol, setProtocol] = useState<string>('auto');
  const [modelName, setModelName] = useState<string>('deepseek-flash');
  const [apiKeyInput, setApiKeyInput] = useState<string>('');
  const [showKey, setShowKey] = useState<boolean>(false);
  const [testing, setTesting] = useState<boolean>(false);
  const [saving, setSaving] = useState<boolean>(false);
  const [testBanner, setTestBanner] = useState<{ ok: boolean; msg: string } | null>(null);

  const [handoffPrompt, setHandoffPrompt] = useState<string>('');
  const [handoffCopied, setHandoffCopied] = useState<boolean>(false);
  const [queueCount, setQueueCount] = useState<number>(0);

  useEffect(() => {
    if (!open) return;
    setTestBanner(null);
    setApiKeyInput('');
    setHandoffCopied(false);
    apiFetch<LlmSettingsPayload>('/api/settings/llm')
      .then((res) => {
        setLlmState(res);
        setProviderId(res.provider_id || 'deepseek');
        setBaseUrl(res.base_url || 'https://api.deepseek.com');
        setProtocol(res.protocol || 'auto');
        setModelName(res.model || 'deepseek-flash');
      })
      .catch(() => {});
    apiFetch<{ handoff_prompt: string }>('/api/agent/handoff-pack')
      .then((res) => setHandoffPrompt(res.handoff_prompt || ''))
      .catch(() => {});
    apiFetch<{ count: number }>('/api/agent/action-queue?pending_only=true')
      .then((res) => setQueueCount(res.count || 0))
      .catch(() => {});
  }, [open]);

  const presets = llmState?.presets || [];
  const domesticPresets = presets.filter((p) => p.group !== 'global');
  const globalPresets = presets.filter((p) => p.group === 'global');
  const activePreset = presets.find((p) => p.id === providerId);

  const handleSelectProvider = (pid: string) => {
    setProviderId(pid);
    setTestBanner(null);
    const preset = presets.find((p) => p.id === pid);
    if (preset) {
      if (preset.base_url) setBaseUrl(preset.base_url);
      if (preset.protocol) setProtocol(preset.protocol);
      if (preset.models.length > 0) {
        setModelName(preset.models[0].value);
      }
    }
  };

  const handleTestLlm = async () => {
    setTesting(true);
    setTestBanner(null);
    try {
      const res = await apiFetch<{ ok: boolean; model: string; protocol: string; latency_ms: number }>(
        '/api/settings/llm/test',
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            base_url: baseUrl.trim(),
            model: modelName.trim(),
            protocol,
            api_key: apiKeyInput.trim() || null,
          }),
        }
      );
      const protoLabel =
        res.protocol === 'anthropic_messages'
          ? 'Anthropic Messages'
          : res.protocol === 'openai_responses'
          ? 'OpenAI Responses'
          : 'OpenAI Chat';
      setTestBanner({
        ok: true,
        msg: `握手成功 · 服务端响应模型 ${res.model}（${protoLabel} 协议）· 延迟 ${res.latency_ms} ms`,
      });
    } catch (err: any) {
      setTestBanner({ ok: false, msg: err.message || '连接测试失败' });
    } finally {
      setTesting(false);
    }
  };

  const handleSaveLlm = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const res = await apiFetch<LlmSettingsPayload>('/api/settings/llm', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          base_url: baseUrl.trim(),
          model: modelName.trim(),
          protocol,
          api_key: apiKeyInput.trim() || null,
          clear_key: false,
        }),
      });
      setLlmState(res);
      setProviderId(res.provider_id);
      setBaseUrl(res.base_url);
      setProtocol(res.protocol);
      setModelName(res.model);
      setApiKeyInput('');
      onLlmSaved?.();
      onToast(`已保存 API 配置（${res.model}）`);
    } catch (err: any) {
      onToast(`保存失败：${err.message}`);
    } finally {
      setSaving(false);
    }
  };

  const handleClearKey = async () => {
    if (isGlobalDemoMode()) {
      onToast('演示模式下使用虚拟密钥预览，无需停用');
      return;
    }
    try {
      const res = await apiFetch<LlmSettingsPayload>('/api/settings/llm', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          base_url: baseUrl.trim(),
          model: modelName.trim(),
          protocol,
          clear_key: true,
        }),
      });
      setLlmState(res);
      setApiKeyInput('');
      setTestBanner(null);
      onLlmSaved?.();
      onToast('已停用 API Key，切换为纯本地离线分轨模式');
    } catch (err: any) {
      onToast(`操作失败：${err.message}`);
    }
  };

  const copyHandoffPrompt = () => {
    if (!handoffPrompt) return;
    navigator.clipboard?.writeText(handoffPrompt);
    setHandoffCopied(true);
    onToast('已复制自动接入指令，直接去其他 Agent 对话框粘贴即可');
    window.setTimeout(() => setHandoffCopied(false), 3000);
  };

  const downloadHandoffZip = () => {
    const a = document.createElement('a');
    a.href = `/api/agent/handoff-bundle.zip${isGlobalDemoMode() ? '?demo=1' : ''}`;
    a.download = 'DayTrace_Agent_AutoSetup_Pack.zip';
    document.body.appendChild(a);
    a.click();
    a.remove();
    onToast('已开始下载 Agent 自动接入压缩包');
  };

  return (
    <ModalShell
      open={open}
      onClose={onClose}
      wide
      title="大模型 API 配置与 Agent 一键接入"
      subtitle="内置国内全主流厂商（DeepSeek V4.1 Flash / 千问 / 豆包 / GLM / Kimi / MiniMax）及 Claude、GPT 原生协议适配"
    >
      <div className="space-y-4 text-xs overflow-y-auto max-h-[72dvh] thin-scroll pr-1">
        {/* Top Segmented Switch */}
        <div className="inline-flex p-1 rounded-xl bg-[var(--surface-1)]">
          <button
            type="button"
            onClick={() => setTab('llm')}
            className={`inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-medium cursor-pointer transition-colors ${
              tab === 'llm'
                ? 'bg-[var(--surface-raised)] shadow-xs text-[var(--ink-1)]'
                : 'text-[var(--ink-3)] hover:text-[var(--ink-1)]'
            }`}
          >
            <KeyRound className="w-3.5 h-3.5" />
            <span>大模型 API 配置</span>
          </button>
          <button
            type="button"
            onClick={() => setTab('agent')}
            className={`inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-medium cursor-pointer transition-colors ${
              tab === 'agent'
                ? 'bg-[var(--surface-raised)] shadow-xs text-[var(--ink-1)]'
                : 'text-[var(--ink-3)] hover:text-[var(--ink-1)]'
            }`}
          >
            <Zap className="w-3.5 h-3.5" />
            <span>发给其他 Agent 自动配置</span>
          </button>
        </div>

        {tab === 'llm' ? (
          <form onSubmit={handleSaveLlm} className="space-y-3.5">
            {/* Active Key Status Card */}
            <div
              className={`flex items-center justify-between gap-3 rounded-2xl border p-3 ${
                llmState?.has_key
                  ? 'border-[var(--line)] bg-[var(--accent-tint)]'
                  : 'border-[var(--line)] bg-[var(--warn-tint)]'
              }`}
            >
              <div className="min-w-0 space-y-0.5">
                <div className="flex flex-wrap items-center gap-2 font-semibold text-[var(--ink-1)]">
                  <span
                    className={`w-2 h-2 rounded-full ${
                      llmState?.has_key ? 'bg-[var(--accent)]' : 'bg-[var(--warn)]'
                    }`}
                  />
                  <span>
                    {llmState?.has_key
                      ? `已生效密钥：${llmState.key_masked} · 当前模型 ${llmState.model}`
                      : '尚未配置大模型 API Key（当前运行纯本地离线分轨）'}
                  </span>
                  {llmState?.has_key && (
                    <span className="rounded-md bg-[var(--surface-selected)] px-1.5 py-0.5 text-[11px] font-normal text-[var(--ink-2)]">
                      {llmState.key_source === 'demo_mode'
                        ? '演示沙箱密钥'
                        : llmState.key_source === 'local_config'
                        ? '网页端已保存'
                        : '自动读取自本地 .env'}
                    </span>
                  )}
                </div>
                <p className="text-[11px] text-[var(--ink-3)]">
                  负责网页内自动智能纪要、章节切分、远场同音第二遍声学精修与单日汇总（直接走 HTTP，无需打开外部 Agent）。
                </p>
              </div>
              {llmState?.has_key && (
                <button
                  type="button"
                  onClick={handleClearKey}
                  className="shrink-0 rounded-lg border border-[var(--line)] bg-[var(--surface-raised)] px-2.5 py-1 text-[11px] text-[var(--ink-3)] hover:text-[var(--danger)] cursor-pointer"
                >
                  停用密钥
                </button>
              )}
            </div>

            {/* Provider Quick Pills: Domestic + International */}
            <div className="space-y-2">
              <div className="space-y-1.5">
                <label className="block font-semibold text-[var(--ink-2)]">
                  1. 国内主流大模型平台
                </label>
                <div className="flex flex-wrap gap-1.5">
                  {domesticPresets.map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => handleSelectProvider(p.id)}
                      className={`rounded-xl border px-2.5 py-1.5 text-xs font-medium cursor-pointer transition-colors ${
                        providerId === p.id
                          ? 'border-[var(--line)] bg-[var(--accent)] text-white shadow-2xs'
                          : 'border-[var(--line)] bg-[var(--surface-1)] text-[var(--ink-2)] hover:border-[var(--line-strong)]'
                      }`}
                    >
                      {p.label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="space-y-1.5">
                <label className="block font-semibold text-[var(--ink-2)]">
                  国际旗舰与自定义中转（原生支持 Claude Messages 与 GPT Responses 协议）
                </label>
                <div className="flex flex-wrap gap-1.5">
                  {globalPresets.map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => handleSelectProvider(p.id)}
                      className={`rounded-xl border px-2.5 py-1.5 text-xs font-medium cursor-pointer transition-colors ${
                        providerId === p.id
                          ? 'border-[var(--line)] bg-[var(--accent)] text-white shadow-2xs'
                          : 'border-[var(--line)] bg-[var(--surface-1)] text-[var(--ink-2)] hover:border-[var(--line-strong)]'
                      }`}
                    >
                      {p.label}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            {/* API Key + Protocol + Base URL Inputs */}
            <div className="grid grid-cols-1 sm:grid-cols-12 gap-2.5">
              <div className="sm:col-span-5 space-y-1">
                <label className="block font-semibold text-[var(--ink-2)]">
                  2. API Key 密钥
                </label>
                <div className="relative">
                  <input
                    type={showKey ? 'text' : 'password'}
                    value={apiKeyInput}
                    onChange={(e) => setApiKeyInput(e.target.value)}
                    placeholder={
                      llmState?.has_key
                        ? `已存 ${llmState.key_masked}（留空不变，填新值覆盖）`
                        : '粘贴对应平台 API Key'
                    }
                    autoComplete="off"
                    className="w-full rounded-xl border border-[var(--line)] bg-[var(--surface-raised)] pl-3 pr-9 py-2 text-xs font-mono-tabular focus:outline-none focus:border-[var(--accent)]"
                  />
                  <button
                    type="button"
                    onClick={() => setShowKey((s) => !s)}
                    aria-label={showKey ? '隐藏密钥' : '显示密钥'}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[var(--ink-3)] hover:text-[var(--ink-2)] cursor-pointer"
                  >
                    {showKey ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
                  </button>
                </div>
              </div>

              <div className="sm:col-span-4 space-y-1">
                <label className="block font-semibold text-[var(--ink-2)]">
                  3. 接口地址 (Base URL)
                </label>
                <input
                  type="text"
                  required
                  value={baseUrl}
                  onChange={(e) => setBaseUrl(e.target.value)}
                  placeholder="https://api.deepseek.com"
                  className="w-full rounded-xl border border-[var(--line)] bg-[var(--surface-raised)] px-3 py-2 text-xs font-mono-tabular focus:outline-none focus:border-[var(--accent)]"
                />
              </div>

              <div className="sm:col-span-3 space-y-1">
                <label className="block font-semibold text-[var(--ink-2)]">
                  通信协议
                </label>
                <CustomSelect
                  value={protocol}
                  onChange={setProtocol}
                  options={[
                    { value: 'auto', label: '自动识别协议' },
                    { value: 'openai_chat', label: 'OpenAI Chat 兼容' },
                    { value: 'anthropic_messages', label: 'Claude 原生 Messages' },
                    { value: 'openai_responses', label: 'GPT 原生 Responses' },
                  ]}
                />
              </div>
            </div>

            {/* Model Input + Vendor Quick Chips */}
            <div className="space-y-1.5">
              <label className="block font-semibold text-[var(--ink-2)]">
                4. 模型名称（可点选下方当前主力型号，或手动输入任意模型 ID / 火山方舟 <code>ep-</code> 接入点）
              </label>
              {activePreset && activePreset.models.length > 0 && (
                <div className="flex flex-wrap gap-1.5 pb-0.5">
                  {activePreset.models.map((m) => (
                    <button
                      key={m.value}
                      type="button"
                      onClick={() => {
                        setModelName(m.value);
                        setTestBanner(null);
                      }}
                      className={`rounded-lg px-2.5 py-1 text-[11px] font-mono-tabular cursor-pointer transition-colors ${
                        modelName === m.value
                          ? 'bg-[var(--ink-1)] text-[var(--bg-canvas)] font-semibold'
                          : 'bg-[var(--surface-1)] text-[var(--ink-2)] hover:bg-[var(--surface-selected)]'
                      }`}
                    >
                      {m.label}
                    </button>
                  ))}
                </div>
              )}
              <input
                type="text"
                required
                value={modelName}
                onChange={(e) => setModelName(e.target.value)}
                placeholder="如：deepseek-flash、qwen3.8-flash、claude-sonnet-5-5、gpt-6.2-sol"
                className="w-full rounded-xl border border-[var(--line)] bg-[var(--surface-raised)] px-3 py-2 text-xs font-mono-tabular focus:outline-none focus:border-[var(--accent)]"
              />
            </div>

            {/* Live Connectivity Test Feedback */}
            {testBanner && (
              <div
                className={`flex items-center gap-2 rounded-xl border px-3.5 py-2 text-xs ${
                  testBanner.ok
                    ? 'border-[var(--line)] bg-[var(--accent-tint)] text-[var(--accent-ink)]'
                    : 'border-[var(--danger)] bg-[var(--danger-tint)] text-[var(--danger)]'
                }`}
              >
                {testBanner.ok ? <Check className="w-4 h-4 shrink-0" /> : <X className="w-4 h-4 shrink-0" />}
                <span>{testBanner.msg}</span>
              </div>
            )}

            {/* Action Bar */}
            <div className="flex items-center justify-between gap-3 pt-2 border-t border-[var(--line)]">
              <span className="text-[11px] text-[var(--ink-3)]">
                密钥仅存本机 <code>config.local.json</code>（已被 <code>.gitignore</code> 排除）
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={testing}
                  onClick={handleTestLlm}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--line)] bg-[var(--surface-raised)] hover:bg-[var(--surface-hover)] disabled:opacity-50 px-3.5 py-2 text-xs font-medium cursor-pointer"
                >
                  {testing && <Loader2 className="w-3.5 h-3.5 animate-spin text-[var(--accent-ink)]" />}
                  <span>{testing ? '握手中…' : '测试连通性'}</span>
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-[var(--ink-1)] text-[var(--bg-canvas)] px-4 py-2 text-xs font-semibold hover:opacity-90 disabled:opacity-50 cursor-pointer"
                >
                  <span>{saving ? '保存中…' : '保存 API 配置'}</span>
                </button>
              </div>
            </div>
          </form>
        ) : (
          <div className="space-y-4">
            {/* Human-Friendly Zero-Config Explanation */}
            <div className="rounded-2xl border border-[var(--line)] bg-[var(--accent-tint)] p-3.5 space-y-1">
              <div className="font-semibold text-[var(--ink-1)]">
                把配置工作交给对方 Agent，你无需手改任何 JSON 文件
              </div>
              <p className="text-[12px] text-[var(--ink-2)] leading-relaxed">
                无论你想让 Claude Code、Cursor、WorkBuddy、Windsurf 还是其他桌面 Agent 读取 DayTrace 的录音记忆，只需点击下方<strong>「一键复制自动接入指令」</strong>粘贴到对方聊天框（或把打包压缩包拖给它），对方会自动定位自身配置文件写入 MCP 并完成连通自检。
              </p>
            </div>

            {/* Primary One-Click Copy + Secondary Zip Bundle Download */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <button
                type="button"
                onClick={copyHandoffPrompt}
                className="flex items-center justify-center gap-2 rounded-2xl bg-[var(--ink-1)] text-[var(--bg-canvas)] py-3 px-4 text-xs font-semibold hover:opacity-92 transition-opacity cursor-pointer shadow-xs"
              >
                {handoffCopied ? <Check className="w-4 h-4 text-[var(--accent-ink)]" /> : <Copy className="w-4 h-4" />}
                <span>{handoffCopied ? '已复制！直接发给目标 Agent 即可' : '一键复制「发给其他 Agent 的自动接入指令」'}</span>
              </button>

              <button
                type="button"
                onClick={downloadHandoffZip}
                className="flex items-center justify-center gap-2 rounded-2xl border border-[var(--line)] bg-[var(--surface-raised)] text-[var(--ink-1)] py-3 px-4 text-xs font-semibold hover:bg-[var(--surface-hover)] transition-colors cursor-pointer"
              >
                <Download className="w-4 h-4 text-[var(--accent-ink)]" />
                <span>打包下载接入包 (.zip，含说明 + SKILL.md)</span>
              </button>
            </div>

            {/* Editable / Transparent Handoff Text Preview */}
            <div className="space-y-1.5">
              <div className="flex items-center justify-between text-[11px] text-[var(--ink-3)]">
                <span>发给其他 Agent 的完整文本预览（已自动填入你本机的真实路径，也可按需微调后复制）：</span>
                <span>当前待领语音工单：{queueCount} 条</span>
              </div>
              <textarea
                rows={11}
                value={handoffPrompt}
                onChange={(e) => setHandoffPrompt(e.target.value)}
                className="w-full rounded-2xl border border-[var(--line)] bg-[var(--surface-1)] p-3.5 text-xs leading-relaxed font-sans focus:outline-none focus:border-[var(--accent)]"
              />
            </div>
          </div>
        )}
      </div>
    </ModalShell>
  );
};
