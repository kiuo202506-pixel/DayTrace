import React, { useMemo, useState } from 'react';
import katex from 'katex';
import 'katex/dist/katex.min.css';
import {
  Check,
  Copy,
  Edit3,
  FileDown,
  Loader2,
  Plus,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import { MergedSourceEntry, SessionMediaItem, StudyGlossaryItem, StudyNotes } from '../types';
import { CustomSelect } from './CustomSelect';
import { CuteWordSticker } from './CuteWordSticker';

export const KatexBlock: React.FC<{ latex: string; displayMode?: boolean }> = ({
  latex,
  displayMode = true,
}) => {
  const clean = (latex || '').trim().replace(/^\$\$|\$\$$/g, '').replace(/^\$|\$$/g, '').trim();
  if (!clean) return null;
  try {
    const html = katex.renderToString(clean, {
      displayMode,
      throwOnError: false,
      strict: false,
    });
    return (
      <span
        className={
          displayMode
            ? 'block overflow-x-auto py-1.5 text-[var(--ink-primary)]'
            : 'katex-inline-chip'
        }
        dangerouslySetInnerHTML={{ __html: html }}
      />
    );
  } catch {
    return <code className="font-mono-tabular text-xs">{clean}</code>;
  }
};

const renderInlineMathSegment = (segment: string, keyPrefix: string) => {
  const parts = segment.split(/(\$[^$\n]+\$|\\\([\s\S]*?\\\)|`[^`\n]+`)/g);
  return parts.map((part, i) => {
    const k = `${keyPrefix}-${i}`;
    if (part.startsWith('$') && part.endsWith('$') && part.length > 2) {
      return <KatexBlock key={k} latex={part.slice(1, -1)} displayMode={false} />;
    }
    if (part.startsWith('\\(') && part.endsWith('\\)') && part.length > 4) {
      return <KatexBlock key={k} latex={part.slice(2, -2)} displayMode={false} />;
    }
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return (
        <code
          key={k}
          className="rounded bg-[var(--surface-raised)] border border-[var(--line)] px-1 py-0.5 font-mono-tabular text-[0.9em] text-[var(--ink-primary)]"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return <React.Fragment key={k}>{part}</React.Fragment>;
  });
};

export const InlineMathText: React.FC<{ text: string }> = ({ text }) => {
  if (!text) return null;
  const boldBlocks = text.split(/(\*\*[^*\n]+?\*\*)/g);
  return (
    <>
      {boldBlocks.map((blk, bIdx) => {
        if (blk.startsWith('**') && blk.endsWith('**') && blk.length > 4) {
          return (
            <strong key={bIdx} className="font-semibold text-[var(--ink-primary)]">
              {renderInlineMathSegment(blk.slice(2, -2), `b${bIdx}`)}
            </strong>
          );
        }
        return <React.Fragment key={bIdx}>{renderInlineMathSegment(blk, `t${bIdx}`)}</React.Fragment>;
      })}
    </>
  );
};

interface StudyNotesPanelProps {
  sessionId: string;
  recordDate: string;
  studyNotes?: StudyNotes;
  studyVersions?: StudyNotes[];
  activeVersionNo?: number;
  sessionMedia?: SessionMediaItem[];
  mergedSources?: MergedSourceEntry[];
  subjectName?: string;
  knownSubjects?: string[];
  vocabTermSet?: Set<string>;
  generating: boolean;
  activeTimeMs: number;
  onGenerateStudy: (subjectOverride?: string, templateOverride?: string) => void;
  onSwitchVersion: (versionNo: number) => void;
  onUpdateSubject: (newSubject: string) => void;
  onAddVocabItem: (item: StudyGlossaryItem, subject: string, sessionId: string, recordDate: string) => void;
  onBatchAddVocab: (items: StudyGlossaryItem[], subject: string, sessionId: string, recordDate: string) => void;
  onUploadBoardMedia?: (files: File[]) => Promise<void>;
  onDeleteBoardMedia?: (mediaId: number) => void;
  onSeekMs: (ms: number) => void;
  onExportStudyMd: () => void;
  onToast: (msg: string) => void;
}

const DEFAULT_SUBJECT_SUGGESTIONS = ['线性代数', '大学英语四级', '工程力学', '机械制图'];

const TEMPLATE_OPTIONS = [
  { value: '', label: '按科目自动匹配规范' },
  { value: 'bilingual_stem', label: '外教双语理工规范（双语力学 / 双语数理）' },
  { value: 'math_physics', label: '数理推导规范（线代 / 高数 / 物理）' },
  { value: 'language', label: '外语精听与词汇规范（英语 / 法语）' },
  { value: 'engineering', label: '工科制图与电路实操规范' },
  { value: 'theory_general', label: '理论通识速背规范' },
];

export const StudyNotesPanel: React.FC<StudyNotesPanelProps> = ({
  sessionId,
  recordDate,
  studyNotes,
  studyVersions = [],
  activeVersionNo = 1,
  sessionMedia = [],
  mergedSources = [],
  subjectName,
  knownSubjects = [],
  vocabTermSet = new Set(),
  generating,
  activeTimeMs,
  onGenerateStudy,
  onSwitchVersion,
  onUpdateSubject,
  onAddVocabItem,
  onBatchAddVocab,
  onUploadBoardMedia,
  onDeleteBoardMedia,
  onSeekMs,
  onExportStudyMd,
  onToast,
}) => {
  const hasNotes = Boolean(
    studyNotes &&
      (studyNotes.schema ||
        studyNotes.one_line_takeaway ||
        (studyNotes.exam_signals && studyNotes.exam_signals.length > 0))
  );

  const effectiveSubject = (subjectName || studyNotes?.subject_name || '').trim() || '未分类课程';
  const effectiveTemplate = (studyNotes?.subject_template || '').trim() || 'math_physics';
  const isLanguageTpl = effectiveTemplate === 'language';
  const isTheoryTpl = effectiveTemplate === 'theory_general';
  const isEngTpl = effectiveTemplate === 'engineering';

  const [editingSubj, setEditingSubj] = useState(false);
  const [subjDraft, setSubjDraft] = useState(effectiveSubject);
  const [backfillSubj, setBackfillSubj] = useState(subjectName || '');
  const [chosenTpl, setChosenTpl] = useState('');
  const [reGenConfigOpen, setReGenConfigOpen] = useState(false);
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);
  const [lightboxMedia, setLightboxMedia] = useState<SessionMediaItem | null>(null);

  const mergedSuggestions = Array.from(new Set([...knownSubjects, ...DEFAULT_SUBJECT_SUGGESTIONS])).slice(0, 6);

  const glossary = studyNotes?.bilingual_glossary || [];
  const uncollectedGlossary = useMemo(
    () => glossary.filter((g) => !vocabTermSet.has(g.term.trim().toLowerCase())),
    [glossary, vocabTermSet]
  );

  if (!hasNotes) {
    return (
      <div className="space-y-5 pt-2">
        <div className="space-y-2">
          <h2 className="dt-section-title">提炼学习讲义</h2>
          <p className="text-[14px] leading-[22px] text-[var(--ink-secondary)] max-w-[560px]">
            两路视角并行扫描（严审考点防漏 + 结构拆解），再比对融合成一份讲义，并按科目套用对应结构——英语不出公式例题，改出精听拆解和可收入单词本的词组。
          </p>
        </div>

        <div className="space-y-2">
          <label className="block dt-eyebrow">所属科目（留空自动判断）</label>
          <div className="flex flex-wrap gap-1.5">
            {mergedSuggestions.map((sb) => (
              <button
                key={sb}
                type="button"
                onClick={() => setBackfillSubj(sb)}
                className={`h-7 rounded-md px-2.5 text-[12px] cursor-pointer transition-colors ${
                  backfillSubj === sb
                    ? 'bg-[var(--ink-primary)] text-[var(--bg-canvas)]'
                    : 'text-[var(--ink-secondary)] shadow-[inset_0_0_0_1px_var(--line-strong)] hover:bg-[var(--surface-hover)]'
                }`}
              >
                {sb}
              </button>
            ))}
          </div>
          <input
            type="text"
            value={backfillSubj}
            onChange={(e) => setBackfillSubj(e.target.value)}
            placeholder="例如：线性代数 / 大学英语四级 / 工程力学 / 机械制图"
            className="w-full max-w-[420px] h-9 rounded-lg bg-[var(--surface-1)] px-3 text-[13px] placeholder:text-[var(--ink-4)] focus:outline-none focus:shadow-[inset_0_0_0_1px_var(--accent)]"
          />
        </div>

        <div className="space-y-2 max-w-[420px]">
          <label className="block dt-eyebrow">讲义结构</label>
          <CustomSelect value={chosenTpl} onChange={setChosenTpl} options={TEMPLATE_OPTIONS} />
        </div>

        <button
          type="button"
          disabled={generating}
          onClick={() => onGenerateStudy(backfillSubj.trim(), chosenTpl)}
          className="btn-primary"
        >
          {generating ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
          <span>{generating ? '正在双路提炼并比对…' : '开始提炼讲义'}</span>
        </button>
      </div>
    );
  }

  const signals = studyNotes?.exam_signals || [];
  const formulas = isLanguageTpl || isTheoryTpl ? [] : studyNotes?.formulas_and_theorems || [];
  const examples = isLanguageTpl || isTheoryTpl ? [] : studyNotes?.worked_examples || [];
  const passages = studyNotes?.language_passages || [];
  const assignments = studyNotes?.assignments_and_deadlines || [];
  const chapters = studyNotes?.study_chapters || [];

  let activeChIdx = -1;
  for (let i = 0; i < chapters.length; i++) {
    if (activeTimeMs >= chapters[i].start_ms - 500) activeChIdx = i;
  }

  const signalHeaderLabel = isLanguageTpl
    ? '得分技巧与防坑'
    : isEngTpl
    ? '规范硬规矩与扣分点'
    : isTheoryTpl
    ? '必背概念'
    : '必考与防坑';

  const versionList =
    studyVersions.length > 0 ? studyVersions : [{ ...studyNotes, version_no: 1, version_label: 'V1' }];

  const TimeAnchor: React.FC<{ ms: number; label: string }> = ({ ms, label }) => (
    <button
      type="button"
      onClick={() => onSeekMs(ms)}
      title="回听课堂原声"
      data-playing={activeTimeMs >= ms && activeTimeMs < ms + 4000 ? 'true' : undefined}
      className="time-anchor shrink-0"
    >
      {label}
    </button>
  );

  const SectionTitle: React.FC<{ title: string; count?: number; right?: React.ReactNode }> = ({ title, count, right }) => (
    <div className="flex items-baseline justify-between gap-3 mb-3">
      <h3 className="dt-section-title flex items-baseline">
        {title}
        {count !== undefined && <span className="dt-count">{count}</span>}
      </h3>
      {right}
    </div>
  );

  return (
    <div className="space-y-10">
      {/* 科目 · 版本 · 新版本 / 导出：合成一行安静的工具条 */}
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 -mt-1">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px] text-[var(--ink-tertiary)]">
          {editingSubj ? (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (subjDraft.trim()) onUpdateSubject(subjDraft.trim());
                setEditingSubj(false);
              }}
            >
              <input
                type="text"
                autoFocus
                value={subjDraft}
                onChange={(e) => setSubjDraft(e.target.value)}
                onBlur={() => {
                  if (subjDraft.trim() && subjDraft.trim() !== effectiveSubject) {
                    onUpdateSubject(subjDraft.trim());
                  }
                  setEditingSubj(false);
                }}
                className="w-36 h-7 rounded-md bg-[var(--surface-1)] px-2 text-[12px] text-[var(--ink-primary)] focus:outline-none focus:shadow-[inset_0_0_0_1px_var(--accent)]"
              />
            </form>
          ) : (
            <button
              type="button"
              onClick={() => {
                setSubjDraft(effectiveSubject);
                setEditingSubj(true);
              }}
              title="修改归属科目"
              className="group inline-flex items-center gap-1 h-7 -ml-1.5 px-1.5 rounded-md hover:bg-[var(--surface-hover)] hover:text-[var(--ink-primary)] cursor-pointer"
            >
              <span>{effectiveSubject}</span>
              <Edit3 className="w-3 h-3 opacity-0 group-hover:opacity-70 transition-opacity" />
            </button>
          )}
          <span className="text-[var(--ink-4)]">·</span>
          <span className="inline-flex items-center gap-0.5" role="tablist" aria-label="讲义版本">
            {versionList.map((ver) => {
              const vNo = ver.version_no || 1;
              const isActive = vNo === activeVersionNo;
              return (
                <button
                  key={vNo}
                  type="button"
                  role="tab"
                  aria-selected={isActive}
                  onClick={() => onSwitchVersion(vNo)}
                  title={ver.updated_at ? `生成于 ${ver.updated_at}` : ''}
                  className={`h-6 px-1.5 rounded-md font-mono-tabular cursor-pointer transition-colors ${
                    isActive
                      ? 'bg-[var(--surface-selected)] text-[var(--ink-primary)] font-medium'
                      : 'hover:bg-[var(--surface-hover)] hover:text-[var(--ink-primary)]'
                  }`}
                >
                  {`V${vNo}`}
                </button>
              );
            })}
          </span>
        </div>

        <div className="flex items-center gap-1 -mr-2">
          <button
            type="button"
            disabled={generating}
            onClick={() => setReGenConfigOpen((p) => !p)}
            title="保留当前版本，再提炼一份新版本"
            className="btn-ghost !h-7 !text-[12px]"
          >
            {generating ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Plus className="w-3.5 h-3.5" />}
            <span>{generating ? '提炼中…' : '重提新版本'}</span>
          </button>
        </div>
      </div>

      {reGenConfigOpen && (
        <div className="-mt-6 rounded-2xl bg-[var(--surface-1)] p-4 space-y-2.5 max-w-[440px]">
          <div className="text-[12px] text-[var(--ink-secondary)]">
            新建 V{(studyVersions[studyVersions.length - 1]?.version_no || 1) + 1}，原有历史版本完整保留
          </div>
          <CustomSelect value={chosenTpl || effectiveTemplate} onChange={setChosenTpl} options={TEMPLATE_OPTIONS.slice(1)} />
          <div className="flex gap-2">
            <button
              type="button"
              disabled={generating}
              onClick={() => {
                setReGenConfigOpen(false);
                onGenerateStudy(effectiveSubject, chosenTpl || effectiveTemplate);
              }}
              className="btn-primary !h-7 !text-[12px]"
            >
              <Sparkles className="w-3.5 h-3.5" />
              <span>开始生成</span>
            </button>
            <button type="button" onClick={() => setReGenConfigOpen(false)} className="btn-ghost !h-7 !text-[12px]">
              取消
            </button>
          </div>
        </div>
      )}

      {/* 外部 Agent 精修与双源核验栏 */}
      {studyNotes?.quality_audit && (
        <section className="rounded-2xl bg-[var(--surface-1)] border border-[var(--line)] p-4 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1 rounded-full bg-[var(--accent-tint)] px-2.5 py-0.5 text-[11.5px] font-semibold text-[var(--accent-ink)]">
                <Sparkles className="w-3 h-3" />
                <span>{studyNotes.synthesis_mode || '外部 Agent 精修定稿'}</span>
              </span>
              {studyNotes.quality_audit.cross_verified_session_id && (
                <span className="rounded-full bg-emerald-500/14 px-2.5 py-0.5 text-[11.5px] font-medium text-emerald-700 dark:text-emerald-300">
                  双机位录音交叉核验
                </span>
              )}
              {(studyNotes.quality_audit.corrected_segment_count || 0) > 0 && (
                <span className="rounded-full bg-[var(--surface-raised)] px-2 py-0.5 text-[11px] font-mono-tabular text-[var(--ink-secondary)]">
                  已校订 {studyNotes.quality_audit.corrected_segment_count} 处转写
                </span>
              )}
              {mergedSources.length > 0 && (
                <span className="rounded-full bg-[var(--surface-raised)] px-2 py-0.5 text-[11px] text-[var(--ink-secondary)]">
                  已合并划一 {mergedSources.length} 场备份音轨
                </span>
              )}
            </div>
          </div>

          {studyNotes.quality_audit.asr_quality_note && (
            <p className="text-[12.5px] leading-[20px] text-[var(--ink-secondary)]">
              {studyNotes.quality_audit.asr_quality_note}
            </p>
          )}

          {studyNotes.quality_audit.uncertain_ranges && studyNotes.quality_audit.uncertain_ranges.length > 0 && (
            <div className="pt-1.5 border-t border-[var(--line)] space-y-1">
              <div className="text-[11.5px] font-medium text-[var(--warn)]">环境杂音较大需结合板书留意处：</div>
              {studyNotes.quality_audit.uncertain_ranges.map((u, idx) => {
                const parts = u.time_label.split(':').map((x) => Number(x) || 0);
                const seekMs =
                  parts.length === 3
                    ? (parts[0] * 3600 + parts[1] * 60 + parts[2]) * 1000
                    : parts.length === 2
                    ? (parts[0] * 60 + parts[1]) * 1000
                    : 0;
                return (
                  <div key={idx} className="flex items-baseline gap-2 text-[12px] text-[var(--ink-secondary)]">
                    <TimeAnchor ms={seekMs} label={u.time_label} />
                    <span>{u.note}</span>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      )}

      {/* 讲义目录速跳胶囊栏 (Compact Single-Row Sticky Jump Bar) */}
      <nav
        aria-label="讲义分区速跳"
        className="sticky top-0 z-10 -mx-1 px-1 py-2 bg-[var(--bg-canvas)]/92 backdrop-blur-md border-b border-[var(--line)] flex items-center gap-1.5 overflow-x-auto no-scrollbar"
      >
        {[
          { id: 'sn-takeaway', label: isLanguageTpl ? '本节主线' : '核心主线', show: Boolean(studyNotes?.one_line_takeaway) },
          { id: 'sn-board', label: `板书 (${sessionMedia.length})`, show: sessionMedia.length > 0 },
          { id: 'sn-assign', label: `考核通知 (${assignments.length})`, show: assignments.length > 0 },
          { id: 'sn-signals', label: `${signalHeaderLabel} (${signals.length})`, show: signals.length > 0 },
          { id: 'sn-passages', label: `${isLanguageTpl ? '精听语篇' : '理论模块'} (${passages.length})`, show: passages.length > 0 },
          { id: 'sn-formulas', label: `核心公式 (${formulas.length})`, show: formulas.length > 0 },
          { id: 'sn-examples', label: `${isEngTpl ? '实操流程' : '例题精解'} (${examples.length})`, show: examples.length > 0 },
          { id: 'sn-glossary', label: `词汇短语 (${glossary.length})`, show: glossary.length > 0 },
          { id: 'sn-chapters', label: `课堂脉络 (${chapters.length})`, show: chapters.length > 0 },
        ]
          .filter((x) => x.show)
          .map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => document.getElementById(item.id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
              className="shrink-0 h-7 px-2.5 rounded-lg bg-[var(--surface-1)] hover:bg-[var(--accent-tint)] text-[12px] font-medium text-[var(--ink-secondary)] hover:text-[var(--accent-ink)] transition-colors cursor-pointer"
            >
              {item.label}
            </button>
          ))}
      </nav>

      {/* 一句话：引文高亮条 */}
      {studyNotes?.one_line_takeaway && (
        <section id="sn-takeaway" className="scroll-mt-14">
          <SectionTitle title={isLanguageTpl ? '本节主线' : '一句话核心'} />
          <div className="rounded-2xl border border-[var(--line)] bg-[var(--accent-tint)]/55 px-5 py-4 text-[15.5px] leading-[27px] tracking-[0.01em] text-[var(--ink-primary)]">
            <InlineMathText text={studyNotes.one_line_takeaway} />
          </div>
        </section>
      )}

      {/* 板书 */}
      {sessionMedia.length > 0 && (
        <section id="sn-board" className="scroll-mt-14">
          <SectionTitle title="板书" count={sessionMedia.length} />
          <div className="grid grid-cols-2 gap-x-4 gap-y-4">
            {sessionMedia.map((m) => (
              <figure key={m.id} className="group space-y-1.5">
                <img
                  src={`/api/sessions/${encodeURIComponent(sessionId)}/media/${m.id}/file`}
                  alt={m.caption}
                  onClick={() => setLightboxMedia(m)}
                  className="w-full aspect-[4/3] object-cover rounded-lg cursor-zoom-in bg-[var(--surface-1)]"
                />
                <figcaption className="flex items-center justify-between gap-2">
                  <span className="truncate text-[12px] text-[var(--ink-secondary)]">{m.caption}</span>
                  <span className="flex items-center gap-1 shrink-0">
                    <TimeAnchor ms={m.offset_ms} label={m.time_label} />
                    {onDeleteBoardMedia && (
                      <button
                        type="button"
                        onClick={() => onDeleteBoardMedia(m.id)}
                        aria-label="删除这张板书"
                        className="hover-reveal p-0.5 text-[var(--ink-tertiary)] hover:text-[var(--danger)] cursor-pointer"
                      >
                        <Trash2 className="w-3 h-3" />
                      </button>
                    )}
                  </span>
                </figcaption>
              </figure>
            ))}
          </div>
        </section>
      )}

      {lightboxMedia && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={lightboxMedia.caption || '课堂板书大图'}
          tabIndex={-1}
          ref={(el) => el?.focus()}
          onKeyDown={(e) => {
            if (e.key === 'Escape') {
              e.stopPropagation();
              setLightboxMedia(null);
            }
          }}
          onClick={() => setLightboxMedia(null)}
          className="fixed inset-0 z-[150] bg-black/70 backdrop-blur-sm flex items-center justify-center p-6 focus:outline-none"
        >
          <div onClick={(e) => e.stopPropagation()} className="max-w-4xl w-full rounded-2xl dt-float p-3 space-y-2">
            <div className="flex items-center justify-between px-1">
              <div className="text-[13px] text-[var(--ink-primary)]">
                <span className="font-mono-tabular text-[var(--ink-tertiary)] mr-2">{lightboxMedia.time_label}</span>
                {lightboxMedia.caption}
              </div>
              <button type="button" aria-label="关闭大图" onClick={() => setLightboxMedia(null)} className="btn-icon">
                <X className="w-4 h-4" />
              </button>
            </div>
            <img
              src={`/api/sessions/${encodeURIComponent(sessionId)}/media/${lightboxMedia.id}/file`}
              alt={lightboxMedia.caption || '课堂板书配图'}
              className="max-h-[72dvh] mx-auto rounded-lg object-contain"
            />
          </div>
        </div>
      )}

      {/* 作业与考核 */}
      {assignments.length > 0 && (
        <section id="sn-assign" className="scroll-mt-14">
          <SectionTitle title="作业与考核" count={assignments.length} />
          <div className="rounded-2xl border border-[var(--line)] bg-[var(--surface-1)] divide-y divide-[var(--line)]">
            {assignments.map((a, idx) => (
              <div
                key={idx}
                className="px-4 py-3.5 grid grid-cols-[92px_minmax(0,1fr)_auto] gap-x-3 items-start"
              >
                <span className="inline-flex items-center rounded-md bg-[var(--warn-tint)] px-2 py-0.5 text-[11.5px] leading-[18px] font-medium text-[var(--warn)] w-fit">
                  {a.deadline || '课堂要求'}
                </span>
                <span className="text-[14px] leading-[22px] text-[var(--ink-primary)]">
                  <InlineMathText text={a.task} />
                </span>
                <span className="pt-0.5">
                  <TimeAnchor ms={a.start_ms} label={a.time_label} />
                </span>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* 必考与防坑 */}
      {signals.length > 0 && (
        <section id="sn-signals" className="scroll-mt-14">
          <SectionTitle title={signalHeaderLabel} count={signals.length} />
          <div className="rounded-2xl border border-[var(--line)] bg-[var(--surface-1)] divide-y divide-[var(--line)]">
            {signals.map((sig, idx) => (
              <div
                key={idx}
                className="px-4 py-4 grid grid-cols-[68px_minmax(0,1fr)_auto] gap-x-3 items-start"
              >
                <CuteWordSticker
                  text={sig.importance}
                  tone={
                    sig.importance === '必考'
                      ? 'danger'
                      : sig.importance === '高频'
                      ? 'amber'
                      : 'accent'
                  }
                  compact
                  className="mt-0.5"
                />
                <div className="min-w-0 space-y-2 pt-0.5">
                  <div className="text-[14.5px] leading-[23px] font-medium text-[var(--ink-primary)]">
                    <InlineMathText text={sig.point} />
                    {sig.source_ref && (
                      <span className="ml-2 inline-flex items-center rounded-md bg-[var(--surface-raised)] border border-[var(--line)] px-1.5 py-0.5 text-[11px] font-normal font-mono-tabular text-[var(--ink-secondary)] align-middle">
                        {sig.source_ref}
                      </span>
                    )}
                  </div>
                  {sig.pitfall && (
                    <div className="rounded-xl bg-[var(--surface-raised)] border border-[var(--line)] px-3 py-2 text-[13px] leading-[21px] text-[var(--ink-secondary)]">
                      <span className="dt-cute-inline-tag mr-1.5">防坑</span>
                      <InlineMathText text={sig.pitfall} />
                    </div>
                  )}
                </div>
                <span className="pt-0.5">
                  <TimeAnchor ms={sig.start_ms} label={sig.time_label} />
                </span>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* 语篇 / 理论模块 */}
      {passages.length > 0 && (
        <section id="sn-passages" className="scroll-mt-14">
          <SectionTitle title={isLanguageTpl ? '精听语篇' : '理论模块'} count={passages.length} />
          <div className="space-y-3.5">
            {passages.map((psg, idx) => (
              <article
                key={idx}
                className="rounded-2xl border border-[var(--line)] bg-[var(--surface-1)] p-4 sm:p-5 space-y-2"
              >
                <div className="flex items-baseline justify-between gap-3">
                  <span className="text-[15px] leading-[22px] font-semibold text-[var(--ink-primary)]">
                    <span className="font-mono-tabular text-[var(--accent-ink)] font-semibold mr-2">
                      {String(idx + 1).padStart(2, '0')}
                    </span>
                    <InlineMathText text={psg.topic} />
                  </span>
                  <TimeAnchor ms={psg.start_ms} label={psg.time_label} />
                </div>
                {psg.key_takeaway && (
                  <p className="text-[14px] leading-[23px] text-[var(--ink-secondary)]">
                    <InlineMathText text={psg.key_takeaway} />
                  </p>
                )}
                {psg.listening_trap && (
                  <div className="rounded-xl bg-[var(--danger-tint)]/45 px-3 py-2 text-[13px] leading-[21px] text-[var(--ink-primary)]">
                    <span className="font-semibold text-[var(--danger)] mr-1.5">{isLanguageTpl ? '易漏听' : '易混淆'}：</span>
                    <InlineMathText text={psg.listening_trap} />
                  </div>
                )}
              </article>
            ))}
          </div>
        </section>
      )}

      {/* 核心公式卡片组 */}
      {formulas.length > 0 && (
        <section id="sn-formulas" className="scroll-mt-14">
          <SectionTitle title="核心公式与定理" count={formulas.length} />
          <div className="space-y-4">
            {formulas.map((fm, idx) => (
              <article
                key={idx}
                className="group rounded-2xl border border-[var(--line)] bg-[var(--surface-1)] p-4 sm:p-5 space-y-3"
              >
                <div className="flex items-baseline justify-between gap-3">
                  <span className="flex flex-wrap items-center gap-2 text-[15px] leading-[22px] font-semibold text-[var(--ink-primary)]">
                    <span className="inline-flex items-center justify-center rounded-md bg-[var(--accent-tint)] px-1.5 py-0.5 font-mono-tabular text-[11px] font-semibold text-[var(--accent-ink)]">
                      F{String(idx + 1).padStart(2, '0')}
                    </span>
                    <span>
                      <InlineMathText text={fm.name} />
                    </span>
                    {fm.source_ref && (
                      <span className="rounded-md bg-[var(--surface-raised)] border border-[var(--line)] px-1.5 py-0.5 text-[11px] font-normal font-mono-tabular text-[var(--ink-secondary)]">
                        {fm.source_ref}
                      </span>
                    )}
                  </span>
                  <span className="flex items-center gap-2 shrink-0">
                    {fm.latex && (
                      <button
                        type="button"
                        onClick={() => {
                          navigator.clipboard?.writeText(fm.latex);
                          setCopiedIdx(idx);
                          onToast('已复制 LaTeX 公式源码');
                          window.setTimeout(() => setCopiedIdx(null), 1800);
                        }}
                        title="复制 LaTeX"
                        aria-label="复制 LaTeX"
                        className="hover-reveal p-0.5 text-[var(--ink-tertiary)] hover:text-[var(--ink-primary)] cursor-pointer"
                      >
                        {copiedIdx === idx ? <Check className="w-3.5 h-3.5 text-[var(--accent-ink)]" /> : <Copy className="w-3.5 h-3.5" />}
                      </button>
                    )}
                    <TimeAnchor ms={fm.start_ms} label={fm.time_label} />
                  </span>
                </div>
                {fm.latex && (
                  <div className="rounded-xl border border-[var(--line)] bg-[var(--surface-raised)] px-4 py-4 text-center text-[17px] overflow-x-auto">
                    <KatexBlock latex={fm.latex} displayMode />
                  </div>
                )}
                {(fm.condition || fm.usage) && (
                  <div className="space-y-1.5 pt-0.5 text-[13.5px] leading-[22px]">
                    {fm.condition && (
                      <p className="text-[var(--ink-secondary)]">
                        <span className="font-semibold text-[var(--ink-primary)]">适用前提：</span>
                        <InlineMathText text={fm.condition} />
                      </p>
                    )}
                    {fm.usage && (
                      <p className="text-[var(--ink-secondary)]">
                        <span className="font-semibold text-[var(--ink-primary)]">解题套路：</span>
                        <InlineMathText text={fm.usage} />
                      </p>
                    )}
                  </div>
                )}
              </article>
            ))}
          </div>
        </section>
      )}

      {/* 例题 / 实操流程卡片组 */}
      {examples.length > 0 && (
        <section id="sn-examples" className="scroll-mt-14">
          <SectionTitle title={isEngTpl ? '实操流程' : '例题精解'} count={examples.length} />
          <div className="space-y-4">
            {examples.map((ex, idx) => (
              <article
                key={idx}
                className="rounded-2xl border border-[var(--line)] bg-[var(--surface-1)] p-4 sm:p-5 space-y-3.5"
              >
                <div className="flex items-baseline justify-between gap-3 border-b border-[var(--line)] pb-2.5">
                  <div className="text-[15px] leading-[23px] font-semibold text-[var(--ink-primary)]">
                    <span className="inline-flex items-center justify-center rounded-md bg-[var(--accent-tint)] px-1.5 py-0.5 font-mono-tabular text-[11.5px] font-semibold text-[var(--accent-ink)] mr-2 align-middle">
                      {isEngTpl ? `流程 ${idx + 1}` : `例 ${String(idx + 1).padStart(2, '0')}`}
                    </span>
                    <InlineMathText text={ex.problem} />
                    {ex.source_ref && (
                      <span className="ml-2 inline-flex items-center rounded-md bg-[var(--surface-raised)] border border-[var(--line)] px-1.5 py-0.5 text-[11px] font-normal font-mono-tabular text-[var(--ink-secondary)] align-middle">
                        {ex.source_ref}
                      </span>
                    )}
                  </div>
                  <TimeAnchor ms={ex.start_ms} label={ex.time_label} />
                </div>
                {ex.steps.length > 0 && (
                  <ol className="space-y-2">
                    {ex.steps.map((st, sIdx) => (
                      <li key={sIdx} className="grid grid-cols-[24px_minmax(0,1fr)] items-baseline text-[14px] leading-[23px] text-[var(--ink-secondary)]">
                        <span className="inline-flex items-center justify-center w-5 h-5 rounded-full bg-[var(--surface-raised)] border border-[var(--line)] font-mono-tabular text-[11px] font-semibold text-[var(--ink-secondary)]">
                          {sIdx + 1}
                        </span>
                        <span>
                          <InlineMathText text={st.replace(/^步骤\s*\d+[：:]\s*/, '')} />
                        </span>
                      </li>
                    ))}
                  </ol>
                )}
                {ex.key_trap && (
                  <div className="rounded-xl bg-[var(--danger-tint)]/45 px-3.5 py-2.5 text-[13px] leading-[21px] text-[var(--ink-primary)]">
                    <span className="font-semibold text-[var(--danger)] mr-1.5">防翻车提醒：</span>
                    <InlineMathText text={ex.key_trap} />
                  </div>
                )}
              </article>
            ))}
          </div>
        </section>
      )}

      {/* 词汇与短语 */}
      {glossary.length > 0 && (
        <section id="sn-glossary" className="scroll-mt-14">
          <SectionTitle
            title="词汇与短语"
            count={glossary.length}
            right={
              uncollectedGlossary.length > 0 ? (
                <button
                  type="button"
                  onClick={() => onBatchAddVocab(uncollectedGlossary, effectiveSubject, sessionId, recordDate)}
                  className="btn-ghost !h-7 -mr-2 !text-[12px]"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>全部收入单词本</span>
                  <span className="font-mono-tabular text-[var(--ink-tertiary)]">{uncollectedGlossary.length}</span>
                </button>
              ) : undefined
            }
          />
          <div className="dt-group">
            {glossary.map((g, idx) => {
              const collected = vocabTermSet.has(g.term.trim().toLowerCase());
              return (
                <div
                  key={idx}
                  className="dt-group-row group py-3 flex items-start justify-between gap-3"
                >
                  <div className="min-w-0 flex-1 space-y-0.5">
                    <div className="flex flex-wrap items-baseline gap-x-2">
                      <span className="text-[15px] leading-[22px] font-semibold text-[var(--ink-primary)]">{g.term}</span>
                      {g.phonetic && <span className="text-[12px] text-[var(--ink-tertiary)]">{g.phonetic}</span>}
                      {g.lang_note && <span className="text-[12px] text-[var(--ink-tertiary)]">{g.lang_note}</span>}
                    </div>
                    <div className="text-[14px] leading-[22px] text-[var(--ink-secondary)]">{g.meaning}</div>
                    {g.collocation && (
                      <div className="text-[13px] leading-[21px] text-[var(--ink-secondary)]">{g.collocation}</div>
                    )}
                    {g.context_sentence && (
                      <div className="text-[13px] leading-[21px] text-[var(--ink-tertiary)]">{g.context_sentence}</div>
                    )}
                  </div>
                  <div className="flex items-center gap-2 shrink-0 pt-0.5">
                    <TimeAnchor ms={g.start_ms} label={g.time_label} />
                    <button
                      type="button"
                      disabled={collected}
                      onClick={() => onAddVocabItem(g, effectiveSubject, sessionId, recordDate)}
                      title={collected ? '已收录进单词本' : '加入单词本'}
                      aria-label={collected ? `已收录 ${g.term}` : `将 ${g.term} 加入单词本`}
                      className={`w-6 h-6 rounded-md flex items-center justify-center transition-colors ${
                        collected
                          ? 'text-[var(--accent-ink)] cursor-default'
                          : 'text-[var(--ink-tertiary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink-primary)] cursor-pointer'
                      }`}
                    >
                      {collected ? <Check className="w-3.5 h-3.5" /> : <Plus className="w-3.5 h-3.5" />}
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* 课堂脉络 */}
      {chapters.length > 0 && (
        <section id="sn-chapters" className="scroll-mt-14">
          <SectionTitle title="课堂脉络" count={chapters.length} />
          <div className="rounded-2xl border border-[var(--line)] bg-[var(--surface-1)] p-2 space-y-0.5">
            {chapters.map((ch, idx) => {
              const isCur = idx === activeChIdx;
              return (
                <button
                  key={idx}
                  type="button"
                  onClick={() => onSeekMs(ch.start_ms)}
                  className={`relative w-full text-left grid grid-cols-[68px_minmax(0,1fr)] gap-x-3 rounded-xl px-3 py-2.5 transition-colors cursor-pointer ${
                    isCur ? 'bg-[var(--accent-tint)]' : 'hover:bg-[var(--surface-hover)]'
                  }`}
                >
                  <span
                    className={`font-mono-tabular text-[12px] leading-[22px] font-medium ${
                      isCur ? 'text-[var(--accent-ink)]' : 'text-[var(--ink-tertiary)]'
                    }`}
                  >
                    {ch.time_label}
                  </span>
                  <span className="min-w-0 space-y-0.5">
                    <span className="block text-[14px] leading-[22px] font-semibold text-[var(--ink-primary)]">
                      <InlineMathText text={ch.title} />
                    </span>
                    {ch.summary && (
                      <span className="block text-[13px] leading-[21px] text-[var(--ink-secondary)]">
                        <InlineMathText text={ch.summary} />
                      </span>
                    )}
                  </span>
                </button>
              );
            })}
          </div>
        </section>
      )}
    </div>
  );
};
