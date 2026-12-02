import React, { useEffect, useMemo, useState } from 'react';
import { motion } from 'framer-motion';
import {
  BookMarked,
  BookOpen,
  Camera,
  Check,
  ChevronRight,
  Compass,
  Copy,
  ExternalLink,
  FileDown,
  FileText,
  FolderOpen,
  Layers,
  Lightbulb,
  Loader2,
  Plus,
  RefreshCw,
  Sparkles,
  Target,
  X,
} from 'lucide-react';
import {
  StudyGlossaryItem,
  StudyHubOverview,
  StudyLessonPlan,
  SubjectResourceConfig,
} from '../types';
import { formatDurationClock } from '../api';
import { daylightBackground, identityColor } from '../identity';
import { SubjectEmblem } from './BrandIcons';
import {
  ComparisonCasesGrid,
  GivenFindBox,
  InlineMathText,
  KatexBlock,
  MathProseBlock,
  SchematicDiagramBox,
  SemanticJudgmentBox,
  SemanticPitfallBox,
  StructuredStepsList,
  TeacherNoteDisclosure,
} from './StudyNotesPanel';

interface StudyHubViewProps {
  hub: StudyHubOverview;
  fullHub: StudyHubOverview;
  activeSubject: string;
  vocabTermSet: Set<string>;
  vocabCount: number;
  demoMode?: boolean;
  onSelectSubject: (subj: string) => void;
  onOpenLecture: (sessionId: string, subjectName: string, seekMs?: number) => void;
  onOpenVocabBook: () => void;
  onAddVocabFromHub: (
    item: StudyGlossaryItem & { subject_name: string; session_id: string; record_date: string }
  ) => void;
  onExportSubjectMd: (subjectName: string) => void;
  onExportSubjectPdf?: (subjectName: string) => Promise<void>;
  onExportLessonPlanMd?: (planId: string) => void;
  onExportLessonPlanPdf?: (planId: string, includeAnswers?: boolean) => Promise<void>;
  onSaveSubjectResources?: (subjectName: string, folderPaths: string[], notes: string) => Promise<void>;
  onRescanSubjectResources?: (subjectName: string) => Promise<void>;
  onOpenImportStudy: (presetSubject?: string, presetTemplate?: string) => void;
  onOpenDayCourseBoard?: (recordDate: string) => void;
  onEnterDemoMode?: () => void;
  onToast?: (msg: string) => void;
}

const TEMPLATE_BADGE_MAP: Record<string, { label: string; cls: string }> = {
  bilingual_stem: {
    label: '外教双语理工',
    cls: 'bg-[var(--surface-subtle)] text-[var(--ink-secondary)]',
  },
  math_physics: {
    label: '数理推导',
    cls: 'bg-[var(--surface-subtle)] text-[var(--ink-secondary)]',
  },
  language: {
    label: '外语精听与词汇',
    cls: 'bg-[var(--surface-subtle)] text-[var(--ink-secondary)]',
  },
  engineering: {
    label: '工科制图与实操',
    cls: 'bg-[var(--surface-subtle)] text-[var(--ink-secondary)]',
  },
  theory_general: {
    label: '理论速背',
    cls: 'bg-[var(--surface-subtle)] text-[var(--ink-secondary)]',
  },
};

const ROLE_LABEL_MAP: Record<string, { label: string; cls: string }> = {
  textbook: {
    label: '教材课件',
    cls: 'bg-[var(--accent-tint)] text-[var(--accent-ink)]',
  },
  tutorial: {
    label: '习题集',
    cls: 'bg-amber-500/14 text-amber-700 dark:text-amber-300',
  },
  notes: {
    label: '高分笔记',
    cls: 'bg-emerald-500/14 text-emerald-700 dark:text-emerald-300',
  },
  exam: {
    label: '真题卷',
    cls: 'bg-rose-500/14 text-rose-700 dark:text-rose-300',
  },
  reference: {
    label: '参考资料',
    cls: 'bg-[var(--surface-raised)] text-[var(--ink-secondary)]',
  },
  board_photo: {
    label: '课堂板书',
    cls: 'bg-emerald-500/14 text-emerald-700 dark:text-emerald-300',
  },
};

type SubTabKey =
  | 'lectures'
  | 'review'
  | 'preview'
  | 'signals'
  | 'formulas'
  | 'glossary'
  | 'assignments';

