import React, { useEffect, useRef, useState } from 'react';
import {
  Check,
  CheckCircle2,
  Dumbbell,
  ExternalLink,
  History,
  Loader2,
  Mic,
  Plus,
  RefreshCw,
  Sparkles,
  Square,
  X,
} from 'lucide-react';
import { BackgroundTaskItem } from '../types';
import { apiFetch, computeAccessibleAccentTokens } from '../api';
import { DayTraceLogo } from './BrandIcons';
import { AuroraGlassBackdrop, LiquidGlassSvgDefs, useSpecularGlassTracker } from './OpticalGlassStage';

/* ============================================================================
 * 1. Non-Blocking Header Dynamic Capsule + On-Demand Popover (Replaces bottom-left blocker!)
 * ========================================================================== */
interface HeaderTaskCapsuleProps {
  tasks: BackgroundTaskItem[];
  onOpenSession: (sessionId: string, track: any) => void;
  onDismissTask: (taskId: string) => void;
}

export const HeaderTaskCapsule: React.FC<HeaderTaskCapsuleProps> = ({
  tasks,
  onOpenSession,
  onDismissTask,
}) => {
  const [open, setOpen] = useState(false);
  const wrapRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onOutside = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onEsc = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    window.addEventListener('mousedown', onOutside);
    window.addEventListener('keydown', onEsc);
    return () => {
      window.removeEventListener('mousedown', onOutside);
      window.removeEventListener('keydown', onEsc);
    };
  }, [open]);

  if (!tasks.length) return null;

  const running = tasks.filter((t) => t.status === 'running' || t.status === 'queued');
  const activeJob = running.find((t) => t.status === 'running') || running[0];
  const doneCount = tasks.filter((t) => t.status === 'done').length;

  return (
    <div ref={wrapRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((p) => !p)}
        className={`inline-flex items-center gap-2 rounded-full px-3 py-1 text-xs font-medium transition-all cursor-pointer border ${
          running.length > 0
            ? 'bg-[var(--accent-soft)] border-[var(--accent)]/25 text-[var(--accent)]'
            : 'bg-[var(--surface-subtle)] border-[var(--border-hairline)] text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]'
        }`}
      >
        {running.length > 0 ? (
          <>
            <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
            <span className="truncate max-w-[140px]">
              处理中 ({running.length}) · {activeJob?.progress_pct ?? 0}%
            </span>
          </>
        ) : (
          <>
            <CheckCircle2 className="w-3.5 h-3.5 text-[var(--accent-ink)] shrink-0" />
            <span>已完成 ({doneCount})</span>
          </>
        )}
      </button>

      {open && (
        <div className="absolute right-0 mt-2 w-80 max-w-[calc(100vw-2rem)] rounded-2xl apple-popover p-3 z-50 space-y-2">
          <div className="flex items-center justify-between px-1 pb-1 border-b border-[var(--border-hairline)]">
            <span className="text-xs font-semibold text-[var(--ink-primary)]">
              后台任务队列 ({tasks.length})
            </span>
            <button
              type="button"
              onClick={() => setOpen(false)}
              aria-label="收起任务面板"
              className="p-1 rounded-full text-[var(--ink-tertiary)] hover:text-[var(--ink-primary)] cursor-pointer"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>

          <div className="max-h-72 overflow-y-auto thin-scroll space-y-1.5">
            {tasks.map((t) => {
              const isRun = t.status === 'running' || t.status === 'queued';
              const isDone = t.status === 'done';
              return (
                <div
                  key={t.id}
                  className="rounded-xl bg-[var(--surface-subtle)] px-3 py-2.5 text-xs space-y-1.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 min-w-0">
                      {isRun ? (
                        <Loader2 className="w-3.5 h-3.5 text-[var(--accent)] animate-spin shrink-0" />
                      ) : isDone ? (
                        <CheckCircle2 className="w-3.5 h-3.5 text-[var(--accent-ink)] shrink-0" />
                      ) : (
                        <span className="w-2 h-2 rounded-full bg-[var(--danger)] shrink-0" />
                      )}
                      <span className="font-medium text-[var(--ink-primary)] truncate">{t.title}</span>
                    </div>
                    {!isRun && (
                      <button
                        type="button"
                        onClick={() => onDismissTask(t.id)}
                        aria-label="移除该记录"
                        className="p-0.5 rounded text-[var(--ink-tertiary)] hover:text-[var(--ink-primary)] cursor-pointer"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>

                  <div className="text-[12px] text-[var(--ink-secondary)] truncate">
                    {t.error ? `异常：${t.error}` : t.stage}
                  </div>

                  {isRun && (
                    <div className="h-1 w-full rounded-full bg-[var(--surface-selected)] overflow-hidden">
                      <div
                        style={{ width: `${t.progress_pct}%` }}
                        className="h-full bg-[var(--accent)] transition-all duration-300 rounded-full"
                      />
                    </div>
                  )}

                  {isDone && t.session_id && (
                    <button
                      type="button"
                      onClick={() => {
                        onOpenSession(t.session_id, t.analysis_track);
                        onDismissTask(t.id);
                        setOpen(false);
                      }}
                      className="w-full rounded-lg bg-[var(--accent)] hover:opacity-90 text-white py-1.5 text-xs font-medium cursor-pointer"
                    >
                      查看生成结果 →
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
};

/* ============================================================================
 * 2. Built-in Development Changelog & Milestone View (`开发日志 · Changelog`)
 * ========================================================================== */
interface ChangelogPayload {
  current_version: string;
  stats: {
    session_count: number;
    segment_count: number;
    total_hours: number;
    study_lecture_count: number;
    vocab_count: number;
    voiceprint_samples: number;
    release_count: number;
  };
  releases: {
    version: string;
    date: string;
    title: string;
    tag: string;
    summary: string;
    items: { kind: string; text: string }[];
  }[];
}

export const ChangelogView: React.FC<{ demoMode?: boolean }> = ({ demoMode = false }) => {
  const [data, setData] = useState<ChangelogPayload | null>(null);

  useEffect(() => {
    apiFetch<ChangelogPayload>(`/api/changelog${demoMode ? '?demo=1' : ''}`).then(setData).catch(() => {});
  }, [demoMode]);

  if (!data) {
    return (
      <div className="mx-auto max-w-4xl px-5 sm:px-8 py-8 space-y-4 animate-pulse">
        <div className="h-28 rounded-3xl apple-glass" />
        <div className="h-56 rounded-3xl apple-glass" />
      </div>
    );
  }

  const st = data.stats;

  return (
    <div className="mx-auto max-w-4xl px-5 sm:px-8 pt-6 pb-24 space-y-6">
      {/* Hero Summary & Live Milestone Counters */}
      <section className="rounded-3xl apple-glass p-6 sm:p-7 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="space-y-1">
            <div className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--accent)]">
              <History className="w-3.5 h-3.5" />
              <span>版本演进与工程沉淀</span>
            </div>
            <h1 className="text-[20px] sm:text-[22px] font-semibold tracking-tight text-[var(--ink-primary)]">
              DayTrace · 昼迹 开发日志
            </h1>
            <p className="text-[13px] text-[var(--ink-secondary)]">
              记录每一次架构迭代、声学算法升级与交互打磨里程碑
            </p>
          </div>
          <span className="rounded-full bg-[var(--accent-soft)] text-[var(--accent)] px-3.5 py-1 font-mono-tabular text-[13px] font-semibold">
            {data.current_version}
          </span>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5 pt-1">
          {[
            { label: '已沉淀音轨', val: `${st.session_count} 场` },
            { label: '累计录制时长', val: `${st.total_hours} 小时` },
            { label: '课程精炼讲义', val: `${st.study_lecture_count} 讲` },
            { label: '转写语句索引', val: `${st.segment_count.toLocaleString()} 句` },
            { label: '声纹特征样本', val: `${st.voiceprint_samples} 条` },
          ].map((m) => (
            <div key={m.label} className="rounded-2xl bg-[var(--surface-subtle)] px-3.5 py-3">
              <div className="text-[12px] text-[var(--ink-tertiary)]">{m.label}</div>
              <div className="mt-0.5 font-mono-tabular text-[16px] font-semibold text-[var(--ink-primary)]">
                {m.val}
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Version Release Timeline */}
      <div className="space-y-4">
        {data.releases.map((rel, idx) => {
          const isLatest = idx === 0;
          return (
            <article key={rel.version} className="rounded-3xl apple-glass p-6 space-y-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <span
                    className={`rounded-full px-2.5 py-0.5 font-mono-tabular text-xs font-semibold ${
                      isLatest
                        ? 'bg-[var(--accent)] text-white'
                        : 'bg-[var(--surface-subtle)] text-[var(--ink-primary)]'
                    }`}
                  >
                    {rel.version}
                  </span>
                  <span className="rounded-full bg-[var(--surface-subtle)] px-2.5 py-0.5 text-[12px] text-[var(--ink-secondary)]">
                    {rel.tag}
                  </span>
                </div>
                <span className="font-mono-tabular text-xs text-[var(--ink-tertiary)]">{rel.date}</span>
              </div>

              <div>
                <h2 className="text-[16px] font-semibold text-[var(--ink-primary)]">{rel.title}</h2>
                <p className="mt-1 text-[13px] text-[var(--ink-secondary)] leading-relaxed">{rel.summary}</p>
              </div>

              <ul className="space-y-2 pt-2 border-t border-[var(--border-hairline)]">
                {rel.items.map((it, i) => (
                  <li key={i} className="flex items-start gap-2.5 text-[13px] leading-relaxed">
                    <span className="mt-0.5 shrink-0 rounded-md bg-[var(--surface-subtle)] px-2 py-0.5 text-[12px] font-medium text-[var(--ink-secondary)]">
                      {it.kind}
                    </span>
                    <span className="text-[var(--ink-primary)]">{it.text}</span>
                  </li>
                ))}
              </ul>
            </article>
          );
        })}
      </div>
    </div>
  );
};

/* ============================================================================
 * 3. Standalone Desktop Frosted Mini-Widget (`/?widget=1` — 360x540 Companion)
 * ========================================================================== */
interface WidgetSummary {
  version: string;
  today_iso: string;
  weekday_zh: string;
  week_no: number;
  iso_week_key: string;
  workout_done: number;
  workout_target: number;
  core_classes: {
    subject_name: string;
    start_hm: string;
    end_hm: string;
    room: string;
    imported_count: number;
  }[];
  todos: { id: number; title: string; done: boolean }[];
  focus_doing: string;
  running_task_count: number;
}

export const DesktopWidgetView: React.FC = () => {
  const isDemo =
    typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('demo') === '1';
  const [summary, setSummary] = useState<WidgetSummary | null>(null);
  const [newTodo, setNewTodo] = useState('');
  const [recording, setRecording] = useState(false);
  const [uploadingVoice, setUploadingVoice] = useState(false);
  const [surface, setSurface] = useState('frosted');
  const recRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const widgetRootRef = useRef<HTMLDivElement | null>(null);

  useSpecularGlassTracker(surface === 'frosted', widgetRootRef);

  const reload = async () => {
    const res = await apiFetch<WidgetSummary>(`/api/widget/summary${isDemo ? '?demo=1' : ''}`);
    setSummary(res);
  };

  useEffect(() => {
    const isDark = localStorage.getItem('daytrace_theme') === 'dark';
    document.documentElement.classList.toggle('dark', isDark);
    apiFetch<{ theme?: { accent?: string; surface?: string; radius?: string } }>(
      `/api/mods${isDemo ? '?demo=1' : ''}`
    )
      .then((m) => {
        const rawAcc = m?.theme?.accent || '#0071E3';
        const { accent, accentOn } = computeAccessibleAccentTokens(rawAcc, isDark);
        document.documentElement.style.setProperty('--accent', accent);
        document.documentElement.style.setProperty('--accent-on', accentOn);
        if (m?.theme?.surface) {
          document.documentElement.dataset.surface = m.theme.surface;
          setSurface(m.theme.surface);
        }
        if (m?.theme?.radius) document.documentElement.dataset.radius = m.theme.radius;
      })
      .catch(() => {});
    reload();
    const id = window.setInterval(reload, 12000);
    return () => window.clearInterval(id);
  }, []);

  const toggleTodo = async (id: number) => {
    if (isDemo) {
      setSummary((prev) =>
        prev
          ? {
              ...prev,
              todos: prev.todos.map((t) => (t.id === id ? { ...t, done: !t.done } : t)),
            }
          : prev
      );
      return;
    }
    const res = await apiFetch<WidgetSummary>('/api/hardware/todo-toggle', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ item_id: id }),
    });
    setSummary(res);
  };

  const addQuickTodo = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newTodo.trim()) return;
    if (isDemo) {
      const txt = newTodo.trim();
      setSummary((prev) =>
        prev
          ? {
              ...prev,
              todos: [{ id: -Date.now(), title: txt, done: false }, ...prev.todos],
            }
          : prev
      );
      setNewTodo('');
      return;
    }
    await apiFetch('/api/personal/inbox', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title: newTodo.trim(), bucket: 'personal_todo' }),
    });
    setNewTodo('');
    await reload();
  };

  const toggleVoiceFlash = async () => {
    if (recording && recRef.current) {
      recRef.current.stop();
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;
      const chunks: BlobPart[] = [];
      const rec = new MediaRecorder(stream);
      recRef.current = rec;
      setRecording(true);
      rec.ondataavailable = (ev) => {
        if (ev.data.size > 0) chunks.push(ev.data);
      };
      rec.onstop = async () => {
        setRecording(false);
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(chunks, { type: rec.mimeType || 'audio/webm' });
        if (blob.size < 500) return;
        setUploadingVoice(true);
        try {
          if (isDemo) {
            setSummary((prev) =>
              prev
                ? {
                    ...prev,
                    todos: [
                      { id: -Date.now(), title: `桌面语音闪念 (${new Date().toTimeString().slice(0, 5)})`, done: false },
                      ...prev.todos,
                    ],
                  }
                : prev
            );
            return;
          }
          const fd = new FormData();
          fd.append('files', blob, `widget_${Date.now()}.webm`);
          fd.append('title', `桌面闪念 (${new Date().toTimeString().slice(0, 5)})`);
          fd.append('mode', 'standard');
          fd.append('asr_engine', 'qwen3_asr');
          fd.append('analysis_track', 'general');
          fd.append('async_mode', 'true');
          await apiFetch('/api/sessions/upload', { method: 'POST', body: fd });
          await reload();
        } catch {
          // ignore upload error in widget
        } finally {
          setUploadingVoice(false);
        }
      };
      rec.start();
    } catch {}
  };

  return (
    <div
      ref={widgetRootRef}
      className="relative min-h-dvh w-full overflow-hidden bg-[var(--bg-stage)] text-[var(--ink-primary)] p-3.5 flex flex-col gap-3 select-none"
    >
      <LiquidGlassSvgDefs />
      <AuroraGlassBackdrop active={surface === 'frosted'} />
      {/* Compact Frosted Header */}
      <div className="relative z-10 rounded-2xl apple-glass px-4 py-3 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2.5 min-w-0">
          <DayTraceLogo size={28} />
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className="text-[15px] font-semibold truncate">DayTrace 小组件</span>
              <span className="font-mono-tabular text-[12px] text-[var(--ink-tertiary)] shrink-0">
                {summary?.version || 'v1.0.0'}
              </span>
            </div>
            <div className="text-[12px] text-[var(--ink-secondary)] mt-0.5 truncate">
              {summary ? `${summary.today_iso} ${summary.weekday_zh} · 第 ${summary.week_no} 周` : '同步中…'}
            </div>
          </div>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={reload}
            title="刷新"
            aria-label="刷新桌面小组件"
            className="p-1.5 rounded-full hover:bg-[var(--surface-subtle)] text-[var(--ink-secondary)] cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" />
          </button>
          <a
            href={isDemo ? '/?demo=1' : '/'}
            target="_blank"
            rel="noreferrer"
            title="打开完整工作台"
            aria-label="打开完整工作台"
            className="p-1.5 rounded-full hover:bg-[var(--surface-subtle)] text-[var(--accent)]"
          >
            <ExternalLink className="w-3.5 h-3.5" />
          </a>
        </div>
      </div>

      {/* Today's Core Classes */}
      <div className="relative z-10 rounded-2xl apple-glass px-4 py-3 space-y-2">
        <div className="flex items-center justify-between text-[12px]">
          <span className="font-semibold text-[var(--ink-secondary)]">今日专业课</span>
          {summary && (
            <span className="inline-flex items-center gap-1 text-[var(--ink-tertiary)] font-mono-tabular">
              <Dumbbell className="w-3 h-3" />
              健身 {summary.workout_done}/{summary.workout_target}
            </span>
          )}
        </div>
        {!summary || summary.core_classes.length === 0 ? (
          <div className="text-[13px] text-[var(--ink-tertiary)] py-1">今日无核心专业课</div>
        ) : (
          <div className="space-y-1.5">
            {summary.core_classes.map((c, i) => (
              <div key={i} className="flex items-center justify-between text-[13px]">
                <div className="flex items-center gap-2 min-w-0">
                  <span className="font-mono-tabular text-[12px] text-[var(--accent)] font-medium">
                    {c.start_hm}
                  </span>
                  <span className="font-medium truncate">{c.subject_name}</span>
                </div>
                <span className="text-[12px] text-[var(--ink-tertiary)] shrink-0">
                  {c.room || ''}
                  {c.imported_count > 0 ? ` · 已录${c.imported_count}讲` : ''}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Direct Checkable Todo List */}
      <div className="relative z-10 flex-1 rounded-2xl apple-glass px-4 py-3 flex flex-col justify-between gap-2.5 min-h-0">
        <div className="space-y-2 overflow-y-auto thin-scroll pr-0.5">
          <div className="flex items-center justify-between text-[12px]">
            <span className="font-semibold text-[var(--ink-secondary)]">待办事项</span>
            {summary && summary.running_task_count > 0 && (
              <span className="inline-flex items-center gap-1 text-[var(--accent)]">
                <Sparkles className="w-3 h-3" />
                后台转写 {summary.running_task_count}
              </span>
            )}
          </div>

          {!summary || summary.todos.length === 0 ? (
            <div className="py-6 text-center text-[13px] text-[var(--ink-tertiary)]">
              暂无待办，下方输入回车即存
            </div>
          ) : (
            <div className="space-y-1.5">
              {summary.todos.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => toggleTodo(t.id)}
                  className="w-full text-left flex items-center gap-2.5 rounded-xl px-2 py-1.5 hover:bg-[var(--surface-subtle)] transition-colors cursor-pointer"
                >
                  <span
                    className={`w-4.5 h-4.5 rounded-full border flex items-center justify-center shrink-0 ${
                      t.done
                        ? 'bg-[var(--accent)] border-[var(--accent)] text-white'
                        : 'border-[var(--line-strong)]'
                    }`}
                  >
                    {t.done && <Check className="w-2.5 h-2.5 stroke-[3]" />}
                  </span>
                  <span
                    className={`text-[13px] truncate ${
                      t.done ? 'line-through text-[var(--ink-tertiary)]' : 'text-[var(--ink-primary)]'
                    }`}
                  >
                    {t.title}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Bottom Quick Add + 1-Tap Voice Flash */}
        <form onSubmit={addQuickTodo} className="flex items-center gap-1.5 pt-2 border-t border-[var(--border-hairline)]">
          <input
            type="text"
            value={newTodo}
            onChange={(e) => setNewTodo(e.target.value)}
            placeholder="添加待办，回车保存…"
            className="flex-1 rounded-xl bg-[var(--surface-subtle)] px-3 py-1.5 text-[13px] focus:outline-none"
          />
          <button
            type="submit"
            aria-label="添加待办"
            className="p-2 rounded-xl bg-[var(--surface-subtle)] hover:bg-[var(--surface-hover)] text-[var(--ink-primary)] cursor-pointer"
          >
            <Plus className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={toggleVoiceFlash}
            title={recording ? '点击结束并送入后台转写' : '录一段语音闪念'}
            className={`p-2 rounded-xl transition-colors cursor-pointer ${
              recording
                ? 'bg-[var(--danger)] text-white'
                : 'bg-[var(--accent)] text-white hover:opacity-90'
            }`}
          >
            {uploadingVoice ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : recording ? (
              <Square className="w-4 h-4 fill-current" />
            ) : (
              <Mic className="w-4 h-4" />
            )}
          </button>
        </form>
      </div>
    </div>
  );
};
