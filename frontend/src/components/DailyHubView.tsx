import React, { useEffect, useState } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  Check,
  ChevronDown,
  ChevronRight,
  Clock,
  Copy,
  Download,
  Eye,
  FileCode2,
  GitBranch,
  GraduationCap,
  Layers,
  Lock,
  Play,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Users,
} from 'lucide-react';
import { DailyReport, MindmapNode, SessionSummary } from '../types';
import { apiFetch, formatDurationClock } from '../api';
import { ModalShell } from './StudioModals';
import { InlineMathText, KatexBlock } from './StudyNotesPanel';
import { DayRibbon, RibbonRecording, hmToMin } from './DayRibbon';
import { daylightBackground } from '../identity';

interface DailyHubViewProps {
  report: DailyReport;
  daySessions: SessionSummary[];
  synthesizing: boolean;
  includeStudy?: boolean;
  availableStudyCount?: number;
  onToggleIncludeStudy?: (next: boolean) => void;
  onResynthesize: () => void;
  onOpenSession: (sessionId: string, seekMs?: number) => void;
  onPlayQuote: (sessionId: string, segmentId: number) => void;
  onToast: (msg: string) => void;
}

const MindmapBranch: React.FC<{ node: MindmapNode; depth?: number }> = ({ node, depth = 0 }) => {
  const [expanded, setExpanded] = useState(depth < 2);
  const hasChildren = Boolean(node.children && node.children.length > 0);

  if (!hasChildren) {
    return (
      <div className="flex items-start gap-2.5 py-1 pl-3 text-xs text-[var(--ink-secondary)]">
        <span className="mt-2 w-1.5 h-1.5 rounded-full bg-[var(--accent)]/55 shrink-0" />
        <span className="leading-relaxed">
          <InlineMathText text={node.label} />
        </span>
      </div>
    );
  }

  return (
    <div className={depth > 0 ? 'pl-4 border-l border-[var(--border-hairline)] my-1.5' : ''}>
      <button
        type="button"
        onClick={() => setExpanded((p) => !p)}
        className="inline-flex items-center gap-1.5 rounded-xl px-2.5 py-1 -ml-2 hover:bg-[var(--surface-subtle)] text-left transition-colors cursor-pointer"
      >
        {expanded ? (
          <ChevronDown className="w-3.5 h-3.5 text-[var(--ink-tertiary)] shrink-0" />
        ) : (
          <ChevronRight className="w-3.5 h-3.5 text-[var(--ink-tertiary)] shrink-0" />
        )}
        <span
          className={
            depth === 0
              ? 'text-xs font-semibold text-[var(--ink-primary)]'
              : 'text-xs font-medium text-[var(--ink-primary)]'
          }
        >
          <InlineMathText text={node.label} />
        </span>
      </button>
      <AnimatePresence initial={false}>
        {expanded && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 'auto', opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.16, ease: 'easeOut' }}
            className="overflow-hidden mt-0.5 space-y-0.5"
          >
            {node.children!.map((child, idx) => (
              <MindmapBranch key={idx} node={child} depth={depth + 1} />
            ))}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
};

