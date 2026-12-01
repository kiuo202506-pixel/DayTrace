import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Archive,
  ArchiveRestore,
  ArrowUpRight,
  Check,
  ChevronRight,
  Edit3,
  Pause,
  Play,
  Plus,
  Search,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import { InboxItem, TodayHubPayload } from '../types';
import { notifyExclusiveAudioPlay, subscribeExclusiveAudio } from '../api';
import { InlineMathText } from './StudyNotesPanel';
import { CuteWordSticker } from './CuteWordSticker';

type TodoTabKey = 'pending' | 'captured' | 'done' | 'archived' | 'all';

interface TodosHubViewProps {
  hub: TodayHubPayload | null;
  demoMode?: boolean;
  onAddTodo: (title: string, bucket?: string, priority?: string, note?: string) => Promise<void>;
  onEditTodo: (item: InboxItem, title: string, note: string, bucket?: string, priority?: string) => Promise<void>;
  onToggleTodoState: (item: InboxItem, nextStatus: 'pending' | 'done' | 'archived') => Promise<void>;
  onDeleteTodo: (item: InboxItem) => Promise<void>;
  onArchiveDoneTodos: (writeFlowLog: boolean) => Promise<void>;
  onOpenSession: (sessionId: string, startMs?: number, wallTime?: string) => void;
  onTriageVoiceCard: (
    cardId: number,
    title: string,
    action: 'to_inbox' | 'dismiss',
    bucket?: string,
    noticeKey?: string
  ) => Promise<void>;
  onBatchDismissNotices?: (noticeKeys: string[]) => Promise<void>;
}

const BUCKET_LABELS: Record<string, { label: string; tone: 'accent' | 'amber' | 'emerald' | 'violet' }> = {
  personal_todo: { label: '日常行动', tone: 'accent' },
  agent_task: { label: '交给 AI', tone: 'violet' },
  waiting_external: { label: '等外部反馈', tone: 'amber' },
  class_committee: { label: '课程与班级', tone: 'emerald' },
};

