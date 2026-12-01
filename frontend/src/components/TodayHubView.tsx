import React, { useEffect, useState } from 'react';
import { motion } from 'framer-motion';
import {
  Archive,
  Check,
  ChevronRight,
  Clock,
  Dumbbell,
  Edit3,
  FileText,
  Mic,
  Plus,
  SlidersHorizontal,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import { InboxItem, ScheduledClassItem, SessionSummary, TodayHubPayload, TodayWidgetItem, VocabBookItem } from '../types';
import { DayRibbon, RibbonClass, RibbonRecording, hmToMin } from './DayRibbon';
import { CuteWordSticker } from './CuteWordSticker';
import { daylightBackground, daylightHue, identityColor } from '../identity';
import { apiFetch, formatDurationClock } from '../api';
import { ModalShell } from './StudioModals';
import { Esp32DockWidgetCard, FocusTimerWidgetCard, VocabFlashWidgetCard } from './ModAndThemeHubView';

interface TodayHubViewProps {
  hub: TodayHubPayload | null;
  widgetsLayout?: TodayWidgetItem[];
  vocabItems?: VocabBookItem[];
  daySessions?: SessionSummary[];
  totalSessionCount?: number;
  demoMode?: boolean;
  onEnterDemoMode?: () => void;
  onOpenQuickImport?: () => void;
  onSelectDate: (dateStr: string) => void;
  onSaveFocus: (payload: { doing: string; next_step: string; deadlines: string; blocked: string }) => Promise<void>;
  onAppendDecision: (payload: { title: string; summary: string; reason: string; overturn_if: string }) => Promise<void>;
  onStepWorkoutCount: (weekKey: string, recordDate: string, delta: number) => Promise<void>;
  onAddTodo: (title: string) => Promise<void>;
  onEditTodo?: (item: InboxItem, title: string, note: string) => Promise<void>;
  onToggleTodoDone: (item: InboxItem) => Promise<void>;
  onDeleteTodo: (item: InboxItem) => Promise<void>;
  onArchiveDoneTodos: (writeFlow: boolean) => Promise<void>;
  onOpenClassImport: (cls: ScheduledClassItem, dateStr: string) => void;
  onOpenSubjectHub: (subjectName: string) => void;
  onOpenSession: (sessionId: string, seekMs?: number, wallTimeHint?: string) => void;
  onOpenVocabBook?: () => void;
  onOpenModStudio?: () => void;
  onOpenTodosHub?: () => void;
  onTriageVoiceCard?: (
    cardId: number,
    title: string,
    action: 'to_inbox' | 'dismiss',
    bucket?: string,
    noticeKey?: string
  ) => Promise<void>;
  onBatchDismissNotices?: (noticeKeys: string[]) => Promise<void>;
}

const InlineLiteMd: React.FC<{ text: string }> = ({ text }) => {
  if (!text) return <>—</>;
  const tokens = text.split(/(`[^`]+`|\*\*[^*]+\*\*)/g);
  return (
    <>
      {tokens.map((tok, idx) => {
        if (tok.startsWith('`') && tok.endsWith('`') && tok.length > 2) {
          return (
            <code
              key={idx}
              className="mx-0.5 rounded-md bg-[var(--surface-1)] px-1.5 py-0.5 font-mono-tabular text-[12px] text-[var(--ink-primary)]"
            >
              {tok.slice(1, -1)}
            </code>
          );
        }
        if (tok.startsWith('**') && tok.endsWith('**') && tok.length > 4) {
          return (
            <strong key={idx} className="font-semibold text-[var(--ink-primary)]">
              {tok.slice(2, -2)}
            </strong>
          );
        }
        return <React.Fragment key={idx}>{tok}</React.Fragment>;
      })}
    </>
  );
};

export const TodayHubView: React.FC<TodayHubViewProps> = ({
  hub,
  widgetsLayout,
  vocabItems = [],
  daySessions = [],
  totalSessionCount = 1,
  demoMode = false,
  onEnterDemoMode,
  onOpenQuickImport,
  onSelectDate,
  onSaveFocus,
  onAppendDecision,
  onStepWorkoutCount,
  onAddTodo,
  onEditTodo,
  onToggleTodoDone,
  onDeleteTodo,
  onArchiveDoneTodos,
  onOpenClassImport,
  onOpenSubjectHub,
  onOpenSession,
  onOpenVocabBook,
  onOpenModStudio,
  onOpenTodosHub,
  onTriageVoiceCard,
  onBatchDismissNotices,
}) => {
  const [newTodoTitle, setNewTodoTitle] = useState('');
  const [showCompleted, setShowCompleted] = useState(false);
  const [showAllVoiceCards, setShowAllVoiceCards] = useState(false);
  const [editingTodoId, setEditingTodoId] = useState<number | null>(null);
  const [editTodoTitle, setEditTodoTitle] = useState('');
  const [editTodoNote, setEditTodoNote] = useState('');

  // Focus edit modal/drawer
  const [editingFocus, setEditingFocus] = useState(false);
  const [doingDraft, setDoingDraft] = useState('');
  const [nextDraft, setNextDraft] = useState('');
  const [ddlDraft, setDdlDraft] = useState('');
  const [blockedDraft, setBlockedDraft] = useState('');
  const [savingFocus, setSavingFocus] = useState(false);

  // Decisions & Docs sheet
  const [decisionsModalOpen, setDecisionsModalOpen] = useState(false);
  const [decTitle, setDecTitle] = useState('');
  const [decSummary, setDecSummary] = useState('');
  const [decReason, setDecReason] = useState('');
  const [decOverturn, setDecOverturn] = useState('');
  const [savingDec, setSavingDec] = useState(false);

  const [previewDoc, setPreviewDoc] = useState<{ open: boolean; name: string; path: string; content: string }>({
    open: false,
    name: '',
    path: '',
    content: '',
  });
  const [onboardingHidden, setOnboardingHidden] = useState<boolean>(() => {
    try {
      return localStorage.getItem('dt_hide_first_run_guide') === '1';
    } catch {
      return false;
    }
  });

  useEffect(() => {
    if (hub?.focus_card?.focus) {
      setDoingDraft(hub.focus_card.focus.doing || '');
      setNextDraft(hub.focus_card.focus.next_step || '');
      setDdlDraft(hub.focus_card.focus.deadlines || '');
      setBlockedDraft(hub.focus_card.focus.blocked || '');
    }
  }, [hub?.focus_card?.focus]);

  if (!hub) {
    return (
      <div className="mx-auto max-w-[1120px] px-5 sm:px-8 pt-8 space-y-5 animate-pulse">
        <div className="h-10 w-60 rounded-xl bg-[var(--surface-1)]" />
        <div className="h-28 rounded-2xl bg-[var(--surface-1)]" />
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          <div className="lg:col-span-7 h-72 rounded-2xl bg-[var(--surface-1)]" />
          <div className="lg:col-span-5 h-72 rounded-2xl bg-[var(--surface-1)]" />
        </div>
      </div>
    );
  }

  const selDay = hub.selected_day;
  const focus = hub.focus_card.focus;
  const wk = hub.workout_summary;
  const allTodos = hub.inbox_items || [];
  const pendingTodos = allTodos.filter((i) => i.status !== 'done');
  const completedTodos = allTodos.filter((i) => i.status === 'done');

  const openMdPreview = async (key: string) => {
    try {
      const res = await apiFetch<{ name: string; path: string; content: string }>(
        `/api/personal/preview-md?key=${encodeURIComponent(key)}`
      );
      setPreviewDoc({ open: true, name: res.name, path: res.path, content: res.content });
    } catch {
      // ignore missing optional doc
    }
  };

  const defaultLayout: TodayWidgetItem[] = [
    { id: 'todo', title: '待办事项与录音待确认抽屉', column: 'left', enabled: true, builtin: true },
    { id: 'schedule', title: '今日排课与日程', column: 'right', enabled: true, builtin: true },
    { id: 'focus', title: '阶段主线概览', column: 'right', enabled: true, builtin: true },
  ];
  const effLayout = widgetsLayout && widgetsLayout.length > 0 ? widgetsLayout : defaultLayout;
  const leftWidgets = effLayout.filter((w) => w.enabled && w.column === 'left');
  const rightWidgets = effLayout.filter((w) => w.enabled && w.column === 'right');

  const renderWidgetById = (wid: string) => {
    if (wid === 'todo') {
      return (
        <section key="todo" className="dt-glass-card p-5 sm:p-6 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <h2 className="dt-section-title flex items-center">
              待办事项
              <span className="dt-count">{pendingTodos.length}</span>
            </h2>

            <div className="flex items-center gap-1 -mr-2">
              {completedTodos.length > 0 && (
                <>
                  <button
                    type="button"
                    onClick={() => setShowCompleted((p) => !p)}
                    className="btn-ghost !h-7 !text-[12px] !text-[var(--ink-tertiary)] hover:!text-[var(--ink-primary)]"
                  >
                    {showCompleted ? '隐藏已完成' : `已完成 (${completedTodos.length})`}
                  </button>
                  <button
                    type="button"
                    onClick={() => onArchiveDoneTodos(true)}
                    className="btn-ghost !h-7 !text-[12px] !text-[var(--ink-tertiary)] hover:!text-[var(--ink-primary)]"
                  >
                    <Archive className="w-3.5 h-3.5" />
                    <span>归档</span>
                  </button>
                </>
              )}
              {onOpenTodosHub && (
                <button
                  type="button"
                  onClick={onOpenTodosHub}
                  className="btn-ghost !h-7 !text-[12px] !text-[var(--accent-ink)]"
                >
                  <span>
                    全部与归档
                    {(hub.archived_inbox_items?.length || 0) > 0 ? ` (${hub.archived_inbox_items?.length})` : ''}
                  </span>
                  <ChevronRight className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
          </div>

          <form
            onSubmit={async (e) => {
              e.preventDefault();
              if (!newTodoTitle.trim()) return;
              await onAddTodo(newTodoTitle.trim());
              setNewTodoTitle('');
            }}
            className="flex items-center gap-2.5 h-9 rounded-xl px-3 bg-[var(--surface-1)] hover:bg-[var(--surface-hover)] focus-within:bg-[var(--surface-raised)] focus-within:shadow-[inset_0_0_0_1.5px_var(--accent)] transition-all"
          >
            <Plus className="w-4 h-4 text-[var(--ink-tertiary)] shrink-0" />
            <input
              type="text"
              value={newTodoTitle}
              onChange={(e) => setNewTodoTitle(e.target.value)}
              placeholder="输入待办，回车直存…"
              className="flex-1 bg-transparent text-[14px] text-[var(--ink-primary)] placeholder:text-[var(--ink-4)] focus:outline-none"
            />
            {newTodoTitle.trim() && (
              <button type="submit" className="btn-primary !h-6 !px-2.5 !text-[12px]">
                添加
              </button>
            )}
          </form>

          <div className="divide-y divide-[var(--line)]">
            {pendingTodos.length === 0 && (!showCompleted || completedTodos.length === 0) ? (
              <div className="py-8 text-center text-[13px] text-[var(--ink-tertiary)]">
                今日待办已清空，轻装推进核心任务
              </div>
            ) : (
              pendingTodos.map((item) => {
                const isEditing = editingTodoId === item.id;
                return (
                  <div key={item.id} className="group py-2.5 first:pt-1 last:pb-0.5 flex items-start justify-between gap-3">
                    <div className="flex items-start gap-3 min-w-0 flex-1">
                      <button
                        type="button"
                        onClick={() => onToggleTodoDone(item)}
                        aria-label="标记完成"
                        className="mt-[3px] w-[17px] h-[17px] rounded-full border-[1.5px] border-[var(--line-strong)] hover:border-[var(--accent)] hover:bg-[var(--accent-tint)] flex items-center justify-center shrink-0 transition-colors cursor-pointer"
                      />
                      {isEditing ? (
                        <form
                          onSubmit={async (e) => {
                            e.preventDefault();
                            if (!editTodoTitle.trim()) return;
                            if (onEditTodo) await onEditTodo(item, editTodoTitle.trim(), editTodoNote.trim());
                            setEditingTodoId(null);
                          }}
                          onKeyDown={(e) => {
                            if (e.key === 'Escape') {
                              e.stopPropagation();
                              setEditingTodoId(null);
                            }
                          }}
                          className="min-w-0 flex-1 space-y-1.5"
                        >
                          <input
                            type="text"
                            autoFocus
                            value={editTodoTitle}
                            onChange={(e) => setEditTodoTitle(e.target.value)}
                            className="w-full rounded-xl bg-[var(--surface-raised)] border border-[var(--accent)] px-2.5 py-1 text-[14px] text-[var(--ink-primary)] focus:outline-none"
                          />
                          <div className="flex items-center gap-2">
                            <input
                              type="text"
                              value={editTodoNote}
                              onChange={(e) => setEditTodoNote(e.target.value)}
                              placeholder="补充备注（可选）…"
                              className="flex-1 rounded-lg bg-[var(--surface-1)] px-2.5 py-1 text-[12px] text-[var(--ink-secondary)] focus:outline-none"
                            />
                            <button type="submit" className="btn-primary !h-7 !px-2.5 !text-[12px]">
                              保存
                            </button>
                            <button
                              type="button"
                              onClick={() => setEditingTodoId(null)}
                              className="btn-ghost !h-7 !px-2 !text-[12px]"
                            >
                              取消
                            </button>
                          </div>
                        </form>
                      ) : (
                        <div className="min-w-0 flex-1 space-y-1">
                          <div
                            onClick={() => {
                              if (!onEditTodo) return;
                              setEditingTodoId(item.id);
                              setEditTodoTitle(item.title);
                              setEditTodoNote(item.note || '');
                            }}
                            title={onEditTodo ? '点击修改内容或备注' : undefined}
                            className={onEditTodo ? 'cursor-text' : ''}
                          >
                            <div className="text-[14px] leading-[22px] font-medium text-[var(--ink-primary)]">{item.title}</div>
                            {item.note && (
                              <div className="mt-0.5 text-[12px] text-[var(--ink-tertiary)] line-clamp-1">
                                {item.note}
                              </div>
                            )}
                          </div>

                          {(item.source_session_id || item.source_quote) && (
                            <details className="group text-[12px]">
                              <summary className="list-none inline-flex flex-wrap items-center gap-2 text-[var(--ink-tertiary)] hover:text-[var(--ink-primary)] cursor-pointer">
                                <span className="inline-flex items-center gap-1 text-[var(--accent-ink)] font-medium">
                                  <ChevronRight className="w-3 h-3 transition-transform group-open:rotate-90" />
                                  <span>{item.source_subject || '录音原话出处'}</span>
                                </span>
                                {item.source_time_label && (
                                  <span className="font-mono-tabular">{item.source_time_label}</span>
                                )}
                                {item.source_session_id && (
                                  <button
                                    type="button"
                                    onClick={(ev) => {
                                      ev.preventDefault();
                                      ev.stopPropagation();
                                      onOpenSession(item.source_session_id, item.source_start_ms, item.source_time_label);
                                    }}
                                    className="text-[var(--ink-secondary)] hover:text-[var(--accent-ink)] underline cursor-pointer"
                                  >
                                    跳转原录音
                                  </button>
                                )}
                              </summary>
                              {item.source_quote && (
                                <blockquote className="mt-1.5 rounded-lg bg-[var(--surface-1)] border-l-2 border-[var(--accent)] px-2.5 py-1.5 text-[12px] leading-[19px] text-[var(--ink-secondary)]">
                                  {item.source_quote}
                                </blockquote>
                              )}
                            </details>
                          )}
                        </div>
                      )}
                    </div>
                    {!isEditing && (
                      <div className="hover-reveal flex items-center gap-0.5 shrink-0">
                        {onEditTodo && (
                          <button
                            type="button"
                            onClick={() => {
                              setEditingTodoId(item.id);
                              setEditTodoTitle(item.title);
                              setEditTodoNote(item.note || '');
                            }}
                            aria-label="编辑待办"
                            className="p-1.5 rounded-lg text-[var(--ink-tertiary)] hover:text-[var(--ink-primary)] cursor-pointer"
                          >
                            <Edit3 className="w-3.5 h-3.5" />
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => onDeleteTodo(item)}
                          aria-label="删除待办"
                          className="p-1.5 rounded-lg text-[var(--ink-tertiary)] hover:text-[var(--danger)] cursor-pointer"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    )}
                  </div>
                );
              })
            )}

            {showCompleted &&
              completedTodos.map((item) => (
                <div key={item.id} className="group py-2.5 flex items-center justify-between gap-3 opacity-60">
                  <div className="flex items-center gap-3 min-w-0 flex-1">
                    <button
                      type="button"
                      onClick={() => onToggleTodoDone(item)}
                      aria-label="取消完成"
                      className="w-[17px] h-[17px] rounded-full bg-[var(--accent)] text-white flex items-center justify-center shrink-0 cursor-pointer"
                    >
                      <Check className="w-3 h-3 stroke-[3]" />
                    </button>
                    <span className="text-[14px] line-through text-[var(--ink-secondary)] truncate">
                      {item.title}
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => onDeleteTodo(item)}
                    aria-label="删除待办"
                    className="p-1 rounded-lg text-[var(--ink-tertiary)] hover:text-[var(--danger)] cursor-pointer shrink-0"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))}
          </div>

          {/* 录音与课堂重点待确认抽屉 */}
          {hub.voice_captured_cards.length > 0 && (
            <details className="group pt-2 border-t border-[var(--line)]">
              <summary className="list-none -mx-2 px-2 h-8 rounded-lg flex items-center justify-between cursor-pointer text-[13px] font-medium text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink-primary)]">
                <span className="inline-flex items-center gap-2">
                  <span className="w-1.5 h-1.5 rounded-full bg-[var(--accent)]" />
                  <span>录音识别到的待确认事项 ({hub.voice_captured_cards.length})</span>
                </span>
                <ChevronRight className="w-4 h-4 transition-transform group-open:rotate-90 text-[var(--ink-tertiary)]" />
              </summary>
              <div className="mt-2 space-y-1 divide-y divide-[var(--line)]">
                {onBatchDismissNotices && hub.voice_captured_cards.some((c) => Boolean(c.notice_key)) && (
                  <div className="flex items-center justify-between pb-2 text-[12px] text-[var(--ink-tertiary)]">
                    <span>点击条目跳回课堂原声核对</span>
                    <button
                      type="button"
                      onClick={() =>
                        onBatchDismissNotices(
                          hub.voice_captured_cards.map((c) => c.notice_key || '').filter(Boolean)
                        )
                      }
                      className="text-[var(--ink-secondary)] hover:text-[var(--ink-primary)] font-medium cursor-pointer"
                    >
                      忽略全部通知
                    </button>
                  </div>
                )}

                {(showAllVoiceCards ? hub.voice_captured_cards : hub.voice_captured_cards.slice(0, 8)).map((vc) => {
                  const isClassNotice =
                    vc.source_kind === 'classroom' ||
                    vc.source_kind === 'classroom_notice' ||
                    vc.category === 'class_notice' ||
                    vc.category === 'classroom_notice' ||
                    Boolean(vc.notice_key);
                  const cleanNoticeTitle =
                    isClassNotice && vc.subject_name && vc.title.startsWith(`[${vc.subject_name}] `)
                      ? vc.title.slice(vc.subject_name.length + 3)
                      : vc.title;
                  return (
                    <div
                      key={vc.notice_key || vc.id}
                      className="py-2.5 flex items-start sm:items-center justify-between gap-3"
                    >
                      <button
                        type="button"
                        onClick={() => onOpenSession(vc.session_id, vc.start_ms, vc.wall_time)}
                        className="min-w-0 flex-1 text-left cursor-pointer"
                      >
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span
                            className={`inline-flex items-center rounded-md px-1.5 py-0.5 text-[11px] font-medium shrink-0 ${
                              isClassNotice
                                ? 'bg-[var(--accent-tint)] text-[var(--accent-ink)]'
                                : 'bg-[var(--surface-1)] text-[var(--ink-secondary)]'
                            }`}
                          >
                            {isClassNotice ? `${vc.subject_name || '课堂'}重点` : '语音口令'}
                          </span>
                          <span className="text-[13px] font-medium text-[var(--ink-primary)] line-clamp-2 sm:line-clamp-1">
                            {cleanNoticeTitle}
                          </span>
                        </div>
                        <div className="mt-1 flex flex-wrap items-center gap-2 text-[12px] text-[var(--ink-tertiary)] font-mono-tabular">
                          <span>
                            {vc.record_date} {vc.wall_time}
                          </span>
                          {vc.deadline && (
                            <span className="text-[var(--warn)] font-sans">· {vc.deadline}</span>
                          )}
                        </div>
                      </button>
                      {onTriageVoiceCard && (
                        <div className="flex items-center gap-1 shrink-0">
                          <button
                            type="button"
                            onClick={() =>
                              onTriageVoiceCard(vc.id, cleanNoticeTitle, 'to_inbox', 'personal_todo', vc.notice_key)
                            }
                            className="btn-secondary !h-7 !px-2.5 !text-[12px]"
                          >
                            加入待办
                          </button>
                          <button
                            type="button"
                            onClick={() =>
                              onTriageVoiceCard(vc.id, cleanNoticeTitle, 'dismiss', 'personal_todo', vc.notice_key)
                            }
                            title="忽略该条（5 秒内可撤销）"
                            aria-label="忽略该条"
                            className="btn-ghost !h-7 !px-2 !text-[12px] !text-[var(--ink-tertiary)]"
                          >
                            <X className="w-3 h-3" />
                          </button>
                        </div>
                      )}
                    </div>
                  );
                })}

                {hub.voice_captured_cards.length > 8 && (
                  <button
                    type="button"
                    onClick={() => setShowAllVoiceCards((p) => !p)}
                    className="w-full pt-2 text-[12px] font-medium text-[var(--accent-ink)] hover:underline cursor-pointer"
                  >
                    {showAllVoiceCards
                      ? '收起列表'
                      : `展开其余 ${hub.voice_captured_cards.length - 8} 条待确认事项`}
                  </button>
                )}
              </div>
            </details>
          )}
        </section>
      );
    }

    if (wid === 'schedule') {
      return (
        <section key="schedule" className="dt-glass-card p-5 sm:p-6 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="dt-section-title flex items-center">
              {selDay.record_date === hub.today_iso ? '今日课程' : `${selDay.mmdd} 课程`}
              {selDay.classes.length > 0 && <span className="dt-count">{selDay.classes.length}</span>}
            </h2>
          </div>

          {selDay.classes.length === 0 ? (
            <div className="py-6 text-center text-[13px] text-[var(--ink-tertiary)]">今日无排课，可安排整块实验或复盘</div>
          ) : (
            <div className="divide-y divide-[var(--line)]">
              {selDay.classes.map((cls, idx) => {
                const isCore = cls.is_core_course !== false;
                const importedCnt = cls.imported_count || 0;
                const subjColor = isCore ? identityColor(cls.subject_name) : 'var(--ink-4)';
                return (
                  <div
                    key={idx}
                    className="group py-3 first:pt-1 last:pb-0.5 flex items-center justify-between gap-3"
                  >
                    <div className="flex items-stretch gap-3 min-w-0 flex-1">
                      <span
                        aria-hidden="true"
                        style={{ backgroundColor: subjColor, opacity: isCore ? 0.9 : 0.35 }}
                        className="w-[3px] rounded-full my-0.5 shrink-0"
                      />
                      <div className="min-w-0 flex-1">
                        <div className="flex items-baseline gap-2.5 min-w-0">
                          <span
                            className={`font-mono-tabular text-[13px] whitespace-nowrap shrink-0 ${
                              isCore ? 'font-medium text-[var(--ink-secondary)]' : 'text-[var(--ink-tertiary)]'
                            }`}
                          >
                            {cls.start_hm}
                          </span>
                          <span
                            className={`text-[14px] truncate ${
                              isCore
                                ? 'font-semibold text-[var(--ink-primary)]'
                                : 'font-normal text-[var(--ink-tertiary)]'
                            }`}
                          >
                            {cls.subject_name}
                          </span>
                        </div>
                        <div className="mt-0.5 text-[12px] text-[var(--ink-tertiary)] truncate">
                          {cls.start_hm}–{cls.end_hm}
                          {cls.room ? ` · ${cls.room}` : ''}
                          {cls.teacher ? ` · ${cls.teacher}` : ''}
                        </div>
                      </div>
                    </div>

                    {isCore ? (
                      <div className="flex items-center gap-1 shrink-0">
                        {importedCnt > 0 && (
                          <button
                            type="button"
                            onClick={() => onOpenSubjectHub(cls.subject_name)}
                            className="h-7 px-2 rounded-lg font-mono-tabular text-[12px] font-medium bg-[var(--surface-1)] text-[var(--ink-secondary)] hover:text-[var(--accent-ink)] hover:bg-[var(--accent-tint)] cursor-pointer"
                          >
                            {importedCnt} 讲
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => onOpenClassImport(cls, selDay.record_date)}
                          title={`导入《${cls.subject_name}》录音`}
                          aria-label={`导入${cls.subject_name}录音`}
                          className="h-7 px-2 rounded-lg inline-flex items-center gap-1 text-[12px] font-medium text-[var(--ink-secondary)] hover:text-[var(--accent-ink)] hover:bg-[var(--accent-tint)] cursor-pointer transition-colors"
                        >
                          <Mic className="w-3.5 h-3.5" strokeWidth={1.75} />
                          <span className="hidden sm:inline">导录音</span>
                        </button>
                      </div>
                    ) : (
                      <span className="rounded-md bg-[var(--surface-1)] px-2 py-0.5 text-[11px] text-[var(--ink-4)] shrink-0">
                        免录通识
                      </span>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </section>
      );
    }

    if (wid === 'focus') {
      return (
        <section key="focus" className="dt-glass-card p-5 sm:p-6 space-y-3.5">
          <div className="flex items-center justify-between">
            <h2 className="dt-section-title">阶段主线</h2>
            <div className="flex items-center gap-0.5 -mr-2">
              <button
                type="button"
                onClick={() => setDecisionsModalOpen(true)}
                className="btn-ghost !h-7 !text-[12px] !text-[var(--ink-tertiary)] hover:!text-[var(--ink-primary)]"
              >
                决定与档案
              </button>
              <button
                type="button"
                onClick={() => setEditingFocus((p) => !p)}
                aria-label="编辑阶段主线"
                className="btn-icon !w-7 !h-7"
              >
                <Edit3 className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          {editingFocus ? (
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                setSavingFocus(true);
                try {
                  await onSaveFocus({
                    doing: doingDraft,
                    next_step: nextDraft,
                    deadlines: ddlDraft,
                    blocked: blockedDraft,
                  });
                  setEditingFocus(false);
                } finally {
                  setSavingFocus(false);
                }
              }}
              className="relative z-10 space-y-2.5 text-[13px]"
            >
              {[
                { label: '当前主线', val: doingDraft, set: setDoingDraft },
                { label: '关键节点', val: ddlDraft, set: setDdlDraft },
                { label: '下一步', val: nextDraft, set: setNextDraft },
                { label: '待解卡点', val: blockedDraft, set: setBlockedDraft },
              ].map((f) => (
                <div key={f.label}>
                  <label className="block text-[12px] text-[var(--ink-secondary)] mb-1">{f.label}</label>
                  <input
                    type="text"
                    value={f.val}
                    onChange={(e) => f.set(e.target.value)}
                    className="w-full rounded-xl bg-[var(--surface-1)] border border-[var(--line)] px-3 py-1.5 text-[13px] focus:outline-none focus:border-[var(--accent)]"
                  />
                </div>
              ))}
              <div className="flex justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => setEditingFocus(false)}
                  className="btn-ghost !h-7 !text-[12px]"
                >
                  取消
                </button>
                <button type="submit" disabled={savingFocus} className="btn-primary !h-7 !px-3.5 !text-[12px]">
                  {savingFocus ? '保存中…' : '保存'}
                </button>
              </div>
            </form>
          ) : (
            <div className="relative z-10 space-y-3 divide-y divide-[var(--line)]">
              <div className="pb-3">
                <p className="text-[14px] leading-[23px] font-medium text-[var(--ink-primary)]">
                  <InlineLiteMd text={focus.doing} />
                </p>
              </div>

              <div className="pt-1 space-y-3">
                {focus.deadlines && (
                  <div className="grid grid-cols-[68px_minmax(0,1fr)] gap-2.5 items-start">
                    <CuteWordSticker text="节点" tone="amber" />
                    <p className="text-[13px] leading-[22px] text-[var(--ink-secondary)] pt-0.5">
                      <InlineLiteMd text={focus.deadlines} />
                    </p>
                  </div>
                )}

                {focus.next_step && (
                  <div className="grid grid-cols-[68px_minmax(0,1fr)] gap-2.5 items-start">
                    <CuteWordSticker text="推进" tone="accent" />
                    <p className="text-[13px] leading-[22px] text-[var(--ink-secondary)] pt-0.5">
                      <InlineLiteMd text={focus.next_step} />
                    </p>
                  </div>
                )}

                {focus.blocked && (
                  <div className="grid grid-cols-[68px_minmax(0,1fr)] gap-2.5 items-start">
                    <CuteWordSticker text="卡点" tone="danger" />
                    <p className="text-[13px] leading-[22px] text-[var(--ink-secondary)] pt-0.5">
                      <InlineLiteMd text={focus.blocked} />
                    </p>
                  </div>
                )}
              </div>
            </div>
          )}
        </section>
      );
    }

    if (wid === 'vocab_flash') {
      return (
        <VocabFlashWidgetCard
          key="vocab_flash"
          items={vocabItems}
          onOpenVocabBook={onOpenVocabBook || (() => {})}
        />
      );
    }
    if (wid === 'focus_timer') {
      return <FocusTimerWidgetCard key="focus_timer" />;
    }
    if (wid === 'esp32_dock') {
      return <Esp32DockWidgetCard key="esp32_dock" />;
    }
    return null;
  };

  const isTodaySel = selDay.record_date === hub.today_iso;
  const [, selMonth, selDate] = selDay.record_date.split('-').map((x) => Number(x));
  const selDayWorkoutDone = Boolean(
    selDay.workout_done ?? wk.selected_day_done ?? (wk.done_dates || []).includes(selDay.record_date)
  );
  const selCoreClasses = selDay.classes.filter((c) => c.is_core_course !== false);
  const selCoreCnt = selCoreClasses.length;
  const nowD = new Date();
  const nowMin = isTodaySel ? nowD.getHours() * 60 + nowD.getMinutes() : null;
  const skyInfo = daylightHue(nowD);

  // 计算下一节或正在进行的专业课状态提示
  const activeOrNextClass =
    nowMin !== null
      ? selCoreClasses.find((c) => c.end_min >= nowMin)
      : selCoreClasses[0];

  const totalDaySpeechMs = (daySessions || []).reduce(
    (acc, s) => acc + (s.speech_duration_ms || s.duration_ms || 0),
    0
  );

  const ribbonRecordings: RibbonRecording[] = (daySessions || [])
    .map((s) => {
      const st = hmToMin(s.start_wall_time);
      if (st === null) return null;
      const en = hmToMin(s.end_wall_time) ?? st + Math.round((s.duration_ms || 0) / 60000);
      return { id: s.id, title: s.title, subjectName: s.subject_name || undefined, startMin: st, endMin: en };
    })
    .filter(Boolean) as RibbonRecording[];

  const ribbonClasses: RibbonClass[] = selDay.classes.map((c) => ({
    label: `${c.start_hm}–${c.end_hm} ${c.subject_name}`,
    shortName: c.subject_name,
    subjectName: c.subject_name,
    startMin: c.start_min,
    endMin: c.end_min,
    muted: c.is_core_course === false,
  }));

  return (
    <div className="relative min-h-full">
      {/* 昼：多源天光散射场（为下方毛玻璃模块提供通透折射光感） */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-x-0 top-0 h-[440px]"
        style={{ background: daylightBackground(skyInfo) }}
      />

      <div className="relative mx-auto max-w-[1120px] px-5 sm:px-8 pt-6 sm:pt-8 pb-24 md:pb-16 space-y-5">
        {totalSessionCount === 0 && !demoMode && !onboardingHidden && (
          <section className="dt-glass-card p-4 sm:p-5 flex flex-wrap items-center justify-between gap-4 border border-[var(--accent)]/25">
            <div className="min-w-0 flex-1 space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="inline-flex items-center gap-1 rounded-full bg-[var(--accent-tint)] px-2.5 py-0.5 text-[11.5px] font-semibold text-[var(--accent-ink)]">
                  <Sparkles className="w-3 h-3" />
                  <span>首次启动向导</span>
                </span>
                <span className="text-[14px] font-semibold text-[var(--ink-primary)]">
                  欢迎使用 DayTrace · 昼迹本地音频记忆工作台
                </span>
              </div>
              <p className="text-[12.5px] leading-[20px] text-[var(--ink-secondary)]">
                当前尚无本地录音，下方课表与阶段主线默认读取仓库 <code className="px-1 py-0.5 rounded bg-[var(--surface-1)] text-[11.5px]">examples/demo_workspace</code> 入门模板。你可以立即导入音频，或一键进入包含双语 KaTeX 讲义、靶向刷题与声纹档案的交互演示模式。
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2 shrink-0">
              {onEnterDemoMode && (
                <button type="button" onClick={onEnterDemoMode} className="btn-primary !h-8 !px-3.5 !text-[12.5px]">
                  <Sparkles className="w-3.5 h-3.5" />
                  <span>一键体验交互演示</span>
                </button>
              )}
              {onOpenQuickImport && (
                <button type="button" onClick={onOpenQuickImport} className="btn-secondary !h-8 !px-3 !text-[12.5px]">
                  <Plus className="w-3.5 h-3.5" />
                  <span>导入第一段录音</span>
                </button>
              )}
              <button
                type="button"
                aria-label="关闭首次启动提示"
                onClick={() => {
                  setOnboardingHidden(true);
                  try {
                    localStorage.setItem('dt_hide_first_run_guide', '1');
                  } catch {}
                }}
                className="btn-icon !w-7 !h-7"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          </section>
        )}

        {/* 页头：大字号日期主角 + 实时课程状态 + 健身打卡胶囊 */}
        <header className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-display text-[var(--ink-primary)]">
                {selMonth}月{selDate}日 {selDay.weekday_zh}
              </h1>
              {isTodaySel && activeOrNextClass && (
                <span className="inline-flex items-center gap-1.5 rounded-full bg-[var(--accent-tint)] px-2.5 py-1 text-[12px] font-medium text-[var(--accent-ink)]">
                  <Clock className="w-3.5 h-3.5 shrink-0" />
                  <span>
                    {nowMin !== null && activeOrNextClass.start_min <= nowMin
                      ? `正在上课 · ${activeOrNextClass.subject_name}`
                      : `下一节 ${activeOrNextClass.start_hm} · ${activeOrNextClass.subject_name}`}
                  </span>
                </span>
              )}
            </div>
            <p className="mt-1 text-[13px] text-[var(--ink-tertiary)]">
              {isTodaySel ? `${skyInfo.label} · ` : ''}第 {selDay.week_no} 教学周 ·{' '}
              {selCoreCnt > 0 ? `${selCoreCnt} 场专业课` : '无专业课'} · {pendingTodos.length} 项待办
              {totalDaySpeechMs > 0 ? ` · 已录原声 ${formatDurationClock(totalDaySpeechMs)}` : ''}
            </p>
          </div>

          <div className="flex items-center gap-2 pb-0.5">
            {/* 单日联动健身模块：左侧对应所选日期打卡状态，右侧同步展示所在周进度 */}
            <div
              className="dt-glass-card !rounded-full h-8 pl-1.5 pr-3 inline-flex items-center gap-2"
              title={`${isTodaySel ? '今日' : `${selMonth}月${selDate}日`}${selDayWorkoutDone ? '已健身打卡' : '尚未打卡'} · 所在周累计 ${wk.done_count}/${wk.target_count}`}
            >
              <button
                type="button"
                onClick={() =>
                  onStepWorkoutCount(selDay.iso_week_key, selDay.record_date, selDayWorkoutDone ? -1 : 1)
                }
                aria-pressed={selDayWorkoutDone}
                aria-label={
                  selDayWorkoutDone
                    ? `取消 ${selMonth}月${selDate}日 健身打卡`
                    : `标记 ${selMonth}月${selDate}日 已健身`
                }
                className={`h-6 px-2.5 rounded-full inline-flex items-center gap-1.5 text-[12px] font-medium transition-all cursor-pointer ${
                  selDayWorkoutDone
                    ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 shadow-[inset_0_0_0_1px_rgba(16,185,129,0.34)]'
                    : 'text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink-primary)]'
                }`}
              >
                {selDayWorkoutDone ? (
                  <Check className="w-3.5 h-3.5 stroke-[2.5] text-emerald-600 dark:text-emerald-400 shrink-0" />
                ) : (
                  <Dumbbell className="w-3.5 h-3.5 text-[var(--ink-tertiary)] shrink-0" />
                )}
                <span>
                  {isTodaySel
                    ? selDayWorkoutDone
                      ? '今日已练'
                      : '今日打卡'
                    : `${selMonth}/${selDate} ${selDayWorkoutDone ? '已练' : '打卡'}`}
                </span>
              </button>

              <span aria-hidden="true" className="w-px h-3.5 bg-[var(--line-strong)]" />

              <span
                className="inline-flex items-center gap-1.5"
                aria-label={`所在周健身 ${wk.done_count}/${wk.target_count}`}
              >
                <span className="font-mono-tabular text-[11px] text-[var(--ink-tertiary)]">
                  周{wk.done_count}/{wk.target_count}
                </span>
                <span className="inline-flex items-center gap-1">
                  {Array.from({ length: Math.max(wk.target_count, wk.done_count) }).map((_, i) => (
                    <span
                      key={i}
                      className={`w-1.5 h-1.5 rounded-full transition-colors ${
                        i < wk.done_count ? 'bg-emerald-500' : 'bg-[var(--line-strong)]'
                      }`}
                    />
                  ))}
                </span>
              </span>
            </div>

            {onOpenModStudio && (
              <button
                type="button"
                onClick={onOpenModStudio}
                title="首页模块编排与外观配色"
                aria-label="首页模块编排与外观配色"
                className="dt-glass-card !rounded-full w-8 h-8 inline-flex items-center justify-center text-[var(--ink-secondary)] hover:text-[var(--ink-primary)] cursor-pointer"
              >
                <SlidersHorizontal className="w-3.5 h-3.5" strokeWidth={1.75} />
              </button>
            )}
          </div>
        </header>

        {/* 主角横栏：十日周条 + 声波昼迹台合一的通透毛玻璃主舱 */}
        <div className="dt-glass-card p-4 sm:px-6 sm:py-5 space-y-4">
          <nav
            aria-label="选择日期"
            className="flex overflow-x-auto no-scrollbar snap-x snap-proximity sm:grid sm:grid-cols-7 lg:grid-cols-10 gap-1 pb-3.5 border-b border-[var(--line)]"
          >
            {hub.horizon_days.map((d) => {
              const isSel = d.record_date === hub.selected_date;
              const isToday = d.record_date === hub.today_iso;
              const coreClasses = d.classes.filter((c) => c.is_core_course !== false);
              const coreCnt = coreClasses.length;
              const dayNum = Number(d.record_date.split('-')[2]);
              const dayWorkedOut = Boolean(d.workout_done || (wk.done_dates || []).includes(d.record_date));
              return (
                <button
                  key={d.record_date}
                  type="button"
                  onClick={() => onSelectDate(d.record_date)}
                  aria-current={isSel ? 'date' : undefined}
                  title={`${d.mmdd} ${d.weekday_zh} · ${coreCnt > 0 ? `${coreCnt} 场专业课` : d.classes.length > 0 ? '通识课' : '无课'}${dayWorkedOut ? ' · 已健身打卡' : ''}`}
                  className={`relative snap-start min-w-[54px] sm:min-w-0 flex flex-col items-center gap-0.5 py-2 rounded-xl transition-colors cursor-pointer ${
                    isSel ? '' : 'hover:bg-[var(--surface-hover)]'
                  }`}
                >
                  {isSel && (
                    <motion.span
                      layoutId="today-horizon-pill"
                      transition={{ type: 'spring', stiffness: 520, damping: 40 }}
                      className="absolute inset-0 rounded-xl bg-[var(--surface-raised)] shadow-[var(--shadow-card)]"
                    />
                  )}
                  {dayWorkedOut && (
                    <span
                      aria-hidden="true"
                      title="当日已健身打卡"
                      className="absolute top-1.5 right-1.5 z-10 w-1.5 h-1.5 rounded-full bg-emerald-500 shadow-[0_0_0_2px_rgba(16,185,129,0.2)]"
                    />
                  )}
                  <span className="relative z-10 text-[11px] font-medium text-[var(--ink-tertiary)]">
                    {isToday ? '今天' : d.weekday_zh.replace('周', '')}
                  </span>
                  <span
                    className={`relative z-10 text-[16px] leading-6 font-mono-tabular ${
                      isToday
                        ? 'text-[var(--accent)] font-semibold'
                        : isSel
                        ? 'text-[var(--ink-primary)] font-semibold'
                        : 'text-[var(--ink-secondary)]'
                    }`}
                  >
                    {dayNum}
                  </span>
                  <span className="relative z-10 h-1.5 flex items-center gap-[3px]">
                    {coreClasses.slice(0, 3).map((c, i) => (
                      <span
                        key={i}
                        style={{ backgroundColor: identityColor(c.subject_name) }}
                        className="w-[4px] h-[4px] rounded-full opacity-85"
                      />
                    ))}
                    {dayWorkedOut && (
                      <span className="w-[4px] h-[4px] rounded-full bg-emerald-500" />
                    )}
                  </span>
                </button>
              );
            })}
          </nav>

          <div>
            <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
              <div className="flex items-center gap-2">
                <span className="text-[13px] font-semibold text-[var(--ink-primary)]">昼迹声波轴</span>
                <span className="text-[12px] text-[var(--ink-tertiary)]">
                  点击声波块可直达对应课堂讲义与原声
                </span>
              </div>
              <div className="flex items-center gap-4 text-[12px] text-[var(--ink-tertiary)]">
                <span className="inline-flex items-center gap-1.5">
                  <span className="inline-flex items-end gap-[1.5px] h-3">
                    <span className="w-[2px] h-1.5 rounded-full bg-[var(--accent)] opacity-75" />
                    <span className="w-[2px] h-3 rounded-full bg-[var(--accent)]" />
                    <span className="w-[2px] h-2 rounded-full bg-[var(--accent)] opacity-85" />
                  </span>
                  <span>录音 {ribbonRecordings.length}</span>
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="w-3 h-1.5 rounded-sm bg-[var(--accent-tint)] shadow-[inset_0_0_0_1px_var(--accent)]" />
                  <span>排课 {selDay.classes.length}</span>
                </span>
              </div>
            </div>

            <DayRibbon
              recordings={ribbonRecordings}
              classes={ribbonClasses}
              nowMin={nowMin}
              onOpenRecording={(id) => onOpenSession(id)}
            />
          </div>
        </div>

        {/* 双栏一层悬浮毛玻璃看板（统一容器语法，顺序与左右分栏严格遵循 widgetsLayout） */}
        <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)] gap-5 items-start">
          <div className="space-y-5 min-w-0">
            {leftWidgets.map((w) => renderWidgetById(w.id))}
          </div>
          <div className="space-y-5 min-w-0">
            {rightWidgets.map((w) => renderWidgetById(w.id))}
          </div>
        </div>

        {/* 有效决定与本地 Markdown 档案预览弹窗 */}
        <ModalShell
          open={decisionsModalOpen}
          onClose={() => setDecisionsModalOpen(false)}
          wide
          title="有效决定与本地状态档案"
          subtitle="按文件修改时间增量同步本地 Markdown 档案"
        >
          <div className="space-y-4 text-[13px]">
            <div className="flex flex-wrap items-center gap-1.5">
              {hub.indexed_files
                .filter((f) => f.exists)
                .map((f) => (
                  <button
                    key={f.key}
                    type="button"
                    onClick={() => openMdPreview(f.key)}
                    className="inline-flex items-center gap-1.5 rounded-full bg-[var(--surface-1)] hover:bg-[var(--surface-hover)] px-3 py-1.5 text-[12px] font-medium text-[var(--ink-primary)] cursor-pointer"
                  >
                    <FileText className="w-3.5 h-3.5 text-[var(--ink-secondary)]" />
                    <span>{f.label}</span>
                  </button>
                ))}
            </div>

            <div className="space-y-2 max-h-64 overflow-y-auto thin-scroll pr-1">
              {hub.active_decisions.map((d) => (
                <div
                  key={d.no}
                  className="rounded-2xl bg-[var(--surface-1)] px-3.5 py-2.5 space-y-0.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-[var(--ink-primary)]">{d.decision}</span>
                    <span className="font-mono-tabular text-[12px] text-[var(--ink-tertiary)] shrink-0">{d.date}</span>
                  </div>
                  <div className="text-[12px] text-[var(--ink-secondary)]">推翻条件：{d.overturn_if}</div>
                </div>
              ))}
            </div>

            <details className="pt-2 border-t border-[var(--line)]">
              <summary className="cursor-pointer text-[13px] font-medium text-[var(--accent-ink)]">
                + 追加一条新决定
              </summary>
              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  if (!decTitle.trim() || !decSummary.trim() || !decOverturn.trim()) return;
                  setSavingDec(true);
                  try {
                    await onAppendDecision({
                      title: decTitle,
                      summary: decSummary,
                      reason: decReason || '基于当前主线判断',
                      overturn_if: decOverturn,
                    });
                    setDecTitle('');
                    setDecSummary('');
                    setDecReason('');
                    setDecOverturn('');
                  } finally {
                    setSavingDec(false);
                  }
                }}
                className="mt-3 space-y-2.5"
              >
                <input
                  type="text"
                  required
                  value={decTitle}
                  onChange={(e) => setDecTitle(e.target.value)}
                  placeholder="决定短标题"
                  className="w-full rounded-xl bg-[var(--surface-1)] px-3 py-2 text-[13px]"
                />
                <input
                  type="text"
                  required
                  value={decSummary}
                  onChange={(e) => setDecSummary(e.target.value)}
                  placeholder="具体边界"
                  className="w-full rounded-xl bg-[var(--surface-1)] px-3 py-2 text-[13px]"
                />
                <input
                  type="text"
                  required
                  value={decOverturn}
                  onChange={(e) => setDecOverturn(e.target.value)}
                  placeholder="推翻条件（什么事实出现时才改主意）"
                  className="w-full rounded-xl bg-[var(--surface-1)] px-3 py-2 text-[13px]"
                />
                <div className="flex justify-end">
                  <button type="submit" disabled={savingDec} className="btn-primary">
                    {savingDec ? '写入中…' : '保存决定'}
                  </button>
                </div>
              </form>
            </details>
          </div>
        </ModalShell>

        <ModalShell
          open={previewDoc.open}
          onClose={() => setPreviewDoc((p) => ({ ...p, open: false }))}
          wide
          title={previewDoc.name}
          subtitle={previewDoc.path}
        >
          <pre className="whitespace-pre-wrap font-sans text-[13px] leading-relaxed text-[var(--ink-primary)] bg-[var(--surface-1)] rounded-2xl p-4 max-h-[65dvh] overflow-y-auto thin-scroll">
            {previewDoc.content}
          </pre>
        </ModalShell>
      </div>
    </div>
  );
};
