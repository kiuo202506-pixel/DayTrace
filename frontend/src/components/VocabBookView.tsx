import React, { useMemo, useState } from 'react';
import {
  ArrowLeft,
  BookMarked,
  Check,
  Eye,
  EyeOff,
  FileDown,
  Play,
  Plus,
  Search,
  Trash2,
} from 'lucide-react';
import { VocabBookItem } from '../types';
import { InlineMathText } from './StudyNotesPanel';

interface VocabBookViewProps {
  items: VocabBookItem[];
  knownSubjects: string[];
  onBack?: () => void;
  onAddManual: (payload: {
    term: string;
    phonetic: string;
    lang_note: string;
    meaning: string;
    collocation: string;
    subject_name: string;
  }) => Promise<void>;
  onUpdateMastery: (id: number, nextMastery: number) => void;
  onDeleteVocab: (item: VocabBookItem) => void;
  onJumpSource: (sessionId: string, startMs: number) => void;
  onExportVocabMd: () => void;
}

const MASTERY_META: Record<number, { label: string; cls: string }> = {
  0: {
    label: '待记生词',
    cls: 'bg-[var(--warn-tint)] text-[var(--warn)] border-[var(--line)]',
  },
  1: {
    label: '巩固中',
    cls: 'bg-[var(--accent-tint)] text-[var(--accent-ink)] border-[var(--line)]',
  },
  2: {
    label: '已掌握',
    cls: 'bg-[var(--accent-tint)] text-[var(--accent-ink)] border-[var(--line)]',
  },
};