export const TodosHubView: React.FC<TodosHubViewProps> = ({
  hub,
  onAddTodo,
  onEditTodo,
  onToggleTodoState,
  onDeleteTodo,
  onArchiveDoneTodos,
  onOpenSession,
  onTriageVoiceCard,
  onBatchDismissNotices,
}) => {
  const [activeTab, setActiveTab] = useState<TodoTabKey>('pending');
  const [searchText, setSearchText] = useState('');
  const [newTitle, setNewTitle] = useState('');
  const [newNote, setNewNote] = useState('');
  const [newBucket, setNewBucket] = useState<string>('personal_todo');
  const [newPriority, setNewPriority] = useState<string>('normal');
  const [adding, setAdding] = useState(false);
  const [writeFlowOnArchive, setWriteFlowOnArchive] = useState(true);

  const [editingId, setEditingId] = useState<number | null>(null);
  const [editTitle, setEditTitle] = useState('');
  const [editNote, setEditNote] = useState('');

  // Inline original-clip preview player
  const clipAudioRef = useRef<HTMLAudioElement | null>(null);
  const [playingSegKey, setPlayingSegKey] = useState<string | null>(null);

  useEffect(() => {
    const audio = new Audio();
    clipAudioRef.current = audio;
    const onEnded = () => setPlayingSegKey(null);
    audio.addEventListener('ended', onEnded);
    const unsub = subscribeExclusiveAudio('todos-hub', () => {
      audio.pause();
      setPlayingSegKey(null);
    });
    return () => {
      audio.pause();
      audio.removeEventListener('ended', onEnded);
      unsub();
    };
  }, []);

  const togglePlaySourceSeg = (segId: number | undefined, keyId: string) => {
    if (!segId || !clipAudioRef.current) return;
    const a = clipAudioRef.current;
    if (playingSegKey === keyId && !a.paused) {
      a.pause();
      setPlayingSegKey(null);
      return;
    }
    notifyExclusiveAudioPlay('todos-hub');
    a.src = `/api/segments/${segId}/audio`;
    setPlayingSegKey(keyId);
    a.play().catch(() => setPlayingSegKey(null));
  };

  const activeItems = hub?.inbox_items || [];
  const archivedItems = hub?.archived_inbox_items || [];
  const capturedCards = hub?.voice_captured_cards || [];

  const pendingItems = useMemo(() => activeItems.filter((i) => i.status === 'pending'), [activeItems]);
  const doneItems = useMemo(() => activeItems.filter((i) => i.status === 'done'), [activeItems]);

  const filterBySearch = (list: InboxItem[]) => {
    const q = searchText.trim().toLowerCase();
    if (!q) return list;
    return list.filter((it) => {
      const ctxText = (it.source_context_lines || []).map((c) => c.text).join(' ');
      const blob = `${it.title} ${it.note} ${it.source_title || ''} ${it.source_subject || ''} ${it.source_quote || ''} ${ctxText}`.toLowerCase();
      return blob.includes(q);
    });
  };

  const visibleItems = useMemo(() => {
    if (activeTab === 'pending') return filterBySearch(pendingItems);
    if (activeTab === 'done') return filterBySearch(doneItems);
    if (activeTab === 'archived') return filterBySearch(archivedItems);
    if (activeTab === 'all') return filterBySearch([...pendingItems, ...doneItems, ...archivedItems]);
    return [];
  }, [activeTab, pendingItems, doneItems, archivedItems, searchText]);

  const visibleCaptured = useMemo(() => {
    const q = searchText.trim().toLowerCase();
    if (!q) return capturedCards;
    return capturedCards.filter((c) =>
      `${c.title} ${c.body} ${c.evidence_quote || ''} ${c.session_title} ${c.subject_name || ''}`.toLowerCase().includes(q)
    );
  }, [capturedCards, searchText]);

  const handleAddSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const clean = newTitle.trim();
    if (!clean || adding) return;
    setAdding(true);
    try {
      await onAddTodo(clean, newBucket, newPriority, newNote.trim());
      setNewTitle('');
      setNewNote('');
      if (activeTab !== 'pending' && activeTab !== 'all') {
        setActiveTab('pending');
      }
    } finally {
      setAdding(false);
    }
  };

  const renderTodoCard = (item: InboxItem) => {
    const isDone = item.status === 'done';
    const isArchived = item.status === 'archived';
    const isEditing = editingId === item.id;
    const hasSource = Boolean(item.source_session_id || item.source_quote || (item.source_context_lines && item.source_context_lines.length > 0));
    const anchorSegId =
      item.source_seg_id ||
      item.source_context_lines?.find((l) => l.is_anchor)?.seg_id ||
      item.source_context_lines?.[0]?.seg_id ||
      0;
    const playKey = `todo-${item.id}`;
    const isPlayingThis = playingSegKey === playKey;
    const bMeta = BUCKET_LABELS[item.bucket] || BUCKET_LABELS.personal_todo;

    return (
      <article
        key={item.id}
        className={`rounded-2xl border border-[var(--line)] bg-[var(--surface-raised)] p-4 sm:p-5 transition-colors ${
          isArchived ? 'opacity-85' : ''
        }`}
      >
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-start gap-3 min-w-0 flex-1">
            <label
              className="inline-flex items-center justify-center w-7 h-7 -ml-1 -mt-0.5 rounded-lg cursor-pointer shrink-0 hover:bg-[var(--surface-hover)]"
              title={isDone || isArchived ? '重新标为未完成待办' : '标为已完成'}
            >
              <input
                type="checkbox"
                checked={isDone || isArchived}
                onChange={() => onToggleTodoState(item, isDone || isArchived ? 'pending' : 'done')}
                aria-label={`标记待办：${item.title}`}
                className="sr-only peer"
              />
              <span
                className={`w-[18px] h-[18px] rounded-full border-[1.75px] flex items-center justify-center transition-colors peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-[var(--accent)] ${
                  isDone || isArchived
                    ? 'bg-[var(--accent)] border-[var(--accent)] text-white'
                    : 'border-[var(--line-strong)] hover:border-[var(--accent)]'
                }`}
              >
                {(isDone || isArchived) && <Check className="w-3 h-3 stroke-[3]" />}
              </span>
            </label>

            {isEditing ? (
              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  if (!editTitle.trim()) return;
                  await onEditTodo(item, editTitle.trim(), editNote.trim());
                  setEditingId(null);
                }}
                className="min-w-0 flex-1 space-y-2"
              >
                <input
                  type="text"
                  autoFocus
                  value={editTitle}
                  onChange={(e) => setEditTitle(e.target.value)}
                  className="w-full rounded-xl border border-[var(--accent)] bg-[var(--surface-1)] px-3 py-1.5 text-[14px] text-[var(--ink-primary)] focus:outline-none"
                />
                <input
                  type="text"
                  value={editNote}
                  onChange={(e) => setEditNote(e.target.value)}
                  placeholder="补充备注、截止节点或交付要求（可选）"
                  className="w-full rounded-xl border border-[var(--line)] bg-[var(--surface-1)] px-3 py-1.5 text-[13px] text-[var(--ink-secondary)] focus:outline-none"
                />
                <div className="flex items-center gap-2">
                  <button type="submit" className="btn-primary !h-7 !px-3 !text-[12px]">
                    保存修改
                  </button>
                  <button
                    type="button"
                    onClick={() => setEditingId(null)}
                    className="btn-ghost !h-7 !px-2.5 !text-[12px]"
                  >
                    取消
                  </button>
                </div>
              </form>
            ) : (
              <div className="min-w-0 flex-1 space-y-1.5">
                <div className="flex flex-wrap items-center gap-2">
                  {item.priority === 'high' && (
                    <CuteWordSticker text="重点" tone="danger" compact />
                  )}
                  {item.bucket && item.bucket !== 'personal_todo' && (
                    <span className="rounded-md bg-[var(--surface-1)] border border-[var(--line)] px-1.5 py-0.5 text-[11px] font-medium text-[var(--ink-secondary)]">
                      {bMeta.label}
                    </span>
                  )}
                  {isArchived && (
                    <span className="rounded-md bg-[var(--surface-1)] px-1.5 py-0.5 text-[11px] font-mono-tabular text-[var(--ink-tertiary)]">
                      已归档 {(item.archived_at || item.updated_at || '').slice(0, 10)}
                    </span>
                  )}
                  <h3
                    className={`text-[15px] leading-[23px] font-medium ${
                      isDone || isArchived
                        ? 'line-through text-[var(--ink-tertiary)]'
                        : 'text-[var(--ink-primary)]'
                    }`}
                  >
                    <InlineMathText text={item.title} />
                  </h3>
                </div>

                {item.note && (
                  <p className="text-[13px] leading-[20px] text-[var(--ink-secondary)]">
                    <InlineMathText text={item.note} />
                  </p>
                )}

                {/* Source Provenance Strip + Native <details> Verbatim Transcript Context */}
                {hasSource && (
                  <div className="pt-1 space-y-2">
                    <div className="flex flex-wrap items-center gap-2 text-[12px]">
                      {item.source_subject && (
                        <span className="rounded-md bg-[var(--accent-tint)] px-2 py-0.5 font-medium text-[var(--accent-ink)]">
                          {item.source_subject}
                        </span>
                      )}
                      {item.source_title && (
                        <span className="text-[var(--ink-secondary)] truncate max-w-[320px]" title={item.source_title}>
                          {item.source_title}
                        </span>
                      )}
                      {item.source_time_label && (
                        <span className="font-mono-tabular text-[var(--ink-tertiary)]">
                          {item.source_date ? `${item.source_date} · ` : ''}
                          {item.source_time_label}
                        </span>
                      )}

                      {anchorSegId !== 0 && (
                        <button
                          type="button"
                          onClick={() => togglePlaySourceSeg(anchorSegId, playKey)}
                          className="inline-flex items-center gap-1 rounded-full bg-[var(--surface-1)] hover:bg-[var(--accent-tint)] border border-[var(--line)] px-2.5 py-0.5 text-[11.5px] font-medium text-[var(--ink-primary)] hover:text-[var(--accent-ink)] transition-colors cursor-pointer"
                        >
                          {isPlayingThis ? <Pause className="w-3 h-3" /> : <Play className="w-3 h-3" />}
                          <span>{isPlayingThis ? '暂停原声' : '听原声'}</span>
                        </button>
                      )}

                      {item.source_session_id && (
                        <button
                          type="button"
                          onClick={() =>
                            onOpenSession(item.source_session_id, item.source_start_ms, item.source_time_label)
                          }
                          className="inline-flex items-center gap-0.5 text-[12px] font-medium text-[var(--accent-ink)] hover:underline cursor-pointer"
                        >
                          <span>跳转原录音</span>
                          <ArrowUpRight className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>

                    {(item.source_quote || (item.source_context_lines && item.source_context_lines.length > 0)) && (
                      <details className="group rounded-xl bg-[var(--surface-1)] border border-[var(--line)] px-3.5 py-2.5">
                        <summary className="list-none flex items-center justify-between gap-2 cursor-pointer text-[12.5px] font-medium text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]">
                          <span className="inline-flex items-center gap-1.5 min-w-0">
                            <ChevronRight className="w-3.5 h-3.5 shrink-0 transition-transform group-open:rotate-90 text-[var(--ink-tertiary)]" />
                            <span className="shrink-0">原话出处：</span>
                            <span className="truncate text-[var(--ink-tertiary)] group-open:hidden font-normal">
                              {item.source_quote || item.source_context_lines?.[0]?.text || '点击展开详细原文'}
                            </span>
                          </span>
                          <span className="shrink-0 text-[11px] text-[var(--ink-tertiary)] group-open:hidden">展开原文</span>
                        </summary>

                        <div className="mt-2.5 pt-2.5 border-t border-[var(--line)] space-y-2">
                          {item.source_context_lines && item.source_context_lines.length > 0 ? (
                            item.source_context_lines.map((ln) => {
                              const lnKey = `ctx-${item.id}-${ln.seg_id}`;
                              const lnPlaying = playingSegKey === lnKey;
                              return (
                                <div
                                  key={ln.seg_id}
                                  className={`rounded-lg px-2.5 py-1.5 text-[13px] leading-[21px] ${
                                    ln.is_anchor
                                      ? 'bg-[var(--accent-tint)]/70 border-l-2 border-[var(--accent)] text-[var(--ink-primary)]'
                                      : 'text-[var(--ink-secondary)]'
                                  }`}
                                >
                                  <div className="flex items-center justify-between gap-2 text-[11.5px] text-[var(--ink-tertiary)] mb-0.5">
                                    <span className="font-medium text-[var(--ink-secondary)]">
                                      {ln.speaker_name}
                                      <span className="ml-2 font-mono-tabular text-[var(--ink-tertiary)]">
                                        {ln.time_label}
                                      </span>
                                    </span>
                                    <button
                                      type="button"
                                      onClick={() => togglePlaySourceSeg(ln.seg_id, lnKey)}
                                      className="inline-flex items-center gap-1 text-[11px] text-[var(--accent-ink)] hover:underline cursor-pointer"
                                    >
                                      {lnPlaying ? <Pause className="w-2.5 h-2.5" /> : <Play className="w-2.5 h-2.5" />}
                                      <span>{lnPlaying ? '暂停' : '播放此句'}</span>
                                    </button>
                                  </div>
                                  <div>{ln.text}</div>
                                </div>
                              );
                            })
                          ) : (
                            <blockquote className="text-[13px] leading-[21px] text-[var(--ink-primary)] border-l-2 border-[var(--accent)] pl-3">
                              {item.source_quote}
                            </blockquote>
                          )}
                        </div>
                      </details>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>

          {!isEditing && (
            <div className="flex items-center gap-1 shrink-0">
              {isArchived && (
                <button
                  type="button"
                  onClick={() => onToggleTodoState(item, 'pending')}
                  title="恢复到进行中待办"
                  className="btn-secondary !h-7 !px-2.5 !text-[12px]"
                >
                  <ArchiveRestore className="w-3.5 h-3.5" />
                  <span>恢复待办</span>
                </button>
              )}
              <button
                type="button"
                onClick={() => {
                  setEditingId(item.id);
                  setEditTitle(item.title);
                  setEditNote(item.note || '');
                }}
                aria-label="编辑待办"
                title="编辑内容或备注"
                className="btn-icon !w-7 !h-7"
              >
                <Edit3 className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={() => onDeleteTodo(item)}
                aria-label="删除待办"
                title="移除（5 秒内可撤销）"
                className="btn-icon !w-7 !h-7 hover:!text-[var(--danger)]"
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            </div>
          )}
        </div>
      </article>
    );
  };

  return (
    <div className="mx-auto max-w-[920px] px-5 sm:px-10 py-6 sm:py-8 space-y-6">
      {/* Header & Metrics */}
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div className="space-y-1">
          <h1 className="text-[22px] sm:text-[24px] font-bold tracking-tight text-[var(--ink-primary)]">
            待办与行动清单
          </h1>
          <p className="text-[13px] text-[var(--ink-secondary)]">
            每条课堂通知与语音口令均保留原话上下文与时间戳，归档事项随时可检索、可恢复。
          </p>
        </div>

        <div className="relative w-full sm:w-64">
          <Search className="w-3.5 h-3.5 text-[var(--ink-tertiary)] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            type="search"
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
            placeholder="搜待办、科目或原话…"
            aria-label="搜索待办事项或原话"
            className="w-full h-8 pl-8 pr-3 rounded-xl border border-[var(--line)] bg-[var(--surface-raised)] text-[13px] text-[var(--ink-primary)] placeholder:text-[var(--ink-tertiary)] focus:outline-none focus:border-[var(--accent)]"
          />
        </div>
      </div>

      {/* Quick Add Card */}
      <form onSubmit={handleAddSubmit} className="dt-glass-card p-4 sm:p-5 space-y-3">
        <div className="flex flex-col sm:flex-row gap-2.5">
          <input
            type="text"
            value={newTitle}
            onChange={(e) => setNewTitle(e.target.value)}
            placeholder="记一条新待办（回车直接保存）…"
            className="flex-1 h-9 rounded-xl border border-[var(--line)] bg-[var(--surface-raised)] px-3.5 text-[14px] text-[var(--ink-primary)] placeholder:text-[var(--ink-tertiary)] focus:outline-none focus:border-[var(--accent)]"
          />
          <button
            type="submit"
            disabled={!newTitle.trim() || adding}
            className="btn-primary !h-9 !px-4 shrink-0 disabled:opacity-45"
          >
            <Plus className="w-4 h-4" />
            <span>新增待办</span>
          </button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5 text-[12px]">
          <div className="flex flex-wrap items-center gap-1.5">
            {Object.entries(BUCKET_LABELS).map(([k, v]) => (
              <button
                key={k}
                type="button"
                onClick={() => setNewBucket(k)}
                className={`rounded-lg px-2.5 py-1 transition-colors cursor-pointer ${
                  newBucket === k
                    ? 'bg-[var(--accent-tint)] text-[var(--accent-ink)] font-semibold'
                    : 'bg-[var(--surface-1)] text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]'
                }`}
              >
                {v.label}
              </button>
            ))}
            <button
              type="button"
              onClick={() => setNewPriority((p) => (p === 'high' ? 'normal' : 'high'))}
              className={`rounded-lg px-2.5 py-1 transition-colors cursor-pointer ${
                newPriority === 'high'
                  ? 'bg-[var(--danger-tint)] text-[var(--danger)] font-semibold'
                  : 'bg-[var(--surface-1)] text-[var(--ink-tertiary)] hover:text-[var(--ink-primary)]'
              }`}
            >
              {newPriority === 'high' ? '★ 高优重点' : '标记重点'}
            </button>
          </div>
          <input
            type="text"
            value={newNote}
            onChange={(e) => setNewNote(e.target.value)}
            placeholder="补充截止日期或备注（可选）"
            className="w-full sm:w-64 h-7 rounded-lg border border-[var(--line)] bg-[var(--surface-1)] px-2.5 text-[12px] text-[var(--ink-secondary)] focus:outline-none focus:border-[var(--accent)]"
          />
        </div>
      </form>

      {/* Filter Tabs + Archive Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--line)] pb-2.5">
        <div className="flex flex-wrap items-center gap-1.5" role="tablist" aria-label="待办视图筛选">
          {(
            [
              { id: 'pending' as TodoTabKey, label: '进行中', count: pendingItems.length },
              { id: 'captured' as TodoTabKey, label: '待确认提醒', count: capturedCards.length },
              { id: 'done' as TodoTabKey, label: '已完成', count: doneItems.length },
              { id: 'archived' as TodoTabKey, label: '已归档历史', count: archivedItems.length },
              {
                id: 'all' as TodoTabKey,
                label: '全部',
                count: pendingItems.length + doneItems.length + archivedItems.length,
              },
            ]
          ).map((tb) => {
            const active = activeTab === tb.id;
            return (
              <button
                key={tb.id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setActiveTab(tb.id)}
                className={`h-8 px-3 rounded-xl inline-flex items-center gap-1.5 text-[13px] transition-colors cursor-pointer ${
                  active
                    ? 'bg-[var(--ink-primary)] text-[var(--bg-canvas)] font-semibold'
                    : 'text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink-primary)]'
                }`}
              >
                <span>{tb.label}</span>
                <span
                  className={`font-mono-tabular text-[11.5px] ${
                    active ? 'opacity-85' : 'text-[var(--ink-tertiary)]'
                  }`}
                >
                  {tb.count}
                </span>
              </button>
            );
          })}
        </div>

        {doneItems.length > 0 && (
          <div className="flex items-center gap-2.5">
            <label className="inline-flex items-center gap-1.5 text-[12px] text-[var(--ink-tertiary)] cursor-pointer select-none">
              <input
                type="checkbox"
                checked={writeFlowOnArchive}
                onChange={(e) => setWriteFlowOnArchive(e.target.checked)}
                className="accent-[var(--accent)] rounded cursor-pointer"
              />
              <span>同步记入阶段流水</span>
            </label>
            <button
              type="button"
              onClick={() => onArchiveDoneTodos(writeFlowOnArchive)}
              className="btn-secondary !h-8 !px-3 !text-[12.5px]"
            >
              <Archive className="w-3.5 h-3.5" />
              <span>归档已完成 ({doneItems.length})</span>
            </button>
          </div>
        )}
      </div>

      {/* Tab Content */}
      {activeTab === 'captured' ? (
        <div className="space-y-3">
          {onBatchDismissNotices && visibleCaptured.some((c) => Boolean(c.notice_key)) && (
            <div className="flex items-center justify-between text-[12.5px] text-[var(--ink-secondary)] px-1">
              <span>从课堂讲义与日常口令自动捕获的事项，确认后带着原话出处进入待办：</span>
              <button
                type="button"
                onClick={() =>
                  onBatchDismissNotices(visibleCaptured.map((c) => c.notice_key || '').filter(Boolean))
                }
                className="text-[var(--ink-tertiary)] hover:text-[var(--ink-primary)] font-medium cursor-pointer"
              >
                全部忽略
              </button>
            </div>
          )}

          {visibleCaptured.length === 0 ? (
            <div className="rounded-2xl border border-[var(--line)] bg-[var(--surface-raised)] py-12 text-center text-[13.5px] text-[var(--ink-tertiary)]">
              当前没有待确认的课堂或语音提醒。
            </div>
          ) : (
            visibleCaptured.map((vc) => {
              const isClass =
                vc.source_kind === 'classroom' || vc.category === 'class_notice' || Boolean(vc.notice_key);
              const cleanTitle =
                isClass && vc.subject_name && vc.title.startsWith(`[${vc.subject_name}] `)
                  ? vc.title.slice(vc.subject_name.length + 3)
                  : vc.title;
              const playKey = `cap-${vc.notice_key || vc.id}`;
              const isPlayingCap = playingSegKey === playKey;

              return (
                <article
                  key={vc.notice_key || vc.id}
                  className="rounded-2xl border border-[var(--line)] bg-[var(--surface-raised)] p-4 sm:p-5 space-y-2.5"
                >
                  <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
                    <div className="space-y-1.5 min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span
                          className={`rounded-md px-2 py-0.5 text-[11.5px] font-medium ${
                            isClass
                              ? 'bg-[var(--accent-tint)] text-[var(--accent-ink)]'
                              : 'bg-[var(--surface-1)] text-[var(--ink-secondary)]'
                          }`}
                        >
                          {isClass ? `${vc.subject_name || '课堂'}通知` : '语音口令'}
                        </span>
                        {vc.deadline && (
                          <span className="rounded-md bg-[var(--warn-tint)] px-2 py-0.5 text-[11.5px] font-medium text-[var(--warn)]">
                            节点：{vc.deadline}
                          </span>
                        )}
                        <span className="font-mono-tabular text-[12px] text-[var(--ink-tertiary)]">
                          {vc.record_date} · {vc.wall_time}
                        </span>
                      </div>

                      <h3 className="text-[15px] leading-[23px] font-medium text-[var(--ink-primary)]">
                        <InlineMathText text={cleanTitle} />
                      </h3>

                      <div className="flex flex-wrap items-center gap-2.5 text-[12px] text-[var(--ink-tertiary)]">
                        <span className="truncate max-w-[340px]">{vc.session_title}</span>
                        {vc.seg_id ? (
                          <button
                            type="button"
                            onClick={() => togglePlaySourceSeg(vc.seg_id, playKey)}
                            className="inline-flex items-center gap-1 text-[var(--ink-primary)] hover:text-[var(--accent-ink)] font-medium cursor-pointer"
                          >
                            {isPlayingCap ? <Pause className="w-3 h-3" /> : <Play className="w-3 h-3" />}
                            <span>{isPlayingCap ? '暂停' : '听原声'}</span>
                          </button>
                        ) : null}
                        <button
                          type="button"
                          onClick={() => onOpenSession(vc.session_id, vc.start_ms, vc.wall_time)}
                          className="inline-flex items-center gap-0.5 text-[var(--accent-ink)] hover:underline font-medium cursor-pointer"
                        >
                          <span>跳转原录音</span>
                          <ArrowUpRight className="w-3.5 h-3.5" />
                        </button>
                      </div>

                      {vc.evidence_quote && (
                        <blockquote className="mt-2 rounded-xl bg-[var(--surface-1)] border-l-2 border-[var(--accent)] px-3 py-2 text-[12.5px] leading-[20px] text-[var(--ink-secondary)]">
                          {vc.evidence_quote}
                        </blockquote>
                      )}
                    </div>

                    <div className="flex items-center gap-1.5 shrink-0">
                      <button
                        type="button"
                        onClick={() =>
                          onTriageVoiceCard(vc.id, cleanTitle, 'to_inbox', 'personal_todo', vc.notice_key)
                        }
                        className="btn-primary !h-8 !px-3 !text-[12.5px]"
                      >
                        <Sparkles className="w-3.5 h-3.5" />
                        <span>加入待办</span>
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          onTriageVoiceCard(vc.id, cleanTitle, 'dismiss', 'personal_todo', vc.notice_key)
                        }
                        title="忽略（5 秒内可撤销）"
                        aria-label="忽略该提醒"
                        className="btn-icon !w-8 !h-8"
                      >
                        <X className="w-4 h-4" />
                      </button>
                    </div>
                  </div>
                </article>
              );
            })
          )}
        </div>
      ) : (
        <div className="space-y-3">
          {activeTab === 'archived' && visibleItems.length > 0 && (
            <div className="text-[12.5px] text-[var(--ink-tertiary)] px-1">
              以下为已归档的历史待办，保留全部课堂/对话原话出处；点击右侧「恢复待办」可随时重新拉回进行中列表。
            </div>
          )}

          {visibleItems.length === 0 ? (
            <div className="rounded-2xl border border-[var(--line)] bg-[var(--surface-raised)] py-12 px-4 text-center space-y-2">
              <div className="text-[14px] font-medium text-[var(--ink-secondary)]">
                {searchText.trim()
                  ? '没有匹配该关键字的待办或原话'
                  : activeTab === 'pending'
                  ? '当前没有未完成的待办事项'
                  : activeTab === 'done'
                  ? '暂无待归档的已完成事项'
                  : '暂无已归档历史记录'}
              </div>
              {activeTab === 'pending' && archivedItems.length > 0 && !searchText.trim() && (
                <button
                  type="button"
                  onClick={() => setActiveTab('archived')}
                  className="text-[12.5px] font-medium text-[var(--accent-ink)] hover:underline cursor-pointer"
                >
                  查看已归档历史 ({archivedItems.length} 条) →
                </button>
              )}
            </div>
          ) : (
            visibleItems.map(renderTodoCard)
          )}
        </div>
      )}
    </div>
  );
};
