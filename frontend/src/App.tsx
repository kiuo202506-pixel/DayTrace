import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import {
  AudioWaveform,
  BookMarked,
  BookOpen,
  Building2,
  CalendarDays,
  Columns2,
  FileText,
  GraduationCap,
  History,
  Languages,
  LayoutDashboard,
  MessageSquareText,
  Moon,
  Palette,
  PanelLeft,
  Plus,
  Puzzle,
  RotateCcw,
  Search,
  Settings2,
  Sparkles,
  Sun,
  Target,
  Terminal,
  Trash2,
  Users,
  X,
  Zap,
} from 'lucide-react';
import {
  AnalysisTrack,
  BackgroundTaskItem,
  BootstrapPayload,
  DailyReport,
  DaySummaryItem,
  HotwordRule,
  InboxItem,
  InsightCard,
  ModsStatePayload,
  PromptTemplate,
  ScheduledClassItem,
  Segment,
  SessionDetail,
  SessionSummary,
  Speaker,
  StudyGlossaryItem,
  StudyHubOverview,
  TodayHubPayload,
  VocabBookItem,
  VoiceTrigger,
  WaveformBar,
} from './types';
import {
  apiFetch,
  computeAccessibleAccentTokens,
  formatDurationClock,
  notifyExclusiveAudioPlay,
  parseRelTimeToMs,
  setGlobalDemoMode,
  subscribeExclusiveAudio,
} from './api';
import {
  DayTraceLogo,
  ModuleExtendIcon,
  ModuleReviewIcon,
  ModuleStudyIcon,
  ModuleTodayIcon,
  ModuleTodoIcon,
  SidebarToggleIcon,
} from './components/BrandIcons';
import { identityColor } from './identity';
import { AuroraGlassBackdrop, LiquidGlassSvgDefs, useSpecularGlassTracker } from './components/OpticalGlassStage';
import { WaveformScrubber } from './components/WaveformScrubber';
import { UtteranceStream } from './components/UtteranceStream';
import { InsightsPanel } from './components/InsightsPanel';
import { DailyHubView } from './components/DailyHubView';
import { StudyHubView } from './components/StudyHubView';
import { VocabBookView } from './components/VocabBookView';
import { TodayHubView } from './components/TodayHubView';
import { TodosHubView } from './components/TodosHubView';
import { FdeBenchView, PeopleCrmView } from './components/PersonalHubViews';
import { ModAndThemeHubView } from './components/ModAndThemeHubView';
import { ChangelogView, DesktopWidgetView, HeaderTaskCapsule } from './components/ChangelogAndWidgetViews';
import { SessionWorkspaceView } from './components/SessionWorkspaceView';
import { TransportIsland } from './components/TransportIsland';
import { ReassignTargetContext, SpeakerPopover } from './components/SpeakerPopover';
import {
  AgentConnectModal,
  AskMemoryModal,
  ExportModal,
  ImportModal,
  LexiconModal,
  ModalShell,
  SpeakersModal,
  SplitModal,
  TemplatesModal,
} from './components/StudioModals';
import { CustomSelect } from './components/CustomSelect';

const SPEEDS = [1.0, 1.25, 1.5, 2.0];

interface ToastItem {
  id: number;
  message: string;
  undoLabel?: string;
  onUndo?: () => void;
}

export const App: React.FC = () => {
  const isWidgetMode =
    typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('widget') === '1';
  if (isWidgetMode) {
    return <DesktopWidgetView />;
  }
  return <DayTraceStudio />;
};