export const VocabBookView: React.FC<VocabBookViewProps> = ({
  items,
  knownSubjects,
  onBack,
  onAddManual,
  onUpdateMastery,
  onDeleteVocab,
  onJumpSource,
  onExportVocabMd,
}) => {
  const [masteryFilter, setMasteryFilter] = useState<'all' | 0 | 1 | 2>('all');
  const [subjFilter, setSubjFilter] = useState<string>('');
  const [query, setQuery] = useState<string>('');
  const [maskMeaning, setMaskMeaning] = useState<boolean>(false);
  const [maskTerm, setMaskTerm] = useState<boolean>(false);
  const [revealedIds, setRevealedIds] = useState<Set<number>>(new Set());

  const [addingOpen, setAddingOpen] = useState<boolean>(false);
  const [newTerm, setNewTerm] = useState('');
  const [newPhonetic, setNewPhonetic] = useState('');
  const [newMeaning, setNewMeaning] = useState('');
  const [newColloc, setNewColloc] = useState('');
  const [newSubj, setNewSubj] = useState('大学英语四级');

  const uniqueSubjects = useMemo(() => {
    const s = new Set<string>(knownSubjects);
    for (const it of items) {
      if (it.subject_name) s.add(it.subject_name);
    }
    return Array.from(s);
  }, [items, knownSubjects]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return items.filter((it) => {
      if (masteryFilter !== 'all' && it.mastery !== masteryFilter) return false;
      if (subjFilter && it.subject_name !== subjFilter) return false;
      if (q) {
        const hay = `${it.term} ${it.meaning} ${it.collocation} ${it.lang_note}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [items, masteryFilter, subjFilter, query]);

  const toggleReveal = (id: number) => {
    setRevealedIds((prev) => {
      const nxt = new Set(prev);
      if (nxt.has(id)) nxt.delete(id);
      else nxt.add(id);
      return nxt;
    });
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newTerm.trim() || !newMeaning.trim()) return;
    await onAddManual({
      term: newTerm.trim(),
      phonetic: newPhonetic.trim(),
      lang_note: '手动补充',
      meaning: newMeaning.trim(),
      collocation: newColloc.trim(),
      subject_name: newSubj.trim(),
    });
    setNewTerm('');
    setNewPhonetic('');
    setNewMeaning('');
    setNewColloc('');
    setAddingOpen(false);
  };

  const pendingCnt = items.filter((i) => i.mastery === 0).length;
  const reviewingCnt = items.filter((i) => i.mastery === 1).length;
  const masteredCnt = items.filter((i) => i.mastery === 2).length;

  return (
    <div className="mx-auto max-w-[1200px] px-4 sm:px-8 pt-6 pb-28 space-y-5">
      {/* Header Banner */}
      <div className="rounded-3xl apple-glass p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1">
            {onBack && (
              <div>
                <button
                  type="button"
                  onClick={onBack}
                  className="inline-flex items-center gap-1 text-xs font-medium text-[var(--ink-secondary)] hover:text-[var(--ink-primary)] cursor-pointer mb-1"
                >
                  <ArrowLeft className="w-3.5 h-3.5" />
                  <span>返回课程科目分类</span>
                </button>
              </div>
            )}
            <h1 className="text-[20px] sm:text-[22px] font-semibold tracking-tight text-[var(--ink-primary)]">
              个人单词与高频词组本
            </h1>
            <p className="text-[13px] text-[var(--ink-secondary)]">
              课堂讲义一键收入，支持遮罩自测与点击回听老师原声讲解
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setMaskMeaning((p) => !p);
                setRevealedIds(new Set());
              }}
              className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium cursor-pointer transition-colors ${
                maskMeaning
                  ? 'border-[var(--accent)] bg-[var(--accent)] text-white'
                  : 'border-[var(--border-hairline)] bg-[var(--surface-subtle)] text-[var(--ink-primary)]'
              }`}
            >
              {maskMeaning ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
              <span>{maskMeaning ? '退出释义遮罩' : '遮住中文自测'}</span>
            </button>

            <button
              type="button"
              onClick={() => {
                setMaskTerm((p) => !p);
                setRevealedIds(new Set());
              }}
              className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium cursor-pointer transition-colors ${
                maskTerm
                  ? 'border-[var(--accent)] bg-[var(--accent)] text-white'
                  : 'border-[var(--border-hairline)] bg-[var(--surface-subtle)] text-[var(--ink-primary)]'
              }`}
            >
              {maskTerm ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
              <span>{maskTerm ? '退出默写遮罩' : '遮住外语默写'}</span>
            </button>

            {items.length > 0 && (
              <button
                type="button"
                onClick={onExportVocabMd}
                className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border-hairline)] bg-[var(--surface-subtle)] px-3 py-1.5 text-xs font-medium text-[var(--ink-primary)] cursor-pointer"
              >
                <FileDown className="w-3.5 h-3.5 text-[var(--accent)]" />
                <span>导出 (.md)</span>
              </button>
            )}

            <button
              type="button"
              onClick={() => setAddingOpen((p) => !p)}
              className="inline-flex items-center gap-1.5 rounded-full bg-[var(--accent)] hover:opacity-90 text-white px-3.5 py-1.5 text-xs font-medium cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>手动加词</span>
            </button>
          </div>
        </div>

        {/* Manual Add Collapsible Form */}
        {addingOpen && (
          <form
            onSubmit={handleCreate}
            className="mt-4 pt-4 border-t border-[var(--line)] grid grid-cols-1 sm:grid-cols-12 gap-2.5"
          >
            <input
              type="text"
              required
              value={newTerm}
              onChange={(e) => setNewTerm(e.target.value)}
              placeholder="英文/法文单词或词组 *"
              className="sm:col-span-3 rounded-xl border border-[var(--line)] bg-[var(--surface-raised)] px-3 py-2 text-xs"
            />
            <input
              type="text"
              value={newPhonetic}
              onChange={(e) => setNewPhonetic(e.target.value)}
              placeholder="词性/音标（如 phr. / n.）"
              className="sm:col-span-2 rounded-xl border border-[var(--line)] bg-[var(--surface-raised)] px-3 py-2 text-xs"
            />
            <input
              type="text"
              required
              value={newMeaning}
              onChange={(e) => setNewMeaning(e.target.value)}
              placeholder="中文释义 *"
              className="sm:col-span-3 rounded-xl border border-[var(--line)] bg-[var(--surface-raised)] px-3 py-2 text-xs"
            />
            <input
              type="text"
              value={newColloc}
              onChange={(e) => setNewColloc(e.target.value)}
              placeholder="固定搭配 / 同义词辨析"
              className="sm:col-span-2 rounded-xl border border-[var(--line)] bg-[var(--surface-raised)] px-3 py-2 text-xs"
            />
            <div className="sm:col-span-2 flex gap-1.5">
              <input
                type="text"
                value={newSubj}
                onChange={(e) => setNewSubj(e.target.value)}
                placeholder="科目"
                className="w-full rounded-xl border border-[var(--line)] bg-[var(--surface-raised)] px-2.5 py-2 text-xs"
              />
              <button
                type="submit"
                className="shrink-0 rounded-xl bg-[var(--ink-1)] text-[var(--bg-canvas)] px-3 py-2 text-xs font-semibold cursor-pointer"
              >
                保存
              </button>
            </div>
          </form>
        )}

        {/* Filter & Search Bar */}
        <div className="mt-5 flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-1.5">
            {[
              { id: 'all' as const, label: `全部 (${items.length})` },
              { id: 0 as const, label: `待记生词 (${pendingCnt})` },
              { id: 1 as const, label: `巩固中 (${reviewingCnt})` },
              { id: 2 as const, label: `已掌握 (${masteredCnt})` },
            ].map((m) => (
              <button
                key={String(m.id)}
                type="button"
                onClick={() => setMasteryFilter(m.id)}
                className={`rounded-xl px-3 py-1.5 text-xs font-semibold cursor-pointer transition-colors ${
                  masteryFilter === m.id
                    ? 'bg-[var(--ink-1)] text-[var(--bg-canvas)]'
                    : 'bg-[var(--surface-raised)] border border-[var(--line)] text-[var(--ink-2)]'
                }`}
              >
                {m.label}
              </button>
            ))}

            {uniqueSubjects.length > 0 && (
              <div className="h-4 w-[1px] bg-[var(--surface-selected)] mx-1" />
            )}

            {uniqueSubjects.map((sb) => (
              <button
                key={sb}
                type="button"
                onClick={() => setSubjFilter((cur) => (cur === sb ? '' : sb))}
                className={`rounded-full px-2.5 py-1 text-[11px] font-medium cursor-pointer transition-colors ${
                  subjFilter === sb
                    ? 'bg-[var(--accent)] text-white'
                    : 'bg-[var(--surface-raised)] text-[var(--ink-3)] hover:text-[var(--ink-1)]'
                }`}
              >
                {sb}
              </button>
            ))}
          </div>

          <div className="relative w-full sm:w-64">
            <Search className="w-3.5 h-3.5 text-[var(--ink-3)] absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="搜单词、短语或中文释义…"
              className="w-full rounded-xl border border-[var(--line)] bg-[var(--surface-raised)] pl-8 pr-3 py-1.5 text-xs focus:outline-none focus:border-[var(--line)]"
            />
          </div>
        </div>
      </div>

      {/* Vocabulary List */}
      {filtered.length === 0 ? (
        <div className="rounded-3xl border border-dashed border-[var(--line-strong)] p-12 text-center space-y-2">
          <BookMarked className="w-7 h-7 text-[var(--ink-2)] mx-auto" />
          <div className="text-sm font-semibold">
            {items.length === 0 ? '单词本还是空的' : '没有匹配当前筛选条件的词条'}
          </div>
          <p className="text-xs text-[var(--ink-3)] max-w-md mx-auto">
            打开任意外语或双语专业课的「学习讲义」，在词汇短语模块点右侧的 <strong>「+」</strong> 即可一键收录进单词本。
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
          {filtered.map((it) => {
            const isRevealed = revealedIds.has(it.id);
            const hideT = maskTerm && !isRevealed;
            const hideM = maskMeaning && !isRevealed;
            const meta = MASTERY_META[it.mastery] || MASTERY_META[0];

            return (
              <div
                key={it.id}
                className="rounded-2xl apple-glass p-4 flex flex-col justify-between gap-2.5"
              >
                <div className="space-y-1.5">
                  <div className="flex items-start justify-between gap-2">
                    <div
                      onClick={() => (maskTerm || maskMeaning) && toggleReveal(it.id)}
                      className={`min-w-0 flex flex-wrap items-baseline gap-2 ${
                        maskTerm || maskMeaning ? 'cursor-pointer' : ''
                      }`}
                    >
                      <span
                        className={`text-[15px] font-bold text-[var(--ink-1)] transition-all ${
                          hideT ? 'blur-sm select-none bg-[var(--surface-selected)] rounded px-1' : ''
                        }`}
                      >
                        {it.term}
                      </span>
                      {it.phonetic && (
                        <span className="font-mono-tabular text-[11px] text-[var(--ink-3)]">{it.phonetic}</span>
                      )}
                      {it.lang_note && (
                        <span className="rounded bg-[var(--surface-1)] text-[var(--ink-2)] px-1.5 py-0.2 text-[11px] font-medium">
                          {it.lang_note}
                        </span>
                      )}
                    </div>

                    <div className="flex items-center gap-1 shrink-0">
                      <button
                        type="button"
                        onClick={() => onUpdateMastery(it.id, (it.mastery + 1) % 3)}
                        title="点击切换掌握状态（待记 -> 巩固中 -> 已掌握）"
                        className={`inline-flex items-center gap-1 rounded-lg border px-2 py-0.5 text-[11px] font-semibold cursor-pointer transition-colors ${meta.cls}`}
                      >
                        {it.mastery === 2 && <Check className="w-2.5 h-2.5" />}
                        <span>{meta.label}</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => onDeleteVocab(it)}
                        title="从单词本移除（5 秒内可撤销）"
                        className="p-1 rounded-lg text-[var(--ink-3)] hover:text-[var(--danger)] cursor-pointer"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>

                  <div
                    onClick={() => (maskTerm || maskMeaning) && toggleReveal(it.id)}
                    className={`space-y-1 transition-all ${
                      hideM ? 'blur-sm select-none cursor-pointer' : ''
                    }`}
                  >
                    <div className="text-[13px] font-medium text-[var(--ink-1)]">
                      <InlineMathText text={it.meaning} />
                    </div>
                    {it.collocation && (
                      <div className="text-[12px] text-[var(--ink-2)] bg-[var(--surface-1)] rounded-lg px-2.5 py-1 leading-relaxed">
                        <strong>搭配 / 辨析：</strong>
                        <InlineMathText text={it.collocation} />
                      </div>
                    )}
                    {it.context_sentence && (
                      <div className="text-[11px] text-[var(--ink-3)] italic leading-relaxed">
                        例：<InlineMathText text={it.context_sentence} />
                      </div>
                    )}
                  </div>
                </div>

                <div className="flex items-center justify-between pt-2 border-t border-[var(--line)] text-[11px] text-[var(--ink-3)]">
                  <span>{it.subject_name || '日常积累'}</span>
                  {it.session_id ? (
                    <button
                      type="button"
                      onClick={() => onJumpSource(it.session_id, it.start_ms)}
                      className="inline-flex items-center gap-1 font-mono-tabular text-[var(--accent-ink)] hover:underline cursor-pointer"
                    >
                      <Play className="w-2.5 h-2.5 fill-current" />
                      原声 {it.record_date} {it.time_label}
                    </button>
                  ) : (
                    <span>手动添加</span>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
