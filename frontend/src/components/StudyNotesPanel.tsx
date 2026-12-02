import React, { useMemo, useState } from 'react';
import katex from 'katex';
import 'katex/dist/katex.min.css';
import {
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  Edit3,
  Eye,
  Loader2,
  Plus,
  RotateCcw,
  Sparkles,
  Trash2,
  Volume2,
  X,
} from 'lucide-react';
import {
  MergedSourceEntry,
  SessionMediaItem,
  StudyGlossaryItem,
  StudyNotes,
  StudyVariantDrill,
  TextbookComparisonCase,
  TextbookDerivationStep,
} from '../types';
import { CustomSelect } from './CustomSelect';

const REDUNDANT_LABEL_RE =
  /^(?:\*\*)?\s*(?:核心问题|最终结论|结论|物理判断|物理检验|易错点|易错辨析|防错要点|校对说明|教师备注|课堂补充备注)\s*(?:\*\*)?\s*[：:]\s*/;

export const stripRedundantPrefix = (raw?: string): string => {
  let s = (raw || '').trim();
  while (s) {
    const next = s.replace(REDUNDANT_LABEL_RE, '').trim();
    if (next === s) break;
    s = next;
  }
  return s;
};

export const KatexBlock: React.FC<{ latex: string; displayMode?: boolean }> = ({
  latex,
  displayMode = true,
}) => {
  const clean = (latex || '')
    .trim()
    .replace(/^\$\$|\$\$$/g, '')
    .replace(/^\\\[|\\\]$/g, '')
    .replace(/^\$|\$$/g, '')
    .trim();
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
            ? 'block overflow-x-auto py-0.5 text-[var(--ink-primary)]'
            : 'katex-inline-chip'
        }
        dangerouslySetInnerHTML={{ __html: html }}
      />
    );
  } catch {
    return <code className="font-mono-tabular text-xs">{clean}</code>;
  }
};

