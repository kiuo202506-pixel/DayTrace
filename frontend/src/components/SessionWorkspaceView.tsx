import React, { useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import {
  AlignLeft,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronsLeft,
  ChevronsRight,
  Copy,
  Edit3,
  FileDown,
  FileText,
  GitMerge,
  GraduationCap,
  Headphones,
  Languages,
  LayoutDashboard,
  ListChecks,
  Loader2,
  MessageSquareQuote,
  MoreHorizontal,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  RotateCw,
  Search,
  Share2,
  Sparkles,
  Trash2,
  UserCheck,
  Volume2,
  VolumeX,
  Wand2,
  X,
  Zap,
} from 'lucide-react';
import {
  InsightCard,
  PromptTemplate,
  Segment,
  SessionDetail,
  Speaker,
  StudyGlossaryItem,
  WaveformBar,
} from '../types';
import { apiFetch, formatDurationClock, notifyExclusiveAudioPlay, subscribeExclusiveAudio } from '../api';
import { SidebarToggleIcon } from './BrandIcons';
import { ModalShell } from './StudioModals';
import { WaveformScrubber } from './WaveformScrubber';
import { UtteranceStream } from './UtteranceStream';
import { InsightsPanel } from './InsightsPanel';
import { InlineMathText, StudyNotesPanel } from './StudyNotesPanel';

interface ParagraphBlock {
  id: string;
  speaker_id: string | null;
  speaker_name: string;
  cluster_label: string;
  start_ms: number;
  end_ms: number;
  rel_label: string;
  wall_start: string;
  segments: Segment[];
}

function formatRelHms(ms: number): string {
  const sec = Math.max(0, Math.floor(ms / 1000));
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

function resolveColor(speakers: Speaker[], speakerId: string | null, speakerName: string): string {
  const found = speakers.find((s) => s.id === speakerId || s.name === speakerName);
  if (found) return found.color;
  const fallback = ['#5B7FD6', '#3E9E8F', '#C2803A', '#B5578F', '#7A6FD0', '#4F9BC4', '#8C9A3E', '#C0605A'];
  let hash = 0;
  for (let i = 0; i < speakerName.length; i++) hash = (hash * 31 + speakerName.charCodeAt(i)) | 0;
  return fallback[Math.abs(hash) % fallback.length];
}

interface SessionWorkspaceViewProps {
  session: SessionDetail;
  speakers: Speaker[];
  templates: PromptTemplate[];
  waveform: { total_ms: number; bars: WaveformBar[] };
  reanalyzing: boolean;
  rescoringAsr?: boolean;
  studyGenerating?: boolean;
  preferredDigestMode?: 'general' | 'study';
  knownSubjects?: string[];
  vocabTermSet?: Set<string>;
  sceneValue: string;
  selectedIds: Set<number>;
  soloSpeaker: string | null;
  speakerFilter: string | null;
  jumpTarget?: { segId: number; startMs: number; nonce: number } | null;
  onSceneChange: (v: string) => void;
  onReanalyze: () => void;
  onBackfillGeneral?: () => void;
  onGenerateStudy?: (subjectOverride?: string, templateOverride?: string) => void;
  onSwitchVersion?: (versionNo: number) => void;
  onUpdateSubject?: (newSubject: string) => void;
  onAddVocabItem?: (item: StudyGlossaryItem, subject: string, sessionId: string, recordDate: string) => void;
  onBatchAddVocab?: (items: StudyGlossaryItem[], subject: string, sessionId: string, recordDate: string) => void;
  onUploadBoardMedia?: (files: File[]) => Promise<void>;
  onDeleteBoardMedia?: (mediaId: number) => void;
  onExportStudyMd?: () => void;
  onExportStudyPdf?: () => Promise<void>;
  onMergeSiblingSession?: (secondaryId: string) => Promise<void>;
  onEnrollLecturer?: (lecturerName: string) => Promise<void>;
  onToast?: (msg: string) => void;
  onRescoreAsr?: () => void;
  onRenameSession: (newTitle: string) => Promise<void>;
  onToggleSidebar: () => void;
  onOpenDayHub: () => void;
  onOpenLexicon: () => void;
  onOpenExportMd: () => void;
  onOpenDeleteConfirm: () => void;
  onOpenTemplates: () => void;
  onOpenNewCard: () => void;
  onToggleSolo: (nm: string) => void;
  onToggleSpeakerFilter: (nm: string) => void;
  onToggleSelect: (segId: number, shiftKey: boolean) => void;
  onClearSelection: () => void;
  onHoverSeg: (segId: number | null) => void;
  onOpenReassignSingle: (rect: DOMRect, seg: Segment) => void;
  onOpenReassignTrack: (rect: DOMRect, speakerName: string, count: number) => void;
  onOpenBatchReassign: (rect: DOMRect) => void;
  onBatchMerge: () => void;
  onBatchDelete: () => void;
  onQuickAcceptSuggest: (seg: Segment) => void;
  onQuickAssignSpeaker: (seg: Segment, speakerId: string) => void;
  onOpenSplitEditor: (seg: Segment) => void;
  onCopySegment: (seg: Segment) => void;
  onToggleApproveCard: (card: InsightCard) => void;
  onSaveEditCard: (card: InsightCard, title: string, body: string) => void;
  onDeleteCard: (cardId: number) => void;
  onCopyCard: (card: InsightCard) => void;
  onToggleApproveAllCards: () => void;
  headerExtra?: React.ReactNode;
  sidebarOpen?: boolean;
}

const SPEEDS = [1.0, 1.25, 1.5, 2.0];

export const SessionWorkspaceView: React.FC<SessionWorkspaceViewProps> = ({
  session,
  speakers,
  templates,
  waveform,
  reanalyzing,
  rescoringAsr = false,
  studyGenerating = false,
  preferredDigestMode = 'general',
  knownSubjects = [],
  vocabTermSet,
  sceneValue,
  selectedIds,
  soloSpeaker,
  speakerFilter,
  jumpTarget = null,
  sidebarOpen = true,
  onSceneChange,
  onReanalyze,
  onBackfillGeneral,
  onGenerateStudy,
  onSwitchVersion,
  onUpdateSubject,
  onAddVocabItem,
  onBatchAddVocab,
  onUploadBoardMedia,
  onDeleteBoardMedia,
  onExportStudyMd,
  onExportStudyPdf,
  onMergeSiblingSession,
  onEnrollLecturer,
  onToast,
  onRescoreAsr,
  onRenameSession,
  onToggleSidebar,
  onOpenDayHub,
  onOpenLexicon,
  onOpenExportMd,
  onOpenDeleteConfirm,
  onOpenTemplates,
  onOpenNewCard,
  onToggleSolo,
  onToggleSpeakerFilter,
  onToggleSelect,
  onClearSelection,
  onHoverSeg,
  onOpenReassignSingle,
  onOpenReassignTrack,
  onOpenBatchReassign,
  onBatchMerge,
  onBatchDelete,
  onQuickAcceptSuggest,
  onQuickAssignSpeaker,
  onOpenSplitEditor,
  onCopySegment,
  onToggleApproveCard,
  onSaveEditCard,
  onDeleteCard,
  onCopyCard,
  onToggleApproveAllCards,
  headerExtra,
}) => {
  // Left Pane state ('digest' = 智能纪要, 'speakers' = 发言人, 'studio' = 声波与卡片)
  const [leftTab, setLeftTab] = useState<'digest' | 'speakers' | 'studio'>('digest');
  const [mobilePane, setMobilePane] = useState<'digest' | 'transcript'>('digest');
  const [digestTrackView, setDigestTrackView] = useState<'general' | 'study'>(() =>
    session.analysis_track === 'study' || preferredDigestMode === 'study' ? 'study' : 'general'
  );
  const [leftCollapsed, setLeftCollapsed] = useState(false);
  const [rightCollapsed, setRightCollapsed] = useState(false);
  const splitContainerRef = useRef<HTMLDivElement>(null);
  const isStudyPrimary =
    session.analysis_track === 'study' ||
    preferredDigestMode === 'study' ||
    Boolean(session.subject_name) ||
    session.mode === 'classroom';
  const splitStorageKey = isStudyPrimary ? 'dt_split_study_left_pct' : 'dt_split_left_pct';
  const defaultLeftPct = isStudyPrimary ? 64 : 46;
  const [leftWidthPct, setLeftWidthPct] = useState<number>(() => {
    try {
      const saved = Number(localStorage.getItem(splitStorageKey));
      if (Number.isFinite(saved) && saved >= 26 && saved <= 82) return saved;
    } catch {}
    return defaultLeftPct;
  });

  useEffect(() => {
    try {
      const saved = Number(localStorage.getItem(splitStorageKey));
      if (Number.isFinite(saved) && saved >= 26 && saved <= 82) {
        setLeftWidthPct(saved);
        return;
      }
    } catch {}
    setLeftWidthPct(defaultLeftPct);
  }, [splitStorageKey, defaultLeftPct]);
  const [isDraggingSplit, setIsDraggingSplit] = useState(false);
  const [outlineExpanded, setOutlineExpanded] = useState(true);
  const [agentModalOpen, setAgentModalOpen] = useState(false);
  const [agentDiag, setAgentDiag] = useState<any | null>(null);
  const [loadingAgentDiag, setLoadingAgentDiag] = useState(false);
  const [enrollingLecturer, setEnrollingLecturer] = useState(false);
  const [exportingPdf, setExportingPdf] = useState(false);

  const inferredLecturerName = useMemo(() => {
    const genericLabels = new Set(['授课讲师', '课堂讲师', '旁人/课堂交谈', '课前/课间交流', '本人']);
    for (const sp of speakers) {
      if (sp.is_wearer && sp.name) genericLabels.add(sp.name.trim());
    }
    for (const seg of session.segments) {
      const nm = (seg.speaker_name || '').trim();
      if (nm && !genericLabels.has(nm) && !nm.startsWith('发言人')) return nm;
    }
    const mc = (session.matched_course || '').trim();
    const mParen = mc.match(/[（(]([^）)]+)[）)]/);
    if (mParen && mParen[1]) return mParen[1].trim();
    return session.subject_name ? `${session.subject_name}讲师` : '';
  }, [session.id, session.segments, session.matched_course, session.subject_name, speakers]);

  const [lecturerDraft, setLecturerDraft] = useState(inferredLecturerName);
  useEffect(() => {
    setLecturerDraft(inferredLecturerName);
  }, [session.id, inferredLecturerName]);

  const openAgentRefineModal = async () => {
    setAgentModalOpen(true);
    if (session.id.startsWith('demo_sess_')) {
      setAgentDiag({
        asr_diagnostics: {
          segment_count: session.segments.length,
          mean_rms_db: -28.4,
          quiet_segment_count: 3,
          quality_grade: 'good',
        },
        sibling_sessions: [],
        prior_lectures: [{ id: 'demo_prev', title: '前序课程示例讲义' }],
      });
      return;
    }
    setLoadingAgentDiag(true);
    try {
      const res = await apiFetch<any>(
        `/api/agent/session/${encodeURIComponent(session.id)}/refine-context?include_paragraphs=false`
      );
      setAgentDiag(res);
    } catch {
      setAgentDiag(null);
    } finally {
      setLoadingAgentDiag(false);
    }
  };

  const agentRefinePrompt = useMemo(() => {
    const isStudy =
      Boolean(session.subject_name) ||
      session.mode === 'classroom' ||
      digestTrackView === 'study' ||
      session.analysis_track === 'study' ||
      session.analysis_track === 'both';
    const sibs: any[] = agentDiag?.sibling_sessions || [];
    const resFiles: any[] = agentDiag?.subject_resources?.indexed_files || [];
    const docOnly = resFiles.filter((f: any) => f.role !== 'board_photo');
    const boardCnt = resFiles.length - docOnly.length;
    const sibLine =
      sibs.length > 0
        ? `\n2. 检测到同日对照录音批次：${sibs.map((s) => `\`${s.id}\`（${s.title}，均值 ${s.mean_rms_db ?? '—'}dB）`).join('、')}，请一并拉取交叉比对补全漏字，并调用 \`merge_sessions\` 将副机位录音归档划一；`
        : '\n2. 检查远场低音量或同音术语识别偏差并按句修正（保留原始转写）；';
    const resLine =
      resFiles.length > 0
        ? `\n3. 重点参考本科目已识别的 ${docOnly.length} 份课件/习题集（${docOnly.map((f: any) => f.name).join('、')}）${boardCnt > 0 ? `及 ${boardCnt} 张课堂板书实拍` : ''}，调用 \`daytrace(action="read_courseware", payload={"subject_name": "${session.subject_name || ''}", "file_index": 0, "start_page": 1, "end_page": 20})\` 读取对应章节原页与原题全文逐行对齐推导，并在 \`source_ref\` 中标明精确页码；`
        : '\n3. 对照前后讲次保持符号体系一致，对杂音遮盖片段填入 `uncertain_ranges` 诚实标注；';
    const writeStep = isStudy
      ? `\n4. 双产出同步写回（默认同时生成纪要与讲义，不要只写讲义）：先调用 \`daytrace(action="writeback_study", session_id="${session.id}", payload=...)\` 写回学科讲义，再调用 \`daytrace(action="writeback_general", session_id="${session.id}", payload={..., "target_track": "both"})\` 写回结构化课堂纪要（纪要正文与要点中的数学符号同样用 \`$...$\` 包裹）。`
      : `\n4. 按规范 Schema 调用 \`daytrace(action="writeback_general", session_id="${session.id}", payload=...)\` 写回结构化纪要与待办卡片。`;
    return (
      `请使用 daytrace 工具接管精修我这场录音（批次 ID：\`${session.id}\`，日期：${session.record_date}，标题：《${session.title}》）：\n` +
      `1. 先调用 \`daytrace(action="refine_context", session_id="${session.id}")\` 读取完整转写段落、声学诊断、关联教材资料与前序课程脉络；` +
      sibLine +
      resLine +
      writeStep
    );
  }, [agentDiag, digestTrackView, session.analysis_track, session.id, session.mode, session.record_date, session.subject_name, session.title]);

  const startSplitDrag = (e: React.PointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDraggingSplit(true);
    const move = (ev: PointerEvent) => {
      const container = splitContainerRef.current;
      if (!container) return;
      const rect = container.getBoundingClientRect();
      if (rect.width <= 120) return;
      const rawPct = ((ev.clientX - rect.left) / rect.width) * 100;
      const clamped = Math.round(Math.min(82, Math.max(26, rawPct)) * 10) / 10;
      setLeftWidthPct(clamped);
      try {
        localStorage.setItem(splitStorageKey, String(clamped));
      } catch {}
    };
    const up = () => {
      setIsDraggingSplit(false);
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
      window.removeEventListener('pointercancel', up);
      document.body.style.cursor = '';
      document.body.style.userSelect = '';
    };
    document.body.style.cursor = 'col-resize';
    document.body.style.userSelect = 'none';
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
    window.addEventListener('pointercancel', up);
  };

  const resetSplitWidth = () => {
    setLeftWidthPct(defaultLeftPct);
    try {
      localStorage.setItem(splitStorageKey, String(defaultLeftPct));
    } catch {}
  };

  // Right Transcript state ('paragraph' = 飞书自然段模式, 'sentence' = 逐句声纹精校模式)
  const [transcriptMode, setTranscriptMode] = useState<'paragraph' | 'sentence'>('paragraph');
  const [showRawAsr, setShowRawAsr] = useState(false);
  const [sentenceFilter, setSentenceFilter] = useState<'all' | 'pending' | 'tagged' | 'triage'>('all');
  const [ctxMenu, setCtxMenu] = useState<{ x: number; y: number; seg: Segment } | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [searchOpen, setSearchOpen] = useState(false);

  // Title inline editing
  const [editingTitle, setEditingTitle] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const [titleDraft, setTitleDraft] = useState(session.title);

  // Continuous Full-Session Audio Player State + Web Audio Preamp Gain Booster
  const GAIN_PCTS = [100, 150, 200, 300] as const;
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const webAudioRef = useRef<{
    ctx: AudioContext;
    gain: GainNode;
    el: HTMLAudioElement;
  } | null>(null);
  const pendingSeekSecRef = useRef<{ sec: number; autoPlay: boolean } | null>(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [currentTimeMs, setCurrentTimeMs] = useState(0);
  const [durationMs, setDurationMs] = useState(session.duration_ms || 1000);
  const [speedIdx, setSpeedIdx] = useState(0);
  const [gainIdx, setGainIdx] = useState(0);
  const [muted, setMuted] = useState(false);
  const lastScrolledSegRef = useRef<number | null>(null);

  const ensureAudioGainGraph = (pct: number) => {
    const a = audioRef.current;
    if (!a) return;
    if (pct <= 100 && !webAudioRef.current) return;
    try {
      if (!webAudioRef.current) {
        const AudioCtx = window.AudioContext || (window as any).webkitAudioContext;
        if (!AudioCtx) return;
        const ctx: AudioContext = new AudioCtx();
        const src = ctx.createMediaElementSource(a);
        const gain = ctx.createGain();
        const limiter = ctx.createDynamicsCompressor();
        limiter.threshold.value = -3;
        limiter.knee.value = 6;
        limiter.ratio.value = 12;
        limiter.attack.value = 0.003;
        limiter.release.value = 0.15;
        src.connect(gain);
        gain.connect(limiter);
        limiter.connect(ctx.destination);
        webAudioRef.current = { ctx, gain, el: a };
      }
      webAudioRef.current.gain.gain.value = pct / 100;
      if (webAudioRef.current.ctx.state === 'suspended') {
        webAudioRef.current.ctx.resume().catch(() => {});
      }
    } catch {}
  };

  useEffect(() => {
    return () => {
      if (webAudioRef.current) {
        webAudioRef.current.ctx.close().catch(() => {});
        webAudioRef.current = null;
      }
    };
  }, []);

  useEffect(() => {
    setTitleDraft(session.title);
    setEditingTitle(false);
    setShowRawAsr(false);
    setCtxMenu(null);
    if (session.analysis_track === 'study') {
      setDigestTrackView('study');
    } else if (
      preferredDigestMode === 'study' &&
      (session.analysis_track === 'both' || Boolean(session.study_notes?.schema))
    ) {
      setDigestTrackView('study');
    } else {
      setDigestTrackView('general');
    }
  }, [session.id, session.title, session.analysis_track, preferredDigestMode]);

  useEffect(() => {
    if (!ctxMenu) return;
    const close = () => setCtxMenu(null);
    window.addEventListener('click', close);
    return () => window.removeEventListener('click', close);
  }, [ctxMenu]);

  // Reset & wire continuous `/api/sessions/{id}/audio` player when session changes
  useEffect(() => {
    if (!audioRef.current) {
      audioRef.current = new Audio();
    }
    const a = audioRef.current;
    a.pause();
    pendingSeekSecRef.current = null;
    a.preload = 'metadata';
    a.src = `/api/sessions/${encodeURIComponent(session.id)}/audio`;
    a.playbackRate = SPEEDS[speedIdx];
    a.muted = muted;
    setIsPlaying(false);
    setCurrentTimeMs(0);
    const maxSegMs = session.segments.length
      ? session.segments[session.segments.length - 1].end_ms
      : 1000;
    setDurationMs(Math.max(session.duration_ms || 0, maxSegMs, 1000));
    lastScrolledSegRef.current = null;

    const onTimeUpdate = () => {
      setCurrentTimeMs(Math.floor(a.currentTime * 1000));
    };
    const onLoadedMeta = () => {
      if (Number.isFinite(a.duration) && a.duration > 0) {
        setDurationMs((prev) => Math.max(prev, Math.floor(a.duration * 1000)));
      }
      if (pendingSeekSecRef.current) {
        const { sec, autoPlay } = pendingSeekSecRef.current;
        pendingSeekSecRef.current = null;
        try {
          a.currentTime = sec;
        } catch {}
        if (autoPlay) a.play().catch(() => {});
      }
    };
    const onEnded = () => setIsPlaying(false);
    const onPlay = () => {
      setIsPlaying(true);
      if (webAudioRef.current && webAudioRef.current.ctx.state === 'suspended') {
        webAudioRef.current.ctx.resume().catch(() => {});
      }
      notifyExclusiveAudioPlay('workspace');
    };
    const onPause = () => setIsPlaying(false);
    const unsubExclusive = subscribeExclusiveAudio('workspace', () => {
      a.pause();
    });

    a.addEventListener('timeupdate', onTimeUpdate);
    a.addEventListener('loadedmetadata', onLoadedMeta);
    a.addEventListener('ended', onEnded);
    a.addEventListener('play', onPlay);
    a.addEventListener('pause', onPause);
    return () => {
      unsubExclusive();
      a.pause();
      a.removeEventListener('timeupdate', onTimeUpdate);
      a.removeEventListener('loadedmetadata', onLoadedMeta);
      a.removeEventListener('ended', onEnded);
      a.removeEventListener('play', onPlay);
      a.removeEventListener('pause', onPause);
    };
  }, [session.id]);

  const seekAndPlay = (targetMs: number, autoPlay = true, scrollTarget = true) => {
    const a = audioRef.current;
    if (!a) return;
    const clampedMs = Math.max(0, Math.min(targetMs, durationMs));
    const targetSec = clampedMs / 1000;
    setCurrentTimeMs(clampedMs);
    if (a.readyState >= 1) {
      pendingSeekSecRef.current = null;
      try {
        a.currentTime = targetSec;
      } catch {}
      if (autoPlay) {
        a.play().catch(() => {});
      }
    } else {
      pendingSeekSecRef.current = { sec: targetSec, autoPlay };
      a.load();
    }
    if (scrollTarget) {
      const hit = session.segments.find((s) => s.end_ms >= clampedMs) || session.segments[0];
      if (hit) {
        const el =
          document.getElementById(`span-seg-${hit.id}`) ||
          document.getElementById(`seg-item-${hit.id}`);
        el?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
    }
  };

  useEffect(() => {
    if (!jumpTarget) return;
    if (typeof window !== 'undefined' && window.innerWidth < 768) {
      setMobilePane('transcript');
    }
    const hitSeg = session.segments.find((s) => s.id === jumpTarget.segId);
    const targetMs =
      jumpTarget.startMs > 0 ? jumpTarget.startMs : hitSeg ? hitSeg.start_ms : 0;
    const t = window.setTimeout(() => {
      seekAndPlay(targetMs, true, true);
    }, 60);
    return () => window.clearTimeout(t);
  }, [jumpTarget?.nonce, session.id]);

  const togglePlay = () => {
    const a = audioRef.current;
    if (!a) return;
    if (a.paused) a.play().catch(() => {});
    else a.pause();
  };

  const skipSeconds = (deltaSec: number) => {
    const a = audioRef.current;
    if (!a) return;
    const nextMs = Math.max(0, Math.min(currentTimeMs + deltaSec * 1000, durationMs));
    a.currentTime = nextMs / 1000;
    setCurrentTimeMs(nextMs);
  };

  // Spacebar shortcut when not focused on any interactive control or dialog
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = document.activeElement as HTMLElement | null;
      const tag = el?.tagName;
      if (
        tag === 'INPUT' ||
        tag === 'TEXTAREA' ||
        tag === 'BUTTON' ||
        tag === 'SELECT' ||
        tag === 'SUMMARY' ||
        tag === 'A' ||
        el?.isContentEditable ||
        document.querySelector('[role="dialog"]')
      ) {
        return;
      }
      if (e.key === ' ') {
        e.preventDefault();
        togglePlay();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [durationMs]);

  // Active segment matching current playback clock
  const activeSegment = useMemo(() => {
    if (!session.segments.length) return null;
    const exact = session.segments.find(
      (s) => currentTimeMs >= s.start_ms && currentTimeMs <= s.end_ms + 250
    );
    if (exact) return exact;
    if (currentTimeMs <= 0) return null;
    // Closest preceding segment
    for (let i = session.segments.length - 1; i >= 0; i--) {
      if (session.segments[i].start_ms <= currentTimeMs) return session.segments[i];
    }
    return session.segments[0];
  }, [session.segments, currentTimeMs]);

  // Gentle auto-scroll during playback
  useEffect(() => {
    if (!isPlaying || !activeSegment) return;
    if (lastScrolledSegRef.current === activeSegment.id) return;
    lastScrolledSegRef.current = activeSegment.id;
    const el =
      document.getElementById(`span-seg-${activeSegment.id}`) ||
      document.getElementById(`seg-item-${activeSegment.id}`);
    if (el) {
      const rect = el.getBoundingClientRect();
      if (rect.top < 120 || rect.bottom > window.innerHeight - 130) {
        el.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
    }
  }, [isPlaying, activeSegment]);

  // Speaker breakdown inside this session
  const sessionSpeakers = useMemo(() => {
    const map = new Map<
      string,
      { name: string; speaker_id: string | null; count: number; durMs: number; color: string }
    >();
    let sumMs = 0;
    for (const seg of session.segments) {
      const nm = seg.speaker_name || '未分轨';
      const d = Math.max(seg.end_ms - seg.start_ms, 300);
      sumMs += d;
      const cur = map.get(nm);
      if (cur) {
        cur.count += 1;
        cur.durMs += d;
      } else {
        map.set(nm, {
          name: nm,
          speaker_id: seg.speaker_id,
          count: 1,
          durMs: d,
          color: resolveColor(speakers, seg.speaker_id, nm),
        });
      }
    }
    return Array.from(map.values())
      .sort((a, b) => b.durMs - a.durMs)
      .map((item) => ({ ...item, ratio: item.durMs / Math.max(sumMs, 1) }));
  }, [session.segments, speakers]);

  // Filtered segments
  const filteredSegments = useMemo(() => {
    let list = session.segments || [];
    if (transcriptMode === 'sentence') {
      if (sentenceFilter === 'pending' || sentenceFilter === 'triage') {
        list = list.filter(
          (s) => s.match_state === 'suggest' || (!s.speaker_id && s.is_manual_verified === 0)
        );
      } else if (sentenceFilter === 'tagged') {
        list = list.filter((s) => Boolean(s.voice_tag));
      }
    }
    if (speakerFilter) {
      list = list.filter((s) => s.speaker_name === speakerFilter);
    }
    const q = searchQuery.trim().toLowerCase();
    if (q) {
      list = list.filter(
        (s) =>
          s.text.toLowerCase().includes(q) ||
          s.speaker_name.toLowerCase().includes(q) ||
          (s.voice_tag || '').toLowerCase().includes(q)
      );
    }
    return list;
  }, [session.segments, transcriptMode, sentenceFilter, speakerFilter, searchQuery]);

  // Group filtered segments into natural Feishu-style speaker paragraphs (~55s or ~260 chars max per paragraph)
  const paragraphs = useMemo<ParagraphBlock[]>(() => {
    const chapterStarts = new Set(
      (session.structured_notes?.chapters || []).map((c) => c.start_ms).filter((ms) => ms > 2000)
    );
    const blocks: ParagraphBlock[] = [];
    for (const seg of filteredSegments) {
      const prev = blocks[blocks.length - 1];
      const prevChars = prev ? prev.segments.reduce((acc, x) => acc + x.text.length, 0) : 0;
      const hitChapterBoundary =
        prev &&
        Array.from(chapterStarts).some((cms) => prev.end_ms <= cms && seg.start_ms >= cms - 1500);

      const shouldMerge =
        prev &&
        !hitChapterBoundary &&
        prev.speaker_name === seg.speaker_name &&
        seg.start_ms - prev.end_ms <= 12000 &&
        seg.end_ms - prev.start_ms <= 62000 &&
        prevChars < 280;

      if (shouldMerge) {
        prev.segments.push(seg);
        prev.end_ms = seg.end_ms;
      } else {
        blocks.push({
          id: `para_${seg.id}`,
          speaker_id: seg.speaker_id,
          speaker_name: seg.speaker_name,
          cluster_label: seg.cluster_label,
          start_ms: seg.start_ms,
          end_ms: seg.end_ms,
          rel_label: formatRelHms(seg.start_ms),
          wall_start: seg.wall_start,
          segments: [seg],
        });
      }
    }
    return blocks;
  }, [filteredSegments, session.structured_notes]);

  // Derive structured notes (with clean fallback from insight cards if needed)
  const notes = session.structured_notes || {};
  const studyChapters = session.study_notes?.study_chapters || [];
  const chapters =
    digestTrackView === 'study' && studyChapters.length > 0 ? studyChapters : notes.chapters || [];
  const outlineSections = notes.outline_sections || [];
  const noteTodos =
    notes.todos && notes.todos.length > 0
      ? notes.todos
      : session.insights
          .filter((c) => c.category === 'todo' || c.category === 'commitment')
          .map((c) => ({ task: `${c.title}：${c.body}`, owner: '', time_label: c.wall_time }));

  const activeChapterIdx = useMemo(() => {
    if (!chapters.length) return -1;
    let idx = 0;
    for (let i = 0; i < chapters.length; i++) {
      if (currentTimeMs >= chapters[i].start_ms - 500) idx = i;
    }
    return idx;
  }, [chapters, currentTimeMs]);

  const pendingCount = useMemo(
    () =>
      session.segments.filter(
        (s) => s.match_state === 'suggest' || (!s.speaker_id && s.is_manual_verified === 0)
      ).length,
    [session.segments]
  );

  const rescoredCount = useMemo(
    () => session.segments.filter((s) => Boolean(s.raw_asr_text && s.raw_asr_text !== s.text)).length,
    [session.segments]
  );

  const engineBadge = useMemo(() => {
    const map: Record<string, string> = {
      qwen3_asr: 'Qwen3-ASR-1.7B',
      glm_asr: 'GLM-ASR-Nano',
      funasr: 'Paraformer',
      sensevoice: 'SenseVoice',
      firered: 'FireRedASR',
    };
    return map[session.asr_engine] || session.asr_engine;
  }, [session.asr_engine]);

  const progressPct = Math.min(100, Math.max(0, (currentTimeMs / Math.max(durationMs, 1)) * 100));
  const inStudyContext =
    (preferredDigestMode === 'study' && Boolean(session.subject_name || session.analysis_track !== 'general')) ||
    session.analysis_track === 'study';

  return (
    <div className="flex-1 min-h-0 flex flex-col overflow-hidden bg-[var(--bg-canvas)]">
      {/* 顶栏：返回 + 面包屑 + 更多 + 导出（讲次标题挪进内容区） */}
      <div className="shrink-0 h-12 px-3 sm:px-4 flex items-center justify-between gap-3 border-b border-[var(--line)] bg-[var(--bg-canvas)] z-20 cq-pane">
        <div className="flex items-center gap-1 min-w-0 flex-1 text-[13px]">
          <button
            type="button"
            onClick={onToggleSidebar}
            title="收起/展开左侧导航栏 (⌘\)"
            aria-label="收起/展开左侧导航栏"
            className="btn-icon shrink-0"
          >
            <SidebarToggleIcon open={sidebarOpen} className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={onOpenDayHub}
            title={
              inStudyContext
                ? `返回《${session.subject_name || '本科目'}》`
                : '返回当日复盘'
            }
            aria-label="返回"
            className="btn-icon shrink-0"
          >
            <ChevronLeft className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={onOpenDayHub}
            className="ml-1 min-w-0 flex items-center gap-1.5 truncate cursor-pointer group"
          >
            <span className="text-[var(--ink-tertiary)] group-hover:text-[var(--ink-primary)] transition-colors">
              {inStudyContext ? '学习' : '复盘'}
            </span>
            <span className="text-[var(--ink-4)]">/</span>
            <span className="font-medium text-[var(--ink-primary)] truncate">
              {inStudyContext ? session.subject_name || '未分类课程' : session.record_date}
            </span>
          </button>
        </div>

        <div className="flex items-center gap-1 shrink-0">
          {headerExtra}

          <div className="relative">
            <button
              type="button"
              onClick={() => setMoreOpen((p) => !p)}
              aria-haspopup="menu"
              aria-expanded={moreOpen}
              aria-label="更多操作"
              title="热词、声学精修、重新生成、删除"
              className={`btn-icon ${moreOpen ? 'bg-[var(--surface-selected)] text-[var(--ink-primary)]' : ''}`}
            >
              {rescoringAsr || reanalyzing ? (
                <RefreshCw className="w-4 h-4 animate-spin text-[var(--accent)]" />
              ) : (
                <MoreHorizontal className="w-4 h-4" />
              )}
            </button>
            {moreOpen && (
              <>
                <button
                  type="button"
                  tabIndex={-1}
                  aria-label="关闭菜单"
                  className="fixed inset-0 z-40 cursor-default"
                  onClick={() => setMoreOpen(false)}
                />
                <div
                  role="menu"
                  onKeyDown={(e) => {
                    if (e.key === 'Escape') setMoreOpen(false);
                  }}
                  className="absolute right-0 top-full mt-1.5 z-50 w-52 rounded-xl apple-popover p-1.5"
                >
                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      setMoreOpen(false);
                      onOpenLexicon();
                    }}
                    className="w-full h-8 px-2 flex items-center gap-2.5 rounded-lg text-[13px] text-[var(--ink-primary)] hover:bg-[var(--surface-hover)] cursor-pointer"
                  >
                    <Languages className="w-4 h-4 text-[var(--ink-tertiary)]" />
                    <span>个人热词</span>
                  </button>
                  {onRescoreAsr && (
                    <button
                      type="button"
                      role="menuitem"
                      disabled={rescoringAsr || reanalyzing}
                      onClick={() => {
                        setMoreOpen(false);
                        onRescoreAsr();
                      }}
                      title="远场同音字与学科术语二次声学精修（保留原声初稿可随时切换对照）"
                      className="w-full h-8 px-2 flex items-center gap-2.5 rounded-lg text-[13px] text-[var(--ink-primary)] hover:bg-[var(--surface-hover)] disabled:text-[var(--ink-4)] cursor-pointer"
                    >
                      <Wand2 className="w-4 h-4 text-[var(--ink-tertiary)]" />
                      <span>{rescoringAsr ? '精修中…' : '声学精修'}</span>
                    </button>
                  )}
                  <button
                    type="button"
                    role="menuitem"
                    disabled={reanalyzing}
                    onClick={() => {
                      setMoreOpen(false);
                      onReanalyze();
                    }}
                    className="w-full h-8 px-2 flex items-center gap-2.5 rounded-lg text-[13px] text-[var(--ink-primary)] hover:bg-[var(--surface-hover)] disabled:text-[var(--ink-4)] cursor-pointer"
                  >
                    <RefreshCw className="w-4 h-4 text-[var(--ink-tertiary)]" />
                    <span>{reanalyzing ? '正在重新生成…' : '重新生成纪要'}</span>
                  </button>
                  <div className="my-1 h-px bg-[var(--line)]" />
                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      setMoreOpen(false);
                      onOpenDeleteConfirm();
                    }}
                    className="w-full h-8 px-2 flex items-center gap-2.5 rounded-lg text-[13px] text-[var(--danger)] hover:bg-[var(--danger-tint)] cursor-pointer"
                  >
                    <Trash2 className="w-4 h-4" />
                    <span>删除录音</span>
                  </button>
                </div>
              </>
            )}
          </div>

          <button
            type="button"
            onClick={openAgentRefineModal}
            title="交给外部高阶 Agent（如 Antigravity / Claude）结合个人背景与双机位录音精炼写回"
            className="btn-secondary !h-7 !px-2.5 !text-[12px]"
          >
            <Sparkles className="w-3.5 h-3.5 text-[var(--accent)]" />
            <span className="hidden sm:inline">交给 Agent 精炼</span>
          </button>

          {leftTab === 'digest' && digestTrackView === 'study' && onExportStudyPdf && !session.id.startsWith('demo_sess_') && (
            <button
              type="button"
              disabled={exportingPdf}
              onClick={async () => {
                setExportingPdf(true);
                try {
                  await onExportStudyPdf();
                } finally {
                  setExportingPdf(false);
                }
              }}
              title="导出排版对齐、不截断公式与配图的无缝单页矢量长 PDF（适合平板或电脑精读）"
              className="btn-primary !h-7 !px-3 !text-[12px]"
            >
              {exportingPdf ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileDown className="w-3.5 h-3.5" />}
              <span className="hidden sm:inline">{exportingPdf ? '生成长PDF…' : '导出长PDF'}</span>
            </button>
          )}

          <button
            type="button"
            onClick={() => {
              if (leftTab === 'digest' && digestTrackView === 'study' && onExportStudyMd) {
                onExportStudyMd();
              } else {
                onOpenExportMd();
              }
            }}
            className={leftTab === 'digest' && digestTrackView === 'study' ? 'btn-secondary !h-7 !px-2.5 !text-[12px]' : 'btn-primary !h-7 !px-3'}
          >
            <Share2 className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">
              {leftTab === 'digest' && digestTrackView === 'study' ? '导出MD' : '导出纪要'}
            </span>
          </button>
        </div>
      </div>

      {/* Mobile-Only (<768px) Segmented Pane Switcher */}
      <div className="md:hidden shrink-0 px-3.5 py-2 border-b border-[var(--border-hairline)] bg-[var(--bg-canvas)]">
        <div className="grid grid-cols-2 p-0.5 rounded-xl bg-[var(--surface-subtle)]">
          <button
            type="button"
            onClick={() => setMobilePane('digest')}
            className={`py-1.5 rounded-lg text-xs font-semibold transition-all cursor-pointer ${
              mobilePane === 'digest'
                ? 'bg-[var(--surface-raised)] text-[var(--ink-primary)] shadow-2xs'
                : 'text-[var(--ink-secondary)]'
            }`}
          >
            讲义与纪要
          </button>
          <button
            type="button"
            onClick={() => setMobilePane('transcript')}
            className={`py-1.5 rounded-lg text-xs font-semibold transition-all cursor-pointer ${
              mobilePane === 'transcript'
                ? 'bg-[var(--surface-raised)] text-[var(--ink-primary)] shadow-2xs'
                : 'text-[var(--ink-secondary)]'
            }`}
          >
            文字记录 ({session.segments.length})
          </button>
        </div>
      </div>

      {/* 2. Main Split Body: Left Smart Summary Rail + Draggable Splitter + Right Transcript Stream */}
      <div ref={splitContainerRef} className="flex-1 min-h-0 flex overflow-hidden relative">
        {/* Collapsed Left Rail Restore Pill (Desktop) */}
        {leftCollapsed && (
          <button
            type="button"
            onClick={() => setLeftCollapsed(false)}
            title="展开左侧智能纪要栏"
            className="hidden md:inline-flex absolute left-3 top-3 z-20 items-center gap-1 rounded-full apple-popover px-3 py-1.5 text-xs font-medium text-[var(--ink-primary)] hover:text-[var(--accent)] cursor-pointer"
          >
            <ChevronsRight className="w-3.5 h-3.5" />
            <span>智能纪要</span>
          </button>
        )}

        {/* Collapsed Right Transcript Restore Pill (Desktop) */}
        {rightCollapsed && (
          <button
            type="button"
            onClick={() => setRightCollapsed(false)}
            title="展开右侧文字记录栏"
            className="hidden md:inline-flex absolute right-3 top-3 z-20 items-center gap-1 rounded-full apple-popover px-3 py-1.5 text-xs font-medium text-[var(--ink-primary)] hover:text-[var(--accent)] cursor-pointer"
          >
            <ChevronsLeft className="w-3.5 h-3.5" />
            <span>文字记录</span>
          </button>
        )}

        {/* Left Column: Smart Digest / Speakers / Acoustic Studio (Smooth Collapse + Container Queries) */}
        <aside
          style={
            leftCollapsed
              ? { width: 0 }
              : rightCollapsed
              ? { width: '100%' }
              : { width: `${leftWidthPct}%` }
          }
          aria-hidden={leftCollapsed}
          {...(leftCollapsed ? ({ inert: '' } as any) : {})}
          className={`cq-pane shrink-0 h-full bg-[var(--bg-canvas)] flex-col overflow-hidden ${
            leftCollapsed
              ? '!w-0 !min-w-0 opacity-0 pointer-events-none border-r-0'
              : `min-w-0 md:min-w-[260px] opacity-100 ${
                  rightCollapsed ? '' : 'md:border-r border-[var(--border-hairline)]'
                }`
          } ${mobilePane === 'digest' ? 'flex max-md:!w-full' : 'hidden md:flex'} ${
            isDraggingSplit ? '' : 'transition-[width,opacity] duration-200 ease-[cubic-bezier(0.22,1,0.36,1)]'
          }`}
        >
          {/* Left Scrollable Body: zero top padding on scrollport so sticky jump bars lock flush at top:0 */}
          <div className="flex-1 overflow-y-auto thin-scroll px-5 sm:px-8 lg:px-12 pb-24">
            <div className="mx-auto w-full max-w-[840px] pt-7 space-y-8">
              {/* 讲次标题 + 元信息 + 合并后的一行标签 */}
              <div className="space-y-5">
                <div className="space-y-1.5">
                  {editingTitle ? (
                    <form
                      onSubmit={async (e) => {
                        e.preventDefault();
                        if (titleDraft.trim() && titleDraft.trim() !== session.title) {
                          await onRenameSession(titleDraft.trim());
                        }
                        setEditingTitle(false);
                      }}
                    >
                      <input
                        type="text"
                        autoFocus
                        value={titleDraft}
                        onChange={(e) => setTitleDraft(e.target.value)}
                        onBlur={async () => {
                          if (titleDraft.trim() && titleDraft.trim() !== session.title) {
                            await onRenameSession(titleDraft.trim());
                          }
                          setEditingTitle(false);
                        }}
                        className="w-full rounded-lg bg-[var(--surface-1)] px-2 -mx-2 py-0.5 text-[24px] leading-[32px] font-semibold tracking-tight text-[var(--ink-primary)] focus:outline-none focus:shadow-[inset_0_0_0_1px_var(--accent)]"
                      />
                    </form>
                  ) : (
                    <h1
                      onClick={() => {
                        setTitleDraft(session.title);
                        setEditingTitle(true);
                      }}
                      title="点击修改标题"
                      className="text-[24px] leading-[32px] font-semibold tracking-tight text-[var(--ink-primary)] cursor-text"
                    >
                      {session.title}
                    </h1>
                  )}
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[12px] text-[var(--ink-tertiary)]">
                    <span className="font-mono-tabular">
                      {session.record_date} {session.start_wall_time.slice(0, 5)}
                    </span>
                    <span className="text-[var(--ink-4)]">·</span>
                    <span className="font-mono-tabular">{formatDurationClock(durationMs)}</span>
                    <span className="text-[var(--ink-4)]">·</span>
                    <span>{sessionSpeakers.length} 位发言人</span>
                    <span className="text-[var(--ink-4)]">·</span>
                    <span>
                      {engineBadge}
                      {rescoredCount > 0 ? ' · 已精修' : ''}
                    </span>
                  </div>
                </div>

                <div className="flex items-center justify-between gap-3 border-b border-[var(--line)]">
                  <div className="flex items-center gap-5" role="tablist">
                    {(() => {
                      const studyTab = {
                        key: 'study',
                        label: '讲义',
                        active: leftTab === 'digest' && digestTrackView === 'study',
                        onClick: () => {
                          setLeftTab('digest');
                          setDigestTrackView('study');
                        },
                      };
                      const generalTab = {
                        key: 'general',
                        label: '纪要',
                        active: leftTab === 'digest' && digestTrackView === 'general',
                        onClick: () => {
                          setLeftTab('digest');
                          setDigestTrackView('general');
                        },
                      };
                      const tabs = [
                        ...(inStudyContext ? [studyTab, generalTab] : [generalTab, studyTab]),
                        {
                          key: 'speakers',
                          label: `发言人 ${sessionSpeakers.length}`,
                          active: leftTab === 'speakers',
                          onClick: () => setLeftTab('speakers'),
                        },
                        {
                          key: 'studio',
                          label: '波形与卡片',
                          active: leftTab === 'studio',
                          onClick: () => setLeftTab('studio'),
                        },
                      ];
                      return tabs.map((tb) => (
                        <button
                          key={tb.key}
                          type="button"
                          role="tab"
                          aria-selected={tb.active}
                          onClick={tb.onClick}
                          className={`relative h-9 inline-flex items-center text-[13px] whitespace-nowrap transition-colors cursor-pointer ${
                            tb.active
                              ? 'text-[var(--ink-primary)] font-medium'
                              : 'text-[var(--ink-tertiary)] hover:text-[var(--ink-primary)]'
                          }`}
                        >
                          {tb.label}
                          {tb.active && (
                            <motion.span
                              layoutId="session-left-tab-bar"
                              transition={{ type: 'spring', stiffness: 520, damping: 42 }}
                              className="absolute -bottom-px inset-x-0 h-[2px] rounded-full bg-[var(--ink-primary)]"
                            />
                          )}
                        </button>
                      ));
                    })()}
                  </div>
                  <div className="hidden md:flex items-center gap-1.5 -mr-1.5">
                    <button
                      type="button"
                      onClick={() => {
                        setLeftCollapsed(false);
                        setRightCollapsed((prev) => !prev);
                      }}
                      title={rightCollapsed ? '恢复右侧逐字稿对照分栏' : '收起逐字稿，开启全宽专注讲义模式'}
                      className={`h-7 px-2.5 rounded-lg text-[12px] font-medium inline-flex items-center gap-1 cursor-pointer transition-colors ${
                        rightCollapsed
                          ? 'bg-[var(--accent-tint)] text-[var(--accent-ink)]'
                          : 'text-[var(--ink-tertiary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink-primary)]'
                      }`}
                    >
                      <span>{rightCollapsed ? '双栏对照' : '专注阅读'}</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setRightCollapsed(false);
                        setLeftCollapsed(true);
                      }}
                      title="收起左栏"
                      aria-label="收起左栏"
                      className="btn-icon !w-7 !h-7"
                    >
                      <ChevronsLeft className="w-4 h-4" />
                    </button>
                  </div>
                </div>
              </div>

              {leftTab === 'digest' && (
                <>
                  {digestTrackView === 'study' ? (
                    <StudyNotesPanel
                      sessionId={session.id}
                      recordDate={session.record_date}
                      studyNotes={session.study_notes}
                      studyVersions={session.study_versions}
                      activeVersionNo={session.active_study_version}
                      sessionMedia={session.media}
                      mergedSources={session.merged_sources}
                      subjectName={session.subject_name}
                      knownSubjects={knownSubjects}
                      vocabTermSet={vocabTermSet}
                      generating={studyGenerating}
                      activeTimeMs={currentTimeMs}
                      onGenerateStudy={(subj, tpl) => onGenerateStudy?.(subj, tpl)}
                      onSwitchVersion={(verNo) => onSwitchVersion?.(verNo)}
                      onUpdateSubject={(subj) => onUpdateSubject?.(subj)}
                      onAddVocabItem={(item, subj, sid, rDate) => onAddVocabItem?.(item, subj, sid, rDate)}
                      onBatchAddVocab={(items, subj, sid, rDate) => onBatchAddVocab?.(items, subj, sid, rDate)}
                      onUploadBoardMedia={onUploadBoardMedia}
                      onDeleteBoardMedia={onDeleteBoardMedia}
                      onSeekMs={(ms) => seekAndPlay(ms, true, true)}
                      onExportStudyMd={() => onExportStudyMd?.()}
                      onToast={(m) => onToast?.(m)}
                    />
                  ) : session.analysis_track === 'study' && !notes.overview ? (
                    <div className="rounded-2xl border border-[var(--line)] bg-[var(--surface-1)] p-5 space-y-3.5">
                      <div className="dt-section-title">本讲尚未写入课堂纪要</div>
                      <p className="text-[14px] leading-[23px] text-[var(--ink-secondary)]">
                        本场录音早期按「仅讲义」导入。默认由外部高阶 Agent（如 Antigravity）结合课程资料与跨日上下文为你补齐结构化课堂纪要并自动升级为「纪要 + 讲义」双产出。
                      </p>
                      <div className="flex flex-wrap items-center gap-2.5">
                        <button
                          type="button"
                          onClick={openAgentRefineModal}
                          className="btn-primary !h-8 !px-3.5 !text-[12.5px]"
                        >
                          <Sparkles className="w-3.5 h-3.5" />
                          <span>交给外部 Agent 补齐本讲纪要</span>
                        </button>
                      </div>
                    </div>
                  ) : (
                    <div className="space-y-8">
                       {/* 纪要分区速跳胶囊栏 (Flush Sticky Anchor Bar, Zero Top Gap) */}
                      {(outlineSections.length > 0 || noteTodos.length > 0 || chapters.length > 0) && (
                        <nav
                          aria-label="纪要目录速跳"
                          className="sticky top-0 z-20 -mx-2 px-2 py-2.5 bg-[var(--bg-canvas)]/96 backdrop-blur-md border-b border-[var(--line)] flex flex-wrap items-center gap-1.5"
                        >
                          {[
                            { id: 'gn-overview', label: '核心导读', show: true },
                            {
                              id: 'gn-outline',
                              label: `结构脉络 (${outlineSections.length})`,
                              show: outlineSections.length > 0,
                            },
                            {
                              id: 'gn-todos',
                              label: `行动待办 (${noteTodos.length})`,
                              show: noteTodos.length > 0,
                            },
                            {
                              id: 'gn-chapters',
                              label: `时间章节 (${chapters.length})`,
                              show: chapters.length > 0,
                            },
                          ]
                            .filter((x) => x.show)
                            .map((item) => (
                              <button
                                key={item.id}
                                type="button"
                                onClick={() =>
                                  document.getElementById(item.id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
                                }
                                className="shrink-0 h-7 px-2.5 rounded-lg bg-[var(--surface-1)] hover:bg-[var(--accent-tint)] text-[12px] font-medium text-[var(--ink-secondary)] hover:text-[var(--accent-ink)] transition-colors cursor-pointer"
                              >
                                {item.label}
                              </button>
                            ))}
                        </nav>
                      )}

                      {/* 1. 核心导读 + 关键结论 */}
                      <section id="gn-overview" className="scroll-mt-14 space-y-3.5">
                        <div className="flex items-center justify-between gap-2">
                          <h3 className="dt-section-title">核心导读</h3>
                          {notes.quality_audit?.refined_by && (
                            <span className="inline-flex items-center gap-1 rounded-full bg-[var(--accent-tint)] px-2.5 py-0.5 text-[11px] font-semibold text-[var(--accent-ink)]">
                              <Sparkles className="w-3 h-3" />
                              <span>Agent 精修纪要</span>
                            </span>
                          )}
                        </div>

                        <div className="rounded-2xl border border-[var(--line)] bg-[var(--accent-tint)]/55 px-5 py-4 text-[15px] leading-[26px] text-[var(--ink-primary)]">
                          <InlineMathText
                            text={
                              notes.overview ||
                              session.insights[0]?.body ||
                              `本场共记录 ${session.segments.length} 句对话，有效时长 ${formatDurationClock(
                                session.speech_duration_ms || durationMs
                              )}。`
                            }
                          />
                        </div>

                        {notes.key_takeaways && notes.key_takeaways.length > 0 && (
                          <div className="rounded-2xl border border-[var(--line)] bg-[var(--surface-1)] p-4 space-y-2">
                            <div className="text-[12px] font-semibold uppercase tracking-wider text-[var(--ink-tertiary)]">
                              关键结论速览
                            </div>
                            <ul className="space-y-2">
                              {notes.key_takeaways.map((kt, kIdx) => (
                                <li
                                  key={kIdx}
                                  className="grid grid-cols-[22px_minmax(0,1fr)] items-baseline text-[13.5px] leading-[22px] text-[var(--ink-primary)]"
                                >
                                  <span className="font-mono-tabular text-[11.5px] font-semibold text-[var(--accent-ink)]">
                                    {String(kIdx + 1).padStart(2, '0')}
                                  </span>
                                  <span>
                                    <InlineMathText text={kt} />
                                  </span>
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}
                      </section>

                      {/* 2. 结构化脉络卡片组 (Numbered Editorial Cards) */}
                      {outlineSections.length > 0 && (
                        <section id="gn-outline" className="scroll-mt-14 space-y-3.5">
                          <div className="flex items-center justify-between">
                            <h3 className="dt-section-title flex items-center">
                              要点脉络
                              <span className="dt-count">{outlineSections.length}</span>
                            </h3>
                            <button
                              type="button"
                              onClick={() => setOutlineExpanded((p) => !p)}
                              className="btn-ghost !h-7 -mr-2 !text-[12px] !text-[var(--ink-tertiary)]"
                            >
                              <span>{outlineExpanded ? '收起详情' : '展开详情'}</span>
                              <ChevronDown
                                className={`w-3 h-3 transition-transform ${outlineExpanded ? 'rotate-180' : ''}`}
                              />
                            </button>
                          </div>

                          {outlineExpanded && (
                            <div className="space-y-3.5">
                              {outlineSections.map((sec, sIdx) => (
                                <article
                                  key={sIdx}
                                  className="rounded-2xl border border-[var(--line)] bg-[var(--surface-1)] p-4 sm:p-5 space-y-3.5"
                                >
                                  <header className="flex items-baseline gap-2.5 border-b border-[var(--line)] pb-2.5">
                                    <span className="inline-flex items-center justify-center rounded-md bg-[var(--accent-tint)] px-1.5 py-0.5 font-mono-tabular text-[11.5px] font-semibold text-[var(--accent-ink)] shrink-0">
                                      {String(sIdx + 1).padStart(2, '0')}
                                    </span>
                                    <h4 className="text-[15.5px] leading-[23px] font-semibold text-[var(--ink-primary)]">
                                      <InlineMathText text={sec.title} />
                                    </h4>
                                  </header>

                                  <div className="space-y-3.5">
                                    {(sec.items || []).map((it, iIdx) => (
                                      <div key={iIdx} className="space-y-1.5">
                                        {it.subtitle && (
                                          <div className="flex items-center gap-2 text-[13.5px] leading-[21px] font-semibold text-[var(--ink-primary)]">
                                            <span className="w-1 h-3.5 rounded-full bg-[var(--accent)] shrink-0" />
                                            <span>
                                              <InlineMathText text={it.subtitle} />
                                            </span>
                                          </div>
                                        )}
                                        <ul className="space-y-1.5 pl-3">
                                          {(it.points || []).map((pt, pIdx) => (
                                            <li
                                              key={pIdx}
                                              className="text-[14px] leading-[23px] text-[var(--ink-secondary)] grid grid-cols-[14px_minmax(0,1fr)]"
                                            >
                                              <span className="text-[var(--ink-tertiary)] select-none">•</span>
                                              <span>
                                                <InlineMathText text={pt} />
                                              </span>
                                            </li>
                                          ))}
                                        </ul>
                                      </div>
                                    ))}
                                  </div>
                                </article>
                              ))}
                            </div>
                          )}
                        </section>
                      )}

                      {/* 3. 本场待办与提醒 */}
                      <section id="gn-todos" className="scroll-mt-14 space-y-2.5">
                        <h3 className="dt-section-title flex items-baseline">
                          本场待办与提醒
                          {noteTodos.length > 0 && <span className="dt-count">{noteTodos.length}</span>}
                        </h3>
                        {noteTodos.length === 0 ? (
                          <div className="rounded-xl border border-[var(--line)] bg-[var(--surface-1)] px-4 py-3 text-[13px] text-[var(--ink-tertiary)]">
                            本场录音无额外行动待办。
                          </div>
                        ) : (
                          <div className="rounded-2xl border border-[var(--line)] bg-[var(--surface-1)] divide-y divide-[var(--line)]">
                            {noteTodos.map((td, idx) => {
                              const parts = (td.time_label || '').split(':').map((n) => Number(n) || 0);
                              const tdMs =
                                parts.length === 3
                                  ? (parts[0] * 3600 + parts[1] * 60 + parts[2]) * 1000
                                  : parts.length === 2
                                  ? (parts[0] * 60 + parts[1]) * 1000
                                  : 0;
                              return (
                                <div
                                  key={idx}
                                  className="px-4 py-3 grid grid-cols-[18px_minmax(0,1fr)_auto] gap-x-2.5 items-start"
                                >
                                  <span className="mt-[5px] w-3.5 h-3.5 rounded-full border-[1.5px] border-[var(--accent)]" />
                                  <div className="text-[14px] leading-[22px] text-[var(--ink-primary)]">
                                    <InlineMathText text={td.task} />
                                    {td.owner && (
                                      <span className="ml-2 text-[12px] text-[var(--ink-tertiary)]">({td.owner})</span>
                                    )}
                                  </div>
                                  {td.time_label ? (
                                    <button
                                      type="button"
                                      onClick={() => seekAndPlay(tdMs, true, true)}
                                      className="font-mono-tabular text-[12px] leading-[22px] text-[var(--accent-ink)] hover:underline cursor-pointer"
                                    >
                                      {td.time_label}
                                    </button>
                                  ) : (
                                    <span />
                                  )}
                                </div>
                              );
                            })}
                          </div>
                        )}
                      </section>

                      {/* 4. 时间轴章节导航 */}
                      {chapters.length > 0 && (
                        <section id="gn-chapters" className="scroll-mt-14 space-y-2.5">
                          <h3 className="dt-section-title flex items-baseline">
                            分段章节时间轴
                            <span className="dt-count">{chapters.length}</span>
                          </h3>

                          <div className="rounded-2xl border border-[var(--line)] bg-[var(--surface-1)] p-2 space-y-0.5">
                            {chapters.map((ch, idx) => {
                              const isCurrent = idx === activeChapterIdx;
                              return (
                                <button
                                  key={idx}
                                  type="button"
                                  onClick={() => seekAndPlay(ch.start_ms, true, true)}
                                  className={`w-full text-left group grid grid-cols-[68px_minmax(0,1fr)] gap-x-3 rounded-xl px-3 py-2.5 transition-colors cursor-pointer ${
                                    isCurrent
                                      ? 'bg-[var(--accent-tint)]'
                                      : 'hover:bg-[var(--surface-hover)]'
                                  }`}
                                >
                                  <span
                                    className={`font-mono-tabular text-[12px] leading-[22px] font-medium ${
                                      isCurrent ? 'text-[var(--accent-ink)]' : 'text-[var(--ink-tertiary)]'
                                    }`}
                                  >
                                    {ch.time_label}
                                  </span>
                                  <div className="min-w-0 space-y-0.5">
                                    <div className="text-[14px] leading-[22px] font-semibold text-[var(--ink-primary)]">
                                      <InlineMathText text={ch.title} />
                                    </div>
                                    {ch.summary && (
                                      <p className="text-[13px] leading-[21px] text-[var(--ink-secondary)]">
                                        <InlineMathText text={ch.summary} />
                                      </p>
                                    )}
                                  </div>
                                </button>
                              );
                            })}
                          </div>
                        </section>
                      )}
                    </div>
                  )}
                </>
              )}

              {leftTab === 'speakers' && (
                <div className="space-y-4">
                  {onEnrollLecturer && (isStudyPrimary || Boolean(session.matched_course)) && (() => {
                    const matchedProfile = speakers.find(
                      (s) => !s.is_wearer && s.name.trim() === lecturerDraft.trim() && s.has_voiceprint
                    );
                    return (
                      <div className="rounded-2xl border border-[var(--line)] bg-[var(--surface-1)] p-4 space-y-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <GraduationCap className="w-4 h-4 text-[var(--accent-ink)] shrink-0" />
                            <span className="text-[13px] font-semibold text-[var(--ink-primary)]">
                              讲师声纹建档与抗串音增强
                            </span>
                          </div>
                          {matchedProfile ? (
                            <span className="rounded-full bg-emerald-500/14 px-2 py-0.5 text-[11px] font-medium text-emerald-700 dark:text-emerald-300">
                              已建档 · {matchedProfile.sample_count} 组正样本 / {matchedProfile.negative_count || 0} 组抗串音样本
                            </span>
                          ) : (
                            <span className="rounded-full bg-[var(--accent-tint)] px-2 py-0.5 text-[11px] font-medium text-[var(--accent-ink)]">
                              待建档
                            </span>
                          )}
                        </div>
                        <p className="text-[12px] leading-[19px] text-[var(--ink-secondary)]">
                          自动从本讲筛选高信噪比、无近场抢麦的讲师长句提取 192 维 ERes2NetV2 多原型声纹，同时采集旁人窃语作为排斥样本，并回溯同步本科目历史课程。
                        </p>
                        <div className="flex flex-wrap items-center gap-2">
                          <input
                            type="text"
                            value={lecturerDraft}
                            onChange={(e) => setLecturerDraft(e.target.value)}
                            placeholder="输入授课老师姓名，如 张老师 / Prof. Martin"
                            className="flex-1 min-w-[180px] h-8 rounded-lg bg-[var(--bg-canvas)] border border-[var(--line)] px-2.5 text-[12.5px] text-[var(--ink-primary)] placeholder:text-[var(--ink-4)] focus:outline-none focus:border-[var(--accent)]"
                          />
                          <button
                            type="button"
                            disabled={enrollingLecturer || !lecturerDraft.trim()}
                            onClick={async () => {
                              if (!lecturerDraft.trim()) return;
                              setEnrollingLecturer(true);
                              try {
                                await onEnrollLecturer(lecturerDraft.trim());
                              } catch (err: any) {
                                onToast?.(`讲师声纹建档失败：${err.message || err}`);
                              } finally {
                                setEnrollingLecturer(false);
                              }
                            }}
                            className="btn-primary !h-8 !px-3 !text-[12px] shrink-0"
                          >
                            {enrollingLecturer ? (
                              <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                            ) : (
                              <UserCheck className="w-3.5 h-3.5" />
                            )}
                            <span>
                              {enrollingLecturer
                                ? '正在提取声纹…'
                                : matchedProfile
                                ? '追加强化讲师声纹'
                                : '一键建立讲师声纹'}
                            </span>
                          </button>
                        </div>
                      </div>
                    );
                  })()}

                  <div>
                    <p className="text-[13px] text-[var(--ink-3)] mb-2">
                      「归属」会把整条发言人音轨绑定到真实人物，并更新声纹库。
                    </p>
                    {sessionSpeakers.map((sp) => {
                    const isFiltered = speakerFilter === sp.name;
                    const isSolo = soloSpeaker === sp.name;
                    return (
                      <div
                        key={sp.name}
                        className="dt-group-row py-3"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <div className="flex items-center gap-2 min-w-0">
                            <span
                              className="w-6 h-6 rounded-full text-white text-[11px] font-bold flex items-center justify-center shrink-0"
                              style={{ backgroundColor: sp.color }}
                            >
                              {sp.name.slice(0, 1)}
                            </span>
                            <div className="min-w-0">
                              <div className="text-xs font-bold text-[var(--ink-1)] truncate">
                                {sp.name}
                              </div>
                              <div className="text-[11px] text-[var(--ink-3)] font-mono-tabular">
                                {Math.round(sp.ratio * 100)}% · {sp.count} 句 · {formatDurationClock(sp.durMs)}
                              </div>
                            </div>
                          </div>

                          <div className="flex items-center gap-1 shrink-0">
                            <button
                              type="button"
                              onClick={() => onToggleSpeakerFilter(sp.name)}
                              className={`rounded-lg px-2 py-1 text-[11px] font-medium cursor-pointer ${
                                isFiltered
                                  ? 'bg-[var(--ink-1)] text-[var(--bg-canvas)]'
                                  : 'bg-[var(--surface-1)] text-[var(--ink-2)]'
                              }`}
                            >
                              只看TA
                            </button>
                            <button
                              type="button"
                              onClick={() => onToggleSolo(sp.name)}
                              title="仅连播该说话人"
                              className={`p-1.5 rounded-lg cursor-pointer ${
                                isSolo
                                  ? 'bg-[var(--warn-tint)] text-[var(--warn)]'
                                  : 'text-[var(--ink-3)] hover:bg-[var(--surface-hover)]'
                              }`}
                            >
                              <Headphones className="w-3.5 h-3.5" />
                            </button>
                            <button
                              type="button"
                              onClick={(e) =>
                                onOpenReassignTrack(e.currentTarget.getBoundingClientRect(), sp.name, sp.count)
                              }
                              className="btn-secondary !h-7 !px-2.5 !text-[12px]"
                            >
                              <UserCheck className="w-3 h-3" />
                              <span>归属</span>
                            </button>
                          </div>
                        </div>
                      </div>
                    );
                  })}
                  </div>
                </div>
              )}

              {leftTab === 'studio' && (
                <div className="space-y-4">
                  <WaveformScrubber
                    bars={waveform.bars}
                    totalMs={waveform.total_ms}
                    segments={session.segments}
                    speakers={speakers}
                    playingSegId={activeSegment?.id ?? null}
                    clipProgress={0.5}
                    soloSpeaker={soloSpeaker}
                    speakerFilter={speakerFilter}
                    onToggleSolo={onToggleSolo}
                    onToggleSpeakerFilter={onToggleSpeakerFilter}
                    onOpenTrackReassign={onOpenReassignTrack}
                    onSeekToSegment={(seg) => seekAndPlay(seg.start_ms, true, true)}
                  />

                  <InsightsPanel
                    cards={session.insights}
                    templates={templates}
                    sceneValue={sceneValue}
                    reanalyzing={reanalyzing}
                    onSceneChange={onSceneChange}
                    onReanalyze={onReanalyze}
                    onOpenTemplates={onOpenTemplates}
                    onOpenNewCard={onOpenNewCard}
                    onToggleApprove={onToggleApproveCard}
                    onSaveEdit={onSaveEditCard}
                    onDeleteCard={onDeleteCard}
                    onCopyCard={onCopyCard}
                    onJumpToQuote={(wt, quote) => {
                      const hit = session.segments.find(
                        (s) => (wt && s.wall_start === wt) || s.text.includes(quote.slice(0, 8))
                      );
                      if (hit) seekAndPlay(hit.start_ms, true, true);
                    }}
                    onToggleApproveAll={onToggleApproveAllCards}
                    onOpenExport={onOpenExportMd}
                  />
                </div>
              )}
            </div>
          </div>
        </aside>

        {/* Draggable Split Resize Handle between Smart Digest and Transcript */}
        {!leftCollapsed && !rightCollapsed && (
          <div
            role="separator"
            aria-orientation="vertical"
            aria-label="拖动调整左右分栏宽度"
            title="拖动自由调整左右分栏宽度 · 双击恢复默认比例"
            onPointerDown={startSplitDrag}
            onDoubleClick={resetSplitWidth}
            className={`hidden md:flex relative w-2 -mx-1 z-20 shrink-0 cursor-col-resize group items-center justify-center select-none ${
              isDraggingSplit ? 'bg-[var(--accent)]/15' : ''
            } transition-colors`}
          >
            <div
              className={`w-1 h-10 rounded-full transition-all ${
                isDraggingSplit
                  ? 'bg-[var(--accent)] h-14'
                  : 'bg-transparent group-hover:bg-[var(--line-strong)] group-hover:h-12'
              }`}
            />
          </div>
        )}

        {/* Right Main Column: 文字记录 (Smooth Collapse + Container-Query Collision-Free Toolbar) */}
        <section
          aria-hidden={rightCollapsed}
          {...(rightCollapsed ? ({ inert: '' } as any) : {})}
          className={`cq-pane h-full flex-col overflow-hidden bg-[var(--surface-pane)] transition-[width,flex,opacity] duration-200 ease-[cubic-bezier(0.22,1,0.36,1)] ${
            rightCollapsed
              ? '!w-0 !min-w-0 flex-none opacity-0 pointer-events-none'
              : 'flex-1 min-w-0 md:min-w-[260px] opacity-100'
          } ${mobilePane === 'transcript' ? 'flex w-full' : 'hidden md:flex'}`}
        >
          {/* Sticky Transcript Sub-Header (Zoom-Safe Wrapping + Container Query Progressive Disclosure) */}
          <div className="min-h-11 shrink-0 px-4 sm:px-6 py-1.5 flex flex-wrap items-center justify-between gap-x-3 gap-y-1.5">
            <div className={`hidden md:flex items-center gap-2 min-w-0 ${leftCollapsed ? 'pl-24' : ''}`}>
              <span className="text-[13px] font-medium text-[var(--ink-primary)] whitespace-nowrap shrink-0">
                逐字稿
              </span>
              <span className="cq-hide-500 text-[11px] font-mono-tabular text-[var(--ink-tertiary)] whitespace-nowrap truncate">
                {transcriptMode === 'paragraph'
                  ? `${paragraphs.length} 段 · ${filteredSegments.length} 句`
                  : `${filteredSegments.length} 句`}
              </span>
              {speakerFilter && (
                <button
                  type="button"
                  onClick={() => onToggleSpeakerFilter(speakerFilter)}
                  className="inline-flex items-center gap-1 rounded-full bg-[var(--accent-soft)] text-[var(--accent)] px-2 py-0.5 text-[11px] font-medium whitespace-nowrap cursor-pointer"
                >
                  <span className="truncate max-w-[96px]">筛选：{speakerFilter}</span>
                  <X className="w-3 h-3 shrink-0" />
                </button>
              )}
            </div>

            <div className="flex flex-wrap items-center justify-end gap-1.5 ml-auto min-w-0">
              {/* Expandable Search Input */}
              {searchOpen || searchQuery ? (
                <div className="relative w-32 sm:w-48">
                  <Search className="w-3.5 h-3.5 text-[var(--ink-tertiary)] absolute left-2.5 top-1/2 -translate-y-1/2" />
                  <input
                    type="search"
                    autoFocus
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    onBlur={() => {
                      if (!searchQuery) setSearchOpen(false);
                    }}
                    placeholder="搜索文字内容…"
                    className="w-full rounded-lg bg-[var(--surface-subtle)] pl-8 pr-2.5 py-1 text-xs focus:outline-none"
                  />
                </div>
              ) : (
                <button
                  type="button"
                  onClick={() => setSearchOpen(true)}
                  title="搜索文字记录"
                  aria-label="搜索文字记录"
                  className="p-1.5 rounded-lg text-[var(--ink-tertiary)] hover:text-[var(--ink-primary)] hover:bg-[var(--surface-subtle)] cursor-pointer shrink-0"
                >
                  <Search className="w-3.5 h-3.5" />
                </button>
              )}

              {/* Rescored vs Raw ASR Toggle */}
              {rescoredCount > 0 && (
                <div className="inline-flex items-center p-0.5 rounded-lg bg-[var(--surface-subtle)] shrink-0">
                  <button
                    type="button"
                    onClick={() => setShowRawAsr(false)}
                    className={`relative px-2 py-1 rounded-md text-[11px] font-medium whitespace-nowrap cursor-pointer transition-colors ${
                      !showRawAsr
                        ? 'text-[var(--accent)] font-semibold'
                        : 'text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]'
                    }`}
                  >
                    {!showRawAsr && (
                      <motion.span
                        layoutId="asr-version-pill"
                        transition={{ type: 'spring', stiffness: 460, damping: 36 }}
                        className="absolute inset-0 rounded-md bg-[var(--surface-elevated)] shadow-2xs"
                      />
                    )}
                    <span className="relative z-10">精修 ({rescoredCount})</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => setShowRawAsr(true)}
                    className={`relative px-2 py-1 rounded-md text-[11px] font-medium whitespace-nowrap cursor-pointer transition-colors ${
                      showRawAsr
                        ? 'text-[var(--ink-primary)] font-semibold'
                        : 'text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]'
                    }`}
                  >
                    {showRawAsr && (
                      <motion.span
                        layoutId="asr-version-pill"
                        transition={{ type: 'spring', stiffness: 460, damping: 36 }}
                        className="absolute inset-0 rounded-md bg-[var(--surface-elevated)] shadow-2xs"
                      />
                    )}
                    <span className="relative z-10">初稿</span>
                  </button>
                </div>
              )}

              {/* Paragraph Mode vs Per-Sentence Mode Switcher */}
              <div className="inline-flex items-center p-0.5 rounded-lg bg-[var(--surface-subtle)] shrink-0">
                <button
                  type="button"
                  onClick={() => setTranscriptMode('paragraph')}
                  className={`relative inline-flex items-center gap-1 px-2 sm:px-2.5 py-1 rounded-md text-[11px] font-medium whitespace-nowrap cursor-pointer transition-colors ${
                    transcriptMode === 'paragraph'
                      ? 'text-[var(--ink-primary)] font-semibold'
                      : 'text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]'
                  }`}
                >
                  {transcriptMode === 'paragraph' && (
                    <motion.span
                      layoutId="transcript-mode-pill"
                      transition={{ type: 'spring', stiffness: 460, damping: 36 }}
                      className="absolute inset-0 rounded-md bg-[var(--surface-elevated)] shadow-2xs"
                    />
                  )}
                  <AlignLeft className="relative z-10 w-3 h-3 shrink-0" />
                  <span className="relative z-10">段落</span>
                </button>
                <button
                  type="button"
                  onClick={() => setTranscriptMode('sentence')}
                  className={`relative inline-flex items-center gap-1 px-2 sm:px-2.5 py-1 rounded-md text-[11px] font-medium whitespace-nowrap cursor-pointer transition-colors ${
                    transcriptMode === 'sentence'
                      ? 'text-[var(--ink-primary)] font-semibold'
                      : 'text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]'
                  }`}
                >
                  {transcriptMode === 'sentence' && (
                    <motion.span
                      layoutId="transcript-mode-pill"
                      transition={{ type: 'spring', stiffness: 460, damping: 36 }}
                      className="absolute inset-0 rounded-md bg-[var(--surface-elevated)] shadow-2xs"
                    />
                  )}
                  <ListChecks className="relative z-10 w-3 h-3 shrink-0" />
                  <span className="relative z-10">逐句{pendingCount > 0 ? ` (${pendingCount})` : ''}</span>
                </button>
              </div>

              <button
                type="button"
                onClick={() => {
                  setLeftCollapsed(false);
                  setRightCollapsed(true);
                }}
                title="收起右侧文字记录栏（专注全宽阅读纪要与讲义）"
                className="hidden md:inline-flex p-1 rounded-md text-[var(--ink-tertiary)] hover:text-[var(--ink-primary)] hover:bg-[var(--surface-subtle)] cursor-pointer shrink-0"
              >
                <ChevronsRight className="w-4 h-4" />
              </button>
            </div>
          </div>

          {/* Per-Sentence Sub-Filter Strip when in Sentence Studio mode */}
          {transcriptMode === 'sentence' && (
            <div className="shrink-0 px-6 py-2 border-b border-[var(--line)] flex flex-wrap items-center justify-between gap-2 bg-[var(--surface-1)]">
              <div className="flex items-center gap-1">
                {[
                  { id: 'all' as const, label: `全部 (${session.segments.length})` },
                  { id: 'pending' as const, label: `待确认声纹 (${pendingCount})` },
                  {
                    id: 'tagged' as const,
                    label: `口令标记 (${session.segments.filter((s) => s.voice_tag).length})`,
                  },
                ].map((f) => (
                  <button
                    key={f.id}
                    type="button"
                    onClick={() => setSentenceFilter(f.id)}
                    className={`rounded-full px-2.5 py-0.5 text-[11px] font-medium cursor-pointer ${
                      sentenceFilter === f.id
                        ? 'bg-[var(--ink-1)] text-[var(--bg-canvas)]'
                        : 'text-[var(--ink-3)] hover:bg-[var(--surface-selected)]'
                    }`}
                  >
                    {f.label}
                  </button>
                ))}
              </div>

              <button
                type="button"
                onClick={() => setSentenceFilter((m) => (m === 'triage' ? 'all' : 'triage'))}
                className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-medium cursor-pointer ${
                  sentenceFilter === 'triage'
                    ? 'bg-[var(--accent)] text-white'
                    : 'bg-[var(--accent-tint)] text-[var(--accent-ink)]'
                }`}
              >
                <Zap className="w-3 h-3" />
                <span>按 1–9 极速归属</span>
              </button>
            </div>
          )}

          {/* Transcript Scrollable Viewport */}
          <div className="flex-1 overflow-y-auto thin-scroll px-5 sm:px-6 lg:px-8 pt-3 pb-8">
            {transcriptMode === 'paragraph' ? (
              paragraphs.length === 0 ? (
                <div className="py-20 text-center text-sm text-[var(--ink-3)]">没有匹配的文字记录</div>
              ) : (
                <div className="mx-auto w-full max-w-[700px] space-y-7 pb-8">
                  {paragraphs.map((para) => {
                    const spkColor = resolveColor(speakers, para.speaker_id, para.speaker_name);
                    return (
                      <article key={para.id} className="group">
                        {/* Speaker Avatar + Name + Relative Timestamp Row (Feishu Minutes Style) */}
                        <div className="flex items-center gap-2 mb-1">
                          <span
                            className="w-2 h-2 rounded-full shrink-0"
                            style={{ backgroundColor: spkColor }}
                            aria-hidden="true"
                          />
                          <button
                            type="button"
                            onClick={(e) =>
                              onOpenReassignSingle(e.currentTarget.getBoundingClientRect(), para.segments[0])
                            }
                            title="点击修改说话人归属"
                            className="text-[13px] font-semibold text-[var(--ink-2)] hover:text-[var(--ink-1)] transition-colors cursor-pointer"
                          >
                            {para.speaker_name}
                          </button>
                          <button
                            type="button"
                            onClick={() => seekAndPlay(para.start_ms, true, false)}
                            className="time-anchor ml-1"
                            title={`真实时间 ${para.wall_start}`}
                          >
                            {para.rel_label}
                          </button>
                        </div>

                        {/* Merged Continuous Paragraph with Clickable Sentence Spans */}
                        <p className="pl-4 text-[16px] leading-[28px] tracking-[0.01em] text-[var(--ink-primary)]">
                          {para.segments.map((seg, sIdx) => {
                            const isCurrent = activeSegment?.id === seg.id && (isPlaying || currentTimeMs > 0);
                            const wasRescored = Boolean(seg.raw_asr_text && seg.raw_asr_text !== seg.text);
                            const shownText = showRawAsr && seg.raw_asr_text ? seg.raw_asr_text : seg.text;
                            const prevSeg = sIdx > 0 ? para.segments[sIdx - 1] : null;
                            const prevTxt = prevSeg
                              ? showRawAsr && prevSeg.raw_asr_text
                                ? prevSeg.raw_asr_text
                                : prevSeg.text
                              : '';
                            const needsAsciiSpace =
                              Boolean(prevTxt) &&
                              /[A-Za-z0-9.,?!;:]$/.test(prevTxt) &&
                              /^[A-Za-z]/.test(shownText) &&
                              !(/\b[A-Z]\.$/.test(prevTxt) && /^[A-Z]\./.test(shownText));
                            return (
                              <span
                                key={seg.id}
                                id={`span-seg-${seg.id}`}
                                onClick={() => seekAndPlay(seg.start_ms, true, false)}
                                onMouseEnter={() => onHoverSeg(seg.id)}
                                onMouseLeave={() => onHoverSeg(null)}
                                onContextMenu={(e) => {
                                  e.preventDefault();
                                  setCtxMenu({ x: e.clientX, y: e.clientY, seg });
                                }}
                                title={
                                  !showRawAsr && wasRescored
                                    ? `[${formatRelHms(seg.start_ms)}] 左键播放 · 右键改归属/拆句 | 初稿：${seg.raw_asr_text}`
                                    : `[${formatRelHms(seg.start_ms)}] 左键从此处播放 · 右键改说话人或切分校对`
                                }
                                className={`cursor-pointer rounded-[3px] transition-colors ${
                                  isCurrent
                                    ? 'bg-[var(--accent-tint)] shadow-[0_0_0_2px_var(--accent-tint)]'
                                    : seg.voice_tag
                                      ? 'dt-mark'
                                      : 'hover:bg-[var(--surface-hover)]'
                                }`}
                              >
                                {needsAsciiSpace ? ` ${shownText}` : shownText}
                              </span>
                            );
                          })}
                        </p>
                      </article>
                    );
                  })}
                </div>
              )
            ) : (
              <div className="max-w-[720px] pb-8">
                <UtteranceStream
                  segments={filteredSegments}
                  allSegments={session.segments}
                  speakers={speakers}
                  playingSegId={activeSegment?.id ?? null}
                  isPlaying={isPlaying}
                  clipProgress={
                    activeSegment
                      ? Math.max(
                          0,
                          Math.min(
                            1,
                            (currentTimeMs - activeSegment.start_ms) /
                              Math.max(activeSegment.end_ms - activeSegment.start_ms, 200)
                          )
                        )
                      : 0
                  }
                  selectedIds={selectedIds}
                  searchQuery={searchQuery}
                  triageMode={sentenceFilter === 'triage'}
                  showRawAsr={showRawAsr}
                  onPlayToggle={(seg) => {
                    if (activeSegment?.id === seg.id && isPlaying) togglePlay();
                    else seekAndPlay(seg.start_ms, true, false);
                  }}
                  onToggleSelect={onToggleSelect}
                  onHoverSeg={onHoverSeg}
                  onOpenReassign={onOpenReassignSingle}
                  onQuickAcceptSuggest={onQuickAcceptSuggest}
                  onQuickAssignSpeaker={onQuickAssignSpeaker}
                  onOpenSplitEditor={onOpenSplitEditor}
                  onCopySegment={onCopySegment}
                />
              </div>
            )}
          </div>
        </section>

        {/* Right-Click Quick Correction Menu in Paragraph Mode */}
        {ctxMenu && (
          <div
            style={{
              left: Math.min(ctxMenu.x, window.innerWidth - 230),
              top: Math.min(ctxMenu.y, window.innerHeight - 240),
            }}
            onClick={(e) => e.stopPropagation()}
            className="fixed z-50 w-56 rounded-xl apple-popover p-1.5 text-[13px] space-y-px"
          >
            <div className="px-2.5 py-1 text-[11px] font-mono-tabular text-[var(--ink-3)] truncate border-b border-[var(--line)]">
              [{formatRelHms(ctxMenu.seg.start_ms)}] {ctxMenu.seg.text}
            </div>
            {speakers.slice(0, 6).map((sp) => (
              <button
                key={sp.id}
                type="button"
                onClick={() => {
                  onQuickAssignSpeaker(ctxMenu.seg, sp.id);
                  setCtxMenu(null);
                }}
                className="w-full flex items-center gap-2 rounded-xl px-2.5 py-1.5 text-left hover:bg-[var(--surface-hover)] text-[var(--ink-1)] cursor-pointer"
              >
                <span className="w-2 h-2 rounded-full shrink-0" style={{ backgroundColor: sp.color }} />
                <span>调归：{sp.name}</span>
              </button>
            ))}
            <button
              type="button"
              onClick={() => {
                onOpenSplitEditor(ctxMenu.seg);
                setCtxMenu(null);
              }}
              className="w-full flex items-center gap-2 rounded-xl px-2.5 py-1.5 text-left hover:bg-[var(--accent-tint)] text-[var(--accent-ink)] font-medium cursor-pointer border-t border-[var(--line)]"
            >
              <Edit3 className="w-3.5 h-3.5" />
              <span>校对文字 / 双人切句…</span>
            </button>
          </div>
        )}
      </div>

      {/* 3. Docked Full-Width Audio Scrubber & Transport Bar */}
      <footer className="shrink-0 border-t border-[var(--line)] bg-[var(--bg-canvas)] px-3 sm:px-4 py-2 select-none z-20">
        {selectedIds.size > 0 ? (
          <div className="h-9 flex items-center justify-between gap-4">
            <span className="text-xs font-medium text-[var(--ink-primary)]">
              已选 <strong className="font-mono-tabular text-[var(--accent)]">{selectedIds.size}</strong> 句对话
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={(e) => onOpenBatchReassign(e.currentTarget.getBoundingClientRect())}
                className="btn-primary !h-7 !text-[12px]"
              >
                <UserCheck className="w-3.5 h-3.5" />
                批量归属说话人
              </button>
              <button
                type="button"
                disabled={selectedIds.size < 2}
                onClick={onBatchMerge}
                className="btn-secondary !h-7 !text-[12px]"
              >
                <GitMerge className="w-3.5 h-3.5" />
                合并连句
              </button>
              <button
                type="button"
                onClick={onBatchDelete}
                className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--danger-tint)] text-[var(--danger)] px-3 py-1.5 text-xs font-medium cursor-pointer"
              >
                <Trash2 className="w-3.5 h-3.5" />
                移除
              </button>
              <button
                type="button"
                onClick={onClearSelection}
                className="p-1.5 rounded-lg text-[var(--ink-tertiary)] hover:text-[var(--ink-primary)] cursor-pointer"
                aria-label="取消多选"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          </div>
        ) : (
          <>
            <div className="h-9 flex items-center gap-3">
              <button
                type="button"
                onClick={togglePlay}
                title="播放 / 暂停 (Space)"
                aria-label={isPlaying ? '暂停' : '播放'}
                className="w-8 h-8 rounded-full bg-[var(--ink-primary)] text-[var(--bg-canvas)] flex items-center justify-center hover:opacity-90 transition-opacity cursor-pointer shrink-0"
              >
                {isPlaying ? (
                  <Pause className="w-3.5 h-3.5 fill-current" />
                ) : (
                  <Play className="w-3.5 h-3.5 fill-current ml-0.5" />
                )}
              </button>
              <button
                type="button"
                onClick={() => skipSeconds(-15)}
                title="后退 15 秒"
                aria-label="后退 15 秒"
                className="btn-icon"
              >
                <RotateCcw className="w-4 h-4" />
              </button>
              <button
                type="button"
                onClick={() => skipSeconds(15)}
                title="快进 15 秒"
                aria-label="快进 15 秒"
                className="btn-icon -ml-2"
              >
                <RotateCw className="w-4 h-4" />
              </button>

              <span className="font-mono-tabular text-[12px] text-[var(--ink-primary)] whitespace-nowrap shrink-0 w-[60px] text-right">
                {formatRelHms(currentTimeMs)}
              </span>

              {/* 进度条：细线 + 章节刻度 + 播放头圆点（与昼迹线同一种画法） */}
              <div
                onClick={(e) => {
                  const rect = e.currentTarget.getBoundingClientRect();
                  const ratio = Math.max(0, Math.min((e.clientX - rect.left) / rect.width, 1));
                  seekAndPlay(Math.floor(ratio * durationMs), isPlaying, true);
                }}
                className="group relative flex-1 min-w-[80px] h-6 flex items-center cursor-pointer"
                role="slider"
                aria-label="播放进度"
                aria-valuemin={0}
                aria-valuemax={Math.round(durationMs / 1000)}
                aria-valuenow={Math.round(currentTimeMs / 1000)}
              >
                <div className="relative w-full h-[3px] group-hover:h-[5px] rounded-full bg-[var(--line-strong)] transition-all">
                  <div style={{ width: `${progressPct}%` }} className="absolute inset-y-0 left-0 bg-[var(--accent)] rounded-full" />
                  {chapters.map((ch, idx) => {
                    const leftPct = Math.min(99.5, Math.max(0, (ch.start_ms / Math.max(durationMs, 1)) * 100));
                    return (
                      <span
                        key={idx}
                        style={{ left: `${leftPct}%` }}
                        title={`${ch.time_label} ${ch.title}`}
                        className="absolute -top-[3px] w-px h-[9px] bg-[var(--ink-4)]"
                      />
                    );
                  })}
                </div>
                <div
                  style={{ left: `${progressPct}%`, boxShadow: '0 0 0 2px var(--bg-canvas)' }}
                  className="w-[9px] h-[9px] rounded-full bg-[var(--accent)] absolute -translate-x-1/2 pointer-events-none"
                />
              </div>

              <span className="font-mono-tabular text-[12px] text-[var(--ink-tertiary)] whitespace-nowrap shrink-0">
                {formatRelHms(durationMs)}
              </span>

              {activeChapterIdx >= 0 && chapters[activeChapterIdx] && (
                <span className="hidden lg:inline-block min-w-0 truncate max-w-[240px] text-[12px] text-[var(--ink-tertiary)]">
                  <InlineMathText text={chapters[activeChapterIdx].title} />
                </span>
              )}

              <button
                type="button"
                onClick={() => {
                  const nxt = (speedIdx + 1) % SPEEDS.length;
                  setSpeedIdx(nxt);
                  if (audioRef.current) audioRef.current.playbackRate = SPEEDS[nxt];
                }}
                title="切换倍速"
                aria-label={`播放倍速 ${SPEEDS[speedIdx]}×`}
                className="min-h-6 px-2 py-1 rounded-md text-[12px] font-mono-tabular text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent)] transition-colors cursor-pointer shrink-0"
              >
                {SPEEDS[speedIdx]}×
              </button>
              <button
                type="button"
                aria-pressed={GAIN_PCTS[gainIdx] > 100}
                aria-label={`音量增强 ${GAIN_PCTS[gainIdx]}%`}
                title="切换回放音量增益（100%–300% 防破音放大）"
                onClick={() => {
                  const nxt = (gainIdx + 1) % GAIN_PCTS.length;
                  setGainIdx(nxt);
                  ensureAudioGainGraph(GAIN_PCTS[nxt]);
                }}
                className={`min-h-6 px-2 py-1 rounded-md text-[12px] font-mono-tabular transition-colors cursor-pointer shrink-0 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent)] ${
                  GAIN_PCTS[gainIdx] > 100
                    ? 'bg-[var(--accent-tint)] text-[var(--accent-ink)] font-semibold'
                    : 'text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)]'
                }`}
              >
                {GAIN_PCTS[gainIdx]}%
              </button>
              <button
                type="button"
                onClick={() => {
                  const next = !muted;
                  setMuted(next);
                  if (audioRef.current) audioRef.current.muted = next;
                }}
                title={muted ? '取消静音' : '静音'}
                aria-label={muted ? '取消静音' : '静音'}
                className="btn-icon -ml-1"
              >
                {muted ? <VolumeX className="w-4 h-4" aria-hidden="true" /> : <Volume2 className="w-4 h-4" aria-hidden="true" />}
              </button>
            </div>
          </>
        )}
      </footer>

      {/* External High-IQ Agent Takeover & Dual-Recording Cross-Verification Modal */}
      <ModalShell
        open={agentModalOpen}
        onClose={() => setAgentModalOpen(false)}
        wide
        title="交给外部高阶 Agent 精炼与规范写回"
        subtitle="无需给小模型堆繁琐上下文：直接让拥有全局记忆的外部 Agent（如 Antigravity / Claude Code）读取转写、比对双机位录音并按严格规范写回"
      >
        <div className="space-y-4 text-[13px]">
          <div className="rounded-2xl bg-[var(--surface-1)] border border-[var(--line)] p-4 space-y-2">
            <div className="font-semibold text-[var(--ink-primary)]">本场声学与上下文自动诊断</div>
            {loadingAgentDiag ? (
              <div className="text-[12px] text-[var(--ink-tertiary)]">正在分析音轨电平与同日关联批次…</div>
            ) : agentDiag?.asr_diagnostics ? (
              <div className="flex flex-wrap gap-2 text-[12px]">
                <span className="rounded-lg bg-[var(--surface-raised)] px-2.5 py-1 font-mono-tabular text-[var(--ink-secondary)]">
                  共 {agentDiag.asr_diagnostics.segment_count} 句 · 平均电平 {agentDiag.asr_diagnostics.mean_rms_db} dB
                </span>
                {agentDiag.asr_diagnostics.quality_grade === 'low_volume_farfield' && (
                  <span className="rounded-lg bg-[var(--warn-tint)] px-2.5 py-1 font-medium text-[var(--warn)]">
                    远场低音量（检出 {agentDiag.asr_diagnostics.quiet_segment_count} 句弱信号，适合 Agent 校订补全）
                  </span>
                )}
                {(agentDiag.sibling_sessions?.length || 0) > 0 && (
                  <span className="rounded-lg bg-emerald-500/14 px-2.5 py-1 font-medium text-emerald-700 dark:text-emerald-300">
                    已检出同日对照录音 {agentDiag.sibling_sessions.length} 场（支持双机位互补纠错）
                  </span>
                )}
                {(agentDiag.prior_lectures?.length || 0) > 0 && (
                  <span className="rounded-lg bg-[var(--accent-tint)] px-2.5 py-1 font-medium text-[var(--accent-ink)]">
                    自动挂载前序同科目课程 {agentDiag.prior_lectures.length} 讲
                  </span>
                )}
                {(agentDiag.subject_resources?.indexed_files?.length || 0) > 0 && (
                  <span className="rounded-lg bg-[var(--surface-raised)] px-2.5 py-1 font-medium text-[var(--ink-primary)]">
                    已绑定外部教材/笔记 {agentDiag.subject_resources.indexed_files.length} 份
                  </span>
                )}
              </div>
            ) : (
              <div className="text-[12px] text-[var(--ink-tertiary)]">已就绪，可直接复制下方指令发给外部 Agent。</div>
            )}
            {(agentDiag?.sibling_sessions?.length || 0) > 0 && onMergeSiblingSession && (
              <div className="pt-2 border-t border-[var(--line)] flex flex-wrap items-center justify-between gap-2">
                <span className="text-[12px] text-[var(--ink-secondary)]">
                  发现并行录音：{agentDiag.sibling_sessions.map((s: any) => s.title).join(' / ')}
                </span>
                {agentDiag.sibling_sessions.map((sib: any) => (
                  <button
                    key={sib.id}
                    type="button"
                    onClick={async () => {
                      await onMergeSiblingSession(sib.id);
                      setAgentModalOpen(false);
                    }}
                    className="btn-secondary !h-7 !px-2.5 !text-[11.5px]"
                  >
                    将副录音并入本场并归档
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-[12px] font-medium text-[var(--ink-secondary)]">
                发给外部 Agent 的精炼指令（服务端内置公式括号、时间锚点与禁用词门禁校验）
              </span>
              <button
                type="button"
                onClick={async () => {
                  await navigator.clipboard.writeText(agentRefinePrompt);
                  onToast?.('已复制 Agent 精炼指令，直接粘贴给外部 Agent 即可执行');
                }}
                className="btn-primary !h-7 !px-3 !text-[12px]"
              >
                <Copy className="w-3.5 h-3.5" />
                <span>复制精炼指令</span>
              </button>
            </div>
            <pre className="rounded-2xl bg-[var(--surface-1)] border border-[var(--line)] p-3.5 text-[12.5px] leading-[21px] text-[var(--ink-primary)] whitespace-pre-wrap font-sans select-all">
              {agentRefinePrompt}
            </pre>
          </div>
        </div>
      </ModalShell>
    </div>
  );
};