export const StudyHubView: React.FC<StudyHubViewProps> = ({
  hub,
  fullHub,
  activeSubject,
  vocabTermSet,
  vocabCount,
  demoMode = false,
  onSelectSubject,
  onOpenLecture,
  onOpenVocabBook,
  onAddVocabFromHub,
  onExportSubjectMd,
  onExportSubjectPdf,
  onExportLessonPlanMd,
  onExportLessonPlanPdf,
  onSaveSubjectResources,
  onRescanSubjectResources,
  onOpenImportStudy,
  onOpenDayCourseBoard,
  onEnterDemoMode,
  onToast,
}) => {
  const activeSubjObj = fullHub.subjects.find((s) => s.subject_name === activeSubject);
  const activeTpl = activeSubjObj?.subject_template || 'math_physics';
  const isLanguageSubj = activeTpl === 'language';
  const isTheorySubj = activeTpl === 'theory_general';

  const [subTab, setSubTab] = useState<SubTabKey>('lectures');
  const [doneMap, setDoneMap] = useState<Record<string, boolean>>({});
  const [practiceMastery, setPracticeMastery] = useState<Record<string, number>>({});
  const [pickedOptionMap, setPickedOptionMap] = useState<Record<string, number>>({});
  const [checklistDoneMap, setChecklistDoneMap] = useState<Record<string, boolean>>({});
  const [practiceFilter, setPracticeFilter] = useState<'all' | 'todo' | 'mastered'>('all');
  const [openDrillMap, setOpenDrillMap] = useState<Record<string, boolean>>({});

  // Resource folder editor state
  const [resourceEditorOpen, setResourceEditorOpen] = useState(false);
  const [folderDraft, setFolderDraft] = useState('');
  const [resourceNotesDraft, setResourceNotesDraft] = useState('');
  const [savingResources, setSavingResources] = useState(false);
  const [rescanningResources, setRescanningResources] = useState(false);
  const [exportingPdfKey, setExportingPdfKey] = useState<string>('');

  // Active lesson plan selection when multiple versions exist
  const [selectedReviewId, setSelectedReviewId] = useState<string>('');
  const [selectedPreviewId, setSelectedPreviewId] = useState<string>('');

  const activeResource: SubjectResourceConfig | undefined = activeSubject
    ? (fullHub.subject_resources || {})[activeSubject]
    : undefined;

  const reviewPlans = useMemo<StudyLessonPlan[]>(
    () => (hub.lesson_plans || []).filter((p) => p.plan_type === 'review'),
    [hub.lesson_plans]
  );
  const previewPlans = useMemo<StudyLessonPlan[]>(
    () => (hub.lesson_plans || []).filter((p) => p.plan_type === 'preview'),
    [hub.lesson_plans]
  );

  const activeReviewPlan = useMemo<StudyLessonPlan | undefined>(
    () => reviewPlans.find((p) => p.id === selectedReviewId) || reviewPlans[0],
    [reviewPlans, selectedReviewId]
  );
  const activePreviewPlan = useMemo<StudyLessonPlan | undefined>(
    () => previewPlans.find((p) => p.id === selectedPreviewId) || previewPlans[0],
    [previewPlans, selectedPreviewId]
  );

  const multiLectureDays = useMemo(() => {
    const source = activeSubject ? hub.lectures : fullHub.lectures;
    const byDate = new Map<string, number>();
    source.forEach((l) => {
      if (l.record_date) byDate.set(l.record_date, (byDate.get(l.record_date) || 0) + 1);
    });
    return Array.from(byDate.entries())
      .filter(([, cnt]) => cnt >= 2)
      .sort((a, b) => b[0].localeCompare(a[0]));
  }, [activeSubject, fullHub.lectures, hub.lectures]);

  useEffect(() => {
    setSubTab('lectures');
    setResourceEditorOpen(false);
    setSelectedReviewId('');
    setSelectedPreviewId('');
    setOpenDrillMap({});
  }, [activeSubject]);

  useEffect(() => {
    try {
      const raw = localStorage.getItem('dt_study_assignments_done');
      if (raw) setDoneMap(JSON.parse(raw));
      const pm = localStorage.getItem('dt_practice_mastery_v1');
      if (pm) setPracticeMastery(JSON.parse(pm));
      const cl = localStorage.getItem('dt_plan_checklist_v1');
      if (cl) setChecklistDoneMap(JSON.parse(cl));
    } catch {}
  }, []);

  const toggleDone = (id: string) => {
    setDoneMap((prev) => {
      const nxt = { ...prev, [id]: !prev[id] };
      localStorage.setItem('dt_study_assignments_done', JSON.stringify(nxt));
      return nxt;
    });
  };

  const cyclePracticeMastery = (key: string) => {
    setPracticeMastery((prev) => {
      const cur = prev[key] || 0;
      const nextVal = (cur + 1) % 3; // 0: 待刷 -> 1: 需二刷 -> 2: 已掌握
      const nxt = { ...prev, [key]: nextVal };
      localStorage.setItem('dt_practice_mastery_v1', JSON.stringify(nxt));
      return nxt;
    });
  };

  const toggleChecklist = (key: string) => {
    setChecklistDoneMap((prev) => {
      const nxt = { ...prev, [key]: !prev[key] };
      localStorage.setItem('dt_plan_checklist_v1', JSON.stringify(nxt));
      return nxt;
    });
  };

  const openResourceEditor = () => {
    setFolderDraft((activeResource?.folder_paths || []).join('\n'));
    setResourceNotesDraft(activeResource?.notes || '');
    setResourceEditorOpen(true);
  };

  const formatPlanSwitcherLabel = (pl: StudyLessonPlan) => {
    const raw = (pl.title || '')
      .replace(/复习与靶向刷题集?|阶段复习教案?|预习导读教案?|下讲预习教案?/g, '')
      .replace(/^[：:·\-\s]+/, '')
      .replace(/\s*[：:]\s*/g, ' · ')
      .trim();
    const shortTxt = raw.length > 20 ? `${raw.slice(0, 19)}…` : raw;
    return shortTxt ? `${shortTxt} (V${pl.version_no})` : `V${pl.version_no}`;
  };

  const buildAgentPlanPrompt = (mode: 'review' | 'preview') => {
    const resFiles = activeResource?.indexed_files || [];
    const docOnly = resFiles.filter((f) => f.role !== 'board_photo');
    const boardCnt = resFiles.length - docOnly.length;
    const resDesc =
      resFiles.length > 0
        ? `已绑定的 ${docOnly.length} 份教材课件（${docOnly.map((f) => f.name).join('、')}）${boardCnt > 0 ? `及 ${boardCnt} 张课堂板书实拍` : ''}`
        : '本科目关联课件与笔记资料';
    if (mode === 'review') {
      return (
        `请使用 daytrace 工具为《${activeSubject}》生成或更新一份【渐进式白话复习与靶向刷题教案】：\n` +
        `1. 调用 \`daytrace(action="lesson_context", q="${activeSubject}")\` 拉取《${activeSubject}》全部已授课堂讲义与 ${resDesc}；\n` +
        `2. 严禁压缩跳步：每个知识模块先写 \`intuition\`（实物直觉比喻 + 可选 \`svg_diagram\` 受力/几何图）与 \`symbols\`（符号含义与单位），再给公式与 \`mini_example\`；8~10 道刷题每题先给 \`concept_recap\`（原理回顾），\`solution_steps\` 逐行展开建系、三角代值与叉积手算绝不跳步；\n` +
        `3. 调用 \`daytrace(action="writeback_lesson_plan", payload={...})\`（\`plan_type="review"\`）写回学习模块。`
      );
    }
    return (
      `请使用 daytrace 工具为《${activeSubject}》生成或更新一份【后续章节白话预习导读教案】：\n` +
      `1. 调用 \`daytrace(action="lesson_context", q="${activeSubject}")\` 查看当前已讲进度，并直接读取 ${resDesc} 的后续章节与参考笔记重点；\n` +
      `2. 用零门槛大白话梳理下一阶段核心概念（配 \`intuition\` 直觉比喻、\`svg_diagram\` 示意图、\`symbols\` 符号逐个认脸与英法术语对照），并附 3~4 道不跳步热身小题；\n` +
      `3. 调用 \`daytrace(action="writeback_lesson_plan", payload={...})\`（\`plan_type="preview"\`）写回学习模块。`
    );
  };

  /* ============================================================================
   * LEVEL 1: 科目分类书架
   * ========================================================================== */
  if (!activeSubject) {
    return (
      <div className="relative min-h-full">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-x-0 top-0 h-[360px]"
          style={{ background: daylightBackground() }}
        />
        <div className="relative mx-auto max-w-[1120px] px-5 sm:px-8 pt-6 sm:pt-8 pb-24">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div>
              <h1 className="text-display text-[var(--ink-primary)]">课程学习</h1>
              <p className="text-[13px] text-[var(--ink-tertiary)] mt-1">
                已收录 {fullHub.subjects.length} 门学科 · 共 {fullHub.lectures.length} 讲结构化原声讲义 · 默认交由外部高阶 Agent 结合资料库精修
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2 shrink-0">
              {onOpenDayCourseBoard && multiLectureDays.length > 0 && (
                <button
                  type="button"
                  onClick={() => onOpenDayCourseBoard(multiLectureDays[0][0])}
                  title="将同日多段课程讲义合并进单日复盘统一浏览"
                  className="btn-secondary !h-8 !text-[12px]"
                >
                  <Layers className="w-3.5 h-3.5 shrink-0" />
                  <span>
                    合并 {multiLectureDays[0][0].slice(5)} 的 {multiLectureDays[0][1]} 讲
                  </span>
                </button>
              )}
              <button type="button" onClick={onOpenVocabBook} className="btn-secondary !h-8 !text-[12px]">
                <BookMarked className="w-3.5 h-3.5 shrink-0" />
                <span>单词本</span>
                <span className="font-mono-tabular text-[var(--ink-tertiary)]">{vocabCount}</span>
              </button>
            </div>
          </div>

          {fullHub.subjects.length === 0 ? (
            <div className="mt-10 dt-glass-card p-8 space-y-3.5 max-w-xl">
              <div className="dt-section-title">还没有课程讲义</div>
              <p className="text-[14px] leading-[22px] text-[var(--ink-secondary)]">
                导入一节课的录音，系统完成本地 GPU 转写后由外部高阶 Agent 结合本科目资料文件夹产出精修讲义与复习/预习教案。
              </p>
              <div className="flex flex-wrap items-center gap-2.5 pt-0.5">
                <button type="button" onClick={() => onOpenImportStudy()} className="btn-primary">
                  <Plus className="w-3.5 h-3.5 shrink-0" />
                  <span>导入课程录音</span>
                </button>
                {onEnterDemoMode && !demoMode && (
                  <button type="button" onClick={onEnterDemoMode} className="btn-secondary">
                    <Sparkles className="w-3.5 h-3.5 shrink-0" />
                    <span>体验完整交互演示</span>
                  </button>
                )}
              </div>
            </div>
          ) : (
            <div className="mt-7 grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-5">
              {fullHub.subjects.map((sb) => {
                const tpl = sb.subject_template || 'math_physics';
                const tplLabel = (TEMPLATE_BADGE_MAP[tpl] || TEMPLATE_BADGE_MAP.math_physics).label;
                const subjColor = identityColor(sb.subject_name);
                const subjLectures = fullHub.lectures.filter((l) => l.subject_name === sb.subject_name);
                const latestLec = subjLectures[0];
                const pendingHwCount = fullHub.assignments.filter(
                  (a) => a.subject_name === sb.subject_name && !doneMap[a.id]
                ).length;
                const subjIndexed = (fullHub.subject_resources || {})[sb.subject_name]?.indexed_files || [];
                const subjBoardCnt = subjIndexed.filter((f) => f.role === 'board_photo').length;
                const subjDocCnt =
                  subjIndexed.length > 0
                    ? subjIndexed.length - subjBoardCnt
                    : sb.resource_file_count || 0;
                const refCnt = subjDocCnt + subjBoardCnt;
                const stats: [string, number][] =
                  tpl === 'language'
                    ? [
                        ['得分技巧', sb.exam_signal_count],
                        ['精听语篇', sb.passage_count || 0],
                        ['高频词', sb.vocab_count],
                      ]
                    : ([
                        ['必考防坑', sb.exam_signal_count],
                        ...(tpl !== 'theory_general' ? [['公式', sb.formula_count] as [string, number]] : []),
                        ...(sb.vocab_count > 0 ? [['外语词', sb.vocab_count] as [string, number]] : []),
                      ] as [string, number][]);

                return (
                  <button
                    key={sb.subject_name}
                    type="button"
                    onClick={() => onSelectSubject(sb.subject_name)}
                    className="group relative overflow-hidden text-left dt-card p-5 flex flex-col gap-3.5 cursor-pointer hover:-translate-y-0.5"
                  >
                    <span
                      aria-hidden="true"
                      style={{
                        background: `linear-gradient(90deg, ${subjColor} 0%, color-mix(in oklab, ${subjColor} 20%, transparent) 85%, transparent 100%)`,
                      }}
                      className="absolute inset-x-0 top-0 h-[2.5px] opacity-80 group-hover:opacity-100 transition-opacity"
                    />

                    <div className="flex items-start gap-3.5 pt-0.5">
                      <SubjectEmblem name={sb.subject_name} size="md" />
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-2">
                          <h2 className="text-heading text-[var(--ink-primary)] truncate">{sb.subject_name}</h2>
                        </div>
                        <div className="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-[12px] text-[var(--ink-tertiary)]">
                          <span>{tplLabel}</span>
                          <span>·</span>
                          <span className="font-mono-tabular">
                            {sb.session_count} 讲 · {formatDurationClock(sb.speech_duration_ms || sb.total_duration_ms)}
                          </span>
                        </div>
                      </div>
                      <ChevronRight className="w-4 h-4 mt-1 text-[var(--ink-4)] group-hover:text-[var(--ink-primary)] group-hover:translate-x-0.5 shrink-0 transition-all" />
                    </div>

                    {(refCnt > 0 || sb.has_review_plan || sb.has_preview_plan) && (
                      <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                        {subjDocCnt > 0 && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-[var(--surface-1)] border border-[var(--line)] px-2 py-0.5 font-medium text-[var(--ink-secondary)]">
                            <FolderOpen className="w-3 h-3 text-[var(--accent-ink)]" />
                            <span>教材课件 {subjDocCnt}</span>
                          </span>
                        )}
                        {subjBoardCnt > 0 && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/12 px-2 py-0.5 font-medium text-emerald-700 dark:text-emerald-300">
                            <Camera className="w-3 h-3" />
                            <span>板书 {subjBoardCnt}张</span>
                          </span>
                        )}
                        {sb.has_review_plan && (
                          <span className="rounded-full bg-[var(--accent-tint)] px-2 py-0.5 font-medium text-[var(--accent-ink)]">
                            含复习刷题
                          </span>
                        )}
                        {sb.has_preview_plan && (
                          <span className="rounded-full bg-emerald-500/14 px-2 py-0.5 font-medium text-emerald-700 dark:text-emerald-300">
                            含预习教案
                          </span>
                        )}
                      </div>
                    )}

                    {latestLec && (
                      <div className="rounded-xl bg-[var(--surface-1)] px-3 py-2 text-[13px] leading-5 text-[var(--ink-secondary)]">
                        <span className="text-[11px] font-medium text-[var(--ink-tertiary)] block mb-0.5">
                          最近讲次 · {latestLec.record_date.slice(5)}
                        </span>
                        <span className="line-clamp-1 font-medium text-[var(--ink-primary)]">
                          <InlineMathText text={latestLec.lecture_title || latestLec.title} />
                        </span>
                      </div>
                    )}

                    <div className="mt-auto pt-2.5 border-t border-[var(--line)] flex flex-wrap items-center justify-between gap-x-3 gap-y-1 text-[12px] text-[var(--ink-tertiary)]">
                      <div className="flex flex-wrap items-center gap-x-3.5 gap-y-1">
                        {stats.map(([lab, n]) => (
                          <span key={lab}>
                            {lab} <span className="font-mono-tabular font-semibold text-[var(--ink-primary)]">{n}</span>
                          </span>
                        ))}
                      </div>
                      {pendingHwCount > 0 && (
                        <span className="rounded-full bg-[var(--warn-tint)] px-2 py-0.5 text-[11px] font-medium text-[var(--warn)]">
                          {pendingHwCount} 项考核/待办
                        </span>
                      )}
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </div>
    );
  }

  /* ============================================================================
   * LEVEL 2: 单科专属空间（外部教材资料架 + 课堂讲义 + 复习刷题 + 预习教案）
   * ========================================================================== */
  const totalDurMs = hub.lectures.reduce((acc, l) => acc + (l.speech_duration_ms || l.duration_ms), 0);
  const badge = TEMPLATE_BADGE_MAP[activeTpl] || TEMPLATE_BADGE_MAP.math_physics;
  const indexedFiles = activeResource?.indexed_files || [];
  const docFilesWithIdx = indexedFiles
    .map((file, origIdx) => ({ file, origIdx }))
    .filter(({ file }) => file.role !== 'board_photo');
  const boardFilesCount = indexedFiles.length - docFilesWithIdx.length;
  const reviewDrillCount = activeReviewPlan?.practice_items?.length || 0;

  const allSubjectTabs: { id: SubTabKey; label: string; count?: string; show: boolean }[] = [
    { id: 'lectures', label: '课堂讲义', count: String(hub.lectures.length), show: true },
    {
      id: 'review',
      label: '复习与刷题',
      count: reviewDrillCount > 0 ? `${reviewDrillCount}题` : reviewPlans.length > 0 ? '已生成' : undefined,
      show: true,
    },
    {
      id: 'preview',
      label: '预习教案',
      count: previewPlans.length > 0 ? `V${activePreviewPlan?.version_no || 1}` : undefined,
      show: true,
    },
    {
      id: 'signals',
      label: isLanguageSubj ? '得分技巧与防坑' : '必考与防坑',
      count: String(hub.exam_signals.length),
      show: hub.exam_signals.length > 0,
    },
    {
      id: 'formulas',
      label: '核心公式与定理',
      count: String(hub.formulas.length),
      show: !isLanguageSubj && !isTheorySubj && hub.formulas.length > 0,
    },
    {
      id: 'glossary',
      label: isLanguageSubj ? '高频词汇短语' : '专业外语术语',
      count: String(hub.glossary.length),
      show: isLanguageSubj || hub.glossary.length > 0,
    },
    {
      id: 'assignments',
      label: '考核与作业',
      count: String(hub.assignments.length),
      show: hub.assignments.length > 0,
    },
  ];
  const subjectTabs = allSubjectTabs.filter((t) => t.show);

  // Filtered drills inside Review Plan
  const allDrills = activeReviewPlan?.practice_items || [];
  const filteredDrills = allDrills.filter((d) => {
    const mKey = `${activeReviewPlan?.id || activeSubject}_${d.id}`;
    const mState = practiceMastery[mKey] || 0;
    if (practiceFilter === 'mastered') return mState === 2;
    if (practiceFilter === 'todo') return mState < 2;
    return true;
  });
  const masteredCount = allDrills.filter((d) => (practiceMastery[`${activeReviewPlan?.id || activeSubject}_${d.id}`] || 0) === 2).length;
  const allFilteredOpen =
    filteredDrills.length > 0 &&
    filteredDrills.every((d) => Boolean(openDrillMap[`${activeReviewPlan?.id || activeSubject}_${d.id}`]));

  return (
    <div className="relative min-h-full">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-x-0 top-0 h-[320px]"
        style={{ background: daylightBackground() }}
      />
      <div className="relative cq-pane mx-auto max-w-[1040px] px-5 sm:px-8 pt-6 sm:pt-8 pb-24">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="min-w-0 flex items-center gap-3.5">
            <SubjectEmblem name={activeSubject} size="lg" />
            <div className="min-w-0">
              <h1 className="text-display text-[var(--ink-primary)] truncate">{activeSubject}</h1>
              <p className="mt-0.5 text-[13px] text-[var(--ink-tertiary)]">
                {badge.label} · <span className="font-mono-tabular">{hub.lectures.length}</span> 讲 ·{' '}
                <span className="font-mono-tabular">{formatDurationClock(totalDurMs)}</span>
                {indexedFiles.length > 0 && (
                  <>
                    {' '}
                    · 已关联 <span className="font-mono-tabular">{docFilesWithIdx.length}</span> 份教材课件
                    {boardFilesCount > 0 && (
                      <>
                        {' '}
                        + <span className="font-mono-tabular">{boardFilesCount}</span> 张课堂板书
                      </>
                    )}
                  </>
                )}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-1.5 shrink-0">
            {onOpenDayCourseBoard && multiLectureDays.length > 0 && (
              <button
                type="button"
                onClick={() => onOpenDayCourseBoard(multiLectureDays[0][0])}
                title="将同日分段课程合并进单日复盘统一浏览"
                className="btn-secondary !h-8 !text-[12px]"
              >
                <Layers className="w-3.5 h-3.5 shrink-0" />
                <span>
                  合并 {multiLectureDays[0][0].slice(5)} 的 {multiLectureDays[0][1]} 讲
                </span>
              </button>
            )}
            {hub.lectures.length > 0 && onExportSubjectPdf && !demoMode && (
              <button
                type="button"
                disabled={exportingPdfKey === `subj_${activeSubject}`}
                onClick={async () => {
                  setExportingPdfKey(`subj_${activeSubject}`);
                  try {
                    await onExportSubjectPdf(activeSubject);
                  } finally {
                    setExportingPdfKey('');
                  }
                }}
                className="btn-primary !h-8 !text-[12px]"
              >
                {exportingPdfKey === `subj_${activeSubject}` ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
                ) : (
                  <FileDown className="w-3.5 h-3.5 shrink-0" />
                )}
                <span>{exportingPdfKey === `subj_${activeSubject}` ? '生成长PDF中…' : '导出全科长PDF'}</span>
              </button>
            )}
            {hub.lectures.length > 0 && (
              <button type="button" onClick={() => onExportSubjectMd(activeSubject)} className="btn-secondary !h-8 !text-[12px]">
                <FileText className="w-3.5 h-3.5 shrink-0" />
                <span>导出MD</span>
              </button>
            )}
            <button
              type="button"
              onClick={() => onOpenImportStudy(activeSubject, activeTpl)}
              className="btn-secondary !h-8 !text-[12px]"
            >
              <Plus className="w-3.5 h-3.5 shrink-0" />
              <span>导入本科录音</span>
            </button>
          </div>
        </div>

        {/* 科目绑定外部教材与资料库架（External Reference Courseware & Senior Notes Shelf） */}
        <section className="mt-5 rounded-2xl bg-[var(--surface-raised)]/85 border border-[var(--line)] px-4 py-3.5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2 min-w-0">
              <FolderOpen className="w-4 h-4 text-[var(--accent-ink)] shrink-0" />
              <span className="text-[13px] font-semibold text-[var(--ink-primary)]">教材与外部参考资料库</span>
              {activeResource?.folder_paths?.length ? (
                <span className="text-[12px] font-mono-tabular text-[var(--ink-tertiary)] truncate max-w-[440px]">
                  {activeResource.folder_paths.join(' ; ')}
                </span>
              ) : (
                <span className="text-[12px] text-[var(--ink-tertiary)]">
                  绑定本科目课件、习题册或高分笔记目录后，Agent 精修讲义与生成教案时将自动跨资料多维引证
                </span>
              )}
            </div>

            {onSaveSubjectResources && !demoMode && (
              <div className="flex items-center gap-1.5 shrink-0">
                {onRescanSubjectResources && (activeResource?.folder_paths?.length || 0) > 0 && (
                  <button
                    type="button"
                    disabled={rescanningResources}
                    onClick={async () => {
                      setRescanningResources(true);
                      try {
                        await onRescanSubjectResources(activeSubject);
                      } finally {
                        setRescanningResources(false);
                      }
                    }}
                    title="重新扫描已绑定的资料目录，提取新放入的课件页码大纲与板书供 Agent 输出讲义参考"
                    className="btn-secondary !h-7 !px-2.5 !text-[12px]"
                  >
                    <RefreshCw className={`w-3.5 h-3.5 ${rescanningResources ? 'animate-spin' : ''}`} />
                    <span>{rescanningResources ? '正在识别…' : '刷新识别'}</span>
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => (resourceEditorOpen ? setResourceEditorOpen(false) : openResourceEditor())}
                  className="btn-ghost !h-7 !px-2.5 !text-[12px]"
                >
                  {resourceEditorOpen ? (
                    <>
                      <X className="w-3.5 h-3.5" />
                      <span>收起</span>
                    </>
                  ) : (
                    <>
                      <FolderOpen className="w-3.5 h-3.5" />
                      <span>{indexedFiles.length > 0 ? '管理资料目录' : '绑定资料文件夹'}</span>
                    </>
                  )}
                </button>
              </div>
            )}
          </div>

          {indexedFiles.length > 0 && (
            <div className="flex flex-wrap items-center gap-2">
              {docFilesWithIdx.map(({ file, origIdx }) => {
                const roleMeta = ROLE_LABEL_MAP[file.role] || ROLE_LABEL_MAP.reference;
                const previewHref = demoMode
                  ? undefined
                  : `/api/study/resources/file?subject=${encodeURIComponent(activeSubject)}&index=${origIdx}`;
                return (
                  <a
                    key={`${file.name}_${origIdx}`}
                    href={previewHref}
                    target={previewHref ? '_blank' : undefined}
                    rel={previewHref ? 'noreferrer' : undefined}
                    onClick={(e) => {
                      if (demoMode) {
                        e.preventDefault();
                        onToast?.('演示模式下展示样例资料索引；在本地模式下点击可直接打开原 PDF');
                      }
                    }}
                    className="group inline-flex items-center gap-2 rounded-xl bg-[var(--surface-1)] border border-[var(--line)] hover:border-[var(--line-strong)] px-3 py-1.5 text-[12.5px] transition-colors cursor-pointer"
                  >
                    <FileText className="w-3.5 h-3.5 text-[var(--ink-tertiary)] group-hover:text-[var(--accent-ink)] shrink-0" />
                    <span className={`rounded-md px-1.5 py-0.5 text-[10.5px] font-medium ${roleMeta.cls}`}>
                      {roleMeta.label}
                    </span>
                    <span className="font-medium text-[var(--ink-primary)] truncate max-w-[260px]">{file.name}</span>
                    {(file.page_count || 0) > 0 && (
                      <span className="font-mono-tabular text-[11px] text-[var(--ink-tertiary)]">{file.page_count}页</span>
                    )}
                    <ExternalLink className="w-3 h-3 text-[var(--ink-4)] group-hover:text-[var(--ink-secondary)] shrink-0" />
                  </a>
                );
              })}

              {boardFilesCount > 0 && (
                <span className="inline-flex items-center gap-2 rounded-xl bg-emerald-500/10 border border-emerald-500/25 px-3 py-1.5 text-[12.5px] text-emerald-700 dark:text-emerald-300">
                  <Camera className="w-3.5 h-3.5 shrink-0" />
                  <span className="font-semibold">课堂板书实拍 {boardFilesCount} 张</span>
                  <span className="text-[11.5px] opacity-80">供 Agent 跨资料校对讲义</span>
                </span>
              )}
            </div>
          )}

          {resourceEditorOpen && onSaveSubjectResources && (
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                const paths = folderDraft
                  .split(/\r?\n/)
                  .map((s) => s.trim())
                  .filter(Boolean);
                setSavingResources(true);
                try {
                  await onSaveSubjectResources(activeSubject, paths, resourceNotesDraft.trim());
                  setResourceEditorOpen(false);
                } finally {
                  setSavingResources(false);
                }
              }}
              className="pt-2 border-t border-[var(--line)] space-y-2.5"
            >
              <div className="space-y-1">
                <label className="block text-[12px] font-medium text-[var(--ink-secondary)]">
                  本地资料文件夹或文件路径（每行一个，支持自动扫描 PDF / Markdown / 讲义图片）
                </label>
                <textarea
                  rows={2}
                  value={folderDraft}
                  onChange={(e) => setFolderDraft(e.target.value)}
                  placeholder="例如：/Users/you/Courseware/Engineering_Mechanics"
                  className="w-full rounded-xl bg-[var(--surface-1)] border border-[var(--line)] px-3 py-2 text-[12.5px] font-mono-tabular text-[var(--ink-primary)] focus:outline-none focus:border-[var(--accent)]"
                />
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <input
                  type="text"
                  value={resourceNotesDraft}
                  onChange={(e) => setResourceNotesDraft(e.target.value)}
                  placeholder="可选备注（如：含官方英文讲义、习题册与往届高分推导笔记）"
                  className="flex-1 min-w-[220px] h-8 rounded-xl bg-[var(--surface-1)] border border-[var(--line)] px-3 text-[12.5px] text-[var(--ink-primary)] focus:outline-none focus:border-[var(--accent)]"
                />
                <button type="submit" disabled={savingResources} className="btn-primary !h-8 !px-3.5 !text-[12px]">
                  {savingResources ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Check className="w-3.5 h-3.5" />}
                  <span>{savingResources ? '正在扫描建立索引…' : '保存并索引资料'}</span>
                </button>
              </div>
            </form>
          )}
        </section>

        {/* 单科主内容舱 */}
        <div className="mt-4 dt-glass-card p-5 sm:p-6">
          <div
            className="flex flex-nowrap items-center gap-x-5 overflow-x-auto no-scrollbar border-b border-[var(--line)] -mt-1"
            role="tablist"
            aria-label={`${activeSubject}学习模块视图`}
          >
            {subjectTabs.map((t) => {
              const active = subTab === t.id;
              return (
                <button
                  key={t.id}
                  id={`study-tab-${t.id}`}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => setSubTab(t.id)}
                  className={`relative flex-none h-9 inline-flex items-center gap-1.5 text-[13px] whitespace-nowrap transition-colors cursor-pointer ${
                    active ? 'text-[var(--ink-primary)] font-semibold' : 'text-[var(--ink-tertiary)] hover:text-[var(--ink-primary)]'
                  }`}
                >
                  <span>{t.label}</span>
                  {t.count && (
                    <span className="font-mono-tabular text-[11.5px] font-normal text-[var(--ink-tertiary)]">
                      {t.count}
                    </span>
                  )}
                  {active && (
                    <motion.span
                      layoutId="study-subtab-pill"
                      transition={{ type: 'spring', stiffness: 520, damping: 42 }}
                      className="absolute bottom-0 inset-x-0 border-b-[2.5px] border-[var(--accent)]"
                    />
                  )}
                </button>
              );
            })}
          </div>

          <div className="mt-5" role="tabpanel" aria-labelledby={`study-tab-${subTab}`}>
            {subTab === 'lectures' ? (
              <div className="divide-y divide-[var(--line)]">
                {hub.lectures.map((lec, idx) => {
                  const isLang = lec.subject_template === 'language';
                  const stats: [string, number][] = isLang
                    ? [
                        ['得分技巧', lec.exam_signal_count],
                        ['精听语篇', lec.passage_count || 0],
                        ['词汇短语', lec.vocab_count],
                      ]
                    : ([
                        ...((lec.concept_count || 0) > 0 ? [['概念讲透', lec.concept_count || 0] as [string, number]] : []),
                        ['公式', lec.formula_count],
                        ['例题', lec.example_count],
                        ['防坑', lec.exam_signal_count],
                        ...(lec.vocab_count > 0 ? [['专业词', lec.vocab_count] as [string, number]] : []),
                      ] as [string, number][]);
                  return (
                    <button
                      key={lec.id}
                      type="button"
                      onClick={() => onOpenLecture(lec.id, activeSubject)}
                      className="group relative w-full text-left -mx-2 px-2 py-3.5 first:pt-1.5 last:pb-1 rounded-xl hover:bg-[var(--surface-hover)] transition-colors cursor-pointer grid grid-cols-[56px_minmax(0,1fr)_auto] gap-x-4"
                      style={{ width: 'calc(100% + 1rem)' }}
                    >
                      <span className="pt-0.5 text-[12px] font-mono-tabular text-[var(--ink-tertiary)]">
                        第 {hub.lectures.length - idx} 讲
                      </span>
                      <span className="min-w-0 space-y-1">
                        <span className="block text-heading text-[var(--ink-primary)]">
                          <InlineMathText text={lec.lecture_title || lec.title} />
                        </span>
                        {lec.one_line_takeaway && (
                          <span className="block text-[13px] leading-5 text-[var(--ink-secondary)] line-clamp-2">
                            <InlineMathText text={lec.one_line_takeaway} />
                          </span>
                        )}
                        <span className="flex flex-wrap items-center gap-x-4 gap-y-1 pt-0.5 text-[12px] text-[var(--ink-tertiary)]">
                          {stats.map(([lab, n]) => (
                            <span key={lab}>
                              {lab} <span className="font-mono-tabular text-[var(--ink-primary)]">{n}</span>
                            </span>
                          ))}
                          {(lec.version_count || 1) > 1 && (
                            <span className="rounded-md bg-[var(--accent-tint)] px-1.5 py-0.5 text-[11px] font-mono-tabular font-medium text-[var(--accent-ink)]">
                              V{lec.active_version || 1} 精修
                            </span>
                          )}
                        </span>
                      </span>
                      <span className="pt-0.5 text-right text-[12px] font-mono-tabular text-[var(--ink-tertiary)] whitespace-nowrap">
                        {lec.record_date.slice(5)}
                        <span className="block">{formatDurationClock(lec.speech_duration_ms || lec.duration_ms)}</span>
                      </span>
                    </button>
                  );
                })}
              </div>
            ) : subTab === 'review' ? (
              /* ===================== 复习教案与靶向刷题训练场 ===================== */
               activeReviewPlan ? (
                <div className="space-y-8">
                  {reviewPlans.length > 1 && (
                    <div
                      role="tablist"
                      aria-label="选择章节复习教案"
                      className="flex items-center gap-1.5 overflow-x-auto no-scrollbar border-b border-[var(--line)] pb-1"
                    >
                      {reviewPlans.map((pl) => {
                        const selected = pl.id === activeReviewPlan.id;
                        return (
                          <button
                            key={pl.id}
                            type="button"
                            role="tab"
                            aria-selected={selected}
                            onClick={() => setSelectedReviewId(pl.id)}
                            className="relative shrink-0 h-8 px-3 rounded-t-lg text-[13px] text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink-primary)] cursor-pointer transition-colors aria-selected:text-[var(--accent-ink)] aria-selected:after:content-[''] aria-selected:after:absolute aria-selected:after:inset-x-2 aria-selected:after:bottom-0 aria-selected:after:border-b-2 aria-selected:after:border-[var(--accent)]"
                          >
                            {formatPlanSwitcherLabel(pl)}
                          </button>
                        );
                      })}
                    </div>
                  )}

                  <div className="rounded-2xl bg-[var(--surface-1)] border border-[var(--line)] p-4 sm:p-5 space-y-3">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="space-y-1 min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="inline-flex items-center gap-1 rounded-full bg-[var(--accent-tint)] px-2.5 py-0.5 text-[11.5px] font-semibold text-[var(--accent-ink)]">
                            <Target className="w-3.5 h-3.5" aria-hidden="true" />
                            <span>复习与靶向刷题教案 · V{activeReviewPlan.version_no}</span>
                          </span>
                          {activeReviewPlan.scope_label && (
                            <span className="text-[12px] text-[var(--ink-tertiary)]">{activeReviewPlan.scope_label}</span>
                          )}
                        </div>
                        <h2 className="text-[17px] font-bold text-[var(--ink-primary)] leading-snug">
                          <InlineMathText text={activeReviewPlan.title} />
                        </h2>
                      </div>

                      <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                        <button
                          type="button"
                          onClick={async () => {
                            await navigator.clipboard.writeText(buildAgentPlanPrompt('review'));
                            onToast?.('已复制复习刷题教案更新指令，粘贴给外部 Agent 即可迭代新题');
                          }}
                          className="btn-secondary !h-7 !px-2.5 !text-[12px]"
                        >
                          <Copy className="w-3.5 h-3.5" />
                          <span>让 Agent 更新题库</span>
                        </button>
                        {onExportLessonPlanPdf && !demoMode && (
                          <>
                            <button
                              type="button"
                              disabled={exportingPdfKey === `${activeReviewPlan.id}_full`}
                              onClick={async () => {
                                setExportingPdfKey(`${activeReviewPlan.id}_full`);
                                try {
                                  await onExportLessonPlanPdf(activeReviewPlan.id, true);
                                } finally {
                                  setExportingPdfKey('');
                                }
                              }}
                              className="btn-primary !h-7 !px-2.5 !text-[12px]"
                            >
                              {exportingPdfKey === `${activeReviewPlan.id}_full` ? (
                                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                              ) : (
                                <FileDown className="w-3.5 h-3.5" />
                              )}
                              <span>导出长PDF</span>
                            </button>
                            {(activeReviewPlan.practice_items?.length || 0) > 0 && (
                              <button
                                type="button"
                                disabled={exportingPdfKey === `${activeReviewPlan.id}_blank`}
                                onClick={async () => {
                                  setExportingPdfKey(`${activeReviewPlan.id}_blank`);
                                  try {
                                    await onExportLessonPlanPdf(activeReviewPlan.id, false);
                                  } finally {
                                    setExportingPdfKey('');
                                  }
                                }}
                                title="导出隐去解析与答案的空白题卷长PDF，适合导入平板手写限时模考"
                                className="btn-secondary !h-7 !px-2.5 !text-[12px]"
                              >
                                <span>空白题卷PDF</span>
                              </button>
                            )}
                          </>
                        )}
                        {onExportLessonPlanMd && (
                          <button
                            type="button"
                            onClick={() => onExportLessonPlanMd(activeReviewPlan.id)}
                            className="btn-secondary !h-7 !px-2.5 !text-[12px]"
                          >
                            <FileText className="w-3.5 h-3.5" />
                            <span>MD</span>
                          </button>
                        )}
                      </div>
                    </div>

                    {activeReviewPlan.summary && (
                      <p className="text-[14px] leading-[23px] text-[var(--ink-secondary)]">
                        <InlineMathText text={activeReviewPlan.summary} />
                      </p>
                    )}

                    {(activeReviewPlan.source_refs?.length || 0) > 0 && (
                      <div className="flex flex-wrap items-center gap-1.5 pt-1 text-[11.5px] text-[var(--ink-tertiary)]">
                        <span>多维结合来源：</span>
                        {activeReviewPlan.source_refs.map((sr, i) => (
                          <span
                            key={i}
                            className="rounded-md bg-[var(--surface-raised)] border border-[var(--line)] px-2 py-0.5 font-mono-tabular text-[var(--ink-secondary)]"
                          >
                            {sr}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>

                   {/* 1. 核心知识串联模块（统一教材排版与四色语义） */}
                  {(activeReviewPlan.sections?.length || 0) > 0 && (
                    <section className="space-y-6">
                      <h3 className="text-[18px] leading-[26px] font-semibold text-[var(--ink-primary)] flex items-baseline border-b border-[var(--line)] pb-2.5">
                        核心知识梳理
                        <span className="dt-count ml-2">{activeReviewPlan.sections.length}</span>
                      </h3>
                      <div className="space-y-7">
                        {activeReviewPlan.sections.map((sec, idx) => (
                          <div
                            key={idx}
                            className="rounded-2xl bg-[var(--surface-1)] border border-[var(--line)] p-5 sm:p-7 space-y-5"
                          >
                            <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-[var(--line)] pb-3">
                              <h4 className="text-[17.5px] leading-[26px] font-semibold text-[var(--ink-primary)]">
                                <span className="font-mono-tabular text-[var(--ink-tertiary)] mr-2">{idx + 1}.</span>
                                <InlineMathText text={sec.title} />
                              </h4>
                              {sec.source_ref && (
                                <span className="text-[12px] font-mono-tabular text-[var(--ink-tertiary)]">
                                  {sec.source_ref}
                                </span>
                              )}
                            </div>

                            {sec.core_question && (
                              <p className="dt-tb-prose font-medium">
                                <InlineMathText text={sec.core_question} />
                              </p>
                            )}

                            {sec.svg_diagram && <SchematicDiagramBox svg={sec.svg_diagram} caption={sec.svg_caption} />}

                            {sec.intuition && <MathProseBlock text={sec.intuition} className="dt-tb-prose" />}

                            {sec.summary && <MathProseBlock text={sec.summary} className="dt-tb-prose-secondary" />}

                            {sec.formula_latex && (
                              <div className="dt-math-display text-[17px]">
                                <KatexBlock latex={sec.formula_latex} displayMode />
                              </div>
                            )}

                            {(sec.symbols?.length || 0) > 0 && (
                              <div className="dt-sem-given space-y-1.5">
                                <div className="text-[13px] dt-sem-given-label">符号与前提说明</div>
                                <ul className="space-y-1.5 text-[15px] leading-[1.68] text-[var(--ink-primary)]">
                                  {sec.symbols!.map((sym, sIdx) => (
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

                            {(sec.structured_steps?.length || 0) > 0 && (
                              <StructuredStepsList structuredSteps={sec.structured_steps} />
                            )}

                            {(sec.key_points?.length || 0) > 0 && (
                              <ul className="space-y-2 dt-tb-prose">
                                {sec.key_points!.map((kp, kIdx) => (
                                  <li key={kIdx} className="grid grid-cols-[16px_minmax(0,1fr)] items-baseline">
                                    <span className="text-[var(--ink-tertiary)] select-none">·</span>
                                    <MathProseBlock text={kp} className="dt-tb-prose-secondary" />
                                  </li>
                                ))}
                              </ul>
                            )}

                            {(sec.physical_judgment || sec.mini_example) && (
                              <SemanticJudgmentBox
                                label={sec.physical_judgment ? '物理判断' : '算例核验'}
                                text={sec.physical_judgment || sec.mini_example}
                              />
                            )}

                            {sec.pitfall && <SemanticPitfallBox text={sec.pitfall} />}

                            {sec.teacher_note && <TeacherNoteDisclosure note={sec.teacher_note} />}
                          </div>
                        ))}
                      </div>
                    </section>
                  )}

                  {/* 2. 靶向刷题训练（先动笔算，再展开核对） */}
                  {allDrills.length > 0 && (
                    <section className="space-y-4" aria-labelledby="practice-drills-heading">
                      <div className="flex flex-wrap items-center justify-between gap-3">
                        <div className="flex flex-wrap items-center gap-3">
                          <h3 id="practice-drills-heading" className="dt-section-title flex items-baseline">
                            靶向刷题训练（先纸笔手算，再展开对答案）
                            <span className="dt-count">{allDrills.length}</span>
                          </h3>
                          <span className="rounded-full bg-emerald-500/14 px-2.5 py-0.5 text-[11.5px] font-mono-tabular font-medium text-emerald-700 dark:text-emerald-300">
                            已掌握 {masteredCount}/{allDrills.length}
                          </span>
                        </div>

                        <div className="flex flex-wrap items-center gap-1.5">
                          {(
                            [
                              ['all', '全部'],
                              ['todo', '待攻克'],
                              ['mastered', '已掌握'],
                            ] as const
                          ).map(([fKey, fLab]) => (
                            <button
                              key={fKey}
                              type="button"
                              onClick={() => setPracticeFilter(fKey)}
                              className={`h-7 px-2.5 rounded-lg text-[12px] cursor-pointer transition-colors ${
                                practiceFilter === fKey
                                  ? 'bg-[var(--ink-primary)] text-[var(--bg-canvas)] font-medium'
                                  : 'bg-[var(--surface-1)] text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)]'
                              }`}
                            >
                              {fLab}
                            </button>
                          ))}

                          <button
                            type="button"
                            aria-expanded={allFilteredOpen}
                            onClick={() => {
                              const nextOpen = !allFilteredOpen;
                              setOpenDrillMap((prev) => {
                                const nxt = { ...prev };
                                filteredDrills.forEach((d) => {
                                  nxt[`${activeReviewPlan.id}_${d.id}`] = nextOpen;
                                });
                                return nxt;
                              });
                            }}
                            className="btn-ghost !h-7 !px-2.5 !text-[12px]"
                          >
                            {allFilteredOpen ? '收起全部解析' : '展开全部解析'}
                          </button>
                        </div>
                      </div>

                      <div className="space-y-4">
                        {filteredDrills.map((drill, dIdx) => {
                          const mKey = `${activeReviewPlan.id}_${drill.id}`;
                          const mState = practiceMastery[mKey] || 0;
                          const pickedOpt = pickedOptionMap[mKey];
                          const isOpen = Boolean(openDrillMap[mKey]);
                          const masteryMeta =
                            mState === 2
                              ? { label: '已掌握', cls: 'bg-emerald-500/16 text-emerald-700 dark:text-emerald-300' }
                              : mState === 1
                              ? { label: '需二刷', cls: 'bg-amber-500/16 text-amber-700 dark:text-amber-300' }
                              : { label: '待刷', cls: 'bg-[var(--surface-raised)] text-[var(--ink-tertiary)]' };

                          return (
                            <div
                              key={drill.id || dIdx}
                              className="rounded-2xl bg-[var(--surface-1)] border border-[var(--line)] p-5 sm:p-7 space-y-4"
                            >
                              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--line)] pb-3">
                                <div className="flex flex-wrap items-center gap-2.5">
                                  <span className="font-mono-tabular text-[14px] font-semibold text-[var(--ink-primary)]">
                                    题 {String(dIdx + 1).padStart(2, '0')}
                                  </span>
                                  <span
                                    className={`inline-flex items-center rounded-md border px-2 py-0.5 text-[11.5px] font-semibold ${
                                      (drill.difficulty || '').includes('拔高') || (drill.difficulty || '').includes('易错')
                                        ? 'bg-rose-500/12 text-rose-700 dark:text-rose-300 border-rose-500/25'
                                        : 'bg-[var(--accent-tint)] text-[var(--accent-ink)] border-transparent'
                                    }`}
                                  >
                                    {drill.difficulty || '核心题'}
                                  </span>
                                  {drill.kind && (
                                    <span className="text-[13px] font-medium text-[var(--ink-secondary)]">
                                      {drill.kind}
                                    </span>
                                  )}
                                  {drill.source_ref && (
                                    <span className="text-[12px] font-mono-tabular text-[var(--ink-tertiary)]">
                                      · {drill.source_ref}
                                    </span>
                                  )}
                                </div>

                                <button
                                  type="button"
                                  onClick={() => cyclePracticeMastery(mKey)}
                                  title="点击切换掌握状态：待刷 → 需二刷 → 已掌握"
                                  className={`h-6 px-2.5 rounded-full text-[11.5px] font-medium cursor-pointer transition-colors ${masteryMeta.cls}`}
                                >
                                  {masteryMeta.label}
                                </button>
                              </div>

                              <MathProseBlock text={drill.question} className="dt-tb-prose" />

                              {drill.svg_diagram && (
                                <SchematicDiagramBox svg={drill.svg_diagram} caption={drill.svg_caption} />
                              )}

                              {(drill.given || drill.find) && (
                                <GivenFindBox given={drill.given} find={drill.find} />
                              )}

                              {(drill.options?.length || 0) > 0 && (
                                <div className="dt-cq-two-col pt-0.5">
                                  {drill.options!.map((opt, oIdx) => {
                                    const chosen = pickedOpt === oIdx;
                                    return (
                                      <button
                                        key={oIdx}
                                        type="button"
                                        onClick={() => setPickedOptionMap((p) => ({ ...p, [mKey]: oIdx }))}
                                        className={`text-left rounded-xl px-3.5 py-2.5 text-[14.5px] leading-[1.6] border transition-colors cursor-pointer ${
                                          chosen
                                            ? 'bg-[var(--accent-tint)] border-[var(--accent)] text-[var(--ink-primary)] font-medium'
                                            : 'bg-[var(--bg-canvas)] border-[var(--line)] text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)]'
                                        }`}
                                      >
                                        <InlineMathText text={opt} />
                                      </button>
                                    );
                                  })}
                                </div>
                              )}

                              {drill.hint && (
                                <div className="text-[14px] leading-[1.65] text-[var(--ink-tertiary)] max-w-[42em]">
                                  审题提示：<InlineMathText text={drill.hint} />
                                </div>
                              )}

                              <details
                                open={isOpen}
                                onToggle={(e) => {
                                  const el = e.currentTarget;
                                  setOpenDrillMap((prev) => ({ ...prev, [mKey]: el.open }));
                                }}
                                className="dt-disclosure pt-2.5 border-t border-[var(--line)]"
                              >
                                <summary className="text-[14px] font-semibold text-[var(--accent-ink)] py-1">
                                  查看标准分步推导与结论
                                </summary>
                                <div className="pt-4 space-y-4">
                                  {drill.concept_recap && (
                                    <div className="dt-sem-given text-[15px] leading-[1.68] text-[var(--ink-primary)] max-w-[44em]">
                                      <span className="dt-sem-given-label mr-1.5">已知定理与思路：</span>
                                      <InlineMathText text={drill.concept_recap} />
                                    </div>
                                  )}

                                  {drill.comparison_cases && drill.comparison_cases.length > 0 && (
                                    <ComparisonCasesGrid cases={drill.comparison_cases} />
                                  )}

                                  {((drill.structured_steps && drill.structured_steps.length > 0) ||
                                    (drill.solution_steps && drill.solution_steps.length > 0)) && (
                                    <StructuredStepsList
                                      structuredSteps={drill.structured_steps}
                                      legacySteps={drill.solution_steps}
                                    />
                                  )}

                                  {drill.answer_latex && (
                                    <div className="dt-math-display text-[16.5px]">
                                      <KatexBlock latex={drill.answer_latex} displayMode />
                                    </div>
                                  )}

                                  {drill.answer_text && (
                                    <div className="pt-1 dt-tb-prose">
                                      <strong className="font-semibold text-[var(--ink-primary)] mr-1.5">结论：</strong>
                                      <InlineMathText text={drill.answer_text} />
                                    </div>
                                  )}

                                  {drill.physical_check && (
                                    <SemanticJudgmentBox label="物理判断" text={drill.physical_check} />
                                  )}

                                  {drill.trap && <SemanticPitfallBox text={drill.trap} />}

                                  {drill.teacher_note && <TeacherNoteDisclosure note={drill.teacher_note} />}
                                </div>
                              </details>
                            </div>
                          );
                        })}
                      </div>
                    </section>
                  )}

                  {/* 3. 考前上场自检清单 */}
                  {(activeReviewPlan.checklist?.length || 0) > 0 && (
                    <section className="space-y-2.5">
                      <h3 className="dt-section-title">考前 / 随堂测上场核对单</h3>
                      <div className="dt-group">
                        {activeReviewPlan.checklist.map((item, cIdx) => {
                          const txt = typeof item === 'string' ? item : item.text;
                          const cKey = `${activeReviewPlan.id}_chk_${cIdx}`;
                          const checked = Boolean(checklistDoneMap[cKey]);
                          return (
                            <button
                              key={cKey}
                              type="button"
                              onClick={() => toggleChecklist(cKey)}
                              className="dt-group-row w-full text-left py-2.5 flex items-start gap-2.5 cursor-pointer"
                            >
                              <span
                                className={`mt-1 w-4 h-4 rounded-full border-[1.5px] flex items-center justify-center shrink-0 ${
                                  checked
                                    ? 'bg-[var(--accent)] border-[var(--accent)] text-white'
                                    : 'border-[var(--line-strong)]'
                                }`}
                              >
                                {checked && <Check className="w-2.5 h-2.5 stroke-[3]" />}
                              </span>
                              <span
                                className={`text-[13.5px] leading-[21px] ${
                                  checked ? 'line-through text-[var(--ink-tertiary)]' : 'text-[var(--ink-primary)]'
                                }`}
                              >
                                <InlineMathText text={txt} />
                              </span>
                            </button>
                          );
                        })}
                      </div>
                    </section>
                  )}
                </div>
              ) : (
                <div className="py-8 space-y-3 max-w-xl">
                  <div className="dt-section-title">尚未生成《{activeSubject}》复习与刷题教案</div>
                  <p className="text-[13.5px] leading-[22px] text-[var(--ink-secondary)]">
                    由外部高阶 Agent 综合本科目已授全部课堂转录与绑定的教材、习题册、高分笔记，为你定制阶段知识点串联与交互式靶向刷题集。
                  </p>
                  <button
                    type="button"
                    onClick={async () => {
                      await navigator.clipboard.writeText(buildAgentPlanPrompt('review'));
                      onToast?.('已复制生成指令，直接粘贴给外部 Agent 即可生成复习刷题教案');
                    }}
                    className="btn-primary !h-8 !text-[12.5px]"
                  >
                    <Sparkles className="w-3.5 h-3.5" />
                    <span>复制发给 Agent 生成复习与刷题教案指令</span>
                  </button>
                </div>
              )
            ) : subTab === 'preview' ? (
              /* ===================== 预习导读教案 ===================== */
              activePreviewPlan ? (
                <div className="space-y-8">
                  {previewPlans.length > 1 && (
                    <div
                      role="tablist"
                      aria-label="选择章节预习教案"
                      className="flex items-center gap-1.5 overflow-x-auto no-scrollbar border-b border-[var(--line)] pb-1"
                    >
                      {previewPlans.map((pl) => {
                        const selected = pl.id === activePreviewPlan.id;
                        return (
                          <button
                            key={pl.id}
                            type="button"
                            role="tab"
                            aria-selected={selected}
                            onClick={() => setSelectedPreviewId(pl.id)}
                            className="relative shrink-0 h-8 px-3 rounded-t-lg text-[13px] text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink-primary)] cursor-pointer transition-colors aria-selected:text-[var(--accent-ink)] aria-selected:after:content-[''] aria-selected:after:absolute aria-selected:after:inset-x-2 aria-selected:after:bottom-0 aria-selected:after:border-b-2 aria-selected:after:border-[var(--accent)]"
                          >
                            {formatPlanSwitcherLabel(pl)}
                          </button>
                        );
                      })}
                    </div>
                  )}

                  <div className="rounded-2xl bg-[var(--surface-1)] border border-[var(--line)] p-4 sm:p-5 space-y-3">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="space-y-1 min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/14 px-2.5 py-0.5 text-[11.5px] font-semibold text-emerald-700 dark:text-emerald-300">
                            <Compass className="w-3.5 h-3.5" aria-hidden="true" />
                            <span>后续内容预习导读教案 · V{activePreviewPlan.version_no}</span>
                          </span>
                          {activePreviewPlan.scope_label && (
                            <span className="text-[12px] text-[var(--ink-tertiary)]">{activePreviewPlan.scope_label}</span>
                          )}
                        </div>
                        <h2 className="text-[17px] font-bold text-[var(--ink-primary)] leading-snug">
                          <InlineMathText text={activePreviewPlan.title} />
                        </h2>
                      </div>

                      <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                        <button
                          type="button"
                          onClick={async () => {
                            await navigator.clipboard.writeText(buildAgentPlanPrompt('preview'));
                            onToast?.('已复制预习教案更新指令，粘贴给外部 Agent 即可推进下一章预习');
                          }}
                          className="btn-secondary !h-7 !px-2.5 !text-[12px]"
                        >
                          <Copy className="w-3.5 h-3.5" />
                          <span>推进下一章预习</span>
                        </button>
                        {onExportLessonPlanPdf && !demoMode && (
                          <button
                            type="button"
                            disabled={exportingPdfKey === `${activePreviewPlan.id}_full`}
                            onClick={async () => {
                              setExportingPdfKey(`${activePreviewPlan.id}_full`);
                              try {
                                await onExportLessonPlanPdf(activePreviewPlan.id, true);
                              } finally {
                                setExportingPdfKey('');
                              }
                            }}
                            className="btn-primary !h-7 !px-2.5 !text-[12px]"
                          >
                            {exportingPdfKey === `${activePreviewPlan.id}_full` ? (
                              <Loader2 className="w-3.5 h-3.5 animate-spin" />
                            ) : (
                              <FileDown className="w-3.5 h-3.5" />
                            )}
                            <span>导出长PDF</span>
                          </button>
                        )}
                        {onExportLessonPlanMd && (
                          <button
                            type="button"
                            onClick={() => onExportLessonPlanMd(activePreviewPlan.id)}
                            className="btn-secondary !h-7 !px-2.5 !text-[12px]"
                          >
                            <FileText className="w-3.5 h-3.5" />
                            <span>MD</span>
                          </button>
                        )}
                      </div>
                    </div>

                    {activePreviewPlan.summary && (
                      <p className="text-[14px] leading-[23px] text-[var(--ink-secondary)]">
                        <InlineMathText text={activePreviewPlan.summary} />
                      </p>
                    )}

                    {(activePreviewPlan.source_refs?.length || 0) > 0 && (
                      <div className="flex flex-wrap items-center gap-1.5 pt-1 text-[11.5px] text-[var(--ink-tertiary)]">
                        <span>预习参考来源：</span>
                        {activePreviewPlan.source_refs.map((sr, i) => (
                          <span
                            key={i}
                            className="rounded-md bg-[var(--surface-raised)] border border-[var(--line)] px-2 py-0.5 font-mono-tabular text-[var(--ink-secondary)]"
                          >
                            {sr}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>

                   {(activePreviewPlan.sections?.length || 0) > 0 && (
                    <section className="space-y-6">
                      <h3 className="text-[18px] leading-[26px] font-semibold text-[var(--ink-primary)] flex items-baseline border-b border-[var(--line)] pb-2.5">
                        先修概念导读
                        <span className="dt-count ml-2">{activePreviewPlan.sections.length}</span>
                      </h3>
                      <div className="space-y-7">
                        {activePreviewPlan.sections.map((sec, idx) => (
                          <div
                            key={idx}
                            className="rounded-2xl bg-[var(--surface-1)] border border-[var(--line)] p-5 sm:p-7 space-y-5"
                          >
                            <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-[var(--line)] pb-3">
                              <h4 className="text-[17.5px] leading-[26px] font-semibold text-[var(--ink-primary)]">
                                <span className="font-mono-tabular text-[var(--ink-tertiary)] mr-2">{idx + 1}.</span>
                                <InlineMathText text={sec.title} />
                              </h4>
                              {sec.source_ref && (
                                <span className="text-[12px] font-mono-tabular text-[var(--ink-tertiary)]">
                                  {sec.source_ref}
                                </span>
                              )}
                            </div>

                            {sec.core_question && (
                              <p className="dt-tb-prose font-medium">
                                <InlineMathText text={sec.core_question} />
                              </p>
                            )}

                            {sec.svg_diagram && <SchematicDiagramBox svg={sec.svg_diagram} caption={sec.svg_caption} />}

                            {sec.intuition && <MathProseBlock text={sec.intuition} className="dt-tb-prose" />}

                            {sec.summary && <MathProseBlock text={sec.summary} className="dt-tb-prose-secondary" />}

                            {sec.formula_latex && (
                              <div className="dt-math-display text-[17px]">
                                <KatexBlock latex={sec.formula_latex} displayMode />
                              </div>
                            )}

                            {(sec.symbols?.length || 0) > 0 && (
                              <div className="dt-sem-given space-y-1.5">
                                <div className="text-[13px] dt-sem-given-label">课堂新符号说明</div>
                                <ul className="space-y-1.5 text-[15px] leading-[1.68] text-[var(--ink-primary)]">
                                  {sec.symbols!.map((sym, sIdx) => (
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

                            {(sec.structured_steps?.length || 0) > 0 && (
                              <StructuredStepsList structuredSteps={sec.structured_steps} />
                            )}

                            {(sec.key_points?.length || 0) > 0 && (
                              <ul className="space-y-2 dt-tb-prose">
                                {sec.key_points!.map((kp, kIdx) => (
                                  <li key={kIdx} className="grid grid-cols-[16px_minmax(0,1fr)] items-baseline">
                                    <span className="text-[var(--ink-tertiary)] select-none">·</span>
                                    <MathProseBlock text={kp} className="dt-tb-prose-secondary" />
                                  </li>
                                ))}
                              </ul>
                            )}

                            {(sec.physical_judgment || sec.mini_example) && (
                              <SemanticJudgmentBox
                                label={sec.physical_judgment ? '物理判断' : '算例核验'}
                                text={sec.physical_judgment || sec.mini_example}
                              />
                            )}

                            {sec.pitfall && <SemanticPitfallBox text={sec.pitfall} />}

                            {sec.teacher_note && <TeacherNoteDisclosure note={sec.teacher_note} />}
                          </div>
                        ))}
                      </div>
                    </section>
                  )}

                  {(activePreviewPlan.practice_items?.length || 0) > 0 && (
                    <section className="space-y-5">
                      <h3 className="text-[18px] leading-[26px] font-semibold text-[var(--ink-primary)] flex items-baseline border-b border-[var(--line)] pb-2.5">
                        课前预习自测题
                        <span className="dt-count ml-2">{activePreviewPlan.practice_items.length}</span>
                      </h3>
                      <div className="space-y-5">
                        {activePreviewPlan.practice_items.map((q, qIdx) => (
                          <div
                            key={q.id || qIdx}
                            className="rounded-2xl bg-[var(--surface-1)] border border-[var(--line)] p-5 sm:p-6 space-y-4"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--line)] pb-2.5">
                              <span className="text-[14.5px] font-semibold text-[var(--ink-primary)]">
                                预习题 {qIdx + 1} · {q.kind || '概念预演'}
                              </span>
                              {q.source_ref && (
                                <span className="text-[12px] font-mono-tabular text-[var(--ink-tertiary)]">
                                  {q.source_ref}
                                </span>
                              )}
                            </div>
                            <MathProseBlock text={q.question} className="dt-tb-prose" />
                            {q.svg_diagram && <SchematicDiagramBox svg={q.svg_diagram} caption={q.svg_caption} />}
                            {(q.given || q.find) && <GivenFindBox given={q.given} find={q.find} />}
                            {q.hint && (
                              <div className="text-[14px] leading-[1.65] text-[var(--ink-tertiary)] max-w-[42em]">
                                提示：<InlineMathText text={q.hint} />
                              </div>
                            )}
                            <details className="dt-disclosure pt-2 border-t border-[var(--line)]">
                              <summary className="text-[13.5px] font-semibold text-[var(--accent-ink)] py-0.5">
                                查看标准推导与结论
                              </summary>
                              <div className="pt-3.5 space-y-3.5">
                                {q.concept_recap && (
                                  <div className="dt-sem-given text-[15px] leading-[1.68] text-[var(--ink-primary)] max-w-[44em]">
                                    <span className="dt-sem-given-label mr-1.5">已知定义：</span>
                                    <InlineMathText text={q.concept_recap} />
                                  </div>
                                )}
                                <StructuredStepsList
                                  structuredSteps={q.structured_steps}
                                  legacySteps={q.solution_steps}
                                />
                                {q.answer_latex && (
                                  <div className="dt-math-display text-[16px]">
                                    <KatexBlock latex={q.answer_latex} displayMode />
                                  </div>
                                )}
                                {q.answer_text && (
                                  <div className="dt-tb-prose">
                                    <strong className="font-semibold text-[var(--ink-primary)] mr-1.5">结论：</strong>
                                    <InlineMathText text={q.answer_text} />
                                  </div>
                                )}
                                {q.trap && <SemanticPitfallBox text={q.trap} />}
                              </div>
                            </details>
                          </div>
                        ))}
                      </div>
                    </section>
                  )}

                  {(activePreviewPlan.checklist?.length || 0) > 0 && (
                    <section className="space-y-2.5">
                      <h3 className="dt-section-title">进教室前 5 分钟自检清单</h3>
                      <div className="dt-group">
                        {activePreviewPlan.checklist.map((item, cIdx) => {
                          const txt = typeof item === 'string' ? item : item.text;
                          const cKey = `${activePreviewPlan.id}_prechk_${cIdx}`;
                          const checked = Boolean(checklistDoneMap[cKey]);
                          return (
                            <button
                              key={cKey}
                              type="button"
                              onClick={() => toggleChecklist(cKey)}
                              className="dt-group-row w-full text-left py-2.5 flex items-start gap-2.5 cursor-pointer"
                            >
                              <span
                                className={`mt-1 w-4 h-4 rounded-full border-[1.5px] flex items-center justify-center shrink-0 ${
                                  checked
                                    ? 'bg-emerald-600 border-emerald-600 text-white'
                                    : 'border-[var(--line-strong)]'
                                }`}
                              >
                                {checked && <Check className="w-2.5 h-2.5 stroke-[3]" />}
                              </span>
                              <span
                                className={`text-[13.5px] leading-[21px] ${
                                  checked ? 'line-through text-[var(--ink-tertiary)]' : 'text-[var(--ink-primary)]'
                                }`}
                              >
                                <InlineMathText text={txt} />
                              </span>
                            </button>
                          );
                        })}
                      </div>
                    </section>
                  )}
                </div>
              ) : (
                <div className="py-8 space-y-3 max-w-xl">
                  <div className="dt-section-title">尚未生成《{activeSubject}》预习导读教案</div>
                  <p className="text-[13.5px] leading-[22px] text-[var(--ink-secondary)]">
                    绑定本科目课件与参考笔记文件夹后，可一键复制指令让外部 Agent 超前梳理后续授课内容、外教符号体系与考试重点。
                  </p>
                  <button
                    type="button"
                    onClick={async () => {
                      await navigator.clipboard.writeText(buildAgentPlanPrompt('preview'));
                      onToast?.('已复制预习教案生成指令，直接粘贴给外部 Agent 即可执行');
                    }}
                    className="btn-primary !h-8 !text-[12.5px]"
                  >
                    <BookOpen className="w-3.5 h-3.5" />
                    <span>复制发给 Agent 生成预习教案指令</span>
                  </button>
                </div>
              )
            ) : subTab === 'signals' ? (
              <div className="divide-y divide-[var(--line)]">
                {hub.exam_signals.map((sig) => {
                  const badgeCls =
                    sig.importance === '必考'
                      ? 'bg-rose-500/12 text-rose-700 dark:text-rose-300 border-rose-500/25'
                      : sig.importance === '易错'
                      ? 'bg-amber-500/12 text-amber-700 dark:text-amber-300 border-amber-500/25'
                      : 'bg-[var(--accent-tint)] text-[var(--accent-ink)] border-transparent';
                  return (
                    <div
                      key={sig.id}
                      className="grid grid-cols-[54px_minmax(0,1fr)_auto] gap-x-3.5 py-4 items-start"
                    >
                      <span
                        className={`mt-0.5 inline-flex items-center justify-center rounded-md border px-2 py-0.5 text-[12px] font-semibold ${badgeCls}`}
                      >
                        {sig.importance}
                      </span>
                      <div className="min-w-0 space-y-2">
                        <div className="dt-tb-prose font-medium">
                          <InlineMathText text={sig.point} />
                          {sig.source_ref && (
                            <span className="ml-2 text-[12px] font-normal font-mono-tabular text-[var(--ink-tertiary)]">
                              · {sig.source_ref}
                            </span>
                          )}
                        </div>
                        {sig.pitfall && <SemanticPitfallBox text={sig.pitfall} />}
                        <div className="text-[12.5px] text-[var(--ink-tertiary)] truncate">
                          {sig.record_date.slice(5)} · <InlineMathText text={sig.session_title} />
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => onOpenLecture(sig.session_id, activeSubject, sig.start_ms)}
                        className="time-anchor h-fit mt-0.5"
                      >
                        {sig.time_label}
                      </button>
                    </div>
                  );
                })}
              </div>
            ) : subTab === 'formulas' ? (
              <div className="space-y-8">
                {hub.formulas.map((fm) => (
                  <div key={fm.id} className="space-y-2">
                    <div className="flex items-baseline justify-between gap-3">
                      <span className="flex flex-wrap items-center gap-2 text-[15px] leading-[22px] font-semibold text-[var(--ink-primary)]">
                        <span><InlineMathText text={fm.name} /></span>
                        {fm.source_ref && (
                          <span className="rounded-md bg-[var(--surface-1)] border border-[var(--line)] px-1.5 py-0.5 text-[11px] font-normal font-mono-tabular text-[var(--ink-secondary)]">
                            {fm.source_ref}
                          </span>
                        )}
                      </span>
                      <button
                        type="button"
                        onClick={() => onOpenLecture(fm.session_id, activeSubject, fm.start_ms)}
                        className="time-anchor shrink-0"
                      >
                        {fm.record_date.slice(5)} {fm.time_label}
                      </button>
                    </div>
                    {fm.latex && (
                      <div className="rounded-xl bg-[var(--surface-1)] px-4 py-4 text-center text-[17px]">
                        <KatexBlock latex={fm.latex} displayMode />
                      </div>
                    )}
                    {fm.condition && (
                      <p className="text-[13px] leading-[21px] text-[var(--ink-secondary)]">
                        <span className="text-[var(--ink-tertiary)]">适用前提：</span>
                        <InlineMathText text={fm.condition} />
                      </p>
                    )}
                    {fm.usage && (
                      <p className="text-[13px] leading-[21px] text-[var(--ink-secondary)]">
                        <span className="text-[var(--ink-tertiary)]">解题套路：</span>
                        <InlineMathText text={fm.usage} />
                      </p>
                    )}
                  </div>
                ))}
              </div>
            ) : subTab === 'glossary' ? (
              <div>
                {hub.glossary.map((g) => {
                  const collected = vocabTermSet.has(g.term.trim().toLowerCase());
                  return (
                    <div
                      key={g.id}
                      className="py-3 border-b border-[var(--line)] last:border-0 flex items-start justify-between gap-4"
                    >
                      <div className="min-w-0 flex-1 space-y-0.5">
                        <div className="flex flex-wrap items-baseline gap-x-2">
                          <span className="text-[15px] leading-[22px] font-semibold text-[var(--ink-primary)]">{g.term}</span>
                          {g.phonetic && <span className="text-[12px] text-[var(--ink-tertiary)]">{g.phonetic}</span>}
                          {g.lang_note && <span className="text-[12px] text-[var(--ink-tertiary)]">{g.lang_note}</span>}
                        </div>
                        <div className="text-[14px] leading-[22px] text-[var(--ink-secondary)]">
                          <InlineMathText text={g.meaning} />
                        </div>
                        {g.collocation && (
                          <div className="text-[13px] leading-[21px] text-[var(--ink-secondary)]">
                            <InlineMathText text={g.collocation} />
                          </div>
                        )}
                      </div>
                      <div className="flex items-center gap-2 shrink-0 pt-0.5">
                        <button
                          type="button"
                          onClick={() => onOpenLecture(g.session_id, activeSubject, g.start_ms)}
                          className="time-anchor"
                        >
                          {g.time_label}
                        </button>
                        <button
                          type="button"
                          disabled={collected}
                          onClick={() => onAddVocabFromHub(g)}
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
            ) : (
              <div>
                {hub.assignments.map((a) => {
                  const done = Boolean(doneMap[a.id]);
                  return (
                    <div
                      key={a.id}
                      className={`py-3 border-b border-[var(--line)] last:border-0 grid grid-cols-[24px_minmax(0,1fr)_auto] gap-x-2 ${
                        done ? 'opacity-55' : ''
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => toggleDone(a.id)}
                        aria-label={done ? '标记未完成' : '标记完成'}
                        className={`mt-[3px] w-4 h-4 rounded-full border-[1.5px] flex items-center justify-center cursor-pointer ${
                          done
                            ? 'bg-[var(--accent)] border-[var(--accent)] text-white'
                            : 'border-[var(--line-strong)] hover:border-[var(--accent)]'
                        }`}
                      >
                        {done && <Check className="w-2.5 h-2.5 stroke-[3]" />}
                      </button>
                      <div className="min-w-0 space-y-0.5">
                        <div
                          className={`text-[14px] leading-[22px] ${
                            done ? 'line-through text-[var(--ink-tertiary)]' : 'text-[var(--ink-primary)]'
                          }`}
                        >
                          <InlineMathText text={a.task} />
                        </div>
                        <div className="text-[12px] text-[var(--ink-tertiary)]">
                          {a.deadline && <span className="text-[var(--warn)]">{a.deadline} · </span>}
                          {a.session_title} · {a.record_date.slice(5)}
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => onOpenLecture(a.session_id, activeSubject, a.start_ms)}
                        className="time-anchor h-fit mt-0.5"
                      >
                        {a.time_label}
                      </button>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