export const DailyHubView: React.FC<DailyHubViewProps> = ({
  report,
  daySessions,
  synthesizing,
  includeStudy = false,
  availableStudyCount = 0,
  onToggleIncludeStudy,
  onResynthesize,
  onOpenSession,
  onPlayQuote,
  onToast,
}) => {
  const prefersReducedMotion = useReducedMotion();
  const [checkedTodos, setCheckedTodos] = useState<Record<string, boolean>>({});
  const [showPrivate, setShowPrivate] = useState(true);

  // HTML Export Customizer Modal state
  const [htmlModalOpen, setHtmlModalOpen] = useState(false);
  const [preset, setPreset] = useState<'personal' | 'external'>('external');
  const [customTitle, setCustomTitle] = useState('');
  const [selectedSessionIds, setSelectedSessionIds] = useState<Set<string>>(new Set());
  const [includeMindmap, setIncludeMindmap] = useState(true);
  const [includeTranscript, setIncludeTranscript] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [exportedHtml, setExportedHtml] = useState<{
    path: string;
    filename: string;
    html: string;
  } | null>(null);

  useEffect(() => {
    const saved = localStorage.getItem(`dt_day_todos_${report.record_date}`);
    if (saved) {
      try {
        setCheckedTodos(JSON.parse(saved));
      } catch {
        setCheckedTodos({});
      }
    } else {
      setCheckedTodos({});
    }
    setSelectedSessionIds(new Set(daySessions.map((s) => s.id)));
  }, [report.record_date, daySessions]);

  const toggleTodo = (id: string) => {
    setCheckedTodos((prev) => {
      const next = { ...prev, [id]: !prev[id] };
      localStorage.setItem(`dt_day_todos_${report.record_date}`, JSON.stringify(next));
      return next;
    });
  };

  const openHtmlBuilder = (defaultPreset: 'personal' | 'external' = 'external') => {
    setPreset(defaultPreset);
    setCustomTitle(
      defaultPreset === 'external'
        ? `${report.record_date} 事项进展与行动对齐汇报`
        : `${report.record_date} DayTrace 单日全景总看板`
    );
    setSelectedSessionIds(new Set(daySessions.map((s) => s.id)));
    setIncludeTranscript(defaultPreset === 'personal');
    setExportedHtml(null);
    setHtmlModalOpen(true);
  };

  const handleGenerateHtml = async (autoDownload = false) => {
    if (selectedSessionIds.size === 0) {
      onToast('请至少勾选一段要纳入汇报的录音时段');
      return;
    }
    setExporting(true);
    try {
      const res = await apiFetch<{ path: string; filename: string; preset: string; html: string }>(
        `/api/days/${encodeURIComponent(report.record_date)}/export-html`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            preset,
            custom_title: customTitle,
            included_session_ids: Array.from(selectedSessionIds),
            include_mindmap: includeMindmap,
            include_transcript: includeTranscript,
            include_study: includeStudy,
          }),
        }
      );
      setExportedHtml(res);
      if (autoDownload) {
        const blob = new Blob([res.html], { type: 'text/html;charset=utf-8' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = res.filename;
        a.click();
        URL.revokeObjectURL(url);
        onToast(`已导出单文件汇报看板：${res.filename}`);
      } else {
        onToast('已生成看板预览并写入本地 exports 目录');
      }
    } catch (err: any) {
      onToast(`生成 HTML 异常：${err.message}`);
    } finally {
      setExporting(false);
    }
  };

  const { metrics } = report;
  const totalTodos = report.commitments.mine.length + report.commitments.theirs.length;
  const courseRollup = report.course_rollup;
  const sectionMotion = prefersReducedMotion
    ? {}
    : {
        initial: { opacity: 0, y: 8 },
        animate: { opacity: 1, y: 0 },
        transition: { duration: 0.2, ease: [0.22, 1, 0.36, 1] as const },
      };

  return (
    <div className="relative min-h-full">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-x-0 top-0 h-[380px]"
        style={{ background: daylightBackground() }}
      />
    <div className="relative mx-auto max-w-[1120px] px-5 sm:px-8 pt-6 sm:pt-8 pb-28 space-y-10 cq-pane">
      {/* 1. 页头：日期 + 标题 + 一层毛玻璃指标与昼迹主舱 */}
      <motion.section {...sectionMotion} className="space-y-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0 flex-1">
            <div className="text-[13px] text-[var(--ink-tertiary)]">
              <span className="font-mono-tabular">{report.record_date}</span> · 单日全景复盘
            </div>
            <h1 className="mt-1.5 text-display text-[var(--ink-primary)] max-w-[24em]" style={{ textWrap: 'balance' }}>
              <InlineMathText text={report.headline} />
            </h1>
          </div>

          <div className="flex flex-wrap items-center gap-1.5 shrink-0 pt-1">
            {onToggleIncludeStudy && (
              <button
                type="button"
                role="switch"
                aria-checked={includeStudy}
                onClick={() => onToggleIncludeStudy(!includeStudy)}
                title="开启后将同日分段录制的课程讲义一并汇入单日复盘"
                className="btn-secondary !h-8 !text-[12px]"
              >
                <span
                  className={`relative inline-flex w-6 h-3.5 rounded-full transition-colors ${
                    includeStudy ? 'bg-[var(--accent)]' : 'bg-[var(--line-strong)]'
                  }`}
                >
                  <span
                    className={`absolute top-[2px] w-2.5 h-2.5 rounded-full bg-white transition-all ${
                      includeStudy ? 'left-[12px]' : 'left-[2px]'
                    }`}
                  />
                </span>
                <span>
                  {includeStudy
                    ? `含课程${courseRollup ? ` ${courseRollup.lecture_count} 讲` : ''}`
                    : availableStudyCount > 0
                    ? `合并课程 +${availableStudyCount} 讲`
                    : '合并课程'}
                </span>
              </button>
            )}
            <button
              type="button"
              disabled={synthesizing}
              onClick={onResynthesize}
              className="btn-secondary !h-8 !text-[12px]"
            >
              <RefreshCw className={`w-3.5 h-3.5 shrink-0 ${synthesizing ? 'animate-spin text-[var(--accent)]' : ''}`} />
              <span>AI 重新汇总</span>
            </button>
            <button type="button" onClick={() => openHtmlBuilder('external')} className="btn-primary !h-8 !text-[12px]">
              <FileCode2 className="w-3.5 h-3.5 shrink-0" />
              <span>导出 HTML</span>
            </button>
          </div>
        </div>

        {/* 一层毛玻璃复盘仪表舱：核心指标 + 声波昼迹线 */}
        <div className="dt-glass-card p-5 sm:p-6 space-y-5">
          <div className="grid grid-cols-3 lg:grid-cols-6 gap-y-4 border-b border-[var(--line)] pb-5">
            {[
              [formatDurationClock(metrics.speech_duration_ms), '有效人声'],
              [String(metrics.session_count), '段音轨'],
              [String(metrics.segment_count), '句原话'],
              [String(totalTodos), '项待办'],
              [String(metrics.voice_trigger_count), '处口令标记'],
              [`${Math.round((metrics.verified_ratio ?? 1) * 100)}%`, '声纹核准'],
            ].map(([v, lab], idx) => (
              <div
                key={lab}
                className={`${idx > 0 ? 'lg:border-l lg:border-[var(--line)] lg:pl-5' : ''}`}
              >
                <div className="text-[25px] leading-[30px] font-semibold tracking-[-0.02em] font-mono-tabular text-[var(--ink-primary)]">
                  {v}
                </div>
                <div className="mt-1 text-[12px] text-[var(--ink-tertiary)]">{lab}</div>
              </div>
            ))}
          </div>

          <DayRibbon
            recordings={report.timeline_chapters
              .map((ch) => {
                const st = hmToMin(ch.start_time);
                if (st === null) return null;
                const en = hmToMin(ch.end_time) ?? st + Math.round((ch.duration_ms || 0) / 60000);
                const matchedSess = daySessions.find((s) => s.id === ch.session_id);
                return {
                  id: ch.session_id,
                  title: ch.title,
                  subjectName: matchedSess?.subject_name || undefined,
                  startMin: st,
                  endMin: en,
                };
              })
              .filter(Boolean) as RibbonRecording[]}
            onOpenRecording={(id) => onOpenSession(id)}
          />
        </div>

        {report.executive_summary.length > 0 && (
          <div className="dt-glass-card p-5 sm:p-6">
            <h2 className="dt-section-title mb-3">单日核心结论</h2>
            <ul className="space-y-2 max-w-[780px]">
              {report.executive_summary.map((item, idx) => (
                <li
                  key={idx}
                  className="grid grid-cols-[18px_minmax(0,1fr)] text-[15px] leading-[26px] text-[var(--ink-primary)]"
                >
                  <span className="text-[var(--accent)] font-semibold">·</span>
                  <span>
                    <InlineMathText text={item} />
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </motion.section>

      {/* 2. 同日课程合辑（合并分段课程时显示） */}
      {includeStudy && courseRollup && courseRollup.subjects.length > 0 && (
        <motion.section {...sectionMotion} className="space-y-14">
          {courseRollup.subjects.map((sg) => (
            <div key={sg.subject_name} className="space-y-8">
              <div>
                <h2 className="dt-section-title flex items-baseline flex-wrap">
                  《{sg.subject_name}》课程合辑
                  <span className="dt-count">
                    {sg.lecture_count} 讲 · {formatDurationClock(sg.total_duration_ms)}
                  </span>
                </h2>
                <div className="mt-3 dt-group !px-2">
                  {sg.lectures.map((lec) => (
                    <button
                      key={lec.session_id}
                      type="button"
                      onClick={() => onOpenSession(lec.session_id)}
                      className="group relative w-full text-left px-3 py-3 rounded-xl hover:bg-[var(--bg-canvas)] transition-colors cursor-pointer grid grid-cols-[56px_minmax(0,1fr)_auto] gap-x-3 after:absolute after:left-3 after:right-3 after:bottom-0 after:h-px after:bg-[var(--line)] last:after:hidden"
                    >
                      <span className="text-[13px] leading-[22px] font-mono-tabular text-[var(--ink-primary)]">
                        {(lec.start_time || '').slice(0, 5) || '—'}
                      </span>
                      <span className="min-w-0">
                        <span className="block text-[14px] leading-[22px] font-medium text-[var(--ink-primary)]">
                          {lec.lecture_title || lec.title}
                        </span>
                        {lec.one_line_takeaway && (
                          <span className="block text-[13px] leading-[21px] text-[var(--ink-secondary)] line-clamp-2">
                            <InlineMathText text={lec.one_line_takeaway} />
                          </span>
                        )}
                      </span>
                      <span className="text-right text-[12px] leading-[22px] text-[var(--ink-tertiary)] whitespace-nowrap">
                        <span className="font-mono-tabular">{formatDurationClock(lec.duration_ms)}</span>
                        <span className="block group-hover:text-[var(--ink-primary)] transition-colors">打开讲义 ›</span>
                      </span>
                    </button>
                  ))}
                </div>
              </div>

              {(sg.exam_signals.length > 0 || sg.formulas.length > 0) && (
                <div className="grid grid-cols-1 lg:grid-cols-12 gap-x-12 gap-y-10">
                  {sg.exam_signals.length > 0 && (
                    <div className={sg.formulas.length > 0 ? 'lg:col-span-7' : 'lg:col-span-12'}>
                      <h3 className="text-[15px] leading-[22px] font-semibold text-[var(--ink-primary)] flex items-baseline">
                        必考与防坑
                        <span className="dt-count">{sg.exam_signals.length}</span>
                      </h3>
                      <div className="mt-3 dt-group">
                        {sg.exam_signals.slice(0, 5).map((sig, idx) => (
                          <div
                            key={idx}
                            className="dt-group-row grid grid-cols-[36px_minmax(0,1fr)_auto] gap-x-3 py-3.5"
                          >
                            <span
                              className={`text-[12px] leading-[22px] font-semibold ${
                                sig.importance === '必考' ? 'text-[var(--danger)]' : 'text-[var(--ink-secondary)]'
                              }`}
                            >
                              {sig.importance}
                            </span>
                            <div className="min-w-0 space-y-1">
                              <div className="text-[14px] leading-[22px] text-[var(--ink-primary)]">
                                <InlineMathText text={sig.point} />
                              </div>
                              {sig.pitfall && (
                                <div className="text-[13px] leading-[21px] text-[var(--ink-secondary)]">
                                  <span className="text-[var(--ink-tertiary)]">↳ </span>
                                  <span className="text-[var(--danger)]">防坑</span>
                                  <span className="text-[var(--ink-tertiary)]">：</span>
                                  <InlineMathText text={sig.pitfall} />
                                </div>
                              )}
                            </div>
                            {sig.time_label ? (
                              <button
                                type="button"
                                onClick={() => onOpenSession(sig.session_id, sig.start_ms)}
                                className="time-anchor h-fit mt-0.5"
                              >
                                {sig.time_label}
                              </button>
                            ) : (
                              <span />
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {sg.formulas.length > 0 && (
                    <div className={sg.exam_signals.length > 0 ? 'lg:col-span-5' : 'lg:col-span-12'}>
                      <h3 className="text-[15px] leading-[22px] font-semibold text-[var(--ink-primary)] flex items-baseline">
                        公式
                        <span className="dt-count">{sg.formulas.length}</span>
                      </h3>
                      <div className="mt-3 space-y-5">
                        {sg.formulas.slice(0, 4).map((fm, idx) => (
                          <div key={idx} className="space-y-1.5">
                            <div className="flex items-baseline justify-between gap-2">
                              <span className="text-[13px] font-medium text-[var(--ink-primary)] truncate">{fm.name}</span>
                              {fm.time_label && (
                                <button
                                  type="button"
                                  onClick={() => onOpenSession(fm.session_id, fm.start_ms)}
                                  className="time-anchor"
                                >
                                  {fm.time_label}
                                </button>
                              )}
                            </div>
                            {fm.latex && (
                              <div className="rounded-2xl bg-[var(--surface-group)] px-3 py-4 text-center overflow-x-auto">
                                <KatexBlock latex={fm.latex} displayMode />
                              </div>
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          ))}
        </motion.section>
      )}

      {/* 3. Speaker Talk-Time Breakdown & Scene Ratio Strip */}
      <motion.div {...sectionMotion} className="grid grid-cols-1 lg:grid-cols-12 gap-x-12 gap-y-12">
        <div className="lg:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <div className="inline-flex items-center gap-2 text-[15px] font-semibold text-[var(--ink-primary)]">
              <Users className="w-3.5 h-3.5 text-[var(--ink-tertiary)] shrink-0 hidden" />
              <span>发言时长占比</span>
            </div>
            <span className="text-[12px] text-[var(--ink-tertiary)]">
              共识别 {metrics.speaker_breakdown.length} 位对话主体
            </span>
          </div>

          <div className="flex h-1.5 w-full rounded-full overflow-hidden gap-px bg-[var(--surface-1)] mb-3">
            {metrics.speaker_breakdown.map((sp) => (
              <div
                key={sp.speaker_name}
                style={{ width: `${Math.max(sp.ratio * 100, 2.5)}%`, backgroundColor: sp.color }}
                title={`${sp.speaker_name}: ${Math.round(sp.ratio * 100)}%`}
              />
            ))}
          </div>

          <div className="flex flex-wrap gap-x-5 gap-y-1">
            {metrics.speaker_breakdown.map((sp) => (
              <span
                key={sp.speaker_name}
                className="inline-flex items-center gap-1.5 py-0.5 text-[13px] text-[var(--ink-primary)]"
              >
                <span className="w-2 h-2 rounded-full shrink-0" style={{ backgroundColor: sp.color }} />
                <span className="font-medium">{sp.speaker_name}</span>
                <span className="font-mono-tabular text-[11px] text-[var(--ink-tertiary)]">
                  {Math.round(sp.ratio * 100)}% · {sp.segment_count}句
                </span>
              </span>
            ))}
          </div>
        </div>

        <div className="lg:col-span-5">
          <div className="flex items-center justify-between mb-3">
            <div className="inline-flex items-center gap-2 text-[15px] font-semibold text-[var(--ink-primary)]">
              <Clock className="w-3.5 h-3.5 text-[var(--ink-tertiary)] shrink-0 hidden" />
              <span>场景时间分布</span>
            </div>
          </div>

          <div className="space-y-3">
            {metrics.scene_breakdown.map((sc) => (
              <div key={sc.label}>
                <div className="flex items-center justify-between gap-2 text-xs mb-1">
                  <span className="font-medium text-[var(--ink-primary)] truncate">{sc.label}</span>
                  <span className="font-mono-tabular text-[var(--ink-tertiary)] shrink-0">
                    {sc.session_count} 段 · {Math.round(sc.ratio * 100)}%
                  </span>
                </div>
                <div className="h-1 w-full rounded-full bg-[var(--surface-1)] overflow-hidden">
                  <div
                    className="h-full rounded-full bg-[var(--ink-secondary)]"
                    style={{ width: `${Math.max(sc.ratio * 100, 4)}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </div>
      </motion.div>

      {/* 4. Chronological Day Timeline Chapters */}
      <motion.section {...sectionMotion} className="space-y-3.5">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="dt-section-title flex items-baseline">
            时间轴
            <span className="dt-count">{report.timeline_chapters.length}</span>
          </h2>
          <span className="text-[12px] text-[var(--ink-tertiary)]">点原话可试听</span>
        </div>

        <div>
          {report.timeline_chapters.map((ch) => (
            <div
              key={ch.id}
              className="group py-6 border-b border-[var(--line)] last:border-0"
            >
              <div className="flex flex-col sm:flex-row sm:items-start gap-4">
                <div className="sm:w-36 shrink-0">
                  <div className="font-mono-tabular text-[13px] text-[var(--ink-primary)]">
                    {(ch.start_time || '').slice(0, 5)} – {(ch.end_time || '').slice(0, 5)}
                  </div>
                  <div className="mt-1 text-[12px] text-[var(--ink-secondary)]">
                    {ch.scene_label}
                  </div>
                  <div className="mt-0.5 text-[12px] text-[var(--ink-tertiary)] font-mono-tabular">
                    {ch.segment_count} 句 · {formatDurationClock(ch.duration_ms)}
                  </div>
                </div>

                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-start justify-between gap-3 mb-2">
                    <h3 className="text-[15px] font-semibold text-[var(--ink-primary)] leading-snug min-w-0 flex-1">
                      {ch.title}
                    </h3>
                    <button
                      type="button"
                      onClick={() => onOpenSession(ch.session_id)}
                      className="shrink-0 btn-ghost !h-7 -mr-2 !text-[12px]"
                    >
                      <span>分轨精读</span>
                      <ArrowRight className="w-3 h-3" />
                    </button>
                  </div>

                  <ul className="space-y-1 text-[14px] leading-[22px] text-[var(--ink-secondary)]">
                    {ch.summary_bullets.map((b, i) => (
                      <li key={i} className="flex items-start gap-2">
                        <span className="text-[var(--ink-4)] shrink-0">·</span>
                        <span>
                          <InlineMathText text={b} />
                        </span>
                      </li>
                    ))}
                  </ul>

                  {ch.key_quotes.length > 0 && (
                    <div className="mt-3 flex flex-col items-start gap-px">
                      {ch.key_quotes.map((q) => (
                        <button
                          key={q.segment_id}
                          type="button"
                          onClick={() => onPlayQuote(q.session_id, q.segment_id)}
                          className="max-w-full min-w-0 inline-flex items-center gap-2 rounded-md -mx-2 px-2 py-1 text-left text-[13px] text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] transition-colors cursor-pointer"
                        >
                          <Play className="w-2.5 h-2.5 fill-current shrink-0 text-[var(--ink-tertiary)]" />
                          <span className="font-mono-tabular text-[var(--ink-tertiary)] shrink-0">{q.wall_start}</span>
                          <span className="font-semibold text-[var(--ink-primary)] shrink-0">{q.speaker_name}：</span>
                          <span className="truncate max-w-[480px]">{q.text}</span>
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </div>
          ))}
        </div>
      </motion.section>

      {/* 5. Bidirectional Action & Commitment Matrix */}
      <motion.section {...sectionMotion} className="space-y-3.5">
        <h2 className="dt-section-title">待办与承诺</h2>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-x-12 gap-y-10">
          {/* Mine */}
          <div>
            <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
              <span className="text-[15px] font-semibold text-[var(--ink-primary)]">
                我方推进与课堂要求 ({report.commitments.mine.length})
              </span>
              <span className="text-[11px] text-[var(--ink-tertiary)]">可勾选追踪完成状态</span>
            </div>

            {report.commitments.mine.length === 0 ? (
              <p className="py-6 text-center text-xs text-[var(--ink-tertiary)]">当日暂无我方待办项</p>
            ) : (
              <div className="divide-y divide-[var(--border-hairline)]">
                {report.commitments.mine.map((item) => {
                  const done = Boolean(checkedTodos[item.id]);
                  return (
                    <div key={item.id} className="py-3 first:pt-1 last:pb-1 flex items-start gap-2.5">
                      <button
                        type="button"
                        onClick={() => toggleTodo(item.id)}
                        className={`mt-0.5 w-4 h-4 shrink-0 rounded-md border flex items-center justify-center transition-colors cursor-pointer ${
                          done
                            ? 'bg-[var(--accent)] border-[var(--accent)] text-white'
                            : 'border-[var(--border-strong)] hover:border-[var(--accent)]'
                        }`}
                      >
                        {done && <Check className="w-2.5 h-2.5 stroke-[3]" />}
                      </button>
                      <div className="min-w-0 flex-1">
                        <div
                          className={`text-[13px] font-medium leading-snug ${
                            done ? 'line-through text-[var(--ink-tertiary)]' : 'text-[var(--ink-primary)]'
                          }`}
                        >
                          <InlineMathText text={item.title} />
                          {item.wall_time && (
                            <span className="ml-2 font-mono-tabular text-[11px] font-normal text-[var(--ink-tertiary)]">
                              {item.wall_time}
                            </span>
                          )}
                        </div>
                        {item.detail && (
                          <p className="mt-1 text-xs text-[var(--ink-secondary)] leading-relaxed whitespace-pre-line">
                            <InlineMathText text={item.detail} />
                          </p>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Theirs */}
          <div>
            <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
              <span className="text-[15px] font-semibold text-[var(--ink-primary)]">
                他人承诺与外部配合 ({report.commitments.theirs.length})
              </span>
              <span className="text-[11px] text-[var(--ink-tertiary)]">按交涉对象归集</span>
            </div>

            {report.commitments.theirs.length === 0 ? (
              <p className="py-6 text-center text-xs text-[var(--ink-tertiary)]">当日暂无外部承诺记录</p>
            ) : (
              <div className="divide-y divide-[var(--border-hairline)]">
                {report.commitments.theirs.map((item) => {
                  const done = Boolean(checkedTodos[item.id]);
                  return (
                    <div key={item.id} className="py-3 first:pt-1 last:pb-1 flex items-start gap-2.5">
                      <button
                        type="button"
                        onClick={() => toggleTodo(item.id)}
                        className={`mt-0.5 w-4 h-4 shrink-0 rounded-md border flex items-center justify-center transition-colors cursor-pointer ${
                          done
                            ? 'bg-[var(--accent)] border-[var(--accent)] text-white'
                            : 'border-[var(--border-strong)] hover:border-[var(--accent)]'
                        }`}
                      >
                        {done && <Check className="w-2.5 h-2.5 stroke-[3]" />}
                      </button>
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-[12px] font-semibold text-[var(--ink-secondary)] shrink-0">
                            {item.owner}
                          </span>
                          <span
                            className={`text-[13px] font-medium ${
                              done ? 'line-through text-[var(--ink-tertiary)]' : 'text-[var(--ink-primary)]'
                            }`}
                          >
                            {item.title}
                          </span>
                        </div>
                        {item.detail && (
                          <p className="mt-1 text-xs text-[var(--ink-secondary)] leading-relaxed whitespace-pre-line">
                            {item.detail}
                          </p>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      </motion.section>

      {/* 6. Voice Highlights & Hierarchical Structure Tree */}
      <motion.section {...sectionMotion} className="grid grid-cols-1 lg:grid-cols-12 gap-x-12 gap-y-12">
        <div className="lg:col-span-6">
          <div className="flex items-center gap-2 mb-3">
            
            <h2 className="text-[15px] font-semibold text-[var(--ink-primary)]">
              语音口令重点与灵感记录 ({report.highlights_and_ideas.length})
            </h2>
          </div>

          {report.highlights_and_ideas.length === 0 ? (
            <p className="py-8 text-center text-xs text-[var(--ink-tertiary)]">
              当日未触发主动口令标记
            </p>
          ) : (
            <div>
              {report.highlights_and_ideas.map((hl) => (
                <div
                  key={hl.id}
                  className="py-3 border-b border-[var(--line)] last:border-0"
                >
                  <div className="flex items-center justify-between gap-2 mb-1">
                    <span className="text-[15px] font-semibold text-[var(--ink-primary)]">{hl.title}</span>
                    <span className="font-mono-tabular text-[11px] text-[var(--ink-tertiary)] shrink-0">
                      {hl.wall_time}
                    </span>
                  </div>
                  <p className="text-xs text-[var(--ink-secondary)] leading-relaxed whitespace-pre-line">
                    <InlineMathText text={hl.body} />
                  </p>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="lg:col-span-6">
          <div className="flex items-center gap-2 mb-3">
            <GitBranch className="w-3.5 h-3.5 text-[var(--ink-tertiary)] shrink-0 hidden" />
            <h2 className="text-[15px] font-semibold text-[var(--ink-primary)]">
              全天事项脉络树
            </h2>
          </div>
          <div className="pl-1">
            <MindmapBranch node={report.mindmap_tree} />
          </div>
        </div>
      </motion.section>

      {/* 7. Private Self-Audit & Speech Diagnostics (Auto-excluded in External Report) */}
      {(report.private_diagnostics.focus_audit.length > 0 || report.private_diagnostics.speech_summary) && (
        <motion.section
          {...sectionMotion}
          className="border-t border-[var(--line)] pt-6"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="inline-flex flex-wrap items-center gap-2 text-xs font-semibold text-[var(--ink-primary)]">
              <Lock className="w-3.5 h-3.5 text-[var(--ink-tertiary)] shrink-0" />
              <span>个人主线内审与表达复盘</span>
              <span className="text-[12px] font-normal text-[var(--ink-tertiary)]">
                仅自己可见，对外导出时自动剔除
              </span>
            </div>
            <button
              type="button"
              onClick={() => setShowPrivate((p) => !p)}
              className="text-xs text-[var(--ink-secondary)] hover:text-[var(--ink-primary)] cursor-pointer"
            >
              {showPrivate ? '收起' : '展开'}
            </button>
          </div>

          <AnimatePresence initial={false}>
            {showPrivate && (
              <motion.div
                initial={{ height: 0, opacity: 0 }}
                animate={{ height: 'auto', opacity: 1 }}
                exit={{ height: 0, opacity: 0 }}
                transition={{ duration: 0.16, ease: 'easeOut' }}
                className="overflow-hidden mt-3 space-y-2.5 text-xs text-[var(--ink-secondary)] leading-relaxed"
              >
                {report.private_diagnostics.focus_audit.map((a, idx) => (
                  <div
                    key={idx}
                    className="py-3 border-b border-[var(--line)] last:border-0"
                  >
                    {a}
                  </div>
                ))}
                {report.private_diagnostics.speech_summary && (
                  <div className="rounded-2xl bg-[var(--surface-elevated)] p-3.5 border border-[var(--border-hairline)] whitespace-pre-line">
                    {report.private_diagnostics.speech_summary}
                  </div>
                )}
              </motion.div>
            )}
          </AnimatePresence>
        </motion.section>
      )}

      {/* Dual-Mode Standalone Single-File HTML Report Builder Modal */}
      <ModalShell
        open={htmlModalOpen}
        onClose={() => setHtmlModalOpen(false)}
        wide
        title="导出零依赖单文件 HTML 汇报看板"
        subtitle="生成独立可交互的 .html 文件（自带排版、待办勾选、搜索与打印样式，发微信或双击直接打开）"
      >
        <div className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {[
              {
                id: 'external' as const,
                title: '对外干净汇报版',
                desc: '自动剔除个人主线挑刺、口水词诊断与私密工单，仅展示选定时段结论与权责待办',
                icon: ShieldCheck,
              },
              {
                id: 'personal' as const,
                title: '个人全量复盘版',
                desc: '完整保留全天时间流、原话摘录、个人主线内审与佩戴者语速/口头禅表达诊断',
                icon: Lock,
              },
            ].map((opt) => {
              const Icon = opt.icon;
              const active = preset === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => {
                    setPreset(opt.id);
                    setCustomTitle(
                      opt.id === 'external'
                        ? `${report.record_date} 事项进展与行动对齐汇报`
                        : `${report.record_date} DayTrace 单日全景总看板`
                    );
                    setIncludeTranscript(opt.id === 'personal');
                    setExportedHtml(null);
                  }}
                  className={`text-left rounded-2xl border p-4 transition-all cursor-pointer ${
                    active
                      ? 'border-[var(--accent)] bg-[var(--accent-soft)]'
                      : 'border-[var(--border-hairline)] bg-[var(--surface-subtle)] hover:bg-[var(--surface-hover)]'
                  }`}
                >
                  <div className="flex items-center gap-2 text-xs font-semibold text-[var(--ink-primary)]">
                    <Icon className="w-4 h-4 text-[var(--accent)] shrink-0" />
                    <span>{opt.title}</span>
                  </div>
                  <p className="mt-1.5 text-[12px] text-[var(--ink-secondary)] leading-relaxed">
                    {opt.desc}
                  </p>
                </button>
              );
            })}
          </div>

          <div>
            <label className="block text-xs font-medium text-[var(--ink-secondary)] mb-1">看板主标题</label>
            <input
              type="text"
              value={customTitle}
              onChange={(e) => setCustomTitle(e.target.value)}
              className="w-full rounded-xl border border-[var(--border-hairline)] bg-[var(--surface-subtle)] px-3 py-2 text-xs text-[var(--ink-primary)] focus:outline-none focus:border-[var(--accent)]"
            />
          </div>

          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label className="text-xs font-medium text-[var(--ink-secondary)]">
                勾选纳入本次汇报的录音时段 ({selectedSessionIds.size}/{daySessions.length})
              </label>
              <button
                type="button"
                onClick={() =>
                  setSelectedSessionIds(
                    selectedSessionIds.size === daySessions.length
                      ? new Set()
                      : new Set(daySessions.map((s) => s.id))
                  )
                }
                className="text-[11px] text-[var(--accent)] hover:underline cursor-pointer"
              >
                {selectedSessionIds.size === daySessions.length ? '取消全选' : '全选当日时段'}
              </button>
            </div>
            <div className="max-h-36 overflow-y-auto thin-scroll rounded-xl border border-[var(--border-hairline)] divide-y divide-[var(--border-hairline)]">
              {daySessions.map((s) => {
                const checked = selectedSessionIds.has(s.id);
                return (
                  <label
                    key={s.id}
                    className="flex items-center justify-between px-3 py-2 text-xs hover:bg-[var(--surface-subtle)] cursor-pointer gap-2"
                  >
                    <div className="flex items-center gap-2.5 min-w-0">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => {
                          setSelectedSessionIds((prev) => {
                            const nxt = new Set(prev);
                            if (nxt.has(s.id)) nxt.delete(s.id);
                            else nxt.add(s.id);
                            return nxt;
                          });
                        }}
                        className="rounded accent-[var(--accent)] shrink-0"
                      />
                      <span className="font-mono-tabular text-[11px] text-[var(--ink-tertiary)] shrink-0">
                        {(s.start_wall_time || '').slice(0, 5)}
                      </span>
                      <span className="truncate font-medium text-[var(--ink-primary)]">{s.title}</span>
                    </div>
                    <span className="text-[11px] font-mono-tabular text-[var(--ink-tertiary)] shrink-0">
                      {formatDurationClock(s.speech_duration_ms || s.duration_ms)}
                    </span>
                  </label>
                );
              })}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-5 pt-1">
            <label className="inline-flex items-center gap-2 text-xs text-[var(--ink-secondary)] cursor-pointer">
              <input
                type="checkbox"
                checked={includeMindmap}
                onChange={(e) => setIncludeMindmap(e.target.checked)}
                className="rounded accent-[var(--accent)]"
              />
              包含可折叠事项脉络树
            </label>
            <label className="inline-flex items-center gap-2 text-xs text-[var(--ink-secondary)] cursor-pointer">
              <input
                type="checkbox"
                checked={includeTranscript}
                onChange={(e) => setIncludeTranscript(e.target.checked)}
                className="rounded accent-[var(--accent)]"
              />
              附带分轨对话全文附录（默认折叠）
            </label>
          </div>

          {exportedHtml && (
            <div className="rounded-xl bg-[var(--accent-tint)] border border-[var(--line)] px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2">
              <div className="min-w-0">
                <div className="text-xs font-semibold text-[var(--accent-ink)]">
                  已落盘：{exportedHtml.filename}
                </div>
                <div className="text-[11px] font-mono-tabular text-[var(--ink-tertiary)] truncate">
                  {exportedHtml.path}
                </div>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <button
                  type="button"
                  onClick={() => {
                    const w = window.open('', '_blank');
                    if (w) {
                      w.document.open();
                      w.document.write(exportedHtml.html);
                      w.document.close();
                    }
                  }}
                  className="inline-flex items-center gap-1 rounded-lg bg-[var(--surface-elevated)] border border-[var(--border-hairline)] px-2.5 py-1 text-xs font-medium text-[var(--ink-primary)] cursor-pointer"
                >
                  <Eye className="w-3.5 h-3.5" />
                  新窗口预览
                </button>
                <button
                  type="button"
                  onClick={() => {
                    navigator.clipboard.writeText(exportedHtml.path);
                    onToast('已复制本地 HTML 路径');
                  }}
                  className="inline-flex items-center gap-1 rounded-lg bg-[var(--surface-elevated)] border border-[var(--border-hairline)] px-2.5 py-1 text-xs font-medium text-[var(--ink-primary)] cursor-pointer"
                >
                  <Copy className="w-3.5 h-3.5" />
                  复制路径
                </button>
              </div>
            </div>
          )}

          <div className="flex flex-wrap justify-end gap-2 pt-2 border-t border-[var(--border-hairline)]">
            <button
              type="button"
              disabled={exporting}
              onClick={() => handleGenerateHtml(false)}
              className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border-hairline)] bg-[var(--surface-subtle)] hover:bg-[var(--surface-hover)] px-4 py-2 text-xs font-medium text-[var(--ink-primary)] cursor-pointer"
            >
              <Eye className="w-3.5 h-3.5" />
              生成并预览
            </button>
            <button
              type="button"
              disabled={exporting}
              onClick={() => handleGenerateHtml(true)}
              className="inline-flex items-center gap-1.5 rounded-full bg-[var(--accent)] hover:opacity-90 text-white px-5 py-2 text-xs font-semibold cursor-pointer"
            >
              <Download className="w-3.5 h-3.5" />
              {exporting ? '正在生成…' : '下载 .html 单文件看板'}
            </button>
          </div>
        </div>
      </ModalShell>
    </div>
    </div>
  );
};