const DayTraceStudio: React.FC = () => {
  // Core Data — Default startup view is `now` (今日概览)
  const [demoMode, setDemoMode] = useState<boolean>(
    () => typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('demo') === '1'
  );
  const [modsState, setModsState] = useState<ModsStatePayload | null>(null);
  const [appModule, setAppModule] = useState<'now' | 'todos' | 'general' | 'study' | 'fde'>('now');
  const [viewingNowHub, setViewingNowHub] = useState<boolean>(true);
  const [viewingChangelog, setViewingChangelog] = useState<boolean>(false);
  const [appVersion, setAppVersion] = useState<string>('v1.1.0');
  const [fdeSubTab, setFdeSubTab] = useState<string>('people');
  const [todayHub, setTodayHub] = useState<TodayHubPayload | null>(null);
  const [activeTasks, setActiveTasks] = useState<BackgroundTaskItem[]>([]);
  const [importDefaultSubject, setImportDefaultSubject] = useState<string>('');
  const [importDefaultTemplate, setImportDefaultTemplate] = useState<string>('');
  const prefersReducedMotion = useReducedMotion();
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [days, setDays] = useState<DaySummaryItem[]>([]);
  const [daysWithStudy, setDaysWithStudy] = useState<DaySummaryItem[]>([]);
  const [includeStudyInDailyHub, setIncludeStudyInDailyHub] = useState<boolean>(
    () => typeof window !== 'undefined' && localStorage.getItem('dt_daily_include_study') === '1'
  );
  const [studyHub, setStudyHub] = useState<StudyHubOverview>({
    schema: 'daytrace.study_hub.v1',
    active_subject: '',
    subjects: [],
    lectures: [],
    assignments: [],
    exam_signals: [],
    formulas: [],
    glossary: [],
    untracked_sessions: [],
  });
  const [activeStudySubject, setActiveStudySubject] = useState<string>('');
  const [viewingStudyHub, setViewingStudyHub] = useState<boolean>(false);
  const [viewingVocabBook, setViewingVocabBook] = useState<boolean>(false);
  const [vocabItems, setVocabItems] = useState<VocabBookItem[]>([]);
  const [importDefaultTrack, setImportDefaultTrack] = useState<AnalysisTrack>('general');
  const [studyGenerating, setStudyGenerating] = useState<boolean>(false);
  const [backfillingSessionId, setBackfillingSessionId] = useState<string | null>(null);
  const [activeDay, setActiveDay] = useState<string | null>(null);
  const [dailyData, setDailyData] = useState<{ report: DailyReport; sessions: SessionSummary[] } | null>(null);
  const [loadingDay, setLoadingDay] = useState(false);
  const [synthesizingDay, setSynthesizingDay] = useState(false);
  const [activeSession, setActiveSession] = useState<SessionDetail | null>(null);
  const [pendingSessionId, setPendingSessionId] = useState<string | null>(null);
  const [waveform, setWaveform] = useState<{ total_ms: number; bars: WaveformBar[] }>({ total_ms: 1000, bars: [] });

  // Client-side instant navigation caches + request sequence guard
  const sessionCacheRef = useRef<Map<string, SessionDetail>>(new Map());
  const waveCacheRef = useRef<Map<string, { total_ms: number; bars: WaveformBar[] }>>(new Map());
  const dayCacheRef = useRef<Map<string, { report: DailyReport; sessions: SessionSummary[] }>>(new Map());
  const navSeqRef = useRef(0);
  const [speakers, setSpeakers] = useState<Speaker[]>([]);
  const [triggers, setTriggers] = useState<VoiceTrigger[]>([]);
  const [hotwords, setHotwords] = useState<HotwordRule[]>([]);
  const [templates, setTemplates] = useState<PromptTemplate[]>([]);
  const [inboxDir, setInboxDir] = useState('');
  const [engineSummary, setEngineSummary] = useState('FunASR + CAM++');
  const [hasLlmKey, setHasLlmKey] = useState(false);
  const [llmModelBadge, setLlmModelBadge] = useState('DeepSeek');

  // Workspace Layout & Filters
  const [dark, setDark] = useState(() => localStorage.getItem('daytrace_theme') === 'dark');
  const [sidebarOpen, setSidebarOpen] = useState(() =>
    typeof window !== 'undefined' ? window.innerWidth >= 1024 : true
  );
  const [settingsMenuOpen, setSettingsMenuOpen] = useState(false);
  const closeMobileDrawer = useCallback(() => {
    if (typeof window !== 'undefined' && window.innerWidth < 1024) {
      setSidebarOpen(false);
    }
  }, []);
  const [layoutView, setLayoutView] = useState<'split' | 'transcript' | 'insights'>('split');
  const [filterMode, setFilterMode] = useState<'all' | 'pending' | 'tagged' | 'triage'>('all');
  const [speakerFilter, setSpeakerFilter] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [sceneValue, setSceneValue] = useState('auto');
  const [reanalyzing, setReanalyzing] = useState(false);
  const [rescoringAsr, setRescoringAsr] = useState(false);

  // Selection & Audio Playback
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
  const lastCheckedRef = useRef<number | null>(null);
  const hoveredSegRef = useRef<number | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [playingSegId, setPlayingSegId] = useState<number | null>(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [clipProgress, setClipProgress] = useState(0);
  const [speedIdx, setSpeedIdx] = useState(0);
  const [autoAdvance, setAutoAdvance] = useState(true);
  const [soloSpeaker, setSoloSpeaker] = useState<string | null>(null);

  // Modals & Popovers
  const [reassignCtx, setReassignCtx] = useState<ReassignTargetContext | null>(null);
  const [importOpen, setImportOpen] = useState(false);
  const [askOpen, setAskOpen] = useState(false);
  const [askInitialQuery, setAskInitialQuery] = useState('');
  const [jumpTarget, setJumpTarget] = useState<{ segId: number; startMs: number; nonce: number } | null>(null);
  const [speakersOpen, setSpeakersOpen] = useState(false);
  const [lexiconOpen, setLexiconOpen] = useState(false);
  const [agentConnectOpen, setAgentConnectOpen] = useState(false);
  const [templatesOpen, setTemplatesOpen] = useState(false);
  const [splitSeg, setSplitSeg] = useState<Segment | null>(null);
  const [exportState, setExportState] = useState<{ open: boolean; path: string; md: string }>({
    open: false,
    path: '',
    md: '',
  });
  const [newCardModal, setNewCardModal] = useState(false);
  const [newCardCat, setNewCardCat] = useState('todo');
  const [newCardTitle, setNewCardTitle] = useState('');
  const [newCardBody, setNewCardBody] = useState('');
  const [confirmDeleteOpen, setConfirmDeleteOpen] = useState(false);
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const toastTimersRef = useRef<Map<number, number>>(new Map());

  const dismissToast = useCallback((id: number) => {
    const tmr = toastTimersRef.current.get(id);
    if (tmr != null) {
      window.clearTimeout(tmr);
      toastTimersRef.current.delete(id);
    }
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const pushToast = useCallback(
    (message: string, undoLabel?: string, onUndo?: () => void) => {
      const id = Date.now() + Math.random();
      const durationMs = undoLabel && onUndo ? 5000 : 3800;
      setToasts((prev) => [...prev.slice(-2), { id, message, undoLabel, onUndo }]);
      const timerId = window.setTimeout(() => {
        toastTimersRef.current.delete(id);
        setToasts((prev) => prev.filter((t) => t.id !== id));
      }, durationMs);
      toastTimersRef.current.set(id, timerId);
    },
    []
  );

  useEffect(() => {
    setGlobalDemoMode(demoMode);
  }, [demoMode]);

  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark);
    localStorage.setItem('daytrace_theme', dark ? 'dark' : 'light');
    const rawAccent = modsState?.theme?.accent || '#0071E3';
    const { accent, accentOn } = computeAccessibleAccentTokens(rawAccent, dark);
    document.documentElement.style.setProperty('--accent', accent);
    document.documentElement.style.setProperty('--accent-on', accentOn);
  }, [dark, modsState?.theme?.accent]);

  useEffect(() => {
    const th = modsState?.theme;
    if (!th) return;
    document.documentElement.dataset.surface = th.surface || 'frosted';
    document.documentElement.dataset.radius = th.radius || 'rounded';
  }, [modsState?.theme]);

  // Dynamic SPA document title per view (WCAG 2.4.2 Page Titled)
  useEffect(() => {
    let prefix = '今日概览';
    if (viewingChangelog) prefix = '开发日志';
    else if (viewingNowHub) prefix = '今日概览';
    else if (appModule === 'todos') prefix = '待办事项';
    else if (appModule === 'fde') prefix = fdeSubTab === 'mods' ? '外观与拓展' : '人物与声纹';
    else if (viewingVocabBook) prefix = '原声单词本';
    else if (viewingStudyHub) prefix = activeStudySubject ? `${activeStudySubject} · 课程学习` : '课程学习';
    else if (activeDay) prefix = `${activeDay} · 单日复盘`;
    else if (activeSession) prefix = activeSession.title || '录音工作台';
    document.title = `${prefix}${demoMode ? ' (演示)' : ''} · DayTrace 昼迹`;
  }, [
    viewingChangelog,
    viewingNowHub,
    appModule,
    fdeSubTab,
    viewingVocabBook,
    viewingStudyHub,
    activeStudySubject,
    activeDay,
    activeSession?.id,
    activeSession?.title,
    demoMode,
  ]);

  // Pause DayHub floating audio whenever activeDay closes so ghost playback never occurs
  useEffect(() => {
    if (!activeDay && audioRef.current && !audioRef.current.paused) {
      audioRef.current.pause();
      setIsPlaying(false);
    }
  }, [activeDay]);

  // Sync activeSession mutations back into client cache automatically
  useEffect(() => {
    if (activeSession) {
      sessionCacheRef.current.set(activeSession.id, activeSession);
    }
  }, [activeSession]);

  const loadSession = useCallback(async (sessionId: string, forceNetwork = false) => {
    const seq = ++navSeqRef.current;
    audioRef.current?.pause();
    setActiveDay(null);
    setViewingNowHub(false);
    setViewingChangelog(false);
    setViewingStudyHub(false);
    setViewingVocabBook(false);
    closeMobileDrawer();
    setPendingSessionId(sessionId);
    setSelectedIds(new Set());
    setSpeakerFilter(null);
    setSoloSpeaker(null);
    setPlayingSegId(null);
    setIsPlaying(false);
    setClipProgress(0);

    // 1. Instant 0ms render if already in memory cache
    const cachedSess = !forceNetwork ? sessionCacheRef.current.get(sessionId) : undefined;
    const cachedWave = !forceNetwork ? waveCacheRef.current.get(sessionId) : undefined;
    if (cachedSess) {
      setActiveSession(cachedSess);
      setPendingSessionId(null);
      if (cachedWave) setWaveform(cachedWave);
    }

    // 2. Fetch session detail first (do NOT block page switch on /waveform!)
    if (!cachedSess || forceNetwork) {
      try {
        const detailRes = await apiFetch<{ session: SessionDetail }>(
          `/api/sessions/${encodeURIComponent(sessionId)}${demoMode ? '?demo=1' : ''}`
        );
        sessionCacheRef.current.set(sessionId, detailRes.session);
        if (navSeqRef.current !== seq) return;
        setActiveSession(detailRes.session);
        setPendingSessionId(null);
      } catch (err: any) {
        if (navSeqRef.current === seq) setPendingSessionId(null);
        return;
      }
    }

    // 3. Lazy-load waveform non-blockingly in the background
    if (!cachedWave || forceNetwork) {
      apiFetch<{ total_ms: number; bars: WaveformBar[] }>(
        `/api/sessions/${encodeURIComponent(sessionId)}/waveform`
      )
        .then((waveRes) => {
          waveCacheRef.current.set(sessionId, waveRes);
          if (navSeqRef.current === seq) {
            setWaveform(waveRes);
          }
        })
        .catch(() => {});
    }
  }, [closeMobileDrawer, demoMode]);

  const loadDayHub = useCallback(
    async (recordDate: string, overrideIncludeStudy?: boolean) => {
      const seq = ++navSeqRef.current;
      const effInc = overrideIncludeStudy !== undefined ? overrideIncludeStudy : includeStudyInDailyHub;
      const cacheKey = `${recordDate}::${effInc ? '1' : '0'}`;
      setPendingSessionId(null);
      setViewingNowHub(false);
      setViewingChangelog(false);
      setViewingStudyHub(false);
      setViewingVocabBook(false);
      closeMobileDrawer();
      setActiveDay(recordDate);
      setSelectedIds(new Set());

      const cached = dayCacheRef.current.get(cacheKey);
      if (cached) {
        setDailyData(cached);
      } else {
        setLoadingDay(true);
      }

      const qs = `?include_study=${effInc ? 1 : 0}${demoMode ? '&demo=1' : ''}`;
      try {
        const res = await apiFetch<{ report: DailyReport; sessions: SessionSummary[] }>(
          `/api/days/${encodeURIComponent(recordDate)}${qs}`
        );
        dayCacheRef.current.set(cacheKey, res);
        if (navSeqRef.current === seq) {
          setDailyData(res);
        }
        if (res.report.llm_pending) {
          window.setTimeout(async () => {
            try {
              const refreshed = await apiFetch<{ report: DailyReport; sessions: SessionSummary[] }>(
                `/api/days/${encodeURIComponent(recordDate)}${qs}`
              );
              dayCacheRef.current.set(cacheKey, refreshed);
              setActiveDay((cur) => {
                if (cur === recordDate) setDailyData(refreshed);
                return cur;
              });
            } catch {}
          }, 10000);
        }
      } finally {
        if (navSeqRef.current === seq) setLoadingDay(false);
      }
    },
    [closeMobileDrawer, demoMode, includeStudyInDailyHub]
  );

  const handleToggleIncludeStudyInDailyHub = useCallback(
    async (next: boolean) => {
      setIncludeStudyInDailyHub(next);
      try {
        localStorage.setItem('dt_daily_include_study', next ? '1' : '0');
      } catch {}
      if (activeDay) {
        const stillInPureDays = days.some((d) => d.record_date === activeDay);
        if (!next && !stillInPureDays) {
          if (days.length > 0) {
            await loadDayHub(days[0].record_date, false);
          } else {
            setActiveDay(null);
            setDailyData(null);
          }
        } else {
          await loadDayHub(activeDay, next);
        }
      }
    },
    [activeDay, days, loadDayHub]
  );

  const handleOpenDayWithStudy = useCallback(
    async (recordDate: string) => {
      setAppModule('general');
      setIncludeStudyInDailyHub(true);
      try {
        localStorage.setItem('dt_daily_include_study', '1');
      } catch {}
      await loadDayHub(recordDate, true);
    },
    [loadDayHub]
  );

  const refreshBootstrap = useCallback(async (overrideDemo?: boolean) => {
    const useDemo = overrideDemo !== undefined ? overrideDemo : demoMode;
    const data = await apiFetch<BootstrapPayload>(`/api/bootstrap${useDemo ? '?demo=1' : ''}`);
    if (data.app_version) setAppVersion(data.app_version);
    if (data.mods_state) setModsState(data.mods_state);
    setSessions(data.sessions || []);
    setDays(data.days || []);
    setDaysWithStudy(data.days_with_study || data.days || []);
    if (data.study_hub) setStudyHub(data.study_hub);
    setVocabItems(data.vocab_items || []);
    if (data.today_hub) setTodayHub(data.today_hub);
    if (data.active_tasks) setActiveTasks(data.active_tasks);
    setSpeakers(data.speakers || []);
    setTriggers(data.triggers || []);
    setHotwords(data.hotword_rules || []);
    setTemplates(data.prompt_templates || []);
    setInboxDir(data.inbox_watch_dir || '');
    setHasLlmKey(Boolean(data.has_llm_key));
    const mName = (data.llm_model || '').toLowerCase();
    setLlmModelBadge(
      !data.has_llm_key
        ? '待配置'
        : mName.includes('deepseek-flash')
        ? 'V4.1 Flash'
        : mName.includes('deepseek-v4')
        ? 'DeepSeek V4'
        : mName.includes('deepseek')
        ? 'DeepSeek'
        : mName.includes('qwen')
        ? 'Qwen'
        : mName.includes('doubao')
        ? '豆包'
        : mName.includes('glm')
        ? 'GLM'
        : mName.includes('kimi')
        ? 'Kimi'
        : mName.includes('minimax')
        ? 'MiniMax'
        : mName.includes('claude')
        ? 'Claude'
        : mName.includes('gpt')
        ? 'GPT'
        : '已接入'
    );
    const svName = data.has_eres2netv2 ? 'ERes2NetV2' : 'CAM++';
    const alignerTag = data.has_qwen3_aligner ? ' + 字级对齐' : '';
    const tags = [data.has_qwen3_asr ? `Qwen3-ASR${alignerTag} + ${svName}` : `FunASR + ${svName}`];
    if (data.has_glm_asr) tags.push('GLM-ASR');
    if (data.has_sensevoice) tags.push('SenseVoice');
    if (data.has_firered) tags.push('FireRedASR');
      setEngineSummary(tags.join(' · '));
      return data;
    },
    [demoMode]
  );

  const handleToggleDemoMode = useCallback(
    async (nextDemo: boolean) => {
      audioRef.current?.pause();
      setIsPlaying(false);
      sessionCacheRef.current.clear();
      waveCacheRef.current.clear();
      dayCacheRef.current.clear();
      setActiveSession(null);
      setPendingSessionId(null);
      setActiveDay(null);
      setDailyData(null);
      setGlobalDemoMode(nextDemo);
      setDemoMode(nextDemo);
      if (typeof window !== 'undefined') {
        const u = new URL(window.location.href);
        if (nextDemo) u.searchParams.set('demo', '1');
        else u.searchParams.delete('demo');
        window.history.replaceState({}, '', u.toString());
      }
      await refreshBootstrap(nextDemo);
      pushToast(nextDemo ? '已开启脱敏演示模式：当前所有视图均可直接录屏出镜' : '已切回本地真实工作区');
    },
    [pushToast, refreshBootstrap]
  );

  useEffect(() => {
    refreshBootstrap();
  }, [refreshBootstrap]);

  // Poll background tasks ONLY while at least one job is queued or running
  const prevDoneIdsRef = useRef<Set<string>>(new Set());
  useEffect(() => {
    const hasRunning = activeTasks.some((t) => t.status === 'queued' || t.status === 'running');
    if (!hasRunning) return;
    const tmr = window.setInterval(async () => {
      try {
        const res = await apiFetch<{ tasks: BackgroundTaskItem[] }>('/api/tasks');
        const list = res.tasks || [];
        setActiveTasks(list);
        for (const job of list) {
          if (job.status === 'done' && !prevDoneIdsRef.current.has(job.id)) {
            prevDoneIdsRef.current.add(job.id);
            refreshBootstrap();
            pushToast(`后台处理完成：「${job.title}」`);
          }
        }
      } catch {}
    }, 1600);
    return () => window.clearInterval(tmr);
  }, [activeTasks, pushToast, refreshBootstrap]);

  // Playable Queue
  const playableQueue = useMemo(() => {
    if (!activeSession?.segments) return [];
    if (soloSpeaker) return activeSession.segments.filter((s) => s.speaker_name === soloSpeaker);
    return activeSession.segments;
  }, [activeSession, soloSpeaker]);

  const playSegment = useCallback(
    (seg: Segment, scrollIntoView = false) => {
      if (!activeSession) return;
      if (!audioRef.current) audioRef.current = new Audio();
      const a = audioRef.current;
      const clipName = seg.clip_rel_path?.split('/').pop();
      a.src = clipName
        ? `/api/clips/${encodeURIComponent(activeSession.id)}/${encodeURIComponent(clipName)}`
        : `/api/segments/${seg.id}/audio`;
      a.playbackRate = SPEEDS[speedIdx];
      setPlayingSegId(seg.id);
      setIsPlaying(true);
      setClipProgress(0);
      notifyExclusiveAudioPlay('app-dayhub');
      a.play().catch(() => {});
      if (scrollIntoView) {
        document.getElementById(`seg-item-${seg.id}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
    },
    [activeSession, speedIdx]
  );

  // Wire audio element events + exclusive audio pause subscription
  useEffect(() => {
    if (!audioRef.current) audioRef.current = new Audio();
    const a = audioRef.current;
    const unsubExclusive = subscribeExclusiveAudio('app-dayhub', () => {
      a.pause();
      setIsPlaying(false);
    });
    const onTime = () => {
      if (a.duration > 0) setClipProgress(a.currentTime / a.duration);
    };
    const onEnded = () => {
      setClipProgress(0);
      if (autoAdvance && playingSegId != null) {
        const idx = playableQueue.findIndex((s) => s.id === playingSegId);
        if (idx >= 0 && idx + 1 < playableQueue.length) {
          playSegment(playableQueue[idx + 1], true);
          return;
        }
      }
      setIsPlaying(false);
    };
    a.addEventListener('timeupdate', onTime);
    a.addEventListener('ended', onEnded);
    return () => {
      unsubExclusive();
      a.removeEventListener('timeupdate', onTime);
      a.removeEventListener('ended', onEnded);
    };
  }, [autoAdvance, playableQueue, playingSegId, playSegment]);

  const togglePlayMaster = useCallback(() => {
    if (!playableQueue.length) return;
    const a = audioRef.current;
    if (playingSegId && a && !a.paused) {
      a.pause();
      setIsPlaying(false);
      return;
    }
    if (playingSegId && a && a.paused && a.src) {
      a.play().catch(() => {});
      setIsPlaying(true);
      return;
    }
    playSegment(playableQueue[0], true);
  }, [playableQueue, playingSegId, playSegment]);

  const stepSegment = useCallback(
    (delta: number) => {
      if (!playableQueue.length) return;
      const idx = playableQueue.findIndex((s) => s.id === playingSegId);
      const next = idx < 0 ? 0 : Math.min(Math.max(idx + delta, 0), playableQueue.length - 1);
      playSegment(playableQueue[next], true);
    },
    [playableQueue, playingSegId, playSegment]
  );

  // Universal Server-Backed Lossless Undo (5s Floating Bar)
  const executeServerUndo = useCallback(
    async (token: string) => {
      try {
        const res = await apiFetch<{
          ok: boolean;
          kind: string;
          touched_session_id?: string | null;
          session?: SessionDetail | null;
          speakers: Speaker[];
          hotword_rules: HotwordRule[];
          triggers: VoiceTrigger[];
          sessions: SessionSummary[];
          days: DaySummaryItem[];
          study_hub?: StudyHubOverview;
          vocab_items?: VocabBookItem[];
          today_hub?: TodayHubPayload;
        }>(`/api/undo/${encodeURIComponent(token)}`, { method: 'POST' });

        setSpeakers(res.speakers);
        setHotwords(res.hotword_rules);
        setTriggers(res.triggers);
        setSessions(res.sessions);
        setDays(res.days);
        if (res.study_hub) setStudyHub(res.study_hub);
        if (res.vocab_items) setVocabItems(res.vocab_items);
        if (res.today_hub) setTodayHub(res.today_hub);
        dayCacheRef.current.clear();

        if (res.touched_session_id) {
          waveCacheRef.current.delete(res.touched_session_id);
          if (res.session) {
            sessionCacheRef.current.set(res.touched_session_id, res.session);
          }
          if (res.kind === 'delete_session' && res.session) {
            setActiveDay(null);
            setActiveSession(res.session);
            apiFetch<{ total_ms: number; bars: WaveformBar[] }>(
              `/api/sessions/${encodeURIComponent(res.touched_session_id)}/waveform`
            )
              .then((w) => {
                waveCacheRef.current.set(res.touched_session_id!, w);
                setWaveform(w);
              })
              .catch(() => {});
          } else if (activeSession && activeSession.id === res.touched_session_id && res.session) {
            setActiveSession(res.session);
            apiFetch<{ total_ms: number; bars: WaveformBar[] }>(
              `/api/sessions/${encodeURIComponent(res.touched_session_id)}/waveform`
            )
              .then((w) => {
                waveCacheRef.current.set(res.touched_session_id!, w);
                setWaveform(w);
              })
              .catch(() => {});
          } else if (activeSession && res.kind === 'delete_speaker') {
            loadSession(activeSession.id, true);
          }
        }
        pushToast('已撤销刚才的操作');
      } catch (err: any) {
        pushToast(`撤销失败：${err.message}`);
      }
    },
    [activeSession, loadSession, pushToast]
  );

  const pushUndoToken = useCallback(
    (message: string, undoToken?: string | null) => {
      if (undoToken) {
        pushToast(message, '撤销', () => executeServerUndo(undoToken));
      } else {
        pushToast(message);
      }
    },
    [executeServerUndo, pushToast]
  );

  // Speaker Reassignment + Undo
  const executeReassign = useCallback(
    async (
      payload: {
        target_speaker_id?: string;
        new_speaker_name?: string;
        new_speaker_role?: string;
        is_wearer?: boolean;
        segment_ids?: number[] | null;
        cluster_label?: string | null;
      },
      _prevSnapshot: { id: number; speaker_id: string | null; speaker_name: string }[] = []
    ) => {
      if (!activeSession) return;
      if (demoMode || activeSession.id.startsWith('demo_sess_')) {
        const pickedName =
          payload.new_speaker_name ||
          speakers.find((s) => s.id === payload.target_speaker_id)?.name ||
          '演示说话人';
        const idSet = new Set(payload.segment_ids || []);
        setActiveSession((prev) =>
          prev
            ? {
                ...prev,
                segments: prev.segments.map((g) =>
                  idSet.has(g.id) || (payload.cluster_label && g.cluster_label === payload.cluster_label)
                    ? { ...g, speaker_name: pickedName, is_manual_verified: 1 }
                    : g
                ),
              }
            : prev
        );
        setSelectedIds(new Set());
        setReassignCtx(null);
        pushToast(`已将选中语句归入「${pickedName}」（演示预览）`);
        return;
      }
      const sid = activeSession.id;
      try {
        const res = await apiFetch<{
          result: { updated_segments: number; speaker_name: string; auto_propagated: number };
          speakers: Speaker[];
          session: SessionDetail;
          undo_token?: string;
        }>(`/api/sessions/${encodeURIComponent(sid)}/reassign`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ ...payload, learn_voiceprint: true }),
        });
        setSpeakers(res.speakers);
        setActiveSession(res.session);
        dayCacheRef.current.delete(res.session.record_date);
        setSelectedIds(new Set());
        setReassignCtx(null);
        refreshBootstrap();
        apiFetch<{ total_ms: number; bars: WaveformBar[] }>(`/api/sessions/${encodeURIComponent(sid)}/waveform`).then(
          (w) => {
            waveCacheRef.current.set(sid, w);
            setWaveform(w);
          }
        );

        pushUndoToken(`已将 ${res.result.updated_segments} 句归入「${res.result.speaker_name}」`, res.undo_token);
      } catch (err: any) {
        pushToast(`归属说话人失败：${err.message}`);
      }
    },
    [activeSession, demoMode, speakers, pushToast, pushUndoToken, refreshBootstrap]
  );

  // Filtered Segments
  const filteredSegments = useMemo(() => {
    if (!activeSession?.segments) return [];
    let list = activeSession.segments;
    if (filterMode === 'pending' || filterMode === 'triage') {
      list = list.filter((s) => s.match_state === 'suggest' || (!s.speaker_id && s.is_manual_verified === 0));
    } else if (filterMode === 'tagged') {
      list = list.filter((s) => Boolean(s.voice_tag));
    }
    if (speakerFilter) list = list.filter((s) => s.speaker_name === speakerFilter);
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
  }, [activeSession, filterMode, speakerFilter, searchQuery]);

  // Global Keyboard Shortcuts (Cmd+K, Cmd+\, 1..9 speaker assign, and Space/J/K only when on Daily Hub)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setAskInitialQuery('');
        setAskOpen((p) => !p);
        return;
      }
      if ((e.metaKey || e.ctrlKey) && e.key === '\\') {
        e.preventDefault();
        setSidebarOpen((p) => !p);
        return;
      }
      const tag = (document.activeElement as HTMLElement)?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || document.querySelector('[role="dialog"]')) {
        return;
      }
      if (activeDay) {
        if (e.key === ' ') {
          e.preventDefault();
          togglePlayMaster();
        } else if (e.key.toLowerCase() === 'j') {
          e.preventDefault();
          stepSegment(1);
        } else if (e.key.toLowerCase() === 'k') {
          e.preventDefault();
          stepSegment(-1);
        }
        return;
      }
      const inSessionView =
        !viewingNowHub &&
        !viewingStudyHub &&
        !viewingVocabBook &&
        appModule !== 'todos' &&
        appModule !== 'fde' &&
        !activeDay &&
        Boolean(activeSession);
      if (/^[1-9]$/.test(e.key) && inSessionView && activeSession) {
        const spk = speakers[Number(e.key) - 1];
        if (!spk) return;
        let targets: Segment[] = [];
        if (selectedIds.size > 0) {
          targets = activeSession.segments.filter((s) => selectedIds.has(s.id));
        } else if (hoveredSegRef.current != null) {
          const hov = activeSession.segments.find((s) => s.id === hoveredSegRef.current);
          if (hov) targets = [hov];
        } else if (filterMode === 'triage') {
          const first = activeSession.segments.find((s) => s.is_manual_verified === 0);
          if (first) targets = [first];
        }
        if (targets.length) {
          e.preventDefault();
          executeReassign(
            { target_speaker_id: spk.id, segment_ids: targets.map((t) => t.id) },
            targets.map((t) => ({ id: t.id, speaker_id: t.speaker_id, speaker_name: t.speaker_name }))
          );
        }
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [
    activeDay,
    activeSession,
    appModule,
    executeReassign,
    filterMode,
    selectedIds,
    speakers,
    stepSegment,
    togglePlayMaster,
    viewingNowHub,
    viewingStudyHub,
    viewingVocabBook,
  ]);

  const handleToggleSelect = (segId: number, shiftKey: boolean) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      const exists = next.has(segId);
      if (shiftKey && lastCheckedRef.current != null) {
        const ids = filteredSegments.map((s) => s.id);
        const a = ids.indexOf(lastCheckedRef.current);
        const b = ids.indexOf(segId);
        if (a >= 0 && b >= 0) {
          const [lo, hi] = a < b ? [a, b] : [b, a];
          for (let i = lo; i <= hi; i++) {
            if (exists) next.delete(ids[i]);
            else next.add(ids[i]);
          }
        }
      } else {
        if (exists) next.delete(segId);
        else next.add(segId);
      }
      lastCheckedRef.current = segId;
      return next;
    });
  };

  const activePlayingSeg = useMemo(
    () => activeSession?.segments.find((s) => s.id === playingSegId) || null,
    [activeSession, playingSegId]
  );

  const pendingCount = useMemo(
    () =>
      (activeSession?.segments || []).filter(
        (s) => s.match_state === 'suggest' || (!s.speaker_id && s.is_manual_verified === 0)
      ).length,
    [activeSession]
  );

  const taggedCount = useMemo(
    () => (activeSession?.segments || []).filter((s) => Boolean(s.voice_tag)).length,
    [activeSession]
  );

  // Filtered Lists for Dual-Module Navigation (Strict Separation)
  const generalSessions = useMemo(
    () => sessions.filter((s) => (s.analysis_track || 'general') !== 'study'),
    [sessions]
  );

  const studySessions = useMemo(
    () =>
      sessions.filter(
        (s) =>
          (s.analysis_track === 'study' || s.analysis_track === 'both') &&
          (!activeStudySubject || s.subject_name === activeStudySubject)
      ),
    [sessions, activeStudySubject]
  );

  const filteredStudyHub = useMemo<StudyHubOverview>(() => {
    if (!activeStudySubject) return studyHub;
    return {
      ...studyHub,
      active_subject: activeStudySubject,
      lectures: studyHub.lectures.filter((l) => l.subject_name === activeStudySubject),
      assignments: studyHub.assignments.filter((a) => a.subject_name === activeStudySubject),
      exam_signals: studyHub.exam_signals.filter((e) => e.subject_name === activeStudySubject),
      formulas: studyHub.formulas.filter((f) => f.subject_name === activeStudySubject),
      glossary: studyHub.glossary.filter((g) => g.subject_name === activeStudySubject),
      lesson_plans: (studyHub.lesson_plans || []).filter((p) => p.subject_name === activeStudySubject),
    };
  }, [studyHub, activeStudySubject]);

  const knownSubjects = useMemo(
    () => studyHub.subjects.map((s) => s.subject_name),
    [studyHub.subjects]
  );

  const vocabTermSet = useMemo(
    () => new Set(vocabItems.map((v) => v.term.trim().toLowerCase())),
    [vocabItems]
  );

  const runStudyBackfill = useCallback(
    async (sid: string, subjectOverride = '', templateOverride = '') => {
      setStudyGenerating(true);
      setBackfillingSessionId(sid);
      try {
        const res = await apiFetch<{
          session: SessionDetail;
          sessions: SessionSummary[];
          days: DaySummaryItem[];
          study_hub: StudyHubOverview;
        }>(`/api/sessions/${encodeURIComponent(sid)}/study-analyze`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            subject_name: subjectOverride,
            subject_template: templateOverride,
            dual_pass: true,
          }),
        });
        sessionCacheRef.current.set(sid, res.session);
        setSessions(res.sessions);
        setDays(res.days);
        setStudyHub(res.study_hub);
        if (activeSession?.id === sid) {
          setActiveSession(res.session);
        }
        const verNo = res.session.active_study_version || res.session.study_notes?.version_no || 1;
        pushToast(`已双路提炼《${res.session.subject_name || '课程'}》讲义 V${verNo}`);
      } catch (err: any) {
        pushToast(`学习讲义生成失败：${err.message}`);
      } finally {
        setStudyGenerating(false);
        setBackfillingSessionId(null);
      }
    },
    [activeSession?.id, pushToast]
  );

  const handleSwitchStudyVersion = useCallback(
    async (sid: string, versionNo: number) => {
      if (demoMode || sid.startsWith('demo_sess_')) {
        setActiveSession((prev) => {
          if (!prev || prev.id !== sid) return prev;
          const verHit = (prev.study_versions || []).find((v) => v.version_no === versionNo);
          if (!verHit) return prev;
          return {
            ...prev,
            active_study_version: versionNo,
            study_notes: { ...(prev.study_notes || {}), ...verHit } as any,
          };
        });
        pushToast(`已切换至讲义版本 V${versionNo}（演示预览）`);
        return;
      }
      try {
        const res = await apiFetch<{
          session: SessionDetail;
          sessions: SessionSummary[];
          study_hub: StudyHubOverview;
        }>(`/api/sessions/${encodeURIComponent(sid)}/study-version`, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ version_no: versionNo }),
        });
        sessionCacheRef.current.set(sid, res.session);
        setSessions(res.sessions);
        setStudyHub(res.study_hub);
        if (activeSession?.id === sid) {
          setActiveSession(res.session);
        }
        pushToast(`已切换至讲义版本 V${versionNo}`);
      } catch (err: any) {
        pushToast(`切换版本失败：${err.message}`);
      }
    },
    [activeSession?.id, demoMode, pushToast]
  );

  const handleAddVocabItem = useCallback(
    async (item: StudyGlossaryItem, subjectName: string, sessionId: string, recordDate: string) => {
      if (demoMode) {
        setVocabItems((prev) => {
          if (prev.some((v) => v.term.toLowerCase() === item.term.toLowerCase())) return prev;
          return [
            {
              id: Date.now(),
              term: item.term,
              phonetic: item.phonetic || '',
              lang_note: item.lang_note || '',
              meaning: item.meaning || '',
              collocation: item.collocation || '',
              context_sentence: item.context_sentence || '',
              subject_name: subjectName,
              session_id: sessionId,
              record_date: recordDate,
              time_label: item.time_label || '',
              start_ms: item.start_ms || 0,
              mastery: 0,
              created_at: new Date().toISOString(),
              updated_at: new Date().toISOString(),
            },
            ...prev,
          ];
        });
        pushToast(`已加入单词本：${item.term}（演示预览）`);
        return;
      }
      try {
        const res = await apiFetch<{ item: VocabBookItem; vocab_items: VocabBookItem[] }>('/api/vocab', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            term: item.term,
            phonetic: item.phonetic || '',
            lang_note: item.lang_note || '',
            meaning: item.meaning || '',
            collocation: item.collocation || '',
            context_sentence: item.context_sentence || '',
            subject_name: subjectName,
            session_id: sessionId,
            record_date: recordDate,
            time_label: item.time_label || '',
            start_ms: item.start_ms || 0,
          }),
        });
        setVocabItems(res.vocab_items);
        pushToast(`已加入单词本：${item.term}`);
      } catch (err: any) {
        pushToast(`加入单词本失败：${err.message}`);
      }
    },
    [demoMode, pushToast]
  );

  const handleBatchAddVocab = useCallback(
    async (items: StudyGlossaryItem[], subjectName: string, sessionId: string, recordDate: string) => {
      if (!items.length) return;
      if (demoMode) {
        setVocabItems((prev) => {
          const seen = new Set(prev.map((v) => v.term.toLowerCase()));
          const added: VocabBookItem[] = [];
          items.forEach((it, idx) => {
            if (!seen.has(it.term.toLowerCase())) {
              seen.add(it.term.toLowerCase());
              added.push({
                id: Date.now() + idx,
                term: it.term,
                phonetic: it.phonetic || '',
                lang_note: it.lang_note || '',
                meaning: it.meaning || '',
                collocation: it.collocation || '',
                context_sentence: it.context_sentence || '',
                subject_name: subjectName,
                session_id: sessionId,
                record_date: recordDate,
                time_label: it.time_label || '',
                start_ms: it.start_ms || 0,
                mastery: 0,
                created_at: new Date().toISOString(),
                updated_at: new Date().toISOString(),
              });
            }
          });
          return [...added, ...prev];
        });
        pushToast(`已将 ${items.length} 个词条收入个人单词本（演示预览）`);
        return;
      }
      try {
        const res = await apiFetch<{ vocab_items: VocabBookItem[] }>('/api/vocab/batch', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            items: items.map((it) => ({
              term: it.term,
              phonetic: it.phonetic || '',
              lang_note: it.lang_note || '',
              meaning: it.meaning || '',
              collocation: it.collocation || '',
              context_sentence: it.context_sentence || '',
              subject_name: subjectName,
              session_id: sessionId,
              record_date: recordDate,
              time_label: it.time_label || '',
              start_ms: it.start_ms || 0,
            })),
          }),
        });
        setVocabItems(res.vocab_items);
        pushToast(`已将 ${items.length} 个词条收入个人单词本`);
      } catch (err: any) {
        pushToast(`批量加入单词本失败：${err.message}`);
      }
    },
    [demoMode, pushToast]
  );

  const taskCapsuleEl = (
    <HeaderTaskCapsule
      tasks={activeTasks}
      onOpenSession={async (sid, track) => {
        setAppModule(track === 'study' ? 'study' : 'general');
        await loadSession(sid, true);
      }}
      onDismissTask={async (tid) => {
        const res = await apiFetch<{ tasks: BackgroundTaskItem[] }>(`/api/tasks/${encodeURIComponent(tid)}`, {
          method: 'DELETE',
        });
        setActiveTasks(res.tasks);
      }}
    />
  );

  const displayedDays = useMemo(
    () => (includeStudyInDailyHub && daysWithStudy.length > 0 ? daysWithStudy : days),
    [days, daysWithStudy, includeStudyInDailyHub]
  );

  const extraStudyDayCount = useMemo(
    () => Math.max(0, daysWithStudy.length - days.length),
    [days.length, daysWithStudy.length]
  );

  const pendingTodoBadgeCount = useMemo(() => {
    return (todayHub?.inbox_items || []).filter((i) => i.status === 'pending').length;
  }, [todayHub?.inbox_items]);

  const handleAddTodoItem = useCallback(
    async (title: string, bucket = 'personal_todo', priority = 'normal', note = '') => {
      if (demoMode) {
        setTodayHub((prev) =>
          prev
            ? {
                ...prev,
                inbox_items: [
                  {
                    id: Date.now(),
                    title,
                    bucket,
                    status: 'pending',
                    priority,
                    note,
                    source_session_id: '',
                    source_seg_id: 0,
                    created_at: new Date().toISOString(),
                    updated_at: new Date().toISOString(),
                  },
                  ...prev.inbox_items,
                ],
              }
            : prev
        );
        pushToast('已新增待办（演示预览）');
        return;
      }
      const res = await apiFetch<{ inbox_items: InboxItem[]; archived_inbox_items?: InboxItem[] }>(
        '/api/personal/inbox',
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ title, bucket, priority, note }),
        }
      );
      setTodayHub((prev) =>
        prev
          ? {
              ...prev,
              inbox_items: res.inbox_items,
              archived_inbox_items: res.archived_inbox_items ?? prev.archived_inbox_items,
            }
          : prev
      );
    },
    [demoMode, pushToast]
  );

  const handleEditTodoItem = useCallback(
    async (item: InboxItem, nextTitle: string, nextNote: string, bucket?: string, priority?: string) => {
      if (demoMode) {
        setTodayHub((prev) =>
          prev
            ? {
                ...prev,
                inbox_items: prev.inbox_items.map((it) =>
                  it.id === item.id ? { ...it, title: nextTitle, note: nextNote } : it
                ),
                archived_inbox_items: (prev.archived_inbox_items || []).map((it) =>
                  it.id === item.id ? { ...it, title: nextTitle, note: nextNote } : it
                ),
              }
            : prev
        );
        pushToast('已修改待办内容（演示预览）');
        return;
      }
      const res = await apiFetch<{ inbox_items: InboxItem[]; archived_inbox_items?: InboxItem[] }>(
        `/api/personal/inbox/${item.id}`,
        {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ title: nextTitle, note: nextNote, bucket, priority }),
        }
      );
      setTodayHub((prev) =>
        prev
          ? {
              ...prev,
              inbox_items: res.inbox_items,
              archived_inbox_items: res.archived_inbox_items ?? prev.archived_inbox_items,
            }
          : prev
      );
      pushToast('已保存待办修改');
    },
    [demoMode, pushToast]
  );

  const handlePatchTodoStatus = useCallback(
    async (item: InboxItem, nextStatus: 'pending' | 'done' | 'archived') => {
      if (demoMode) {
        setTodayHub((prev) => {
          if (!prev) return prev;
          const updated = { ...item, status: nextStatus, updated_at: new Date().toISOString() };
          const restActive = prev.inbox_items.filter((x) => x.id !== item.id);
          const restArch = (prev.archived_inbox_items || []).filter((x) => x.id !== item.id);
          if (nextStatus === 'archived') {
            return { ...prev, inbox_items: restActive, archived_inbox_items: [updated, ...restArch] };
          }
          return { ...prev, inbox_items: [updated, ...restActive], archived_inbox_items: restArch };
        });
        if (item.status === 'archived' && nextStatus === 'pending') {
          pushToast('已将归档待办恢复至进行中（演示预览）');
        }
        return;
      }
      const res = await apiFetch<{ inbox_items: InboxItem[]; archived_inbox_items?: InboxItem[] }>(
        `/api/personal/inbox/${item.id}`,
        {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ status: nextStatus }),
        }
      );
      setTodayHub((prev) =>
        prev
          ? {
              ...prev,
              inbox_items: res.inbox_items,
              archived_inbox_items: res.archived_inbox_items ?? prev.archived_inbox_items,
            }
          : prev
      );
      if (item.status === 'archived' && nextStatus === 'pending') {
        pushToast('已将归档事项恢复到进行中待办');
      }
    },
    [demoMode, pushToast]
  );

  const handleDeleteTodoItem = useCallback(
    async (item: InboxItem) => {
      if (demoMode) {
        setTodayHub((prev) =>
          prev
            ? {
                ...prev,
                inbox_items: prev.inbox_items.filter((it) => it.id !== item.id),
                archived_inbox_items: (prev.archived_inbox_items || []).filter((it) => it.id !== item.id),
              }
            : prev
        );
        pushToast(`已移除待办「${item.title.slice(0, 16)}」（演示预览）`);
        return;
      }
      const res = await apiFetch<{
        inbox_items: InboxItem[];
        archived_inbox_items?: InboxItem[];
        undo_token?: string;
      }>(`/api/personal/inbox/${item.id}`, { method: 'DELETE' });
      setTodayHub((prev) =>
        prev
          ? {
              ...prev,
              inbox_items: res.inbox_items,
              archived_inbox_items: res.archived_inbox_items ?? prev.archived_inbox_items,
            }
          : prev
      );
      pushUndoToken(`已移除待办「${item.title.slice(0, 16)}」`, res.undo_token);
    },
    [demoMode, pushToast, pushUndoToken]
  );

  const handleArchiveDoneTodos = useCallback(
    async (writeFlow: boolean) => {
      if (demoMode) {
        setTodayHub((prev) => {
          if (!prev) return prev;
          const moving = prev.inbox_items
            .filter((it) => it.status === 'done')
            .map((it) => ({ ...it, status: 'archived', archived_at: prev.today_iso }));
          return {
            ...prev,
            inbox_items: prev.inbox_items.filter((it) => it.status !== 'done'),
            archived_inbox_items: [...moving, ...(prev.archived_inbox_items || [])],
          };
        });
        pushToast('已归档已完成事项，可在「已归档历史」查阅或恢复（演示预览）');
        return;
      }
      const res = await apiFetch<{
        archived_count: number;
        inbox_items?: InboxItem[];
        archived_inbox_items?: InboxItem[];
        today_hub: TodayHubPayload;
        undo_token?: string | null;
      }>('/api/personal/inbox/archive-done', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ write_flow_log: writeFlow }),
      });
      if (res.today_hub) setTodayHub(res.today_hub);
      pushUndoToken(`已归档 ${res.archived_count} 条已完成待办（可在已归档历史查看）`, res.undo_token);
    },
    [demoMode, pushToast, pushUndoToken]
  );

  const handleOpenSessionWithJump = useCallback(
    async (sid: string, seekMs?: number, wallTimeHint?: string) => {
      const hit = sessions.find((s) => s.id === sid);
      const isStudySess = Boolean(hit?.subject_name) || hit?.analysis_track === 'study';
      setAppModule(isStudySess ? 'study' : 'general');
      if (isStudySess && hit?.subject_name) {
        setActiveStudySubject(hit.subject_name);
      }
      setViewingNowHub(false);
      setViewingStudyHub(false);
      setViewingVocabBook(false);
      setViewingChangelog(false);
      setActiveDay(null);
      await loadSession(sid);
      const cached = sessionCacheRef.current.get(sid);
      const wallHit = wallTimeHint
        ? cached?.segments.find((g) => g.wall_start === wallTimeHint)
        : undefined;
      const parsedMs = seekMs ?? parseRelTimeToMs(wallTimeHint);
      if (wallHit) {
        setJumpTarget({ segId: wallHit.id, startMs: wallHit.start_ms, nonce: Date.now() });
      } else if (parsedMs != null && cached?.segments.length) {
        const segHit = cached.segments.find((g) => g.end_ms >= parsedMs) || cached.segments[0];
        setJumpTarget({ segId: segHit.id, startMs: parsedMs, nonce: Date.now() });
      }
    },
    [loadSession, sessions]
  );

  const handleTriageVoiceCard = useCallback(
    async (
      cardId: number,
      title: string,
      action: 'to_inbox' | 'dismiss',
      bucket = 'personal_todo',
      noticeKey?: string
    ) => {
      const matchedCap = (todayHub?.voice_captured_cards || []).find((c) =>
        noticeKey ? c.notice_key === noticeKey : c.id === cardId
      );
      if (demoMode) {
        setTodayHub((prev) =>
          prev
            ? {
                ...prev,
                inbox_items:
                  action === 'to_inbox'
                    ? [
                        {
                          id: Date.now(),
                          title,
                          bucket: bucket as InboxItem['bucket'],
                          status: 'pending' as const,
                          priority: 'normal',
                          note: matchedCap?.subject_name ? `来自《${matchedCap.subject_name}》课堂通知` : '',
                          source_session_id: matchedCap?.session_id || '',
                          source_seg_id: matchedCap?.seg_id || 0,
                          source_start_ms: matchedCap?.start_ms || 0,
                          source_time_label: matchedCap?.wall_time || '',
                          source_quote: matchedCap?.evidence_quote || '',
                          source_title: matchedCap?.session_title || '',
                          source_subject: matchedCap?.subject_name || '',
                          source_date: matchedCap?.record_date || '',
                          created_at: new Date().toISOString(),
                          updated_at: new Date().toISOString(),
                        },
                        ...prev.inbox_items,
                      ]
                    : prev.inbox_items,
                voice_captured_cards: prev.voice_captured_cards.filter((c) =>
                  noticeKey ? c.notice_key !== noticeKey : c.id !== cardId
                ),
              }
            : prev
        );
        pushToast(action === 'to_inbox' ? `已加入待办：「${title.slice(0, 16)}」` : '已忽略该提醒');
        return;
      }
      const res = await apiFetch<{
        ok: boolean;
        undo_token?: string;
        today_hub: TodayHubPayload;
      }>(`/api/personal/voice-card/${cardId}/triage`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          action,
          bucket,
          selected_date: todayHub?.selected_date || '',
          notice_key: noticeKey || '',
          title,
          source_session_id: matchedCap?.session_id || '',
          source_seg_id: matchedCap?.seg_id || 0,
          source_start_ms: matchedCap?.start_ms || 0,
          source_time_label: matchedCap?.wall_time || '',
          source_quote: matchedCap?.evidence_quote || '',
          source_title: matchedCap?.session_title || '',
        }),
      });
      setTodayHub(res.today_hub);
      pushUndoToken(
        action === 'to_inbox'
          ? `已加入待办：「${title.slice(0, 16)}」`
          : `已忽略提醒：「${title.slice(0, 16)}」`,
        res.undo_token
      );
    },
    [demoMode, pushToast, pushUndoToken, todayHub?.selected_date, todayHub?.voice_captured_cards]
  );

  const handleBatchDismissNotices = useCallback(
    async (noticeKeys: string[]) => {
      if (!noticeKeys.length) return;
      if (demoMode) {
        const keySet = new Set(noticeKeys);
        setTodayHub((prev) =>
          prev
            ? {
                ...prev,
                voice_captured_cards: prev.voice_captured_cards.filter(
                  (c) => !c.notice_key || !keySet.has(c.notice_key)
                ),
              }
            : prev
        );
        pushToast(`已批量忽略 ${noticeKeys.length} 条课堂提醒（演示预览）`);
        return;
      }
      const res = await apiFetch<{
        ok: boolean;
        dismissed_count: number;
        undo_token?: string;
        today_hub: TodayHubPayload;
      }>('/api/personal/voice-card/batch-dismiss', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          notice_keys: noticeKeys,
          selected_date: todayHub?.selected_date || '',
        }),
      });
      setTodayHub(res.today_hub);
      pushUndoToken(`已批量忽略 ${res.dismissed_count} 条课堂通知`, res.undo_token);
    },
    [demoMode, pushToast, pushUndoToken, todayHub?.selected_date]
  );

  const workspaceViewKey = viewingChangelog
    ? 'changelog'
    : viewingNowHub
    ? 'now_hub'
    : appModule === 'todos'
    ? 'todos_hub'
    : appModule === 'fde'
    ? 'fde_hub'
    : viewingVocabBook
    ? 'vocab_book'
    : viewingStudyHub
    ? `study_hub_${activeStudySubject || 'all'}`
    : activeDay
    ? `day_${activeDay}_${includeStudyInDailyHub ? 'all' : 'gen'}`
    : activeSession
    ? `sess_${activeSession.id}`
    : 'empty_general';

  const mainStageRef = useRef<HTMLElement | null>(null);
  const activeSurface = modsState?.theme?.surface || 'frosted';
  const isLiquidGlass = activeSurface === 'frosted';
  // 双栏讲义与逐字稿阅读页自动屏蔽底层动态彩色光球，保证连续阅读公式与长文不疲劳
  const isReadingWorkspace =
    !viewingNowHub &&
    !viewingChangelog &&
    appModule !== 'todos' &&
    appModule !== 'fde' &&
    !viewingVocabBook &&
    !viewingStudyHub &&
    !activeDay &&
    Boolean(activeSession);

  useSpecularGlassTracker(isLiquidGlass, mainStageRef);

  return (
    <div className="flex h-dvh w-full bg-[var(--bg-sidebar)] text-[var(--ink-primary)] overflow-hidden">
      <LiquidGlassSvgDefs />
      {/* Mobile Drawer Backdrop (<1024px) */}
      <AnimatePresence>
        {sidebarOpen && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.18 }}
            onClick={() => setSidebarOpen(false)}
            className="lg:hidden fixed inset-0 z-40 bg-black/30 backdrop-blur-[2px]"
          />
        )}
      </AnimatePresence>

      {/* Keyboard Skip Link (WCAG 2.4.1 Bypass Blocks) */}
      <a href="#main-stage" className="visually-hidden dt-skip-link">
        跳转至主工作区
      </a>

      {/* Apple Frosted Minimalist Left Sidebar (Smooth Width/Opacity Rail on Desktop + Slide Drawer on Mobile) */}
      <aside
        aria-hidden={!sidebarOpen}
        {...(!sidebarOpen ? ({ inert: '' } as any) : {})}
        className={`fixed inset-y-0 left-0 z-50 w-[272px] lg:relative lg:z-auto shrink-0 h-full overflow-hidden select-none bg-[var(--bg-sidebar)] border-r border-[var(--line)] lg:border-r-0 transition-[width,transform,box-shadow] duration-240 ease-[cubic-bezier(0.22,1,0.36,1)] ${
          sidebarOpen
            ? 'translate-x-0 shadow-xl lg:shadow-none lg:w-[248px]'
            : '-translate-x-full pointer-events-none shadow-none lg:translate-x-0 lg:w-0 lg:border-r-0'
        }`}
      >
        <div
          className={`w-[272px] lg:w-[248px] h-full flex flex-col overflow-hidden transition-[transform,opacity] duration-200 ease-[cubic-bezier(0.22,1,0.36,1)] ${
            sidebarOpen ? 'opacity-100 lg:translate-x-0' : 'opacity-0 lg:-translate-x-4'
          }`}
        >
          {/* 品牌行：立体深空底板标志 + 昼迹品牌字样 + 醒目演示胶囊 + 搜索 / 导入 */}
          <div className="h-13 px-3.5 pt-1 flex items-center justify-between gap-2 shrink-0">
            <div className="flex items-center gap-2.5 min-w-0">
              <DayTraceLogo size={28} />
              <div className="min-w-0 leading-tight">
                <div className="flex items-center gap-1.5">
                  <span className="text-[15px] font-semibold tracking-tight text-[var(--ink-primary)]">昼迹</span>
                  {demoMode ? (
                    <button
                      type="button"
                      onClick={() => handleToggleDemoMode(false)}
                      title="正在使用脱敏演示数据（点击切回真实数据）"
                      className="inline-flex items-center gap-1 rounded-full bg-[var(--warn-tint)] px-2 py-0.5 text-[10px] font-semibold text-[var(--warn)] cursor-pointer hover:opacity-85"
                    >
                      <span className="w-1.5 h-1.5 rounded-full bg-[var(--warn)]" />
                      <span>演示</span>
                    </button>
                  ) : (
                    <span className="text-[11px] font-medium text-[var(--ink-tertiary)]">DayTrace</span>
                  )}
                </div>
              </div>
            </div>
            <div className="flex items-center gap-0.5 shrink-0">
              <button
                type="button"
                onClick={() => {
                  setAskInitialQuery('');
                  setAskOpen(true);
                  closeMobileDrawer();
                }}
                title="搜索跨日期原话 (⌘K)"
                aria-label="搜索原话"
                className="btn-icon"
              >
                <Search className="w-4 h-4" strokeWidth={1.75} />
              </button>
              <button
                type="button"
                onClick={() => {
                  setImportDefaultTrack(appModule === 'study' ? 'both' : 'general');
                  setImportDefaultSubject('');
                  setImportDefaultTemplate('');
                  setImportOpen(true);
                  closeMobileDrawer();
                }}
                title={appModule === 'study' ? '导入课程录音（纪要+讲义双产出）' : '导入录音'}
                aria-label={appModule === 'study' ? '导入课程录音' : '导入录音'}
                className="btn-icon"
              >
                <Plus className="w-4 h-4" strokeWidth={1.75} />
              </button>
              <button
                type="button"
                onClick={() => setSidebarOpen(false)}
                aria-label="关闭侧边栏"
                className="lg:hidden btn-icon"
              >
                <X className="w-4 h-4" strokeWidth={1.75} />
              </button>
            </div>
          </div>

          {/* 五主模块：macOS Sequoia 设置风圆角彩标 + 悬浮玻璃选中态 */}
          <nav className="px-2.5 pt-1.5 pb-1.5 space-y-0.5 shrink-0" aria-label="模块">
            {[
              {
                id: 'now' as const,
                label: '今日概览',
                Icon: ModuleTodayIcon,
                tone: '#0071E3',
                badge: undefined as number | undefined,
                onSelect: () => {
                  setAppModule('now');
                  setViewingNowHub(true);
                  setViewingChangelog(false);
                  setViewingStudyHub(false);
                  setViewingVocabBook(false);
                  setActiveDay(null);
                  closeMobileDrawer();
                },
              },
              {
                id: 'todos' as const,
                label: '待办事项',
                Icon: ModuleTodoIcon,
                tone: '#EA580C',
                badge: pendingTodoBadgeCount > 0 ? pendingTodoBadgeCount : undefined,
                onSelect: () => {
                  setAppModule('todos');
                  setViewingNowHub(false);
                  setViewingChangelog(false);
                  setViewingStudyHub(false);
                  setViewingVocabBook(false);
                  setActiveDay(null);
                  closeMobileDrawer();
                },
              },
              {
                id: 'general' as const,
                label: '通用复盘',
                Icon: ModuleReviewIcon,
                tone: '#0D9488',
                badge: generalSessions.length > 0 ? generalSessions.length : undefined,
                onSelect: () => {
                  setAppModule('general');
                  setViewingNowHub(false);
                  setViewingChangelog(false);
                  setViewingStudyHub(false);
                  setViewingVocabBook(false);
                  setActiveDay(null);
                  if (!activeSession || activeSession.analysis_track === 'study') {
                    if (generalSessions.length) loadSession(generalSessions[0].id);
                    else {
                      setActiveSession(null);
                      closeMobileDrawer();
                    }
                  } else {
                    closeMobileDrawer();
                  }
                },
              },
              {
                id: 'study' as const,
                label: '学习模块',
                Icon: ModuleStudyIcon,
                tone: '#6366F1',
                badge: studyHub.lectures.length > 0 ? studyHub.lectures.length : undefined,
                onSelect: () => {
                  setAppModule('study');
                  setViewingNowHub(false);
                  setViewingChangelog(false);
                  setActiveDay(null);
                  setViewingVocabBook(false);
                  setViewingStudyHub(true);
                  closeMobileDrawer();
                },
              },
              {
                id: 'fde' as const,
                label: '人物与拓展',
                Icon: ModuleExtendIcon,
                tone: '#D97706',
                badge: undefined as number | undefined,
                onSelect: () => {
                  setAppModule('fde');
                  setViewingNowHub(false);
                  setViewingChangelog(false);
                  setViewingStudyHub(false);
                  setViewingVocabBook(false);
                  setActiveDay(null);
                  closeMobileDrawer();
                },
              },
            ].map((m) => {
              const isActive = appModule === m.id && !viewingChangelog;
              const IconComp = m.Icon;
              const chipColor = m.id === 'now' ? 'var(--accent)' : m.tone;
              return (
                <button
                  key={m.id}
                  type="button"
                  onClick={m.onSelect}
                  aria-current={isActive ? 'page' : undefined}
                  className={`relative w-full h-9 px-2 flex items-center gap-2.5 rounded-xl text-[13px] transition-colors cursor-pointer ${
                    isActive
                      ? 'text-[var(--ink-primary)] font-semibold'
                      : 'text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink-primary)]'
                  }`}
                >
                  {isActive && (
                    <motion.span
                      layoutId="sidebar-module-pill"
                      transition={{ type: 'spring', stiffness: 520, damping: 40 }}
                      className="absolute inset-0 rounded-xl bg-[var(--surface-raised)] shadow-[var(--shadow-card)]"
                    />
                  )}
                  <span
                    style={
                      isActive
                        ? {
                            background: chipColor,
                            color: '#FFFFFF',
                            boxShadow: `inset 0 1px 0 rgba(255,255,255,0.32), 0 2px 6px -1px color-mix(in oklab, ${chipColor} 40%, transparent)`,
                          }
                        : {
                            background: `color-mix(in oklab, ${chipColor} 13%, transparent)`,
                            color: chipColor,
                          }
                    }
                    className="relative z-10 w-[22px] h-[22px] rounded-[6.5px] inline-flex items-center justify-center shrink-0 transition-all"
                  >
                    <IconComp active={isActive} className="w-3.5 h-3.5" />
                  </span>
                  <span className="relative z-10 flex-1 text-left truncate">{m.label}</span>
                  {m.badge !== undefined && (
                    <span className="relative z-10 font-mono-tabular text-[11px] font-medium text-[var(--ink-tertiary)]">
                      {m.badge}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>

            <div className="flex-1 overflow-y-auto thin-scroll px-2 pt-2 pb-4 [&>div.space-y-1:first-child]:mt-3">
              {appModule === 'now' ? (
                <>
                  <div className="px-2.5 pt-5 pb-1 dt-eyebrow">今天</div>
                  <div className="space-y-px">
                    <button
                      type="button"
                      onClick={() => {
                        setViewingNowHub(true);
                        setViewingChangelog(false);
                        setViewingStudyHub(false);
                        setViewingVocabBook(false);
                        setActiveDay(null);
                        closeMobileDrawer();
                      }}
                      className={`w-full text-left rounded-lg px-2.5 py-1.5 text-[13px] transition-all cursor-pointer flex items-center justify-between ${
                        viewingNowHub && !viewingChangelog
                          ? 'bg-[var(--surface-selected)] font-medium text-[var(--ink-primary)]'
                          : 'text-[var(--ink-secondary)] hover:bg-[var(--surface-subtle)] hover:text-[var(--ink-primary)]'
                      }`}
                    >
                      <span className="inline-flex items-center gap-2">
                        <ModuleTodayIcon active={viewingNowHub && !viewingChangelog} className="w-4 h-4 text-[var(--ink-tertiary)]" />
                        <span>课表与待办</span>
                      </span>
                    </button>

                    <button
                      type="button"
                      onClick={() => {
                        setAppModule('study');
                        setViewingNowHub(false);
                        setViewingChangelog(false);
                        setViewingStudyHub(false);
                        setViewingVocabBook(true);
                        closeMobileDrawer();
                      }}
                      className="w-full text-left rounded-lg px-2.5 py-1.5 text-[13px] text-[var(--ink-secondary)] hover:bg-[var(--surface-subtle)] hover:text-[var(--ink-primary)] transition-colors cursor-pointer flex items-center justify-between"
                    >
                      <span className="inline-flex items-center gap-2">
                        <BookMarked className="w-3.5 h-3.5" />
                        <span>单词本</span>
                      </span>
                      <span className="text-[11px] font-mono-tabular text-[var(--ink-tertiary)]">{vocabItems.length}</span>
                    </button>
                  </div>

                  {sessions.length > 0 && (
                    <div>
                      <div className="px-2.5 pt-5 pb-1 dt-eyebrow">
                        最近
                      </div>
                      <div className="space-y-0.5 mt-0.5">
                        {sessions.slice(0, 6).map((s) => {
                          const isStudyS = Boolean(s.subject_name) || s.analysis_track === 'study';
                          return (
                            <button
                              key={s.id}
                              type="button"
                              onClick={() => {
                                setAppModule(isStudyS ? 'study' : 'general');
                                if (isStudyS && s.subject_name) setActiveStudySubject(s.subject_name);
                                loadSession(s.id);
                              }}
                              className="w-full text-left rounded-lg px-2.5 h-8 flex items-center justify-between gap-2 text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink-primary)] transition-colors cursor-pointer"
                              title={`${isStudyS ? s.subject_name || '学习' : s.record_date} · ${s.title}`}
                            >
                              <span className="min-w-0 truncate text-[13px]">{s.title}</span>
                              <span className="shrink-0 font-mono-tabular text-[12px] text-[var(--ink-tertiary)]">
                                {formatDurationClock(s.speech_duration_ms || s.duration_ms)}
                              </span>
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  )}
                </>
              ) : appModule === 'todos' ? (
                <>
                  <div className="px-2.5 pt-5 pb-1 dt-eyebrow">待办统计</div>
                  <div className="px-2.5 space-y-1 text-[12.5px] text-[var(--ink-secondary)]">
                    <div className="flex items-center justify-between py-1">
                      <span>进行中待办</span>
                      <span className="font-mono-tabular text-[var(--ink-primary)] font-semibold">
                        {(todayHub?.inbox_items || []).filter((i) => i.status === 'pending').length}
                      </span>
                    </div>
                    <div className="flex items-center justify-between py-1">
                      <span>录音待确认提醒</span>
                      <span className="font-mono-tabular text-[var(--accent-ink)] font-semibold">
                        {(todayHub?.voice_captured_cards || []).length}
                      </span>
                    </div>
                    <div className="flex items-center justify-between py-1">
                      <span>已完成待归档</span>
                      <span className="font-mono-tabular text-[var(--ink-tertiary)]">
                        {(todayHub?.inbox_items || []).filter((i) => i.status === 'done').length}
                      </span>
                    </div>
                    <div className="flex items-center justify-between py-1">
                      <span>已归档历史库</span>
                      <span className="font-mono-tabular text-[var(--ink-tertiary)]">
                        {(todayHub?.archived_inbox_items || []).length}
                      </span>
                    </div>
                  </div>
                </>
              ) : appModule === 'fde' ? (
                <div className="space-y-1">
                  <button
                    type="button"
                    onClick={() => {
                      setFdeSubTab('people');
                      setViewingChangelog(false);
                      closeMobileDrawer();
                    }}
                    className={`w-full text-left rounded-lg px-2.5 py-1.5 text-[13px] transition-all cursor-pointer flex items-center gap-2 ${
                      fdeSubTab === 'people' && !viewingChangelog
                        ? 'bg-[var(--surface-selected)] font-medium text-[var(--ink-primary)]'
                        : 'text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink-primary)]'
                    }`}
                  >
                    <Users className="w-4 h-4 text-[var(--ink-tertiary)]" />
                    <span>人物</span>
                  </button>

                  {(modsState?.mods || [])
                    .filter((m) => m.kind === 'bench' && m.enabled)
                    .map((m) => {
                      const key = `bench:${m.id}`;
                      const label = m.bench_config?.tab_label || m.name;
                      return (
                        <button
                          key={m.id}
                          type="button"
                          onClick={() => {
                            setFdeSubTab(key);
                            setViewingChangelog(false);
                            closeMobileDrawer();
                          }}
                          className={`w-full text-left rounded-lg px-2.5 py-1.5 text-[13px] transition-all cursor-pointer flex items-center gap-2 ${
                            fdeSubTab === key && !viewingChangelog
                              ? 'bg-[var(--surface-selected)] font-medium text-[var(--ink-primary)]'
                              : 'text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink-primary)]'
                          }`}
                        >
                          <Building2 className="w-4 h-4 text-[var(--ink-tertiary)] shrink-0" />
                          <span className="truncate">{label}</span>
                        </button>
                      );
                    })}

                  <button
                    type="button"
                    onClick={() => {
                      setFdeSubTab('mods');
                      setViewingChangelog(false);
                      closeMobileDrawer();
                    }}
                    className={`w-full text-left rounded-lg px-2.5 py-1.5 text-[13px] transition-all cursor-pointer flex items-center gap-2 ${
                      fdeSubTab === 'mods' && !viewingChangelog
                        ? 'bg-[var(--surface-selected)] font-medium text-[var(--ink-primary)]'
                        : 'text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink-primary)]'
                    }`}
                  >
                    <Palette className="w-4 h-4 text-[var(--ink-tertiary)]" />
                    <span>外观与拓展</span>
                  </button>
                </div>
              ) : appModule === 'study' ? (
                <>
                  <div className="space-y-1">
                    <button
                      type="button"
                      onClick={() => {
                        setActiveStudySubject('');
                        setActiveDay(null);
                        setViewingChangelog(false);
                        setViewingVocabBook(false);
                        setViewingStudyHub(true);
                        closeMobileDrawer();
                      }}
                      className={`w-full text-left rounded-lg px-2.5 py-1.5 text-[13px] transition-all cursor-pointer flex items-center justify-between ${
                        viewingStudyHub && !viewingVocabBook && !activeStudySubject && !viewingChangelog
                          ? 'bg-[var(--surface-selected)] font-medium text-[var(--ink-primary)]'
                          : 'text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink-primary)]'
                      }`}
                    >
                      <span className="inline-flex items-center gap-2">
                        <GraduationCap className="w-4 h-4 text-[var(--ink-tertiary)]" />
                        <span>全部课程</span>
                      </span>
                      <span className="text-[11px] font-mono-tabular text-[var(--ink-tertiary)]">
                        {studyHub.subjects.length}
                      </span>
                    </button>

                    <button
                      type="button"
                      onClick={() => {
                        setActiveDay(null);
                        setViewingChangelog(false);
                        setViewingStudyHub(false);
                        setViewingVocabBook(true);
                        closeMobileDrawer();
                      }}
                      className={`w-full text-left rounded-lg px-2.5 py-1.5 text-[13px] transition-all cursor-pointer flex items-center justify-between ${
                        viewingVocabBook && !viewingChangelog
                          ? 'bg-[var(--surface-selected)] font-medium text-[var(--ink-primary)]'
                          : 'text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink-primary)]'
                      }`}
                    >
                      <span className="inline-flex items-center gap-2">
                        <BookMarked className="w-4 h-4 text-[var(--ink-tertiary)]" />
                        <span>单词本</span>
                      </span>
                      <span className="text-[11px] font-mono-tabular text-[var(--ink-tertiary)]">
                        {vocabItems.length}
                      </span>
                    </button>
                  </div>

                  {/* Grouped by Subject */}
                  <div>
                    <div className="px-2.5 pt-5 pb-1 dt-eyebrow">
                      科目
                    </div>
                    <div className="space-y-1 mt-0.5">
                      {studyHub.subjects.map((sb) => {
                        const targetId = pendingSessionId || activeSession?.id;
                        const subjSessions = sessions.filter(
                          (s) =>
                            (s.analysis_track === 'study' || s.analysis_track === 'both') &&
                            s.subject_name === sb.subject_name
                        );
                        const isReadingSubjLecture =
                          !viewingStudyHub &&
                          !viewingVocabBook &&
                          !viewingChangelog &&
                          !activeDay &&
                          subjSessions.some((s) => s.id === targetId);
                        const isSubjExpanded =
                          activeStudySubject === sb.subject_name || isReadingSubjLecture;
                        const isSubjHubSelected =
                          viewingStudyHub && !viewingVocabBook && !viewingChangelog && activeStudySubject === sb.subject_name;

                        return (
                          <div key={sb.subject_name} className="space-y-1">
                            <button
                              type="button"
                              onClick={() => {
                                setActiveStudySubject(sb.subject_name);
                                setActiveDay(null);
                                setViewingChangelog(false);
                                setViewingVocabBook(false);
                                setViewingStudyHub(true);
                                closeMobileDrawer();
                              }}
                              className={`w-full text-left rounded-lg px-2.5 py-1.5 text-[13px] transition-all cursor-pointer flex items-center justify-between ${
                                isSubjHubSelected
                                  ? 'bg-[var(--surface-selected)] font-medium text-[var(--ink-primary)]'
                                  : isSubjExpanded
                                  ? 'text-[var(--ink-primary)] font-medium'
                                  : 'text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink-primary)]'
                              }`}
                            >
                              <span className="inline-flex items-center gap-2.5 truncate">
                                <span
                                  className="w-2 h-2 rounded-full shrink-0"
                                  style={{ backgroundColor: identityColor(sb.subject_name) }}
                                  aria-hidden="true"
                                />
                                <span className="truncate">{sb.subject_name}</span>
                              </span>
                              <span className="text-[11px] font-mono-tabular opacity-75 shrink-0">
                                {sb.session_count} 讲
                              </span>
                            </button>

                            {isSubjExpanded && subjSessions.length > 0 && (
                              <div className="ml-3.5 pl-2.5 border-l border-[var(--border-hairline)] space-y-0.5">
                                {subjSessions.map((s) => {
                                  const isLecActive =
                                    !viewingStudyHub && !viewingVocabBook && !viewingChangelog && !activeDay && targetId === s.id;
                                  return (
                                    <button
                                      key={s.id}
                                      type="button"
                                      onClick={() => {
                                        setActiveStudySubject(sb.subject_name);
                                        loadSession(s.id);
                                      }}
                                      className={`w-full text-left rounded-lg px-2.5 py-1.5 transition-all cursor-pointer ${
                                        isLecActive
                                          ? 'bg-[var(--surface-selected)] font-medium text-[var(--ink-primary)]'
                                          : 'text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink-primary)]'
                                      }`}
                                    >
                                      <div className="text-xs truncate">{s.title}</div>
                                      <div className="flex items-center justify-between text-[11px] font-mono-tabular text-[var(--ink-tertiary)] mt-0.5">
                                        <span>{s.record_date}</span>
                                        <span>{formatDurationClock(s.speech_duration_ms || s.duration_ms)}</span>
                                      </div>
                                    </button>
                                  );
                                })}
                              </div>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </div>
                </>
              ) : (
                <>
                  {(displayedDays.length > 0 || daysWithStudy.length > 0) && (
                    <div>
                      <div className="px-2.5 pt-5 pb-1 flex items-center justify-between gap-1 dt-eyebrow">
                        <span>单日复盘</span>
                        {daysWithStudy.some((d) => (d.study_count || 0) > 0) && (
                          <button
                            type="button"
                            onClick={() => handleToggleIncludeStudyInDailyHub(!includeStudyInDailyHub)}
                            title="开启后将同日分段课程一并汇入单日总看板"
                            className={`rounded-full px-2 py-0.5 text-[11px] font-medium transition-colors cursor-pointer ${
                              includeStudyInDailyHub
                                ? 'bg-[var(--accent-soft)] text-[var(--accent)] font-semibold'
                                : 'bg-[var(--surface-subtle)] text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]'
                            }`}
                          >
                            {includeStudyInDailyHub
                              ? '已含课程'
                              : extraStudyDayCount > 0
                              ? `+含课程(${extraStudyDayCount}日)`
                              : '含课程'}
                          </button>
                        )}
                      </div>
                      <div className="space-y-0.5 mt-0.5">
                        {displayedDays.map((d) => {
                          const isDayActive = activeDay === d.record_date && !viewingChangelog;
                          return (
                            <button
                              key={d.record_date}
                              type="button"
                              onClick={() => loadDayHub(d.record_date)}
                              className={`w-full text-left rounded-lg px-2.5 py-1.5 transition-colors cursor-pointer ${
                                isDayActive
                                  ? 'bg-[var(--surface-selected)] font-medium text-[var(--ink-primary)]'
                                  : 'text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink-primary)]'
                              }`}
                            >
                              <div className="flex items-center justify-between text-xs gap-1">
                                <span className="inline-flex items-center gap-1.5 font-mono-tabular">
                                  <CalendarDays className="w-4 h-4 text-[var(--ink-tertiary)] shrink-0" />
                                  <span>{d.record_date}</span>
                                </span>
                                <span className="text-[11px] font-mono-tabular text-[var(--ink-tertiary)] shrink-0">
                                  {includeStudyInDailyHub && (d.study_count || 0) > 0 && (d.general_count || 0) === 0
                                    ? `${d.study_count} 讲`
                                    : `${d.session_count} 段`}
                                </span>
                              </div>
                              <div className="mt-0.5 text-[12px] text-[var(--ink-tertiary)] truncate">
                                {d.headline || `有效对话 ${formatDurationClock(d.speech_duration_ms)}`}
                              </div>
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  )}

                  <div>
                    <div className="px-2.5 pt-5 pb-1 dt-eyebrow">
                      音轨
                    </div>
                    <div className="space-y-0.5 mt-0.5">
                      {generalSessions.map((s) => {
                        const targetId = pendingSessionId || activeSession?.id;
                        const isActive = !activeDay && !viewingStudyHub && !viewingChangelog && targetId === s.id;
                        return (
                          <button
                            key={s.id}
                            type="button"
                            onClick={() => loadSession(s.id)}
                            className={`w-full text-left rounded-lg px-2.5 py-1.5 transition-colors cursor-pointer ${
                              isActive
                                ? 'bg-[var(--surface-selected)] font-medium text-[var(--ink-primary)]'
                                : 'text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink-primary)]'
                            }`}
                          >
                            <div className="flex items-center justify-between text-[11px] font-mono-tabular text-[var(--ink-tertiary)]">
                              <span>{s.record_date}</span>
                              <span>{formatDurationClock(s.speech_duration_ms || s.duration_ms)}</span>
                            </div>
                            <div className="mt-0.5 text-xs text-[var(--ink-primary)] truncate">
                              {s.title}
                            </div>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </>
              )}
            </div>

            {/* 高频能力一键直达条（声纹库 / 热词口令 / 外观工坊，无需翻二级菜单） */}
            <div className="px-2.5 pt-2 pb-1.5 border-t border-[var(--line)] grid grid-cols-3 gap-1 shrink-0">
              <button
                type="button"
                onClick={() => {
                  setSpeakersOpen(true);
                  closeMobileDrawer();
                }}
                title={`长期声纹库（已建 ${speakers.length} 人）`}
                className="h-7 rounded-lg px-2 flex items-center justify-center gap-1.5 text-[12px] font-medium text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink-primary)] cursor-pointer"
              >
                <Users className="w-3.5 h-3.5 text-[var(--ink-tertiary)] shrink-0" />
                <span>声纹</span>
              </button>
              <button
                type="button"
                onClick={() => {
                  setLexiconOpen(true);
                  closeMobileDrawer();
                }}
                title={`拼音热词与口令（${hotwords.length} 条）`}
                className="h-7 rounded-lg px-2 flex items-center justify-center gap-1.5 text-[12px] font-medium text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink-primary)] cursor-pointer"
              >
                <Languages className="w-3.5 h-3.5 text-[var(--ink-tertiary)] shrink-0" />
                <span>热词</span>
              </button>
              <button
                type="button"
                onClick={() => {
                  setAppModule('fde');
                  setFdeSubTab('mods');
                  setViewingNowHub(false);
                  setViewingChangelog(false);
                  setViewingStudyHub(false);
                  setViewingVocabBook(false);
                  setActiveDay(null);
                  closeMobileDrawer();
                }}
                title="个性调色盘、毛玻璃材质与小组件编排"
                className={`h-7 rounded-lg px-2 flex items-center justify-center gap-1.5 text-[12px] font-medium cursor-pointer ${
                  appModule === 'fde' && fdeSubTab === 'mods' && !viewingChangelog
                    ? 'bg-[var(--accent-tint)] text-[var(--accent-ink)]'
                    : 'text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink-primary)]'
                }`}
              >
                <Palette className="w-3.5 h-3.5 shrink-0" />
                <span>外观</span>
              </button>
            </div>

            {/* 侧栏底部：引擎状态 + 开发日志 / 更多工具 + 明暗 */}
            <div className="relative px-2.5 pb-2 pt-1 flex items-center justify-between gap-1 shrink-0">
              <span
                className="min-w-0 inline-flex items-center gap-1.5 px-1.5 text-[12px] text-[var(--ink-tertiary)]"
                title={engineSummary}
              >
                <span className="w-1.5 h-1.5 rounded-full bg-[var(--accent)] shrink-0" />
                <span className="truncate">本地引擎</span>
              </span>
              <div className="flex items-center gap-0.5 shrink-0">
                <button
                  type="button"
                  onClick={() => {
                    setViewingChangelog(true);
                    setViewingNowHub(false);
                    setViewingStudyHub(false);
                    setViewingVocabBook(false);
                    setActiveDay(null);
                    closeMobileDrawer();
                  }}
                  title={`开发日志 (${appVersion})`}
                  aria-label="查看开发日志"
                  className={`h-7 px-2 rounded-lg font-mono-tabular text-[11px] font-medium cursor-pointer ${
                    viewingChangelog
                      ? 'bg-[var(--surface-selected)] text-[var(--ink-primary)]'
                      : 'text-[var(--ink-tertiary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink-primary)]'
                  }`}
                >
                  {appVersion}
                </button>
                <button
                  type="button"
                  onClick={() => setSettingsMenuOpen((p) => !p)}
                  aria-haspopup="menu"
                  aria-expanded={settingsMenuOpen}
                  aria-label="设置与 API 工具"
                  title="API 接入与工具菜单"
                  className={`btn-icon !w-7 !h-7 ${settingsMenuOpen ? 'bg-[var(--surface-selected)] text-[var(--ink-primary)]' : ''}`}
                >
                  <Settings2 className="w-3.5 h-3.5" strokeWidth={1.75} />
                </button>
                <button
                  type="button"
                  onClick={() => setDark((d) => !d)}
                  aria-label="切换明暗外观"
                  title="切换明暗外观"
                  className="btn-icon !w-7 !h-7"
                >
                  {dark ? <Sun className="w-3.5 h-3.5" strokeWidth={1.75} /> : <Moon className="w-3.5 h-3.5" strokeWidth={1.75} />}
                </button>
              </div>

              {settingsMenuOpen && (
                <>
                  <button
                    type="button"
                    aria-label="关闭菜单"
                    tabIndex={-1}
                    className="fixed inset-0 z-40 cursor-default"
                    onClick={() => setSettingsMenuOpen(false)}
                  />
                  <div
                    role="menu"
                    onKeyDown={(e) => {
                      if (e.key === 'Escape') setSettingsMenuOpen(false);
                    }}
                    className="absolute bottom-full left-2 right-2 mb-1.5 z-50 rounded-2xl apple-popover p-1.5"
                  >
                    {[
                      {
                        key: 'speakers',
                        label: '长期声纹库',
                        Icon: Users,
                        meta: String(speakers.length),
                        run: () => setSpeakersOpen(true),
                      },
                      {
                        key: 'lexicon',
                        label: '拼音热词与口令',
                        Icon: Languages,
                        meta: String(hotwords.length),
                        run: () => setLexiconOpen(true),
                      },
                      {
                        key: 'agent',
                        label: 'API 与 Agent 接入',
                        Icon: Terminal,
                        meta: llmModelBadge,
                        run: () => setAgentConnectOpen(true),
                      },
                      {
                        key: 'studio',
                        label: '外观与拓展工坊',
                        Icon: Palette,
                        meta: '',
                        run: () => {
                          setAppModule('fde');
                          setFdeSubTab('mods');
                          setViewingNowHub(false);
                          setViewingChangelog(false);
                          setViewingStudyHub(false);
                          setViewingVocabBook(false);
                          setActiveDay(null);
                        },
                      },
                      {
                        key: 'changelog',
                        label: '开发日志',
                        Icon: History,
                        meta: appVersion,
                        run: () => {
                          setViewingChangelog(true);
                          setViewingNowHub(false);
                          setViewingStudyHub(false);
                          setViewingVocabBook(false);
                          setActiveDay(null);
                        },
                      },
                    ].map((it) => (
                      <button
                        key={it.key}
                        type="button"
                        role="menuitem"
                        onClick={() => {
                          setSettingsMenuOpen(false);
                          it.run();
                          closeMobileDrawer();
                        }}
                        className="w-full h-8 px-2.5 flex items-center justify-between gap-2 rounded-xl text-[13px] text-[var(--ink-primary)] hover:bg-[var(--surface-hover)] cursor-pointer"
                      >
                        <span className="inline-flex items-center gap-2.5 min-w-0">
                          <it.Icon className="w-4 h-4 text-[var(--ink-tertiary)] shrink-0" strokeWidth={1.75} />
                          <span className="truncate">{it.label}</span>
                        </span>
                        {it.meta && (
                          <span className="font-mono-tabular text-[12px] text-[var(--ink-tertiary)] shrink-0">{it.meta}</span>
                        )}
                      </button>
                    ))}
                  </div>
                </>
              )}
            </div>
          </div>
        </aside>

      {/* Main Studio Stage (Atmospheric Aurora Stage + Liquid Glass Cards + Rounded Window Frame) */}
      <main
        id="main-stage"
        tabIndex={-1}
        ref={mainStageRef}
        className={`relative flex-1 min-w-0 flex flex-col h-full overflow-hidden bg-[var(--bg-stage)] pb-[calc(3.5rem+env(safe-area-inset-bottom))] md:pb-0 lg:h-[calc(100%-16px)] lg:my-2 lg:mr-2 lg:rounded-[18px] lg:shadow-[var(--shadow-panel)] transition-[margin] duration-200 focus:outline-none ${sidebarOpen ? '' : 'lg:ml-2'}`}
      >
        <AuroraGlassBackdrop active={isLiquidGlass && !isReadingWorkspace} />
        {/* Single-Row Compact Frosted Sub-Header (Zoom-Safe min-h-11) */}
        {(viewingNowHub ||
          viewingChangelog ||
          appModule === 'todos' ||
          appModule === 'fde' ||
          viewingVocabBook ||
          viewingStudyHub ||
          activeDay ||
          !activeSession) && (
          <header className="h-11 shrink-0 px-3 sm:px-4 flex items-center justify-between gap-3 apple-chrome border-b border-[var(--line)] z-20">
            <div className="flex items-center gap-2 min-w-0 text-[13px]">
              <button
                type="button"
                onClick={() => setSidebarOpen((p) => !p)}
                title="切换侧边栏 (⌘\)"
                aria-label="切换侧边栏"
                className="btn-icon shrink-0"
              >
                <SidebarToggleIcon open={sidebarOpen} className="w-4 h-4" />
              </button>

              {viewingChangelog ? (
                <div className="flex items-center gap-1.5 truncate">
                  <span className="font-medium text-[var(--ink-primary)]">开发日志</span>
                  <span className="font-mono-tabular text-[var(--ink-tertiary)]">{appVersion}</span>
                </div>
              ) : viewingNowHub ? null : appModule === 'todos' ? (
                <div className="flex items-center gap-1.5 truncate">
                  <span className="font-medium text-[var(--ink-primary)]">待办事项</span>
                </div>
              ) : appModule === 'fde' ? (
                <div className="flex items-center gap-1.5 truncate">
                  <span className="text-[var(--ink-tertiary)]">人物与拓展</span>
                  <span className="text-[var(--ink-4)]">/</span>
                  <span className="font-medium text-[var(--ink-primary)] truncate">
                    {fdeSubTab === 'people'
                      ? '人物'
                      : fdeSubTab === 'mods'
                      ? '外观与拓展'
                      : (modsState?.mods || []).find((m) => `bench:${m.id}` === fdeSubTab)?.bench_config?.tab_label ||
                        '自定义核查台'}
                  </span>
                </div>
              ) : viewingVocabBook ? (
                <div className="flex items-center gap-1.5 truncate">
                  <button
                    type="button"
                    onClick={() => {
                      setViewingVocabBook(false);
                      setViewingStudyHub(true);
                    }}
                    className="text-[var(--ink-tertiary)] hover:text-[var(--ink-primary)] cursor-pointer"
                  >
                    学习
                  </button>
                  <span className="text-[var(--ink-4)]">/</span>
                  <span className="font-medium text-[var(--ink-primary)]">单词本</span>
                </div>
              ) : viewingStudyHub ? (
                <div className="flex items-center gap-1.5 truncate">
                  <button
                    type="button"
                    onClick={() => setActiveStudySubject('')}
                    className={`cursor-pointer ${
                      activeStudySubject
                        ? 'text-[var(--ink-tertiary)] hover:text-[var(--ink-primary)]'
                        : 'font-medium text-[var(--ink-primary)]'
                    }`}
                  >
                    学习
                  </button>
                  {activeStudySubject && (
                    <>
                      <span className="text-[var(--ink-4)]">/</span>
                      <span className="font-medium text-[var(--ink-primary)] truncate">{activeStudySubject}</span>
                    </>
                  )}
                </div>
              ) : activeDay ? (
                <div className="flex items-center gap-1.5 truncate">
                  <span className="text-[var(--ink-tertiary)]">复盘</span>
                  <span className="text-[var(--ink-4)]">/</span>
                  <span className="font-medium font-mono-tabular text-[var(--ink-primary)]">{activeDay}</span>
                </div>
              ) : (
                <span className="font-medium text-[var(--ink-primary)]">复盘</span>
              )}
            </div>

            <div className="flex items-center gap-1.5 sm:gap-2 shrink-0">
              {taskCapsuleEl}
              <button
                type="button"
                onClick={() => {
                  setAskInitialQuery('');
                  setAskOpen(true);
                }}
                aria-label="搜索原话"
                title="搜索原话 (⌘K)"
                className="lg:hidden btn-icon !w-7 !h-7"
              >
                <Search className="w-3.5 h-3.5" strokeWidth={1.75} />
              </button>
              <button
                type="button"
                onClick={() => setDark((d) => !d)}
                aria-label="切换明暗外观"
                title="切换明暗外观"
                className="lg:hidden btn-icon !w-7 !h-7"
              >
                {dark ? <Sun className="w-3.5 h-3.5" strokeWidth={1.75} /> : <Moon className="w-3.5 h-3.5" strokeWidth={1.75} />}
              </button>
              {!demoMode && sessions.length === 0 && (
                <button
                  type="button"
                  onClick={() => handleToggleDemoMode(true)}
                  className="btn-secondary !h-7 !px-2.5 !text-[12px]"
                >
                  <Sparkles className="w-3.5 h-3.5 shrink-0" />
                  <span className="hidden sm:inline">交互演示</span>
                </button>
              )}
              <button
                type="button"
                onClick={() => {
                  setImportDefaultTrack(appModule === 'study' ? 'both' : 'general');
                  setImportDefaultSubject('');
                  setImportDefaultTemplate('');
                  setImportOpen(true);
                }}
                className="btn-primary !h-7 !px-3"
              >
                <Plus className="w-3.5 h-3.5" strokeWidth={2} />
                <span>{appModule === 'study' ? '导入课程录音' : '导入录音'}</span>
              </button>
            </div>
          </header>
        )}

        {/* Scrollable Workspace Content (Instant Cross-View Transition without Exit Deadlock) */}
        <motion.div
          key={workspaceViewKey}
          initial={prefersReducedMotion ? false : { opacity: 0.92, y: 3 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.12, ease: [0.22, 1, 0.36, 1] }}
          className="relative z-10 flex-1 min-h-0 flex flex-col overflow-hidden"
        >
        {viewingChangelog ? (
          <div className="flex-1 overflow-y-auto thin-scroll">
            <ChangelogView demoMode={demoMode} />
          </div>
        ) : viewingNowHub ? (
          <div className="flex-1 overflow-y-auto thin-scroll">
            <TodayHubView
              hub={todayHub}
              daySessions={sessions.filter((s) => s.record_date === (todayHub?.selected_date || ''))}
              totalSessionCount={sessions.length}
              demoMode={demoMode}
              onEnterDemoMode={() => handleToggleDemoMode(true)}
              onOpenQuickImport={() => setImportOpen(true)}
              widgetsLayout={modsState?.today_widgets}
              vocabItems={vocabItems}
              onSelectDate={async (dStr) => {
                if (demoMode && todayHub) {
                  const hit = todayHub.horizon_days.find((d) => d.record_date === dStr);
                  if (hit) {
                    const wkDates = todayHub.horizon_days
                      .filter((d) => d.iso_week_key === hit.iso_week_key && d.workout_done)
                      .map((d) => d.record_date);
                    setTodayHub({
                      ...todayHub,
                      selected_date: dStr,
                      selected_day: hit,
                      workout_summary: {
                        ...todayHub.workout_summary,
                        week_key: hit.iso_week_key,
                        selected_date: dStr,
                        selected_day_done: Boolean(hit.workout_done),
                        done_dates: wkDates,
                        done_count: wkDates.length,
                      },
                    });
                    return;
                  }
                }
                const res = await apiFetch<{ today_hub: TodayHubPayload }>(
                  `/api/personal/today?date=${encodeURIComponent(dStr)}${demoMode ? '&demo=1' : ''}`
                );
                setTodayHub(res.today_hub);
              }}
              onSaveFocus={async (payload) => {
                if (demoMode) {
                  setTodayHub((prev) =>
                    prev
                      ? {
                          ...prev,
                          focus_card: {
                            ...prev.focus_card,
                            focus: {
                              doing: payload.doing,
                              next_step: payload.next_step,
                              deadlines: payload.deadlines,
                              blocked: payload.blocked,
                              updated_at: prev.today_iso,
                            },
                          },
                        }
                      : prev
                  );
                  pushToast('已更新当前阶段焦点（演示预览，不写盘）');
                  return;
                }
                const res = await apiFetch<{ ok: boolean; undo_token?: string; today_hub: TodayHubPayload }>(
                  '/api/personal/focus',
                  {
                    method: 'PATCH',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(payload),
                  }
                );
                setTodayHub(res.today_hub);
                pushUndoToken('已增量更新当前阶段焦点', res.undo_token);
              }}
              onAppendDecision={async (payload) => {
                if (demoMode) {
                  setTodayHub((prev) =>
                    prev
                      ? {
                          ...prev,
                          active_decisions: [
                            {
                              no: String(prev.active_decisions.length + 1),
                              decision: payload.summary ? `${payload.title}：${payload.summary}` : payload.title,
                              date: prev.today_iso,
                              overturn_if: payload.overturn_if || '待补充',
                            },
                            ...prev.active_decisions,
                          ],
                        }
                      : prev
                  );
                  pushToast(`已追加决定「${payload.title}」（演示预览）`);
                  return;
                }
                const res = await apiFetch<{ ok: boolean; undo_token?: string; today_hub: TodayHubPayload }>(
                  '/api/personal/decisions',
                  {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(payload),
                  }
                );
                setTodayHub(res.today_hub);
                pushUndoToken(`已向决定档案追加「${payload.title}」`, res.undo_token);
              }}
              onStepWorkoutCount={async (weekKey, recordDate, delta) => {
                if (demoMode) {
                  const markDone = delta > 0;
                  setTodayHub((prev) => {
                    if (!prev) return prev;
                    const nextHorizon = prev.horizon_days.map((d) =>
                      d.record_date === recordDate ? { ...d, workout_done: markDone } : d
                    );
                    const nextSelDay =
                      prev.selected_day.record_date === recordDate
                        ? { ...prev.selected_day, workout_done: markDone }
                        : prev.selected_day;
                    const effWk = nextSelDay.iso_week_key || weekKey;
                    const wkDates = nextHorizon
                      .filter((d) => d.iso_week_key === effWk && d.workout_done)
                      .map((d) => d.record_date);
                    return {
                      ...prev,
                      selected_day: nextSelDay,
                      horizon_days: nextHorizon,
                      workout_summary: {
                        ...prev.workout_summary,
                        week_key: effWk,
                        selected_date: prev.selected_date,
                        selected_day_done:
                          prev.selected_date === recordDate ? markDone : prev.workout_summary.selected_day_done,
                        done_dates: wkDates,
                        done_count: wkDates.length,
                      },
                    };
                  });
                  pushToast(
                    markDone
                      ? `已标记 ${recordDate.slice(5)} 已健身（演示预览）`
                      : `已取消 ${recordDate.slice(5)} 健身打卡（演示预览）`
                  );
                  return;
                }
                const res = await apiFetch<{ today_hub: TodayHubPayload }>('/api/personal/workout-step', {
                  method: 'POST',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify({ week_key: weekKey, record_date: recordDate, delta }),
                });
                setTodayHub(res.today_hub);
                pushToast(
                  delta > 0
                    ? `已记录 ${recordDate.slice(5)} 健身打卡`
                    : `已撤回 ${recordDate.slice(5)} 健身打卡`
                );
              }}
              onAddTodo={(title) => handleAddTodoItem(title)}
              onEditTodo={(item, nextTitle, nextNote) => handleEditTodoItem(item, nextTitle, nextNote)}
              onToggleTodoDone={(item) =>
                handlePatchTodoStatus(item, item.status === 'done' ? 'pending' : 'done')
              }
              onDeleteTodo={handleDeleteTodoItem}
              onArchiveDoneTodos={handleArchiveDoneTodos}
              onOpenClassImport={(cls: ScheduledClassItem) => {
                setImportDefaultTrack('both');
                setImportDefaultSubject(cls.subject_name);
                setImportDefaultTemplate(cls.recommended_template);
                setImportOpen(true);
              }}
              onOpenSubjectHub={(subj) => {
                setAppModule('study');
                setActiveStudySubject(subj);
                setViewingNowHub(false);
                setViewingChangelog(false);
                setViewingVocabBook(false);
                setViewingStudyHub(true);
              }}
              onOpenVocabBook={() => {
                setAppModule('study');
                setViewingNowHub(false);
                setViewingChangelog(false);
                setViewingStudyHub(false);
                setViewingVocabBook(true);
              }}
              onOpenModStudio={() => {
                setAppModule('fde');
                setFdeSubTab('mods');
                setViewingNowHub(false);
                setViewingChangelog(false);
                setViewingStudyHub(false);
                setViewingVocabBook(false);
                setActiveDay(null);
              }}
              onOpenTodosHub={() => {
                setAppModule('todos');
                setViewingNowHub(false);
                setViewingChangelog(false);
                setViewingStudyHub(false);
                setViewingVocabBook(false);
                setActiveDay(null);
              }}
              onOpenSession={handleOpenSessionWithJump}
              onTriageVoiceCard={handleTriageVoiceCard}
              onBatchDismissNotices={handleBatchDismissNotices}
            />
          </div>
        ) : appModule === 'todos' ? (
          <div className="flex-1 overflow-y-auto thin-scroll">
            <TodosHubView
              hub={todayHub}
              demoMode={demoMode}
              onAddTodo={handleAddTodoItem}
              onEditTodo={handleEditTodoItem}
              onToggleTodoState={handlePatchTodoStatus}
              onDeleteTodo={handleDeleteTodoItem}
              onArchiveDoneTodos={handleArchiveDoneTodos}
              onOpenSession={handleOpenSessionWithJump}
              onTriageVoiceCard={handleTriageVoiceCard}
              onBatchDismissNotices={handleBatchDismissNotices}
            />
          </div>
        ) : appModule === 'fde' ? (
          <div className="flex-1 overflow-y-auto thin-scroll">
            {/* Compact Top Sub-Tab Strip for People, Custom Benches & Extension Studio */}
            <div className="mx-auto max-w-[1080px] px-5 sm:px-10 pt-4">
              <div className="flex flex-wrap items-center gap-x-5 border-b border-[var(--line)]">
                <button
                  type="button"
                  onClick={() => setFdeSubTab('people')}
                  className={`relative h-9 inline-flex items-center gap-1.5 text-[13px] transition-colors cursor-pointer ${
                    fdeSubTab === 'people'
                      ? 'text-[var(--ink-primary)] font-medium'
                      : 'text-[var(--ink-tertiary)] hover:text-[var(--ink-primary)]'
                  }`}
                >
                  {fdeSubTab === 'people' && (
                    <motion.span
                      layoutId="fde-subtab-pill"
                      transition={{ type: 'spring', stiffness: 460, damping: 36 }}
                      className="absolute -bottom-px inset-x-0 h-[2px] rounded-full bg-[var(--ink-primary)]"
                    />
                  )}
                  <span className="relative z-10">人物</span>
                </button>
                {(modsState?.mods || [])
                  .filter((m) => m.kind === 'bench' && m.enabled)
                  .map((m) => {
                    const key = `bench:${m.id}`;
                    const active = fdeSubTab === key;
                    return (
                      <button
                        key={m.id}
                        type="button"
                        onClick={() => setFdeSubTab(key)}
                        className={`relative h-9 inline-flex items-center gap-1.5 text-[13px] transition-colors cursor-pointer ${
                          active
                            ? 'text-[var(--ink-primary)] font-medium'
                            : 'text-[var(--ink-tertiary)] hover:text-[var(--ink-primary)]'
                        }`}
                      >
                        {active && (
                          <motion.span
                            layoutId="fde-subtab-pill"
                            transition={{ type: 'spring', stiffness: 460, damping: 36 }}
                            className="absolute -bottom-px inset-x-0 h-[2px] rounded-full bg-[var(--ink-primary)]"
                          />
                        )}
                        <span className="relative z-10">{m.bench_config?.tab_label || m.name}</span>
                      </button>
                    );
                  })}
                <button
                  type="button"
                  onClick={() => setFdeSubTab('mods')}
                  className={`relative h-9 inline-flex items-center gap-1.5 text-[13px] transition-colors cursor-pointer ${
                    fdeSubTab === 'mods'
                      ? 'text-[var(--ink-primary)] font-medium'
                      : 'text-[var(--ink-tertiary)] hover:text-[var(--ink-primary)]'
                  }`}
                >
                  {fdeSubTab === 'mods' && (
                    <motion.span
                      layoutId="fde-subtab-pill"
                      transition={{ type: 'spring', stiffness: 460, damping: 36 }}
                      className="absolute -bottom-px inset-x-0 h-[2px] rounded-full bg-[var(--ink-primary)]"
                    />
                  )}
                  <span className="relative z-10">外观与拓展</span>
                </button>
              </div>
            </div>

            {fdeSubTab === 'people' ? (
              <PeopleCrmView
                demoMode={demoMode}
                onOpenVoiceprintModal={() => setSpeakersOpen(true)}
                onSpeakersUpdated={setSpeakers}
                onUndoableAction={pushUndoToken}
                onOpenSession={async (sid, seekMs, wallHint) => {
                  setAppModule('general');
                  await loadSession(sid);
                  const cached = sessionCacheRef.current.get(sid);
                  const wallHit = wallHint ? cached?.segments.find((g) => g.wall_start === wallHint) : undefined;
                  const parsedMs = seekMs ?? parseRelTimeToMs(wallHint);
                  if (wallHit) {
                    setJumpTarget({ segId: wallHit.id, startMs: wallHit.start_ms, nonce: Date.now() });
                  } else if (parsedMs != null && cached?.segments.length) {
                    const segHit = cached.segments.find((g) => g.end_ms >= parsedMs) || cached.segments[0];
                    setJumpTarget({ segId: segHit.id, startMs: parsedMs, nonce: Date.now() });
                  }
                }}
                onOpenSearchWithQuery={(q) => {
                  setAskInitialQuery(q);
                  setAskOpen(true);
                }}
                onToast={pushToast}
              />
            ) : fdeSubTab === 'mods' ? (
              <ModAndThemeHubView
                modsState={modsState}
                dark={dark}
                demoMode={demoMode}
                onToggleDark={() => setDark((d) => !d)}
                onToggleDemoMode={handleToggleDemoMode}
                onToggleMod={async (modId, enabled) => {
                  if (demoMode) {
                    setModsState((prev) => {
                      if (!prev) return prev;
                      const hit = prev.mods.find((m) => m.id === modId);
                      const nextMods = prev.mods.map((m) =>
                        m.id === modId
                          ? { ...m, enabled }
                          : hit?.kind === 'theme' && enabled && m.kind === 'theme'
                          ? { ...m, enabled: false }
                          : m
                      );
                      const nextWidgets = hit?.widget_id
                        ? prev.today_widgets.map((w) => (w.id === hit.widget_id ? { ...w, enabled } : w))
                        : prev.today_widgets;
                      const nextTheme =
                        hit?.kind === 'theme'
                          ? enabled && hit.theme_preset
                            ? { ...prev.theme, ...hit.theme_preset }
                            : { accent: '#0071E3', surface: 'frosted', radius: 'rounded' }
                          : prev.theme;
                      return { ...prev, mods: nextMods, today_widgets: nextWidgets, theme: nextTheme };
                    });
                    pushToast(enabled ? '已启用该拓展组件（演示预览）' : '已停用该拓展组件（演示预览）');
                    return;
                  }
                  const res = await apiFetch<ModsStatePayload & { prompt_templates?: PromptTemplate[] }>(
                    '/api/mods/toggle',
                    {
                      method: 'POST',
                      headers: { 'Content-Type': 'application/json' },
                      body: JSON.stringify({ mod_id: modId, enabled }),
                    }
                  );
                  setModsState(res);
                  if (res.prompt_templates) setTemplates(res.prompt_templates);
                  pushToast(enabled ? '已启用该拓展组件' : '已停用该拓展组件');
                }}
                onUpdatePreferences={async (payload) => {
                  if (demoMode) {
                    setModsState((prev) => {
                      if (!prev) return prev;
                      const nextWidgets = payload.today_widgets || prev.today_widgets;
                      const nextTheme = payload.theme ? { ...prev.theme, ...payload.theme } : prev.theme;
                      const nextMods = prev.mods.map((m) => {
                        if (m.widget_id && payload.today_widgets) {
                          const wHit = nextWidgets.find((w) => w.id === m.widget_id);
                          if (wHit) return { ...m, enabled: wHit.enabled };
                        }
                        if (m.kind === 'theme' && m.theme_preset && payload.theme) {
                          const match = Object.entries(m.theme_preset).every(
                            ([k, v]) => String((nextTheme as any)[k] || '').toLowerCase() === String(v).toLowerCase()
                          );
                          return { ...m, enabled: match };
                        }
                        return m;
                      });
                      return { ...prev, mods: nextMods, today_widgets: nextWidgets, theme: nextTheme };
                    });
                    return;
                  }
                  const res = await apiFetch<ModsStatePayload>('/api/mods/preferences', {
                    method: 'PATCH',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(payload),
                  });
                  setModsState(res);
                }}
                onOpenBenchMod={(modId) => setFdeSubTab(`bench:${modId}`)}
                onToast={pushToast}
              />
            ) : (
              <FdeBenchView
                modId={fdeSubTab.startsWith('bench:') ? fdeSubTab.slice(6) : ''}
                demoMode={demoMode}
                onOpenSession={async (sid, seekMs, wallHint) => {
                  setAppModule('general');
                  await loadSession(sid);
                  const cached = sessionCacheRef.current.get(sid);
                  const wallHit = wallHint ? cached?.segments.find((g) => g.wall_start === wallHint) : undefined;
                  const parsedMs = seekMs ?? parseRelTimeToMs(wallHint);
                  if (wallHit) {
                    setJumpTarget({ segId: wallHit.id, startMs: wallHit.start_ms, nonce: Date.now() });
                  } else if (parsedMs != null && cached?.segments.length) {
                    const segHit = cached.segments.find((g) => g.end_ms >= parsedMs) || cached.segments[0];
                    setJumpTarget({ segId: segHit.id, startMs: parsedMs, nonce: Date.now() });
                  }
                }}
                onToast={pushToast}
                onUndoableAction={pushUndoToken}
              />
            )}
          </div>
        ) : viewingVocabBook ? (
          <div className="flex-1 overflow-y-auto thin-scroll">
            <VocabBookView
              items={vocabItems}
              knownSubjects={knownSubjects}
              onBack={() => {
                setAppModule('study');
                setViewingVocabBook(false);
                setViewingStudyHub(true);
              }}
              onAddManual={async (payload) => {
                if (demoMode) {
                  setVocabItems((prev) => [
                    {
                      id: Date.now(),
                      term: payload.term,
                      phonetic: payload.phonetic || '',
                      lang_note: payload.lang_note || '',
                      meaning: payload.meaning || '',
                      collocation: payload.collocation || '',
                      context_sentence: '',
                      subject_name: payload.subject_name || '大学英语精听',
                      session_id: '',
                      record_date: new Date().toISOString().slice(0, 10),
                      time_label: '',
                      start_ms: 0,
                      mastery: 0,
                      created_at: new Date().toISOString(),
                      updated_at: new Date().toISOString(),
                    },
                    ...prev,
                  ]);
                  pushToast(`已添加词条：${payload.term}（演示预览）`);
                  return;
                }
                const res = await apiFetch<{ item: VocabBookItem; vocab_items: VocabBookItem[] }>('/api/vocab', {
                  method: 'POST',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify(payload),
                });
                setVocabItems(res.vocab_items);
                pushToast(`已添加词条：${payload.term}`);
              }}
              onUpdateMastery={async (id, nextMastery) => {
                if (demoMode) {
                  setVocabItems((prev) =>
                    prev.map((v) => (v.id === id ? { ...v, mastery: nextMastery } : v))
                  );
                  return;
                }
                const res = await apiFetch<{ vocab_items: VocabBookItem[] }>(`/api/vocab/${id}`, {
                  method: 'PATCH',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify({ mastery: nextMastery }),
                });
                setVocabItems(res.vocab_items);
              }}
              onDeleteVocab={async (item) => {
                if (demoMode) {
                  setVocabItems((prev) => prev.filter((v) => v.id !== item.id));
                  pushToast(`已从单词本移除「${item.term}」（演示预览）`);
                  return;
                }
                const res = await apiFetch<{ vocab_items: VocabBookItem[]; undo_token?: string }>(
                  `/api/vocab/${item.id}`,
                  { method: 'DELETE' }
                );
                setVocabItems(res.vocab_items);
                pushUndoToken(`已从单词本移除「${item.term}」`, res.undo_token);
              }}
              onJumpSource={async (sid, startMs) => {
                const sessMeta = sessions.find((s) => s.id === sid);
                setAppModule('study');
                if (sessMeta?.subject_name) {
                  setActiveStudySubject(sessMeta.subject_name);
                }
                setViewingVocabBook(false);
                setViewingStudyHub(false);
                await loadSession(sid);
                const cached = sessionCacheRef.current.get(sid);
                const hit = cached?.segments.find((g) => g.end_ms >= startMs) || cached?.segments[0];
                if (hit) {
                  setJumpTarget({ segId: hit.id, startMs, nonce: Date.now() });
                }
              }}
              onExportVocabMd={async () => {
                const res = await apiFetch<{ path: string; markdown: string }>('/api/study/export-markdown', {
                  method: 'POST',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify({ subject_name: '__vocab__' }),
                });
                setExportState({ open: true, path: res.path, md: res.markdown });
              }}
            />
          </div>
        ) : viewingStudyHub ? (
          <div className="flex-1 overflow-y-auto thin-scroll">
            <StudyHubView
              hub={filteredStudyHub}
              fullHub={studyHub}
              activeSubject={activeStudySubject}
              vocabTermSet={vocabTermSet}
              vocabCount={vocabItems.length}
              demoMode={demoMode}
              onSelectSubject={(subj) => setActiveStudySubject(subj)}
              onOpenVocabBook={() => {
                setViewingStudyHub(false);
                setViewingVocabBook(true);
              }}
              onAddVocabFromHub={(it) =>
                handleAddVocabItem(it, it.subject_name, it.session_id, it.record_date)
              }
              onOpenLecture={async (sid, subj, seekMs) => {
                setAppModule('study');
                if (subj) setActiveStudySubject(subj);
                setViewingStudyHub(false);
                setViewingVocabBook(false);
                await loadSession(sid);
                if (seekMs != null) {
                  const cached = sessionCacheRef.current.get(sid);
                  const hit =
                    cached?.segments.find((g) => g.end_ms >= seekMs) || cached?.segments[0];
                  if (hit) {
                    setJumpTarget({ segId: hit.id, startMs: seekMs, nonce: Date.now() });
                  }
                }
              }}
              onExportSubjectMd={async (subj) => {
                const res = await apiFetch<{ path: string; markdown: string }>('/api/study/export-markdown', {
                  method: 'POST',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify({ subject_name: subj }),
                });
                setExportState({ open: true, path: res.path, md: res.markdown });
              }}
              onExportSubjectPdf={async (subj) => {
                try {
                  pushToast(`正在排版《${subj}》全套讲义无缝长 PDF，请稍候…`);
                  const resp = await fetch(`/api/study/export-pdf?subject=${encodeURIComponent(subj)}`);
                  if (!resp.ok) {
                    const errJson = await resp.json().catch(() => ({}));
                    throw new Error(errJson.detail || `HTTP ${resp.status}`);
                  }
                  const blob = await resp.blob();
                  const url = URL.createObjectURL(blob);
                  const a = document.createElement('a');
                  a.href = url;
                  a.download = `${subj}_全套讲义长PDF.pdf`;
                  document.body.appendChild(a);
                  a.click();
                  a.remove();
                  URL.revokeObjectURL(url);
                  pushToast(`已导出《${subj}》全套讲义长 PDF`);
                } catch (err: any) {
                  pushToast(`导出长 PDF 失败：${err.message || err}`);
                }
              }}
              onExportLessonPlanMd={async (planId) => {
                const res = await apiFetch<{ path: string; markdown: string }>(
                  '/api/study/lesson-plans/export-markdown',
                  {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ plan_id: planId }),
                  }
                );
                setExportState({ open: true, path: res.path, md: res.markdown });
              }}
              onExportLessonPlanPdf={async (planId, includeAnswers = true) => {
                try {
                  pushToast('正在生成矢量长 PDF 教案…');
                  const resp = await fetch(
                    `/api/study/lesson-plans/${encodeURIComponent(planId)}/export-pdf?include_answers=${includeAnswers ? 1 : 0}`
                  );
                  if (!resp.ok) {
                    const errJson = await resp.json().catch(() => ({}));
                    throw new Error(errJson.detail || `HTTP ${resp.status}`);
                  }
                  const blob = await resp.blob();
                  const url = URL.createObjectURL(blob);
                  const a = document.createElement('a');
                  a.href = url;
                  a.download = `${planId}_${includeAnswers ? '精讲版' : '空白题卷'}.pdf`;
                  document.body.appendChild(a);
                  a.click();
                  a.remove();
                  URL.revokeObjectURL(url);
                  pushToast(includeAnswers ? '已导出教案长 PDF' : '已导出空白自测题卷长 PDF');
                } catch (err: any) {
                  pushToast(`导出教案长 PDF 失败：${err.message || err}`);
                }
              }}
              onSaveSubjectResources={async (subjName, folderPaths, notes) => {
                const res = await apiFetch<{ study_hub: StudyHubOverview }>('/api/study/resources', {
                  method: 'POST',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify({
                    subject_name: subjName,
                    folder_paths: folderPaths,
                    notes,
                  }),
                });
                setStudyHub(res.study_hub);
                pushToast(`已更新《${subjName}》外部资料索引`);
              }}
              onRescanSubjectResources={async (subjName) => {
                try {
                  const res = await apiFetch<{
                    study_hub: StudyHubOverview;
                    stats: { doc_count: number; board_count: number; added_count: number; removed_count: number };
                  }>('/api/study/resources/rescan', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ subject_name: subjName }),
                  });
                  setStudyHub(res.study_hub);
                  const delta =
                    res.stats.added_count > 0
                      ? `（新识别 +${res.stats.added_count} 份）`
                      : res.stats.removed_count > 0
                      ? `（移除 ${res.stats.removed_count} 份）`
                      : '（已是最新）';
                  pushToast(
                    `已刷新《${subjName}》资料库：${res.stats.doc_count} 份课件讲义 + ${res.stats.board_count} 张板书${delta}`
                  );
                } catch (err: any) {
                  pushToast(`刷新资料目录失败：${err.message || err}`);
                }
              }}
              onOpenImportStudy={(presetSubj, presetTpl) => {
                setImportDefaultTrack('both');
                setImportDefaultSubject(presetSubj ?? activeStudySubject);
                setImportDefaultTemplate(presetTpl ?? '');
                setImportOpen(true);
              }}
              onOpenDayCourseBoard={handleOpenDayWithStudy}
              onEnterDemoMode={() => handleToggleDemoMode(true)}
              onToast={pushToast}
            />
          </div>
        ) : activeDay ? (
          <div className="flex-1 overflow-y-auto thin-scroll">
            {dailyData && dailyData.report.record_date === activeDay ? (
              <DailyHubView
                report={dailyData.report}
                daySessions={dailyData.sessions}
                synthesizing={synthesizingDay}
                includeStudy={includeStudyInDailyHub}
                availableStudyCount={
                  daysWithStudy.find((d) => d.record_date === activeDay)?.study_count || 0
                }
                onToggleIncludeStudy={handleToggleIncludeStudyInDailyHub}
                onResynthesize={async () => {
                  if (demoMode) {
                    pushToast('演示模式下单日看板已使用示例汇总');
                    return;
                  }
                  setSynthesizingDay(true);
                  try {
                    const res = await apiFetch<{
                      report: DailyReport;
                      sessions: SessionSummary[];
                      days: DaySummaryItem[];
                      days_with_study?: DaySummaryItem[];
                    }>(
                      `/api/days/${encodeURIComponent(activeDay)}/synthesize?include_study=${
                        includeStudyInDailyHub ? 1 : 0
                      }`,
                      { method: 'POST' }
                    );
                    const ck = `${activeDay}::${includeStudyInDailyHub ? '1' : '0'}`;
                    dayCacheRef.current.set(ck, { report: res.report, sessions: res.sessions });
                    setDailyData({ report: res.report, sessions: res.sessions });
                    setDays(res.days);
                    if (res.days_with_study) setDaysWithStudy(res.days_with_study);
                    pushToast('已重新汇总全天看板');
                  } catch (err: any) {
                    pushToast(`汇总异常：${err.message}`);
                  } finally {
                    setSynthesizingDay(false);
                  }
                }}
                onOpenSession={async (sid, seekMs) => {
                  const hit = sessions.find((s) => s.id === sid);
                  setAppModule(hit?.analysis_track === 'study' ? 'study' : 'general');
                  await loadSession(sid);
                  if (seekMs != null) {
                    const cached = sessionCacheRef.current.get(sid);
                    const segHit = cached?.segments.find((g) => g.end_ms >= seekMs) || cached?.segments[0];
                    if (segHit) {
                      setJumpTarget({ segId: segHit.id, startMs: seekMs, nonce: Date.now() });
                    }
                  }
                }}
                onPlayQuote={async (sid, segId) => {
                  let targetSess = sessionCacheRef.current.get(sid) || (activeSession?.id === sid ? activeSession : null);
                  if (!targetSess) {
                    const res = await apiFetch<{ session: SessionDetail }>(`/api/sessions/${encodeURIComponent(sid)}`);
                    sessionCacheRef.current.set(sid, res.session);
                    targetSess = res.session;
                  }
                  const seg = targetSess.segments.find((g) => g.id === segId);
                  if (!seg) return;
                  if (!audioRef.current) audioRef.current = new Audio();
                  const a = audioRef.current;
                  const clipName = seg.clip_rel_path?.split('/').pop();
                  a.src = clipName
                    ? `/api/clips/${encodeURIComponent(sid)}/${encodeURIComponent(clipName)}`
                    : `/api/segments/${seg.id}/audio`;
                  a.playbackRate = SPEEDS[speedIdx];
                  setActiveSession(targetSess);
                  setPlayingSegId(seg.id);
                  setIsPlaying(true);
                  notifyExclusiveAudioPlay('app-dayhub');
                  a.play().catch(() => {});
                }}
                onToast={pushToast}
              />
            ) : (
              <div className="mx-auto max-w-[1280px] px-8 pt-10 space-y-4 animate-pulse">
                <div className="h-36 rounded-3xl apple-glass" />
                <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
                  <div className="lg:col-span-7 h-28 rounded-3xl apple-glass" />
                  <div className="lg:col-span-5 h-28 rounded-3xl apple-glass" />
                </div>
                <div className="h-56 rounded-3xl apple-glass" />
              </div>
            )}
          </div>
        ) : !activeSession ? (
          <div className="flex-1 flex flex-col items-center justify-center p-8 text-center">
            <div className="mb-4">
              <DayTraceLogo size={48} tile />
            </div>
            <h1 className="text-lg font-semibold text-[var(--ink-primary)]">导入今日录音，开启全天音轨复盘</h1>
            <p className="mt-2 max-w-md text-xs text-[var(--ink-secondary)] leading-relaxed">
              支持随身领夹麦、手机/平板录音或网页麦克风直录，在本地完成静音裁剪、192 维长期声纹分轨、拼音热词纠错与结构化复盘。
            </p>
            <div className="mt-5 flex flex-wrap items-center justify-center gap-2.5">
              <button
                type="button"
                onClick={() => setImportOpen(true)}
                className="btn-primary !h-9 !px-5 !rounded-full"
              >
                <Plus className="w-3.5 h-3.5" />
                <span>导入第一段音频</span>
              </button>
              {!demoMode && (
                <button
                  type="button"
                  onClick={() => handleToggleDemoMode(true)}
                  className="btn-secondary !h-9 !px-4 !rounded-full"
                >
                  <Sparkles className="w-3.5 h-3.5" />
                  <span>体验交互演示</span>
                </button>
              )}
            </div>
          </div>
        ) : (
          <SessionWorkspaceView
            session={activeSession}
            speakers={speakers}
            templates={templates}
            waveform={waveform}
            headerExtra={taskCapsuleEl}
            sidebarOpen={sidebarOpen}
            reanalyzing={reanalyzing}
            rescoringAsr={rescoringAsr}
            studyGenerating={studyGenerating}
            preferredDigestMode={appModule === 'study' ? 'study' : 'general'}
            knownSubjects={knownSubjects}
            vocabTermSet={vocabTermSet}
            sceneValue={sceneValue}
            selectedIds={selectedIds}
            soloSpeaker={soloSpeaker}
            speakerFilter={speakerFilter}
            jumpTarget={jumpTarget}
            onSceneChange={setSceneValue}
            onGenerateStudy={(subjOverride, tplOverride) =>
              runStudyBackfill(activeSession.id, subjOverride || '', tplOverride || '')
            }
            onSwitchVersion={(verNo) => handleSwitchStudyVersion(activeSession.id, verNo)}
            onAddVocabItem={handleAddVocabItem}
            onBatchAddVocab={handleBatchAddVocab}
            onUploadBoardMedia={async (files) => {
              const fd = new FormData();
              files.forEach((f) => fd.append('files', f));
              fd.append('last_modified_list', JSON.stringify(files.map((f) => f.lastModified || 0)));
              const res = await apiFetch<{ created: any[]; session: SessionDetail }>(
                `/api/sessions/${encodeURIComponent(activeSession.id)}/media`,
                { method: 'POST', body: fd }
              );
              setActiveSession(res.session);
              pushToast(`已按时间轴挂载 ${res.created.length} 张板书/课件配图`);
            }}
            onDeleteBoardMedia={async (mediaId) => {
              const res = await apiFetch<{ session: SessionDetail; undo_token?: string }>(`/api/media/${mediaId}`, {
                method: 'DELETE',
              });
              setActiveSession(res.session);
              pushUndoToken('已移除课堂板书配图', res.undo_token);
            }}
            onEnrollLecturer={async (lecturerName) => {
              if (demoMode || activeSession.id.startsWith('demo_sess_')) {
                pushToast(`已建档/强化讲师声纹：${lecturerName}（演示预览）`);
                return;
              }
              const res = await apiFetch<{
                result: {
                  speaker_name: string;
                  enrolled_positive_samples: number;
                  enrolled_negative_samples: number;
                  propagated_sessions: number;
                };
                speakers: Speaker[];
                session: SessionDetail;
                sessions: SessionSummary[];
              }>(`/api/sessions/${encodeURIComponent(activeSession.id)}/enroll-lecturer`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                  lecturer_name: lecturerName,
                  subject_name: activeSession.subject_name || '',
                }),
              });
              setSpeakers(res.speakers);
              setActiveSession(res.session);
              setSessions(res.sessions);
              pushToast(
                `已建档/强化讲师声纹：${res.result.speaker_name}（提取 ${res.result.enrolled_positive_samples} 组纯净声纹 + ${res.result.enrolled_negative_samples || 0} 组抗串音负样本，同步 ${res.result.propagated_sessions} 讲）`
              );
            }}
            onUpdateSubject={async (newSubj) => {
              if (demoMode || activeSession.id.startsWith('demo_sess_')) {
                setActiveSession((prev) => (prev ? { ...prev, subject_name: newSubj } : prev));
                pushToast(`已归入科目《${newSubj}》（演示预览）`);
                return;
              }
              try {
                const res = await apiFetch<{
                  session: SessionDetail;
                  sessions: SessionSummary[];
                  study_hub: StudyHubOverview;
                }>(`/api/sessions/${encodeURIComponent(activeSession.id)}/subject`, {
                  method: 'PATCH',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify({ subject_name: newSubj }),
                });
                setActiveSession(res.session);
                setSessions(res.sessions);
                setStudyHub(res.study_hub);
                pushToast(`已归入科目《${newSubj}》`);
              } catch (err: any) {
                pushToast(`更新科目失败：${err.message}`);
              }
            }}
            onExportStudyMd={async () => {
              const res = await apiFetch<{ path: string; markdown: string }>('/api/study/export-markdown', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ session_id: activeSession.id }),
              });
              setExportState({ open: true, path: res.path, md: res.markdown });
            }}
            onExportStudyPdf={async () => {
              try {
                pushToast('正在生成本讲矢量无缝长 PDF…');
                const resp = await fetch(`/api/sessions/${encodeURIComponent(activeSession.id)}/export-study-pdf`);
                if (!resp.ok) {
                  const errJson = await resp.json().catch(() => ({}));
                  throw new Error(errJson.detail || `HTTP ${resp.status}`);
                }
                const blob = await resp.blob();
                const url = URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = `${activeSession.record_date}_${activeSession.subject_name || '课程讲义'}_${activeSession.title.slice(0, 24)}.pdf`;
                document.body.appendChild(a);
                a.click();
                a.remove();
                URL.revokeObjectURL(url);
                pushToast('已导出本讲无缝长 PDF（保存副本于 data/exports）');
              } catch (err: any) {
                pushToast(`导出长 PDF 失败：${err.message || err}`);
              }
            }}
            onMergeSiblingSession={async (secondaryId) => {
              const res = await apiFetch<{
                session: SessionDetail;
                sessions: SessionSummary[];
                days: DaySummaryItem[];
                study_hub: StudyHubOverview;
              }>(`/api/sessions/${encodeURIComponent(activeSession.id)}/merge-secondary`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ secondary_session_id: secondaryId }),
              });
              sessionCacheRef.current.set(activeSession.id, res.session);
              sessionCacheRef.current.delete(secondaryId);
              setActiveSession(res.session);
              setSessions(res.sessions);
              setDays(res.days);
              setStudyHub(res.study_hub);
              const th = await apiFetch<any>(
                `/api/personal/today?date=${encodeURIComponent(todayHub?.selected_date || '')}`
              );
              setTodayHub(th);
              pushToast('已将副机位录音合并划一并归档备份');
            }}
            onToast={pushToast}
            onBackfillGeneral={async () => {
              setReanalyzing(true);
              try {
                const res = await apiFetch<{
                  session: SessionDetail;
                  sessions: SessionSummary[];
                  days: DaySummaryItem[];
                  study_hub: StudyHubOverview;
                }>(`/api/sessions/${encodeURIComponent(activeSession.id)}/analyze`, {
                  method: 'POST',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify({ scene_override: sceneValue, upgrade_to_both: true }),
                });
                setActiveSession(res.session);
                setSessions(res.sessions);
                setDays(res.days);
                setStudyHub(res.study_hub);
                pushToast('已补生成通用纪要并纳入单日总看板');
              } catch (err: any) {
                pushToast(`提炼异常：${err.message}`);
              } finally {
                setReanalyzing(false);
              }
            }}
            onRescoreAsr={async () => {
              setRescoringAsr(true);
              try {
                const res = await apiFetch<{
                  stats: { rescored_segments: number };
                  session: SessionDetail;
                  sessions: SessionSummary[];
                }>(`/api/sessions/${encodeURIComponent(activeSession.id)}/rescore-asr`, {
                  method: 'POST',
                });
                setActiveSession(res.session);
                setSessions(res.sessions);
                pushToast(`声学精修完成：共修正 ${res.stats.rescored_segments} 句远场同音与专业术语`);
              } catch (err: any) {
                pushToast(`精修失败：${err.message}`);
              } finally {
                setRescoringAsr(false);
              }
            }}
            onReanalyze={async () => {
              setReanalyzing(true);
              try {
                const res = await apiFetch<{ session: SessionDetail }>(
                  `/api/sessions/${encodeURIComponent(activeSession.id)}/analyze`,
                  {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ scene_override: sceneValue }),
                  }
                );
                setActiveSession(res.session);
                refreshBootstrap();
                pushToast('已重新提炼智能纪要与章节');
              } catch (err: any) {
                pushToast(`提炼异常：${err.message}`);
              } finally {
                setReanalyzing(false);
              }
            }}
            onRenameSession={async (newTitle) => {
              if (demoMode || activeSession.id.startsWith('demo_sess_')) {
                setActiveSession((prev) => (prev ? { ...prev, title: newTitle } : prev));
                setSessions((prev) => prev.map((s) => (s.id === activeSession.id ? { ...s, title: newTitle } : s)));
                pushToast('已更新标题（演示预览）');
                return;
              }
              try {
                const res = await apiFetch<{ session: SessionDetail; sessions: SessionSummary[] }>(
                  `/api/sessions/${encodeURIComponent(activeSession.id)}`,
                  {
                    method: 'PATCH',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ title: newTitle }),
                  }
                );
                setActiveSession(res.session);
                setSessions(res.sessions);
                pushToast('已更新标题');
              } catch (err: any) {
                pushToast(`重命名失败：${err.message}`);
              }
            }}
            onToggleSidebar={() => setSidebarOpen((p) => !p)}
            onOpenDayHub={() => {
              if (appModule === 'study' || activeSession.analysis_track === 'study') {
                setAppModule('study');
                if (activeSession.subject_name) {
                  setActiveStudySubject(activeSession.subject_name);
                }
                setViewingStudyHub(true);
              } else {
                loadDayHub(activeSession.record_date);
              }
            }}
            onOpenLexicon={() => setLexiconOpen(true)}
            onOpenExportMd={async () => {
              const res = await apiFetch<{ path: string; markdown: string }>(
                `/api/sessions/${encodeURIComponent(activeSession.id)}/export-markdown`,
                { method: 'POST' }
              );
              setExportState({ open: true, path: res.path, md: res.markdown });
            }}
            onOpenDeleteConfirm={() => setConfirmDeleteOpen(true)}
            onOpenTemplates={() => setTemplatesOpen(true)}
            onOpenNewCard={() => setNewCardModal(true)}
            onToggleSolo={(nm) => {
              const next = soloSpeaker === nm ? null : nm;
              setSoloSpeaker(next);
              if (next) pushToast(`已开启单人独奏：连播只播放「${nm}」的原声`);
            }}
            onToggleSpeakerFilter={(nm) => setSpeakerFilter((p) => (p === nm ? null : nm))}
            onToggleSelect={handleToggleSelect}
            onClearSelection={() => setSelectedIds(new Set())}
            onHoverSeg={(id) => {
              hoveredSegRef.current = id;
            }}
            onOpenReassignSingle={(rect, seg) =>
              setReassignCtx({
                anchorRect: rect,
                segmentIds: [seg.id],
                clusterLabel: null,
                summary: `[${seg.wall_start}] 原「${seg.speaker_name}」调至：`,
                prevSnapshot: [
                  { id: seg.id, speaker_id: seg.speaker_id, speaker_name: seg.speaker_name },
                ],
              })
            }
            onOpenReassignTrack={(rect, nm, cnt) => {
              const segs = activeSession.segments.filter((s) => s.speaker_name === nm);
              setReassignCtx({
                anchorRect: rect,
                segmentIds: null,
                clusterLabel: nm,
                summary: `将「${nm}」整轨 (${cnt} 句) 归入：`,
                prevSnapshot: segs.map((x) => ({
                  id: x.id,
                  speaker_id: x.speaker_id,
                  speaker_name: x.speaker_name,
                })),
              });
            }}
            onOpenBatchReassign={(rect) => {
              const ids = Array.from(selectedIds);
              const segs = activeSession.segments.filter((s) => selectedIds.has(s.id));
              setReassignCtx({
                anchorRect: rect,
                segmentIds: ids,
                clusterLabel: null,
                summary: `将已选 ${ids.length} 句批量归入：`,
                prevSnapshot: segs.map((x) => ({
                  id: x.id,
                  speaker_id: x.speaker_id,
                  speaker_name: x.speaker_name,
                })),
              });
            }}
            onBatchMerge={async () => {
              const ids = Array.from(selectedIds);
              if (ids.length < 2) return;
              const res = await apiFetch<{ session: SessionDetail; undo_token?: string }>('/api/segments/merge', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ segment_ids: ids }),
              });
              setActiveSession(res.session);
              setSelectedIds(new Set());
              pushUndoToken(`已合并 ${ids.length} 句并拼接原声`, res.undo_token);
            }}
            onBatchDelete={async () => {
              const ids = Array.from(selectedIds);
              const res = await apiFetch<{ session: SessionDetail; undo_token?: string }>('/api/segments/batch-delete', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ segment_ids: ids }),
              });
              setActiveSession(res.session);
              setSelectedIds(new Set());
              refreshBootstrap();
              pushUndoToken(`已移除 ${ids.length} 句转写`, res.undo_token);
            }}
            onQuickAcceptSuggest={(seg) =>
              executeReassign(
                { target_speaker_id: seg.suggested_speaker_id, segment_ids: [seg.id] },
                [{ id: seg.id, speaker_id: seg.speaker_id, speaker_name: seg.speaker_name }]
              )
            }
            onQuickAssignSpeaker={(seg, spkId) =>
              executeReassign(
                { target_speaker_id: spkId, segment_ids: [seg.id] },
                [{ id: seg.id, speaker_id: seg.speaker_id, speaker_name: seg.speaker_name }]
              )
            }
            onOpenSplitEditor={setSplitSeg}
            onCopySegment={async (seg) => {
              await navigator.clipboard.writeText(`[${seg.wall_start}] ${seg.speaker_name}: ${seg.text}`);
              pushToast('已复制该句文本');
            }}
            onToggleApproveCard={async (card) => {
              const nextVal = card.approved ? 0 : 1;
              if (!demoMode && !activeSession.id.startsWith('demo_sess_')) {
                try {
                  await apiFetch(`/api/insights/${card.id}`, {
                    method: 'PATCH',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ approved: nextVal }),
                  });
                } catch (err: any) {
                  pushToast(`更新卡片失败：${err.message}`);
                  return;
                }
              }
              setActiveSession((prev) =>
                prev
                  ? {
                      ...prev,
                      insights: prev.insights.map((c) =>
                        c.id === card.id ? { ...c, approved: nextVal } : c
                      ),
                    }
                  : prev
              );
            }}
            onSaveEditCard={async (card, title, body) => {
              if (!demoMode && !activeSession.id.startsWith('demo_sess_')) {
                try {
                  await apiFetch(`/api/insights/${card.id}`, {
                    method: 'PATCH',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ title, body, approved: 1 }),
                  });
                } catch (err: any) {
                  pushToast(`保存卡片失败：${err.message}`);
                  return;
                }
              }
              setActiveSession((prev) =>
                prev
                  ? {
                      ...prev,
                      insights: prev.insights.map((c) =>
                        c.id === card.id ? { ...c, title, body, approved: 1 } : c
                      ),
                    }
                  : prev
              );
              pushToast(demoMode ? '卡片已更新（演示预览）' : '卡片已更新并核准');
            }}
            onDeleteCard={async (cardId) => {
              const deletedCard = activeSession.insights.find((c) => c.id === cardId);
              if (demoMode || activeSession.id.startsWith('demo_sess_')) {
                setActiveSession((prev) =>
                  prev ? { ...prev, insights: prev.insights.filter((c) => c.id !== cardId) } : prev
                );
                pushToast(`已删除卡片「${(deletedCard?.title || '复盘卡').slice(0, 16)}」（演示预览）`);
                return;
              }
              try {
                const res = await apiFetch<{ ok: boolean; undo_token?: string }>(`/api/insights/${cardId}`, {
                  method: 'DELETE',
                });
                setActiveSession((prev) =>
                  prev ? { ...prev, insights: prev.insights.filter((c) => c.id !== cardId) } : prev
                );
                pushUndoToken(
                  `已删除卡片「${(deletedCard?.title || '复盘卡').slice(0, 16)}」`,
                  res.undo_token
                );
              } catch (err: any) {
                pushToast(`删除卡片失败：${err.message}`);
              }
            }}
            onCopyCard={async (card) => {
              await navigator.clipboard.writeText(`${card.title}\n${card.body}`);
              pushToast('已复制卡片内容');
            }}
            onToggleApproveAllCards={async () => {
              const cards = activeSession.insights;
              if (!cards.length) return;
              const target = cards.every((c) => c.approved === 1) ? 0 : 1;
              if (!demoMode && !activeSession.id.startsWith('demo_sess_')) {
                try {
                  await apiFetch(`/api/sessions/${encodeURIComponent(activeSession.id)}/insights/approve-all`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ approved: target }),
                  });
                } catch (err: any) {
                  pushToast(`操作失败：${err.message}`);
                  return;
                }
              }
              setActiveSession((prev) =>
                prev
                  ? { ...prev, insights: prev.insights.map((c) => ({ ...c, approved: target })) }
                  : prev
              );
            }}
          />
        )}
        </motion.div>

        {/* Bottom Floating Capsule Transport Island (only shown when actively playing a quote in Daily Hub) */}
        {activeDay && activeSession && (playingSegId !== null || isPlaying) && (
          <TransportIsland
            activeSeg={activePlayingSeg}
            isPlaying={isPlaying}
            speed={SPEEDS[speedIdx]}
            autoAdvance={autoAdvance}
            soloSpeaker={soloSpeaker}
            selectedCount={selectedIds.size}
            onTogglePlay={togglePlayMaster}
            onStep={stepSegment}
            onCycleSpeed={() => {
              const nxt = (speedIdx + 1) % SPEEDS.length;
              setSpeedIdx(nxt);
              if (audioRef.current) audioRef.current.playbackRate = SPEEDS[nxt];
            }}
            onToggleAutoAdvance={() => setAutoAdvance((p) => !p)}
            onClearSolo={() => setSoloSpeaker(null)}
            onBatchReassign={(rect) => {
              const ids = Array.from(selectedIds);
              const segs = activeSession.segments.filter((s) => selectedIds.has(s.id));
              setReassignCtx({
                anchorRect: rect,
                segmentIds: ids,
                clusterLabel: null,
                summary: `将已选 ${ids.length} 句批量归入：`,
                prevSnapshot: segs.map((x) => ({
                  id: x.id,
                  speaker_id: x.speaker_id,
                  speaker_name: x.speaker_name,
                })),
              });
            }}
            onBatchMerge={async () => {
              const ids = Array.from(selectedIds);
              if (ids.length < 2) return;
              const res = await apiFetch<{ session: SessionDetail; undo_token?: string }>('/api/segments/merge', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ segment_ids: ids }),
              });
              setActiveSession(res.session);
              setSelectedIds(new Set());
              pushUndoToken(`已合并 ${ids.length} 句并拼接原声`, res.undo_token);
            }}
            onBatchDelete={async () => {
              const ids = Array.from(selectedIds);
              const res = await apiFetch<{ session: SessionDetail; undo_token?: string }>('/api/segments/batch-delete', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ segment_ids: ids }),
              });
              setActiveSession(res.session);
              setSelectedIds(new Set());
              refreshBootstrap();
              pushUndoToken(`已移除 ${ids.length} 句转写`, res.undo_token);
            }}
            onClearSelection={() => setSelectedIds(new Set())}
          />
        )}
      </main>

      {/* Floating Speaker Reassignment Popover */}
      <SpeakerPopover
        context={reassignCtx}
        speakers={speakers}
        onClose={() => setReassignCtx(null)}
        onSelectExisting={(spkId) =>
          reassignCtx &&
          executeReassign(
            {
              target_speaker_id: spkId,
              segment_ids: reassignCtx.segmentIds,
              cluster_label: reassignCtx.clusterLabel,
            },
            reassignCtx.prevSnapshot
          )
        }
        onCreateAndAssign={(name, role, wearer) =>
          reassignCtx &&
          executeReassign(
            {
              new_speaker_name: name,
              new_speaker_role: role,
              is_wearer: wearer,
              segment_ids: reassignCtx.segmentIds,
              cluster_label: reassignCtx.clusterLabel,
            },
            reassignCtx.prevSnapshot
          )
        }
      />

      {/* Modals */}
      <ImportModal
        open={importOpen}
        onClose={() => setImportOpen(false)}
        templates={templates}
        inboxWatchDir={inboxDir}
        defaultTrack={importDefaultTrack}
        defaultSubject={importDefaultSubject}
        defaultTemplate={importDefaultTemplate}
        knownSubjects={knownSubjects}
        onQueuedTasks={(tasks) => setActiveTasks(tasks)}
        onImported={async (sid, track) => {
          if (track === 'study') {
            setAppModule('study');
          } else {
            setAppModule('general');
          }
          await refreshBootstrap();
          await loadSession(sid);
          pushToast(
            track === 'study'
              ? '已完成转写分轨与专门学习讲义提炼'
              : track === 'both'
              ? '已完成通用纪要 + 专门学习讲义双轨提炼'
              : '转写、声纹分轨与复盘提炼已完成'
          );
        }}
        onToast={pushToast}
      />

      {/* Mobile Bottom Frosted Tab Bar (<768px iOS / Mobile PWA Navigation) */}
      <nav
        aria-label="移动端主导航"
        className="md:hidden fixed bottom-0 inset-x-0 z-40 h-[calc(3.5rem+env(safe-area-inset-bottom))] pb-[env(safe-area-inset-bottom)] apple-chrome border-t border-[var(--border-hairline)] grid grid-cols-5 select-none"
      >
        <button
          type="button"
          onClick={() => {
            setAppModule('now');
            setViewingNowHub(true);
            setViewingChangelog(false);
            setViewingStudyHub(false);
            setViewingVocabBook(false);
            setActiveDay(null);
          }}
          className={`flex flex-col items-center justify-center gap-0.5 text-[11px] font-medium cursor-pointer ${
            appModule === 'now' && !viewingChangelog ? 'text-[var(--accent)]' : 'text-[var(--ink-tertiary)]'
          }`}
        >
          <ModuleTodayIcon active={appModule === 'now' && !viewingChangelog} className="w-[18px] h-[18px]" />
          <span>今日</span>
        </button>

        <button
          type="button"
          onClick={() => {
            setAppModule('todos');
            setViewingNowHub(false);
            setViewingChangelog(false);
            setViewingStudyHub(false);
            setViewingVocabBook(false);
            setActiveDay(null);
          }}
          className={`flex flex-col items-center justify-center gap-0.5 text-[11px] font-medium cursor-pointer ${
            appModule === 'todos' && !viewingChangelog ? 'text-[var(--accent)]' : 'text-[var(--ink-tertiary)]'
          }`}
        >
          <ModuleTodoIcon active={appModule === 'todos' && !viewingChangelog} className="w-[18px] h-[18px]" />
          <span>待办</span>
        </button>

        <button
          type="button"
          onClick={() => {
            setAppModule('general');
            setViewingNowHub(false);
            setViewingChangelog(false);
            setViewingStudyHub(false);
            setViewingVocabBook(false);
            if (!activeSession || activeSession.analysis_track === 'study') {
              if (generalSessions.length) loadSession(generalSessions[0].id);
              else setActiveSession(null);
            }
          }}
          className={`flex flex-col items-center justify-center gap-0.5 text-[11px] font-medium cursor-pointer ${
            appModule === 'general' && !viewingChangelog ? 'text-[var(--accent)]' : 'text-[var(--ink-tertiary)]'
          }`}
        >
          <ModuleReviewIcon active={appModule === 'general' && !viewingChangelog} className="w-[18px] h-[18px]" />
          <span>复盘</span>
        </button>

        <button
          type="button"
          onClick={() => {
            setAppModule('study');
            setViewingNowHub(false);
            setViewingChangelog(false);
            setActiveDay(null);
            setViewingVocabBook(false);
            setViewingStudyHub(true);
          }}
          className={`flex flex-col items-center justify-center gap-0.5 text-[11px] font-medium cursor-pointer ${
            appModule === 'study' && !viewingChangelog ? 'text-[var(--accent)]' : 'text-[var(--ink-tertiary)]'
          }`}
        >
          <ModuleStudyIcon active={appModule === 'study' && !viewingChangelog} className="w-[18px] h-[18px]" />
          <span>学习</span>
        </button>

        <button
          type="button"
          onClick={() => {
            setAppModule('fde');
            setViewingNowHub(false);
            setViewingChangelog(false);
            setViewingStudyHub(false);
            setViewingVocabBook(false);
            setActiveDay(null);
          }}
          className={`flex flex-col items-center justify-center gap-0.5 text-[11px] font-medium cursor-pointer ${
            appModule === 'fde' && !viewingChangelog ? 'text-[var(--accent)]' : 'text-[var(--ink-tertiary)]'
          }`}
        >
          <ModuleExtendIcon active={appModule === 'fde' && !viewingChangelog} className="w-[18px] h-[18px]" />
          <span>人物拓展</span>
        </button>
      </nav>

      <AskMemoryModal
        open={askOpen}
        onClose={() => setAskOpen(false)}
        speakers={speakers}
        initialQuery={askInitialQuery}
        onJumpCitation={async (sid, segId, startMs) => {
          const sessMeta = sessions.find((s) => s.id === sid);
          const isStudy =
            sessMeta?.analysis_track === 'study' ||
            (sessMeta?.analysis_track === 'both' && Boolean(sessMeta?.subject_name));
          if (isStudy) {
            setAppModule('study');
            if (sessMeta?.subject_name) setActiveStudySubject(sessMeta.subject_name);
          } else {
            setAppModule('general');
          }
          if (
            viewingNowHub ||
            viewingStudyHub ||
            viewingVocabBook ||
            appModule === 'fde' ||
            activeDay ||
            activeSession?.id !== sid
          ) {
            await loadSession(sid);
          }
          setJumpTarget({ segId, startMs, nonce: Date.now() });
        }}
      />

      <SpeakersModal
        open={speakersOpen}
        onClose={() => setSpeakersOpen(false)}
        speakers={speakers}
        onUpdated={(spks) => {
          setSpeakers(spks);
          if (activeSession) loadSession(activeSession.id, true);
        }}
        onToast={pushToast}
        onUndoableAction={pushUndoToken}
      />

      <LexiconModal
        open={lexiconOpen}
        onClose={() => setLexiconOpen(false)}
        hotwords={hotwords}
        triggers={triggers}
        activeSessionId={activeSession?.id || null}
        onHotwordsUpdated={setHotwords}
        onTriggersUpdated={setTriggers}
        onUndoableAction={pushUndoToken}
        onRetroHotwordsApplied={async (cnt) => {
          dayCacheRef.current.clear();
          if (activeSession) await loadSession(activeSession.id, true);
          pushToast(`拼音纠错完成：共修正 ${cnt} 处同音错词`);
        }}
      />

      <SplitModal
        seg={splitSeg}
        speakers={speakers}
        onClose={() => setSplitSeg(null)}
        onSaved={() => {
          dayCacheRef.current.clear();
          if (activeSession) loadSession(activeSession.id, true);
        }}
        onToast={pushToast}
      />

      <TemplatesModal
        open={templatesOpen}
        onClose={() => setTemplatesOpen(false)}
        templates={templates}
        onSaved={(tpls) => {
          setTemplates(tpls);
          pushToast('复盘场景模板已更新');
        }}
      />

      <ExportModal
        open={exportState.open}
        onClose={() => setExportState((p) => ({ ...p, open: false }))}
        savedPath={exportState.path}
        markdown={exportState.md}
        onCopy={async () => {
          await navigator.clipboard.writeText(exportState.md);
          pushToast('已复制完整 Markdown');
        }}
      />

      {/* Manual Insight Card Modal */}
      <ModalShell open={newCardModal} onClose={() => setNewCardModal(false)} title="手动补充复盘或待办卡">
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!activeSession || !newCardTitle.trim()) return;
            const res = await apiFetch<{ session: SessionDetail }>(
              `/api/sessions/${encodeURIComponent(activeSession.id)}/insights`,
              {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                  category: newCardCat,
                  title: newCardTitle.trim(),
                  body: newCardBody.trim(),
                }),
              }
            );
            setActiveSession(res.session);
            setNewCardTitle('');
            setNewCardBody('');
            setNewCardModal(false);
            pushToast('已加入核准列表');
          }}
          className="space-y-3"
        >
          <CustomSelect
            value={newCardCat}
            onChange={setNewCardCat}
            className="w-full"
            options={[
              { value: 'todo', label: '待办事项' },
              { value: 'commitment', label: '双向承诺' },
              { value: 'daily_review', label: '每日复盘' },
              { value: 'agent_task', label: 'Agent 工单' },
              { value: 'idea', label: '灵感选题' },
            ]}
          />
          <input
            type="text"
            required
            value={newCardTitle}
            onChange={(e) => setNewCardTitle(e.target.value)}
            placeholder="一句话标题"
            className="w-full rounded-xl border border-[var(--line)] px-3.5 py-2 text-xs"
          />
          <textarea
            rows={4}
            required
            value={newCardBody}
            onChange={(e) => setNewCardBody(e.target.value)}
            placeholder="具体要点与交付标准…"
            className="w-full rounded-xl border border-[var(--line)] px-3.5 py-2 text-xs leading-relaxed"
          />
          <div className="flex justify-end gap-2 pt-2">
            <button
              type="submit"
              className="rounded-xl bg-[var(--ink-1)] text-[var(--bg-canvas)] px-4 py-2 text-xs font-semibold cursor-pointer"
            >
              保存卡片
            </button>
          </div>
        </form>
      </ModalShell>

      {/* Delete Confirmation Modal */}
      <AgentConnectModal
        open={agentConnectOpen}
        onClose={() => setAgentConnectOpen(false)}
        onToast={pushToast}
        onLlmSaved={() => {
          refreshBootstrap();
        }}
      />
      <ModalShell open={confirmDeleteOpen} onClose={() => setConfirmDeleteOpen(false)} title="确认删除当前录音批次？">
        <p className="text-xs text-[var(--ink-3)] leading-relaxed mb-4">
          删除后 5 秒内仍可通过页面底部悬浮撤销栏一键无损恢复（含完整音轨与纪要）。
        </p>
        <div className="flex justify-end gap-2">
          <button
            type="button"
            onClick={() => setConfirmDeleteOpen(false)}
            className="rounded-xl px-4 py-2 text-xs text-[var(--ink-3)] hover:bg-[var(--surface-hover)] cursor-pointer"
          >
            保留
          </button>
          <button
            type="button"
            onClick={async () => {
              if (!activeSession) return;
              if (demoMode || activeSession.id.startsWith('demo_sess_')) {
                setConfirmDeleteOpen(false);
                pushToast('演示模式会话仅作只读预览，不支持删除');
                return;
              }
              try {
                const deletedTitle = activeSession.title;
                const deletedId = activeSession.id;
                const res = await apiFetch<{ ok: boolean; undo_token?: string }>(
                  `/api/sessions/${encodeURIComponent(deletedId)}`,
                  { method: 'DELETE' }
                );
                sessionCacheRef.current.delete(deletedId);
                waveCacheRef.current.delete(deletedId);
                dayCacheRef.current.clear();
                setConfirmDeleteOpen(false);
                const boot = await refreshBootstrap();
                if (boot.sessions.length) await loadSession(boot.sessions[0].id);
                else setActiveSession(null);
                pushUndoToken(`已删除录音批次「${deletedTitle.slice(0, 18)}」`, res.undo_token);
              } catch (err: any) {
                setConfirmDeleteOpen(false);
                pushToast(`删除失败：${err.message}`);
              }
            }}
            className="rounded-xl bg-[var(--danger)] text-white px-4 py-2 text-xs font-semibold cursor-pointer"
          >
            确认删除
          </button>
        </div>
      </ModalShell>

      {/* Bottom Floating Non-Blocking 5s Undo / Toast Bar */}
      <div
        role="status"
        aria-live="polite"
        className={`fixed ${
          speakersOpen ||
          lexiconOpen ||
          agentConnectOpen ||
          importOpen ||
          askOpen ||
          templatesOpen ||
          newCardModal ||
          confirmDeleteOpen ||
          Boolean(splitSeg) ||
          exportState.open
            ? 'bottom-5'
            : 'bottom-20 md:bottom-14'
        } left-1/2 -translate-x-1/2 z-[140] flex flex-col items-center gap-2 pointer-events-none px-4 w-full max-w-xl`}
      >
        <AnimatePresence>
          {toasts.map((t) => (
            <motion.div
              key={t.id}
              initial={{ opacity: 0, y: 14, scale: 0.96 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: 10, scale: 0.96 }}
              transition={{ duration: 0.18 }}
              className="pointer-events-auto relative overflow-hidden flex items-center gap-3 rounded-xl dt-float text-[var(--ink-primary)] pl-4 pr-2 py-2.5 text-[13px]"
            >
              <span className="leading-snug">{t.message}</span>
              <div className="flex items-center gap-1 shrink-0 ml-1">
                {t.undoLabel && t.onUndo && (
                  <button
                    type="button"
                    onClick={() => {
                      const fn = t.onUndo;
                      dismissToast(t.id);
                      fn?.();
                    }}
                    className="btn-ghost !h-7 !text-[12px] !text-[var(--accent-ink)] font-medium"
                  >
                    <RotateCcw className="w-3 h-3" />
                    <span>{t.undoLabel}</span>
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => dismissToast(t.id)}
                  aria-label="关闭撤销弹框"
                  title="关闭提示"
                  className="btn-icon !w-7 !h-7"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
              {t.undoLabel && t.onUndo && (
                <motion.div
                  initial={{ scaleX: 1 }}
                  animate={{ scaleX: 0 }}
                  transition={{ duration: 5, ease: 'linear' }}
                  className="absolute bottom-0 left-0 right-0 h-[2px] origin-left bg-[var(--accent)] opacity-40 pointer-events-none"
                />
              )}
            </motion.div>
          ))}
        </AnimatePresence>
      </div>
    </div>
  );
};