const INLINE_TOKEN_RE = /(\$[^$\n]+\$|\\\([\s\S]*?\\\)|`[^`\n]+`)/g;

const renderRestoredSegment = (
  segment: string,
  tokens: React.ReactNode[],
  keyPrefix: string
): React.ReactNode => {
  const parts = segment.split(/(\x00DTTOK\d+\x00)/g);
  return parts.map((p, idx) => {
    const m = p.match(/^\x00DTTOK(\d+)\x00$/);
    if (m) {
      const tIdx = Number(m[1]);
      return <React.Fragment key={`${keyPrefix}-tk-${idx}`}>{tokens[tIdx]}</React.Fragment>;
    }
    return <React.Fragment key={`${keyPrefix}-tx-${idx}`}>{p}</React.Fragment>;
  });
};

export const InlineMathText: React.FC<{ text: string }> = ({ text }) => {
  if (!text) return null;
  const tokens: React.ReactNode[] = [];
  const stashed = text.replace(INLINE_TOKEN_RE, (match) => {
    const idx = tokens.length;
    if (match.startsWith('$') && match.endsWith('$') && match.length > 2) {
      tokens.push(<KatexBlock key={`m-${idx}`} latex={match.slice(1, -1)} displayMode={false} />);
    } else if (match.startsWith('\\(') && match.endsWith('\\)') && match.length > 4) {
      tokens.push(<KatexBlock key={`m-${idx}`} latex={match.slice(2, -2)} displayMode={false} />);
    } else if (match.startsWith('`') && match.endsWith('`') && match.length > 2) {
      tokens.push(
        <code
          key={`c-${idx}`}
          className="rounded bg-[var(--surface-raised)] border border-[var(--line)] px-1.5 py-0.5 font-mono-tabular text-[0.88em] text-[var(--ink-primary)]"
        >
          {match.slice(1, -1)}
        </code>
      );
    } else {
      tokens.push(match);
    }
    return `\x00DTTOK${idx}\x00`;
  });

  const boldParts = stashed.split(/(\*\*[\s\S]+?\*\*)/g);
  return (
    <>
      {boldParts.map((blk, bIdx) => {
        if (blk.startsWith('**') && blk.endsWith('**') && blk.length > 4) {
          return (
            <strong key={bIdx} className="font-semibold text-[var(--ink-primary)]">
              {renderRestoredSegment(blk.slice(2, -2), tokens, `b${bIdx}`)}
            </strong>
          );
        }
        return <React.Fragment key={bIdx}>{renderRestoredSegment(blk, tokens, `t${bIdx}`)}</React.Fragment>;
      })}
    </>
  );
};

export const MathProseBlock: React.FC<{
  text?: string;
  className?: string;
}> = ({ text, className = 'dt-tb-prose' }) => {
  if (!text || !text.trim()) return null;
  const segments = text.split(/(\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\])/g);
  return (
    <div className="space-y-2.5">
      {segments.map((seg, idx) => {
        const trimmed = seg.trim();
        if (!trimmed) return null;
        if (
          (trimmed.startsWith('$$') && trimmed.endsWith('$$') && trimmed.length > 4) ||
          (trimmed.startsWith('\\[') && trimmed.endsWith('\\]') && trimmed.length > 4)
        ) {
          const inner = trimmed.slice(2, -2);
          return (
            <div key={idx} className="dt-math-step">
              <KatexBlock latex={inner} displayMode />
            </div>
          );
        }
        const paragraphs = trimmed.split(/\n{2,}/).filter((p) => p.trim());
        return (
          <React.Fragment key={idx}>
            {paragraphs.map((p, pIdx) => (
              <p key={`${idx}-${pIdx}`} className={className}>
                <InlineMathText text={p.trim()} />
              </p>
            ))}
          </React.Fragment>
        );
      })}
    </div>
  );
};

export const SourceBadgePill: React.FC<{ badge?: string }> = ({ badge }) => {
  const b = (badge || '').trim();
  if (!b) return null;
  const cls =
    b === '课堂原题'
      ? 'bg-[var(--accent-tint)] text-[var(--accent-ink)]'
      : b === '补充变式'
      ? 'bg-emerald-500/12 text-emerald-700 dark:text-emerald-300'
      : 'bg-[var(--surface-raised)] text-[var(--ink-secondary)] border border-[var(--line)]';
  return (
    <span className={`inline-flex items-center rounded px-1.5 py-0.5 text-[11.5px] font-semibold ${cls}`}>
      {b}
    </span>
  );
};

export const SchematicDiagramBox: React.FC<{ svg?: string; caption?: string }> = ({ svg, caption }) => {
  const clean = (svg || '').trim();
  if (
    !clean ||
    !clean.startsWith('<svg') ||
    /<script|<foreignobject|javascript:|on\w+\s*=/i.test(clean)
  ) {
    return null;
  }
  return (
    <figure className="py-2 space-y-2 text-[var(--ink-primary)]">
      <div
        className="mx-auto max-w-[580px] w-full [&_svg]:w-full [&_svg]:h-auto [&_svg]:max-h-[260px] [&_svg]:block"
        dangerouslySetInnerHTML={{ __html: clean }}
      />
      {caption && (
        <figcaption className="text-center text-[13px] leading-[20px] text-[var(--ink-tertiary)]">
          <InlineMathText text={caption} />
        </figcaption>
      )}
    </figure>
  );
};

export const GivenFindBox: React.FC<{
  given?: string[];
  find?: string[];
  sceneSetup?: string;
}> = ({ given, find, sceneSetup }) => {
  const hasGiven = Boolean(given && given.length > 0);
  const hasFind = Boolean(find && find.length > 0);
  if (!hasGiven && !hasFind && !sceneSetup) return null;

  if (hasGiven || hasFind) {
    return (
      <div className="dt-sem-given space-y-2">
        <div className={hasGiven && hasFind ? 'dt-cq-two-col' : 'space-y-2.5'}>
          {hasGiven && (
            <div className="space-y-1">
              <div className="text-[12.5px] dt-sem-given-label">已知条件</div>
              <ul className="space-y-1 text-[15px] leading-[1.66] text-[var(--ink-primary)]">
                {given!.map((item, idx) => (
                  <li key={idx} className="grid grid-cols-[14px_minmax(0,1fr)] items-baseline">
                    <span className="dt-sem-given-label select-none">·</span>
                    <span>
                      <InlineMathText text={item} />
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {hasFind && (
            <div className="space-y-1">
              <div className="text-[12.5px] font-semibold text-[var(--ink-primary)]">求解目标</div>
              <ul className="space-y-1 text-[15px] leading-[1.66] text-[var(--ink-primary)]">
                {find!.map((item, idx) => (
                  <li key={idx} className="grid grid-cols-[18px_minmax(0,1fr)] items-baseline">
                    <span className="font-mono-tabular text-[12.5px] text-[var(--ink-tertiary)] select-none">
                      ({idx + 1})
                    </span>
                    <span>
                      <InlineMathText text={item} />
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="dt-sem-given text-[15px] leading-[1.68] text-[var(--ink-primary)]">
      <span className="dt-sem-given-label mr-1.5">建模前提：</span>
      <InlineMathText text={sceneSetup || ''} />
    </div>
  );
};

export const ComparisonCasesGrid: React.FC<{ cases?: TextbookComparisonCase[] }> = ({ cases }) => {
  if (!cases || cases.length === 0) return null;
  return (
    <div className="dt-cq-two-col py-3 border-y border-[var(--line)]">
      {cases.map((cs, cIdx) => (
        <div
          key={cIdx}
          className={`flex flex-col space-y-3 ${
            cIdx === 0 && cases.length > 1 ? 'md:pr-4 md:border-r md:border-[var(--line)]' : ''
          }`}
        >
          <div className="space-y-0.5">
            <h4 className="text-[15.5px] leading-[23px] font-semibold text-[var(--ink-primary)]">
              <InlineMathText text={cs.title} />
              {cs.subtitle && (
                <span className="ml-2 font-normal text-[13px] text-[var(--ink-tertiary)]">
                  <InlineMathText text={cs.subtitle} />
                </span>
              )}
            </h4>
          </div>

          <div className="space-y-2.5">
            {cs.steps.map((st, sIdx) => (
              <div key={sIdx} className="space-y-1">
                {(st.label || st.prose) && (
                  <p className="text-[15px] leading-[1.68] text-[var(--ink-secondary)]">
                    {st.label && (
                      <span className="font-medium text-[var(--ink-primary)] mr-1.5">
                        <InlineMathText text={st.label} />
                      </span>
                    )}
                    {st.prose && <InlineMathText text={st.prose} />}
                  </p>
                )}
                {st.latex_block && (
                  <div className="dt-math-step">
                    <KatexBlock latex={st.latex_block} displayMode />
                  </div>
                )}
              </div>
            ))}
          </div>

          {cs.conclusion && (
            <div className="mt-auto pt-2 border-t border-dashed border-[var(--line)] text-[14.5px] leading-[1.65] text-[var(--ink-primary)]">
              <strong className="font-semibold text-[var(--ink-primary)] mr-1">小结：</strong>
              <InlineMathText text={stripRedundantPrefix(cs.conclusion)} />
            </div>
          )}
        </div>
      ))}
    </div>
  );
};

const STEP_PREFIX_RE = /^(?:第\s*\d+\s*步|步骤\s*\d+)\s*(?:[｜|:：.\-—]\s*|(?:[（(][^）)]*[）)])?\s*[：:.\s]*)/;
const VERIFY_HINT_RE = /(验算|验证|自检|核验|换到|换点)/;

export const StructuredStepsList: React.FC<{
  structuredSteps?: TextbookDerivationStep[];
  legacySteps?: string[];
  proseClassName?: string;
  afterCases?: boolean;
}> = ({ structuredSteps, legacySteps, proseClassName = 'dt-tb-prose-secondary', afterCases = false }) => {
  if (structuredSteps && structuredSteps.length > 0) {
    let stepCounter = 1;
    return (
      <div className="space-y-4">
        {structuredSteps.map((st, idx) => {
          const cleanTitle = (st.title || '').replace(STEP_PREFIX_RE, '').trim();
          const explicitLbl = (st.step_label || '').trim();
          let headingPrefix = '';
          if (explicitLbl) {
            headingPrefix = cleanTitle ? `${explicitLbl}｜` : explicitLbl;
          } else if (cleanTitle) {
            if (afterCases && VERIFY_HINT_RE.test(cleanTitle)) {
              headingPrefix = '核验｜';
            } else {
              headingPrefix = `步骤 ${stepCounter}｜`;
              stepCounter += 1;
            }
          }

          return (
            <div key={idx} className="space-y-1.5">
              {(headingPrefix || cleanTitle) && (
                <h4 className="text-[15.5px] leading-[23px] font-semibold text-[var(--ink-primary)]">
                  <span>{headingPrefix}</span>
                  {cleanTitle && <InlineMathText text={cleanTitle} />}
                </h4>
              )}
              {st.prose && <MathProseBlock text={st.prose} className={proseClassName} />}
              {st.latex_block && (
                <div className="dt-math-step">
                  <KatexBlock latex={st.latex_block} displayMode />
                </div>
              )}
              {st.explanation && (
                <p className="text-[15px] leading-[1.68] text-[var(--ink-secondary)] max-w-[43em]">
                  <InlineMathText text={st.explanation} />
                </p>
              )}
            </div>
          );
        })}
      </div>
    );
  }

  if (!legacySteps || legacySteps.length === 0) return null;
  return (
    <ol className="space-y-3">
      {legacySteps.map((st, idx) => {
        const cleaned = st.replace(STEP_PREFIX_RE, '');
        return (
          <li key={idx} className="text-[15.5px] leading-[1.7] text-[var(--ink-secondary)]">
            <span className="font-semibold text-[var(--ink-primary)] mr-1.5">步骤 {idx + 1}：</span>
            <InlineMathText text={cleaned} />
          </li>
        );
      })}
    </ol>
  );
};

export const SemanticJudgmentBox: React.FC<{ text?: string; label?: string }> = ({
  text,
  label = '物理判断',
}) => {
  const clean = stripRedundantPrefix(text);
  if (!clean) return null;
  return (
    <p className="dt-sem-judgment text-[15px] leading-[1.68] text-[var(--ink-primary)] max-w-[44em]">
      <span className="dt-sem-judgment-label mr-1.5">{label}：</span>
      <InlineMathText text={clean} />
    </p>
  );
};

export const SemanticPitfallBox: React.FC<{ text?: string; label?: string }> = ({
  text,
  label = '易错点',
}) => {
  const clean = stripRedundantPrefix(text);
  if (!clean) return null;
  return (
    <div className="dt-sem-pitfall text-[15px] leading-[1.66] text-[var(--ink-primary)] max-w-[44em]">
      <span className="dt-sem-pitfall-label mr-1.5">{label}：</span>
      <InlineMathText text={clean} />
    </div>
  );
};

export const VariantDrillInline: React.FC<{ variant?: StudyVariantDrill }> = ({ variant }) => {
  if (!variant || (!variant.prompt && !variant.latex_block)) return null;
  return (
    <div className="pt-3 border-t border-dashed border-[var(--line-strong)] space-y-1.5 max-w-[44em]">
      <div className="text-[15px] leading-[1.68] text-[var(--ink-primary)]">
        <SourceBadgePill badge={variant.source_badge || '补充变式'} />
        <strong className="font-semibold ml-2 mr-1.5">
          <InlineMathText text={variant.title || '变式思考'} />：
        </strong>
        {variant.prompt && <InlineMathText text={variant.prompt} />}
      </div>
      {variant.latex_block && (
        <div className="dt-math-step">
          <KatexBlock latex={variant.latex_block} displayMode />
        </div>
      )}
      {variant.conclusion && (
        <p className="text-[14.5px] leading-[1.65] text-[var(--ink-secondary)]">
          <strong className="font-semibold text-[var(--ink-primary)] mr-1">变式结论：</strong>
          <InlineMathText text={stripRedundantPrefix(variant.conclusion)} />
        </p>
      )}
    </div>
  );
};

export const TeacherNoteDisclosure: React.FC<{ note?: string; correctionNote?: string }> = ({
  note,
  correctionNote,
}) => {
  const cleanCorr = stripRedundantPrefix(correctionNote);
  const cleanNote = stripRedundantPrefix(note);
  if (!cleanCorr && !cleanNote) return null;
  return (
    <div className="pt-1 space-y-1 text-[13px] leading-[1.6] text-[var(--ink-tertiary)] max-w-[45em]">
      {cleanCorr && (
        <p>
          <strong className="font-semibold text-[var(--ink-secondary)]">校对说明：</strong>
          <InlineMathText text={cleanCorr} />
        </p>
      )}
      {cleanNote && (
        <p>
          <span>课堂备注：</span>
          <InlineMathText text={cleanNote} />
        </p>
      )}
    </div>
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
  onDeleteBoardMedia,
  onSeekMs,
  onToast,
}) => {
  const hasNotes = Boolean(
    studyNotes &&
      (studyNotes.schema ||
        studyNotes.one_line_takeaway ||
        (studyNotes.concept_tutorials && studyNotes.concept_tutorials.length > 0) ||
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
  const [showAllBoards, setShowAllBoards] = useState(false);
  const [stepGuideMode, setStepGuideMode] = useState(false);
  const [revealedStepsMap, setRevealedStepsMap] = useState<Record<number, number>>({});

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
          <p className="dt-tb-prose-secondary">
            按学科规范整理结构化讲义：理工科按「核心问题与知识路线 → 公式速查 → 概念推导 → 课堂例题与变式 → 巩固练习与防错表」编排，英语则提取精听语篇与高频词组。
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
          <span>{generating ? '正在提炼讲义…' : '开始提炼讲义'}</span>
        </button>
      </div>
    );
  }

  const roadmap = studyNotes?.learning_roadmap || [];
  const conceptTutorials = isLanguageTpl ? [] : studyNotes?.concept_tutorials || [];
  const pitfallTable = studyNotes?.pitfall_table || [];
  const signals = studyNotes?.exam_signals || [];
  const formulas = isLanguageTpl || isTheoryTpl ? [] : studyNotes?.formulas_and_theorems || [];
  const examples = isLanguageTpl || isTheoryTpl ? [] : studyNotes?.worked_examples || [];
  const practices = studyNotes?.practice_exercises || [];
  const selfChecks = studyNotes?.self_check_questions || [];
  const passages = studyNotes?.language_passages || [];
  const assignments = studyNotes?.assignments_and_deadlines || [];
  const chapters = studyNotes?.study_chapters || [];

  let activeChIdx = -1;
  for (let i = 0; i < chapters.length; i++) {
    if (activeTimeMs >= chapters[i].start_ms - 500) activeChIdx = i;
  }

  const pitfallCount = pitfallTable.length > 0 ? pitfallTable.length : signals.length;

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

  const SectionHeading: React.FC<{ title: string; count?: number; right?: React.ReactNode }> = ({
    title,
    count,
    right,
  }) => (
    <div className="flex items-baseline justify-between gap-3 pb-2.5 border-b border-[var(--ink-primary)]/25">
      <h2 className="text-[19px] leading-[28px] font-bold tracking-tight text-[var(--ink-primary)] flex items-baseline">
        {title}
        {count !== undefined && <span className="dt-count ml-2">{count}</span>}
      </h2>
      {right}
    </div>
  );

  return (
    <div className="space-y-12">
      {/* 顶部安静的科目与版本栏 */}
      <div className="space-y-2 -mt-2">
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[12.5px] text-[var(--ink-tertiary)]">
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
                    className="relative h-6 px-1.5 rounded-md font-mono-tabular cursor-pointer transition-colors hover:bg-[var(--surface-hover)] hover:text-[var(--ink-primary)] aria-selected:text-[var(--accent-ink)] aria-selected:after:content-[''] aria-selected:after:absolute aria-selected:after:inset-x-1 aria-selected:after:bottom-0 aria-selected:after:border-b-2 aria-selected:after:border-[var(--accent)]"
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
          <div className="rounded-xl bg-[var(--surface-1)] border border-[var(--line)] p-4 space-y-2.5 max-w-[440px]">
            <div className="text-[12px] text-[var(--ink-secondary)]">
              新建 V{(studyVersions[studyVersions.length - 1]?.version_no || 1) + 1}，历史版本完整保留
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

        {studyNotes?.quality_audit && (
          <details className="dt-disclosure text-[12.5px] text-[var(--ink-tertiary)]">
            <summary className="py-0.5 hover:text-[var(--ink-secondary)]">
              <span>
                录音校订与资料来源说明
                {studyNotes.quality_audit.cross_verified_session_id ? ' · 双机位交叉核验' : ''}
                {(studyNotes.quality_audit.corrected_segment_count || 0) > 0
                  ? ` · 已校订 ${studyNotes.quality_audit.corrected_segment_count} 处转写`
                  : ''}
                {mergedSources.length > 0 ? ` · 含 ${mergedSources.length} 条备份音轨` : ''}
              </span>
            </summary>
            <div className="mt-2 rounded-xl bg-[var(--surface-1)] border border-[var(--line)] p-3.5 space-y-2 text-[13px] leading-[21px] text-[var(--ink-secondary)]">
              {studyNotes.quality_audit.asr_quality_note && <p>{studyNotes.quality_audit.asr_quality_note}</p>}
              {studyNotes.quality_audit.uncertain_ranges && studyNotes.quality_audit.uncertain_ranges.length > 0 && (
                <div className="pt-1.5 border-t border-[var(--line)] space-y-1">
                  <div className="text-[12px] font-medium text-[var(--ink-primary)]">环境杂音需对照板书处：</div>
                  {studyNotes.quality_audit.uncertain_ranges.map((u, idx) => {
                    const parts = u.time_label.split(':').map((x) => Number(x) || 0);
                    const seekMs =
                      parts.length === 3
                        ? (parts[0] * 3600 + parts[1] * 60 + parts[2]) * 1000
                        : parts.length === 2
                        ? (parts[0] * 60 + parts[1]) * 1000
                        : 0;
                    return (
                      <div key={idx} className="flex items-baseline gap-2">
                        <TimeAnchor ms={seekMs} label={u.time_label} />
                        <span>{u.note}</span>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </details>
        )}
      </div>

      {/* 讲义目录速跳栏（按认知学习顺序排列） */}
      <nav
        aria-label="讲义目录"
        className="sticky top-0 z-20 !mt-3 -mx-2 px-2 py-2 bg-[var(--bg-canvas)]/96 backdrop-blur-md border-b border-[var(--line)] flex flex-wrap items-center gap-1.5"
      >
        {[
          { id: 'sn-takeaway', label: isLanguageTpl ? '本讲导读' : '核心问题与路线', show: Boolean(studyNotes?.one_line_takeaway) },
          { id: 'sn-formulas', label: `公式速查 (${formulas.length})`, show: formulas.length > 0 },
          { id: 'sn-concepts', label: `概念推导 (${conceptTutorials.length})`, show: conceptTutorials.length > 0 },
          { id: 'sn-passages', label: `${isLanguageTpl ? '精听语篇' : '知识模块'} (${passages.length})`, show: passages.length > 0 },
          { id: 'sn-examples', label: `${isEngTpl ? '实操流程' : '典型例题'} (${examples.length})`, show: examples.length > 0 },
          { id: 'sn-practice', label: `巩固练习 (${practices.length})`, show: practices.length > 0 || selfChecks.length > 0 },
          { id: 'sn-signals', label: `防错速查 (${pitfallCount})`, show: pitfallCount > 0 },
          { id: 'sn-assign', label: `考核与任务 (${assignments.length})`, show: assignments.length > 0 },
          { id: 'sn-glossary', label: `专业词汇 (${glossary.length})`, show: glossary.length > 0 },
          { id: 'sn-board', label: `板书档案 (${sessionMedia.length})`, show: sessionMedia.length > 0 },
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

      {/* 开头：本讲核心问题 + 知识路线 */}
      {studyNotes?.one_line_takeaway && (
        <section id="sn-takeaway" className="scroll-mt-16 space-y-3">
          <SectionHeading title={isLanguageTpl ? '本讲导读' : '本讲核心问题与知识路线'} />
          <div className="pl-3.5 border-l-[3px] border-[var(--ink-primary)] py-0.5">
            <MathProseBlock text={stripRedundantPrefix(studyNotes.one_line_takeaway)} className="dt-tb-prose" />
          </div>
          {roadmap.length > 0 && (
            <div className="rounded-lg bg-[var(--surface-group)] px-4 py-3 text-[14.5px] leading-[1.68] text-[var(--ink-secondary)] flex flex-wrap items-center gap-x-2 gap-y-1">
              <strong className="font-semibold text-[var(--ink-primary)]">知识路线：</strong>
              {roadmap.map((step, rIdx) => (
                <React.Fragment key={rIdx}>
                  {rIdx > 0 && <span className="text-[var(--ink-4)]">→</span>}
                  <span>
                    <strong className="font-mono-tabular text-[var(--ink-primary)] mr-1">{rIdx + 1}.</strong>
                    <InlineMathText text={step} />
                  </span>
                </React.Fragment>
              ))}
            </div>
          )}
        </section>
      )}

      {/* 一、关键公式与概念速查（前置成紧凑速查表，零卡片堆叠） */}
      {formulas.length > 0 && (
        <section id="sn-formulas" className="scroll-mt-16 space-y-4">
          <SectionHeading title="关键公式与概念速查" count={formulas.length} />
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-[14.5px] leading-[1.62]">
              <thead>
                <tr className="border-y border-[var(--line-strong)] bg-[var(--surface-group)] text-[12.5px] font-semibold text-[var(--ink-secondary)]">
                  <th className="py-2.5 px-3 w-[24%]">概念 / 定理</th>
                  <th className="py-2.5 px-3 w-[42%]">核心公式</th>
                  <th className="py-2.5 px-3 w-[34%]">适用条件与位矢方向</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--line)]">
                {formulas.map((fm, idx) => (
                  <tr key={idx} className="align-top group">
                    <td className="py-3 px-3 space-y-1">
                      <div className="font-semibold text-[var(--ink-primary)]">
                        <InlineMathText text={fm.name} />
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5 text-[11.5px] font-mono-tabular text-[var(--ink-tertiary)]">
                        <TimeAnchor ms={fm.start_ms} label={fm.time_label} />
                        {fm.source_ref && <span>· {fm.source_ref}</span>}
                        {fm.latex && (
                          <button
                            type="button"
                            onClick={() => {
                              navigator.clipboard?.writeText(fm.latex);
                              setCopiedIdx(idx);
                              onToast('已复制 LaTeX 公式');
                              window.setTimeout(() => setCopiedIdx(null), 1800);
                            }}
                            title="复制 LaTeX"
                            className="hover-reveal p-0.5 text-[var(--ink-tertiary)] hover:text-[var(--ink-primary)] cursor-pointer"
                          >
                            {copiedIdx === idx ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
                          </button>
                        )}
                      </div>
                    </td>
                    <td className="py-2.5 px-3 [&_span.katex-display]:!text-left [&_span.katex-display]:!my-1">
                      {fm.latex && <KatexBlock latex={fm.latex} displayMode />}
                    </td>
                    <td className="py-3 px-3 text-[14px] text-[var(--ink-secondary)] space-y-1">
                      {fm.condition && (
                        <div>
                          <InlineMathText text={fm.condition} />
                        </div>
                      )}
                      {(fm.usage || fm.physical_meaning) && (
                        <div className="text-[13.5px] text-[var(--ink-tertiary)]">
                          <InlineMathText text={fm.usage || fm.physical_meaning || ''} />
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* 二、基本概念与公式推导（去外层多余卡片，用清晰留白与分隔线组织） */}
      {conceptTutorials.length > 0 && (
        <section id="sn-concepts" className="scroll-mt-16 space-y-6">
          <SectionHeading title="基本概念与公式推导" count={conceptTutorials.length} />
          <div className="divide-y divide-[var(--line)]">
            {conceptTutorials.map((cp, idx) => (
              <article key={idx} className="py-6 first:pt-1 last:pb-1 space-y-4">
                <header className="flex items-baseline justify-between gap-3">
                  <div className="space-y-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2 text-[12px] text-[var(--ink-tertiary)] font-mono-tabular">
                      <span>概念 {String(idx + 1).padStart(2, '0')}</span>
                      <SourceBadgePill badge={cp.source_badge} />
                      {cp.source_ref && <span>· {cp.source_ref}</span>}
                    </div>
                    <h3 className="text-[18px] leading-[26px] font-semibold text-[var(--ink-primary)]">
                      <InlineMathText text={cp.title} />
                    </h3>
                  </div>
                  <TimeAnchor ms={cp.start_ms} label={cp.time_label} />
                </header>

                {(cp.core_question || cp.why_it_matters) && (
                  <p className="dt-tb-prose">
                    <strong className="font-semibold text-[var(--ink-primary)] mr-1.5">核心问题：</strong>
                    <InlineMathText text={stripRedundantPrefix(cp.core_question || cp.why_it_matters)} />
                  </p>
                )}

                {cp.intuition && <MathProseBlock text={cp.intuition} className="dt-tb-prose-secondary" />}

                {cp.svg_diagram && <SchematicDiagramBox svg={cp.svg_diagram} caption={cp.svg_caption} />}

                {cp.formula_latex && (
                  <div className="dt-math-display text-[16.5px]">
                    <KatexBlock latex={cp.formula_latex} displayMode />
                  </div>
                )}

                {cp.symbols && cp.symbols.length > 0 && (
                  <div className="dt-sem-given space-y-1">
                    <div className="text-[12.5px] dt-sem-given-label">符号说明与位矢方向</div>
                    <ul className="space-y-1 text-[14.5px] leading-[1.65] text-[var(--ink-primary)]">
                      {cp.symbols.map((sym, sIdx) => (
                        <li key={sIdx} className="grid grid-cols-[14px_minmax(0,1fr)] items-baseline">
                          <span className="dt-sem-given-label select-none">·</span>
                          <span>
                            <InlineMathText text={sym} />
                          </span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {((cp.structured_steps && cp.structured_steps.length > 0) ||
                  (cp.derivation_steps && cp.derivation_steps.length > 0)) && (
                  <div className="pt-1">
                    <StructuredStepsList
                      structuredSteps={cp.structured_steps}
                      legacySteps={cp.derivation_steps}
                    />
                  </div>
                )}

                {(cp.physical_judgment || cp.mini_example) && (
                  <SemanticJudgmentBox
                    label={cp.physical_judgment ? '物理判断' : '即时检验'}
                    text={cp.physical_judgment || cp.mini_example}
                  />
                )}

                {cp.common_confusion && <SemanticPitfallBox text={cp.common_confusion} />}

                <VariantDrillInline variant={cp.variant_drill} />

                <TeacherNoteDisclosure note={cp.teacher_note} correctionNote={cp.correction_note} />
              </article>
            ))}
          </div>
        </section>
      )}

      {/* 语篇 / 理论模块 */}
      {passages.length > 0 && (
        <section id="sn-passages" className="scroll-mt-16 space-y-5">
          <SectionHeading title={isLanguageTpl ? '精听语篇' : '知识模块'} count={passages.length} />
          <div className="divide-y divide-[var(--line)]">
            {passages.map((psg, idx) => (
              <article key={idx} className="py-5 first:pt-1 space-y-3">
                <div className="flex items-baseline justify-between gap-3">
                  <h3 className="text-[17px] leading-[25px] font-semibold text-[var(--ink-primary)]">
                    <span className="font-mono-tabular text-[var(--ink-tertiary)] mr-2">
                      {String(idx + 1).padStart(2, '0')}.
                    </span>
                    <InlineMathText text={psg.topic} />
                  </h3>
                  <TimeAnchor ms={psg.start_ms} label={psg.time_label} />
                </div>
                {psg.key_takeaway && <MathProseBlock text={psg.key_takeaway} className="dt-tb-prose" />}
                {psg.listening_trap && (
                  <SemanticPitfallBox
                    label={isLanguageTpl ? '易漏听点' : '易混辨析'}
                    text={psg.listening_trap}
                  />
                )}
              </article>
            ))}
          </div>
        </section>
      )}

      {/* 三、典型例题与变式演练（最多：1 例题外框 + 1 最终结论框 + 1 必要易错框） */}
      {examples.length > 0 && (
        <section id="sn-examples" className="scroll-mt-16 space-y-6">
          <SectionHeading
            title={isEngTpl ? '实操流程' : '典型例题与变式演练'}
            count={examples.length}
            right={
              <button
                type="button"
                aria-pressed={stepGuideMode}
                onClick={() => {
                  setStepGuideMode((prev) => {
                    const next = !prev;
                    if (next) setRevealedStepsMap({});
                    return next;
                  });
                }}
                className={`h-7 px-2.5 rounded-lg text-[12px] inline-flex items-center gap-1.5 cursor-pointer transition-colors ${
                  stepGuideMode
                    ? 'bg-[var(--ink-primary)] text-[var(--bg-canvas)] font-medium'
                    : 'bg-[var(--surface-1)] border border-[var(--line)] text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)]'
                }`}
              >
                <Eye className="w-3.5 h-3.5" aria-hidden="true" />
                <span>{stepGuideMode ? '退出自算遮挡' : '逐步遮挡自算'}</span>
              </button>
            }
          />
          <div className="space-y-7">
            {examples.map((ex, idx) => {
              const hasStructured = Boolean(ex.structured_steps && ex.structured_steps.length > 0);
              const caseCount = ex.comparison_cases?.length || 0;
              const stepCount = hasStructured ? ex.structured_steps!.length : ex.steps.length;
              const totalUnits = (caseCount > 0 ? 1 : 0) + stepCount;
              const revealedUnits = stepGuideMode ? (revealedStepsMap[idx] ?? 0) : totalUnits;
              const showCases = caseCount > 0 && (!stepGuideMode || revealedUnits >= 1);
              const revealedStepSlice =
                caseCount > 0 ? Math.max(0, revealedUnits - 1) : revealedUnits;
              const visibleStructured = hasStructured
                ? ex.structured_steps!.slice(0, stepGuideMode ? revealedStepSlice : stepCount)
                : undefined;
              const visibleLegacy = !hasStructured
                ? ex.steps.slice(0, stepGuideMode ? revealedStepSlice : stepCount)
                : undefined;
              const allRevealed = revealedUnits >= totalUnits;
              const cleanProb = (ex.problem || '').replace(/^例\s*\d+\s*[｜|:：]\s*/, '').trim();

              return (
                <article
                  key={idx}
                  className="rounded-xl border border-[var(--line-strong)] bg-[var(--bg-canvas)] p-5 sm:p-6 space-y-4"
                >
                  <header className="flex items-baseline justify-between gap-3">
                    <div className="space-y-1 min-w-0">
                      <div className="flex flex-wrap items-center gap-2 text-[12px] font-mono-tabular text-[var(--ink-tertiary)]">
                        <span>{isEngTpl ? `流程 ${idx + 1}` : `例 ${String(idx + 1).padStart(2, '0')}`}</span>
                        <SourceBadgePill badge={ex.source_badge || '课堂原题'} />
                        {ex.source_ref && <span>· {ex.source_ref}</span>}
                      </div>
                      <h3 className="text-[18px] leading-[26px] font-semibold text-[var(--ink-primary)]">
                        <InlineMathText text={cleanProb} />
                      </h3>
                    </div>
                    <TimeAnchor ms={ex.start_ms} label={ex.time_label} />
                  </header>

                  {ex.core_question && ex.complexity !== 'simple' && (
                    <p className="dt-tb-prose">
                      <strong className="font-semibold text-[var(--ink-primary)] mr-1.5">核心问题：</strong>
                      <InlineMathText text={stripRedundantPrefix(ex.core_question)} />
                    </p>
                  )}

                  {ex.svg_diagram && <SchematicDiagramBox svg={ex.svg_diagram} caption={ex.svg_caption} />}

                  <GivenFindBox given={ex.given} find={ex.find} sceneSetup={ex.scene_setup} />

                  {showCases && <ComparisonCasesGrid cases={ex.comparison_cases} />}

                  {((visibleStructured && visibleStructured.length > 0) ||
                    (visibleLegacy && visibleLegacy.length > 0)) && (
                    <div className="pt-0.5">
                      <StructuredStepsList
                        structuredSteps={visibleStructured}
                        legacySteps={visibleLegacy}
                        afterCases={caseCount > 0}
                      />
                    </div>
                  )}

                  {stepGuideMode && totalUnits > 0 && (
                    <div className="flex flex-wrap items-center gap-2 pt-1">
                      {!allRevealed ? (
                        <>
                          <button
                            type="button"
                            onClick={() =>
                              setRevealedStepsMap((prev) => ({
                                ...prev,
                                [idx]: Math.min(totalUnits, (prev[idx] ?? 0) + 1),
                              }))
                            }
                            className="btn-primary !h-8 !px-3.5 !text-[12.5px]"
                          >
                            <span>展开第 {revealedUnits + 1} / {totalUnits} 部分</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => setRevealedStepsMap((prev) => ({ ...prev, [idx]: totalUnits }))}
                            className="btn-ghost !h-8 !px-2.5 !text-[12.5px]"
                          >
                            展开全部推导
                          </button>
                        </>
                      ) : (
                        <button
                          type="button"
                          onClick={() => setRevealedStepsMap((prev) => ({ ...prev, [idx]: 0 }))}
                          className="btn-ghost !h-8 !px-2.5 !text-[12.5px]"
                        >
                          <RotateCcw className="w-3 h-3" aria-hidden="true" />
                          <span>收起步骤重新自算</span>
                        </button>
                      )}
                    </div>
                  )}

                  {allRevealed && ex.conclusion && (
                    <div className="rounded-lg border-[1.5px] border-[var(--ink-primary)] bg-[var(--surface-group)] px-4 py-3 text-[15.5px] leading-[1.68] text-[var(--ink-primary)]">
                      <strong className="font-semibold mr-1.5">结论：</strong>
                      <InlineMathText text={stripRedundantPrefix(ex.conclusion)} />
                    </div>
                  )}

                  {allRevealed &&
                    ex.physical_check &&
                    ex.complexity !== 'simple' &&
                    ex.complexity !== 'trap' && (
                      <SemanticJudgmentBox label="物理核验" text={ex.physical_check} />
                    )}

                  {allRevealed && ex.key_trap && ex.complexity !== 'simple' && (
                    <SemanticPitfallBox label="易错点" text={ex.key_trap} />
                  )}

                  {allRevealed && <VariantDrillInline variant={ex.variant_drill} />}

                  {allRevealed && (
                    <TeacherNoteDisclosure note={ex.teacher_note} correctionNote={ex.correction_note} />
                  )}
                </article>
              );
            })}
          </div>
        </section>
      )}

      {/* 四、巩固练习与自检问题（正文仅列题目，答案与核验集中附后） */}
      {(practices.length > 0 || selfChecks.length > 0) && (
        <section id="sn-practice" className="scroll-mt-16 space-y-5">
          <SectionHeading
            title="巩固练习与自检问题"
            count={practices.length}
            right={
              <span className="text-[12px] text-[var(--ink-tertiary)]">
                正文仅列题目，答案与核验集中附于文末
              </span>
            }
          />
          {practices.length > 0 && (
            <div className="divide-y divide-[var(--line)]">
              {practices.map((pe, pIdx) => (
                <div key={pe.id || pIdx} className="py-4 first:pt-1 space-y-2.5">
                  <div className="flex flex-wrap items-center gap-2 text-[12.5px]">
                    <span className="font-mono-tabular font-semibold text-[var(--ink-primary)]">
                      练习 {String(pIdx + 1).padStart(2, '0')}
                    </span>
                    <SourceBadgePill badge={pe.source_badge || '补充变式'} />
                    {pe.category && (
                      <span className="font-mono-tabular text-[var(--ink-tertiary)]">[{pe.category}]</span>
                    )}
                    {pe.topic && (
                      <span className="text-[var(--ink-secondary)]">
                        <InlineMathText text={pe.topic} />
                      </span>
                    )}
                  </div>
                  <p className="dt-tb-prose">
                    <InlineMathText text={pe.question} />
                  </p>
                  {pe.svg_diagram && <SchematicDiagramBox svg={pe.svg_diagram} caption={pe.svg_caption} />}
                  <GivenFindBox given={pe.given} find={pe.find} />
                </div>
              ))}
            </div>
          )}

          {selfChecks.length > 0 && (
            <div className="rounded-lg bg-[var(--surface-group)] p-4 space-y-2">
              <div className="text-[14.5px] font-semibold text-[var(--ink-primary)]">
                概念自检问题（尝试不看推导口头解释）
              </div>
              <ol className="list-decimal pl-5 space-y-1.5 text-[15px] leading-[1.68] text-[var(--ink-primary)]">
                {selfChecks.map((sq, sIdx) => (
                  <li key={sIdx}>
                    <InlineMathText text={sq.question} />
                  </li>
                ))}
              </ol>
            </div>
          )}
        </section>
      )}

      {/* 五、高频防错速查表（紧凑三列表格，替代整段加粗粉色卡片群） */}
      {pitfallCount > 0 && (
        <section id="sn-signals" className="scroll-mt-16 space-y-4">
          <SectionHeading title="高频防错速查表" count={pitfallCount} />
          <div className="overflow-x-auto">
            {pitfallTable.length > 0 ? (
              <table className="w-full border-collapse text-left text-[14.5px] leading-[1.62]">
                <thead>
                  <tr className="border-y border-[var(--line-strong)] bg-[var(--surface-group)] text-[12.5px] font-semibold text-[var(--ink-secondary)]">
                    <th className="py-2.5 px-3 w-[20%]">场景</th>
                    <th className="py-2.5 px-3 w-[36%]">常见错误</th>
                    <th className="py-2.5 px-3 w-[44%]">正确处理</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--line)]">
                  {pitfallTable.map((row, rIdx) => (
                    <tr key={rIdx} className="align-top">
                      <td className="py-3 px-3 font-semibold text-[var(--ink-primary)]">
                        <InlineMathText text={row.scene} />
                      </td>
                      <td className="py-3 px-3 text-rose-700 dark:text-rose-300">
                        <InlineMathText text={row.common_error} />
                      </td>
                      <td className="py-3 px-3 text-[var(--ink-primary)]">
                        <InlineMathText text={row.correct_handling} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <table className="w-full border-collapse text-left text-[14.5px] leading-[1.62]">
                <thead>
                  <tr className="border-y border-[var(--line-strong)] bg-[var(--surface-group)] text-[12.5px] font-semibold text-[var(--ink-secondary)]">
                    <th className="py-2.5 px-3 w-[12%]">级别</th>
                    <th className="py-2.5 px-3 w-[44%]">核心核对点</th>
                    <th className="py-2.5 px-3 w-[34%]">防错处理</th>
                    <th className="py-2.5 px-3 w-[10%]">原声</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--line)]">
                  {signals.map((sig, idx) => (
                    <tr key={idx} className="align-top">
                      <td className="py-3 px-3 font-semibold text-[var(--ink-primary)]">{sig.importance}</td>
                      <td className="py-3 px-3 text-[var(--ink-primary)]">
                        <InlineMathText text={sig.point} />
                      </td>
                      <td className="py-3 px-3 text-rose-700 dark:text-rose-300">
                        <InlineMathText text={stripRedundantPrefix(sig.pitfall)} />
                      </td>
                      <td className="py-3 px-3">
                        <TimeAnchor ms={sig.start_ms} label={sig.time_label} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </section>
      )}

      {/* 六、考核与任务 */}
      {assignments.length > 0 && (
        <section id="sn-assign" className="scroll-mt-16 space-y-4">
          <SectionHeading title="考核与任务" count={assignments.length} />
          <div className="divide-y divide-[var(--line)] border-y border-[var(--line)]">
            {assignments.map((a, idx) => (
              <div
                key={idx}
                className="py-3.5 px-2 grid grid-cols-[110px_minmax(0,1fr)_auto] gap-x-3 items-start"
              >
                <span className="text-[13px] font-semibold text-[var(--ink-primary)]">
                  {a.deadline || '课程要求'}
                </span>
                <span className="text-[15px] leading-[1.65] text-[var(--ink-primary)] max-w-[44em]">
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

      {/* 七、专业外语词汇表 */}
      {glossary.length > 0 && (
        <section id="sn-glossary" className="scroll-mt-16 space-y-4">
          <SectionHeading
            title="专业外语词汇表"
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
                  <div className="min-w-0 flex-1 space-y-0.5 max-w-[44em]">
                    <div className="flex flex-wrap items-baseline gap-x-2">
                      <span className="text-[15px] leading-[22px] font-semibold text-[var(--ink-primary)]">
                        {g.term}
                      </span>
                      {g.phonetic && <span className="text-[12px] text-[var(--ink-tertiary)]">{g.phonetic}</span>}
                      {g.lang_note && <span className="text-[12px] text-[var(--ink-tertiary)]">· {g.lang_note}</span>}
                    </div>
                    <div className="text-[14.5px] leading-[1.62] text-[var(--ink-primary)]">
                      <InlineMathText text={g.meaning} />
                    </div>
                    {g.collocation && (
                      <div className="text-[13.5px] leading-[1.6] text-[var(--ink-tertiary)]">
                        <InlineMathText text={g.collocation} />
                      </div>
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

      {/* 八、巩固练习参考答案、提示与核验（集中置于后部） */}
      {(practices.length > 0 || selfChecks.some((x) => x.answer_cue)) && (
        <section id="sn-practice-answers" className="scroll-mt-16 space-y-4">
          <SectionHeading title="巩固练习参考答案、提示与核验" />
          <details className="dt-disclosure rounded-xl border border-[var(--line)] bg-[var(--surface-1)] p-4 sm:p-5">
            <summary className="text-[14.5px] font-semibold text-[var(--ink-primary)]">
              <span>独立作答完毕后点击展开完整提示、推导与量纲核验（共 {practices.length} 题）</span>
            </summary>
            <div className="pt-4 mt-3 border-t border-[var(--line)] divide-y divide-dashed divide-[var(--line-strong)]">
              {practices.map((pe, pIdx) => (
                <div key={pe.id || pIdx} className="py-4 first:pt-0 space-y-2">
                  <div className="font-semibold text-[15.5px] text-[var(--ink-primary)]">
                    练习 {String(pIdx + 1).padStart(2, '0')} 参考解答
                    {pe.topic && (
                      <span className="font-normal text-[var(--ink-secondary)]">
                        ｜<InlineMathText text={pe.topic} />
                      </span>
                    )}
                  </div>
                  {pe.hint && (
                    <p className="text-[14.5px] text-[var(--ink-secondary)]">
                      <strong className="font-semibold text-[var(--ink-primary)] mr-1">思路提示：</strong>
                      <InlineMathText text={pe.hint} />
                    </p>
                  )}
                  {pe.structured_steps && pe.structured_steps.length > 0 && (
                    <StructuredStepsList structuredSteps={pe.structured_steps} />
                  )}
                  {pe.answer_latex && (
                    <div className="dt-math-step">
                      <KatexBlock latex={pe.answer_latex} displayMode />
                    </div>
                  )}
                  {pe.answer_text && (
                    <p className="text-[15px] text-[var(--ink-primary)]">
                      <strong className="font-semibold mr-1">答案：</strong>
                      <InlineMathText text={stripRedundantPrefix(pe.answer_text)} />
                    </p>
                  )}
                  {pe.verification_note && (
                    <SemanticJudgmentBox label="数值与量纲核验" text={pe.verification_note} />
                  )}
                </div>
              ))}

              {selfChecks.some((x) => x.answer_cue) && (
                <div className="pt-4 space-y-2">
                  <div className="font-semibold text-[15px] text-[var(--ink-primary)]">自检问题参考要点</div>
                  <ol className="list-decimal pl-5 space-y-1.5 text-[14.5px] leading-[1.65] text-[var(--ink-secondary)]">
                    {selfChecks.map((sq, sIdx) =>
                      sq.answer_cue ? (
                        <li key={sIdx}>
                          <InlineMathText text={sq.answer_cue} />
                        </li>
                      ) : null
                    )}
                  </ol>
                </div>
              )}
            </div>
          </details>
        </section>
      )}

      {/* 九、课堂板书档案（移至文末归档，避免挤占开篇视线） */}
      {sessionMedia.length > 0 && (
        <section id="sn-board" className="scroll-mt-16 space-y-4">
          <SectionHeading
            title="课堂板书档案"
            count={sessionMedia.length}
            right={
              sessionMedia.length > 8 ? (
                <button
                  type="button"
                  onClick={() => setShowAllBoards((v) => !v)}
                  className="btn-ghost !h-7 !px-2.5 !text-[12px]"
                >
                  {showAllBoards ? '仅看代表性 8 张' : `展开全部 ${sessionMedia.length} 张档案`}
                </button>
              ) : undefined
            }
          />
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            {(showAllBoards ? sessionMedia : sessionMedia.slice(0, 8)).map((m) => (
              <figure
                key={m.id}
                className="group rounded-lg border border-[var(--line)] bg-[var(--surface-1)] p-1.5 space-y-1"
              >
                <img
                  src={`/api/sessions/${encodeURIComponent(sessionId)}/media/${m.id}/file`}
                  alt={m.caption}
                  loading="lazy"
                  onClick={() => setLightboxMedia(m)}
                  className="w-full aspect-[4/3] object-cover rounded cursor-zoom-in bg-[var(--surface-subtle)]"
                />
                <figcaption className="space-y-0.5 px-0.5">
                  <div className="flex items-center justify-between gap-1">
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
                  </div>
                  <p className="text-[11.5px] leading-[1.4] text-[var(--ink-secondary)] line-clamp-2" title={m.caption}>
                    {m.caption}
                  </p>
                </figcaption>
              </figure>
            ))}
          </div>
        </section>
      )}

      {lightboxMedia && (() => {
        const curIdx = sessionMedia.findIndex((x) => x.id === lightboxMedia.id);
        const hasPrev = curIdx > 0;
        const hasNext = curIdx >= 0 && curIdx < sessionMedia.length - 1;
        return (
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
              } else if (e.key === 'ArrowLeft' && hasPrev) {
                e.stopPropagation();
                setLightboxMedia(sessionMedia[curIdx - 1]);
              } else if (e.key === 'ArrowRight' && hasNext) {
                e.stopPropagation();
                setLightboxMedia(sessionMedia[curIdx + 1]);
              }
            }}
            onClick={() => setLightboxMedia(null)}
            className="fixed inset-0 z-[150] bg-black/75 backdrop-blur-sm flex items-center justify-center p-4 sm:p-6 focus:outline-none"
          >
            <div onClick={(e) => e.stopPropagation()} className="max-w-5xl w-full rounded-2xl dt-float p-3.5 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2 px-1">
                <div className="flex items-center gap-2 min-w-0 text-[13px] text-[var(--ink-primary)]">
                  {curIdx >= 0 && (
                    <span className="rounded-md bg-[var(--surface-1)] px-1.5 py-0.5 text-[11px] font-mono-tabular text-[var(--ink-tertiary)] shrink-0">
                      {curIdx + 1} / {sessionMedia.length}
                    </span>
                  )}
                  <span className="truncate font-medium">{lightboxMedia.caption}</span>
                </div>
                <div className="flex items-center gap-1.5 shrink-0">
                  <button
                    type="button"
                    onClick={() => onSeekMs(lightboxMedia.offset_ms)}
                    className="btn-secondary !h-7 !px-2.5 !text-[12px]"
                  >
                    <Volume2 className="w-3.5 h-3.5" />
                    <span className="font-mono-tabular">{lightboxMedia.time_label}</span>
                    <span>听原声</span>
                  </button>
                  {sessionMedia.length > 1 && (
                    <>
                      <button
                        type="button"
                        disabled={!hasPrev}
                        onClick={() => hasPrev && setLightboxMedia(sessionMedia[curIdx - 1])}
                        aria-label="上一张板书"
                        className="btn-secondary !h-7 !px-2 disabled:opacity-40"
                      >
                        <ChevronLeft className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        disabled={!hasNext}
                        onClick={() => hasNext && setLightboxMedia(sessionMedia[curIdx + 1])}
                        aria-label="下一张板书"
                        className="btn-secondary !h-7 !px-2 disabled:opacity-40"
                      >
                        <ChevronRight className="w-3.5 h-3.5" />
                      </button>
                    </>
                  )}
                  <button type="button" aria-label="关闭大图" onClick={() => setLightboxMedia(null)} className="btn-icon">
                    <X className="w-4 h-4" />
                  </button>
                </div>
              </div>
              <img
                src={`/api/sessions/${encodeURIComponent(sessionId)}/media/${lightboxMedia.id}/file`}
                alt={lightboxMedia.caption || '课堂板书配图'}
                className="max-h-[76dvh] mx-auto rounded-lg object-contain"
              />
            </div>
          </div>
        );
      })()}

      {/* 十、课堂时间脉络 */}
      {chapters.length > 0 && (
        <section id="sn-chapters" className="scroll-mt-16 space-y-4">
          <SectionHeading title="课堂时间脉络" count={chapters.length} />
          <div className="rounded-xl border border-[var(--line)] bg-[var(--surface-1)] p-2 space-y-0.5">
            {chapters.map((ch, idx) => {
              const isCur = idx === activeChIdx;
              return (
                <button
                  key={idx}
                  type="button"
                  onClick={() => onSeekMs(ch.start_ms)}
                  className={`relative w-full text-left grid grid-cols-[72px_minmax(0,1fr)] gap-x-3 rounded-lg px-3 py-2.5 transition-colors cursor-pointer ${
                    isCur ? 'bg-[var(--accent-tint)]' : 'hover:bg-[var(--surface-hover)]'
                  }`}
                >
                  <span
                    className={`font-mono-tabular text-[12px] leading-[21px] font-medium ${
                      isCur ? 'text-[var(--accent-ink)]' : 'text-[var(--ink-tertiary)]'
                    }`}
                  >
                    {ch.time_label}
                  </span>
                  <span className="min-w-0 space-y-0.5 max-w-[44em]">
                    <span className="block text-[14.5px] leading-[22px] font-semibold text-[var(--ink-primary)]">
                      <InlineMathText text={ch.title} />
                    </span>
                    {ch.summary && (
                      <span className="block text-[13.5px] leading-[21px] text-[var(--ink-secondary)]">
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
