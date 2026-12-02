export interface Speaker {
  id: string;
  name: string;
  role: string;
  comm_note: string;
  color: string;
  is_wearer: number;
  sample_count: number;
  negative_count: number;
  has_voiceprint: boolean;
  prototype_count?: number;
  sv_model?: string;
}

export interface Segment {
  id: number;
  session_id: string;
  seq_idx: number;
  start_ms: number;
  end_ms: number;
  wall_start: string;
  wall_end: string;
  text: string;
  raw_asr_text?: string;
  speaker_id: string | null;
  speaker_name: string;
  cluster_label: string;
  confidence: number;
  match_state: 'auto' | 'suggest' | 'unknown' | 'verified' | 'classroom';
  suggested_speaker_id: string;
  suggested_speaker_name: string;
  rms_db: number;
  clip_rel_path: string;
  voice_tag: string;
  emotion_tag?: string;
  sv_model?: string;
  is_overlap_separated: number;
  is_manual_verified: number;
}

export interface InsightCard {
  id: number;
  session_id: string;
  category: string;
  title: string;
  body: string;
  evidence_quote: string;
  wall_time: string;
  approved: number;
}

export interface StructuredOutlineSection {
  title: string;
  items: {
    subtitle?: string;
    points: string[];
  }[];
}

export interface StructuredChapter {
  start_ms: number;
  time_label: string;
  title: string;
  summary: string;
}

export interface StructuredNotes {
  scene_label?: string;
  auto_title?: string;
  overview?: string;
  key_takeaways?: string[];
  outline_sections?: StructuredOutlineSection[];
  todos?: {
    task: string;
    owner?: string;
    time_label?: string;
  }[];
  chapters?: StructuredChapter[];
  quality_audit?: StudyQualityAudit;
  updated_at?: string;
}

export type AnalysisTrack = 'general' | 'study' | 'both';
export type SubjectTemplateKey =
  | 'bilingual_stem'
  | 'math_physics'
  | 'language'
  | 'engineering'
  | 'theory_general';

export interface SessionMediaItem {
  id: number;
  session_id: string;
  kind: 'board_photo' | 'slide_page' | string;
  file_rel_path: string;
  caption: string;
  ocr_text: string;
  offset_ms: number;
  time_label: string;
  page_no: number;
  created_at: string;
}

export interface SubjectCramSheet {
  subject_name: string;
  subject_template: string;
  lecture_count: number;
  title: string;
  pass_strategy: string;
  must_memorize_points: { point: string; trap: string }[];
  core_formulas: { name: string; latex: string; when_to_use: string }[];
  top_vocab: { term: string; meaning: string }[];
  updated_at?: string;
}

export interface TextbookDerivationStep {
  title?: string;
  step_label?: string;
  prose?: string;
  latex_block?: string;
  explanation?: string;
}

export interface StudyVariantDrill {
  title: string;
  source_badge?: string;
  prompt: string;
  latex_block?: string;
  conclusion?: string;
}

export interface StudyPracticeExercise {
  id: string;
  category: '理解题' | '变式题' | '综合题' | string;
  source_badge?: string;
  topic?: string;
  question: string;
  given?: string[];
  find?: string[];
  svg_diagram?: string;
  svg_caption?: string;
  hint?: string;
  structured_steps?: TextbookDerivationStep[];
  answer_latex?: string;
  answer_text?: string;
  verification_note?: string;
}

export interface StudySelfCheckQuestion {
  question: string;
  answer_cue?: string;
}

export interface StudyPitfallRow {
  scene: string;
  common_error: string;
  correct_handling: string;
}

export interface TextbookComparisonCase {
  title: string;
  subtitle?: string;
  steps: {
    label?: string;
    prose?: string;
    latex_block?: string;
  }[];
  conclusion: string;
}

export interface StudyConceptTutorial {
  title: string;
  source_badge?: string;
  core_question?: string;
  why_it_matters?: string;
  intuition?: string;
  svg_diagram?: string;
  svg_caption?: string;
  formula_latex?: string;
  symbols?: string[];
  derivation_steps?: string[];
  structured_steps?: TextbookDerivationStep[];
  mini_example?: string;
  physical_judgment?: string;
  common_confusion?: string;
  correction_note?: string;
  variant_drill?: StudyVariantDrill;
  teacher_note?: string;
  source_ref?: string;
  time_label: string;
  start_ms: number;
}

export interface StudyExamSignal {
  point: string;
  importance: '必考' | '高频' | '易错' | string;
  pitfall: string;
  source_ref?: string;
  time_label: string;
  start_ms: number;
}

export interface StudyFormulaItem {
  name: string;
  latex: string;
  physical_meaning?: string;
  symbols?: string[];
  condition: string;
  usage: string;
  source_ref?: string;
  time_label: string;
  start_ms: number;
}

export interface StudyWorkedExample {
  problem: string;
  source_badge?: string;
  complexity?: string;
  core_question?: string;
  scene_setup?: string;
  given?: string[];
  find?: string[];
  svg_diagram?: string;
  svg_caption?: string;
  comparison_cases?: TextbookComparisonCase[];
  structured_steps?: TextbookDerivationStep[];
  steps: string[];
  conclusion?: string;
  physical_check?: string;
  key_trap: string;
  correction_note?: string;
  variant_drill?: StudyVariantDrill;
  teacher_note?: string;
  source_ref?: string;
  time_label: string;
  start_ms: number;
}

export interface StudyLanguagePassage {
  topic: string;
  key_takeaway: string;
  listening_trap: string;
  time_label: string;
  start_ms: number;
}

export interface StudyAssignmentItem {
  task: string;
  deadline: string;
  time_label: string;
  start_ms: number;
}

export interface StudyGlossaryItem {
  term: string;
  phonetic?: string;
  lang_note: string;
  meaning: string;
  collocation?: string;
  context_sentence?: string;
  time_label: string;
  start_ms: number;
}

export interface VocabBookItem {
  id: number;
  term: string;
  phonetic: string;
  lang_note: string;
  meaning: string;
  collocation: string;
  context_sentence: string;
  subject_name: string;
  session_id: string;
  record_date: string;
  time_label: string;
  start_ms: number;
  mastery: number;
  created_at: string;
  updated_at: string;
}

export interface StudyQualityAudit {
  refined_by?: string;
  refined_at?: string;
  asr_quality_note?: string;
  cross_verified_session_id?: string;
  corrected_segment_count?: number;
  uncertain_ranges?: { time_label: string; note: string }[];
}

export interface StudyNotes {
  schema?: string;
  version_no?: number;
  version_label?: string;
  subject_name?: string;
  subject_template?: SubjectTemplateKey | string;
  synthesis_mode?: string;
  lecture_title?: string;
  one_line_takeaway?: string;
  learning_roadmap?: string[];
  concept_tutorials?: StudyConceptTutorial[];
  exam_signals?: StudyExamSignal[];
  pitfall_table?: StudyPitfallRow[];
  formulas_and_theorems?: StudyFormulaItem[];
  worked_examples?: StudyWorkedExample[];
  practice_exercises?: StudyPracticeExercise[];
  self_check_questions?: StudySelfCheckQuestion[];
  language_passages?: StudyLanguagePassage[];
  assignments_and_deadlines?: StudyAssignmentItem[];
  bilingual_glossary?: StudyGlossaryItem[];
  study_chapters?: StructuredChapter[];
  quality_audit?: StudyQualityAudit;
  updated_at?: string;
}

export interface SubjectResourceFile {
  name: string;
  path?: string;
  ext: string;
  role: 'textbook' | 'tutorial' | 'notes' | 'exam' | 'reference' | string;
  size_bytes: number;
  page_count?: number;
  toc?: string[];
  outline_preview?: string;
}

export interface SubjectResourceConfig {
  subject_name: string;
  folder_paths: string[];
  notes: string;
  indexed_files: SubjectResourceFile[];
  updated_at: string;
}

export interface StudyLessonPlanSection {
  title: string;
  core_question?: string;
  source_ref?: string;
  intuition?: string;
  svg_diagram?: string;
  svg_caption?: string;
  summary?: string;
  formula_latex?: string;
  symbols?: string[];
  structured_steps?: TextbookDerivationStep[];
  key_points?: string[];
  mini_example?: string;
  physical_judgment?: string;
  pitfall?: string;
  teacher_note?: string;
}

export interface StudyPracticeItem {
  id: string;
  difficulty?: string;
  kind?: string;
  source_ref?: string;
  question: string;
  given?: string[];
  find?: string[];
  svg_diagram?: string;
  svg_caption?: string;
  options?: string[];
  hint?: string;
  concept_recap?: string;
  comparison_cases?: TextbookComparisonCase[];
  structured_steps?: TextbookDerivationStep[];
  solution_steps: string[];
  answer_latex?: string;
  answer_text?: string;
  physical_check?: string;
  trap?: string;
  teacher_note?: string;
}

export interface StudyLessonPlan {
  id: string;
  subject_name: string;
  plan_type: 'review' | 'preview';
  version_no: number;
  title: string;
  scope_label: string;
  summary: string;
  source_refs: string[];
  sections: StudyLessonPlanSection[];
  practice_items: StudyPracticeItem[];
  checklist: (string | { text: string })[];
  author: string;
  created_at?: string;
  updated_at: string;
}

export interface MergedSourceEntry {
  id: string;
  title: string;
  record_date?: string;
  time_span?: string;
  duration_ms?: number;
  segment_count?: number;
  backup_audio_rel_path?: string;
  archived_dir?: string;
  merged_at?: string;
  note?: string;
}

export interface StudySubjectSummary {
  subject_name: string;
  subject_template?: string;
  session_count: number;
  total_duration_ms: number;
  speech_duration_ms: number;
  concept_count?: number;
  exam_signal_count: number;
  formula_count: number;
  example_count: number;
  passage_count?: number;
  assignment_count: number;
  vocab_count: number;
  latest_date: string;
  resource_file_count?: number;
  has_review_plan?: boolean;
  has_preview_plan?: boolean;
}

export interface StudyHubOverview {
  schema: string;
  active_subject: string;
  templates?: { key: string; label: string; desc: string }[];
  subjects: StudySubjectSummary[];
  lectures: {
    id: string;
    title: string;
    lecture_title: string;
    subject_name: string;
    subject_template?: string;
    version_count?: number;
    active_version?: number;
    record_date: string;
    start_wall_time: string;
    end_wall_time: string;
    duration_ms: number;
    speech_duration_ms: number;
    asr_engine: string;
    analysis_track: AnalysisTrack;
    one_line_takeaway: string;
    concept_count?: number;
    exam_signal_count: number;
    formula_count: number;
    example_count: number;
    passage_count?: number;
    assignment_count: number;
    vocab_count: number;
    chapter_count: number;
    has_study_notes: boolean;
  }[];
  assignments: (StudyAssignmentItem & {
    id: string;
    session_id: string;
    session_title: string;
    subject_name: string;
    record_date: string;
  })[];
  exam_signals: (StudyExamSignal & {
    id: string;
    session_id: string;
    session_title: string;
    subject_name: string;
    record_date: string;
  })[];
  formulas: (StudyFormulaItem & {
    id: string;
    session_id: string;
    session_title: string;
    subject_name: string;
    record_date: string;
  })[];
  glossary: (StudyGlossaryItem & {
    id: string;
    session_id: string;
    session_title: string;
    subject_name: string;
    record_date: string;
  })[];
  vocab_book?: VocabBookItem[];
  cram_sheets?: Record<string, SubjectCramSheet>;
  subject_resources?: Record<string, SubjectResourceConfig>;
  lesson_plans?: StudyLessonPlan[];
  untracked_sessions: {
    id: string;
    title: string;
    record_date: string;
    duration_ms: number;
    speech_duration_ms: number;
    matched_course: string;
  }[];
}

export interface SessionSummary {
  id: string;
  title: string;
  record_date: string;
  start_wall_time: string;
  end_wall_time: string;
  duration_ms: number;
  speech_duration_ms: number;
  mode: string;
  asr_engine: string;
  scene_hint: string;
  analysis_track?: AnalysisTrack;
  subject_name?: string;
  subject_template?: string;
  active_study_version?: number;
  has_study_notes?: number;
  has_general_notes?: number;
  matched_course: string;
  domain_context?: string;
  full_audio_rel_path?: string;
  merged_sources?: MergedSourceEntry[];
  segment_count: number;
  pending_review_count: number;
  voice_tag_count: number;
}

export interface SessionDetail extends SessionSummary {
  segments: Segment[];
  insights: InsightCard[];
  media?: SessionMediaItem[];
  structured_notes?: StructuredNotes;
  study_notes?: StudyNotes;
  study_versions?: StudyNotes[];
}

export interface WaveformBar {
  idx: number;
  ms: number;
  peak: number;
  seg_id: number | null;
  speaker_id: string | null;
  speaker_name: string;
  wall_start: string;
  voice_tag: string;
}

export interface VoiceTrigger {
  id: number;
  phrase: string;
  tag_type: string;
  label: string;
  description: string;
  enabled: number;
}

export interface HotwordRule {
  id: number;
  rule_line: string;
  note: string;
  enabled: number;
}

export interface PromptTemplate {
  key: string;
  name: string;
  description: string;
  instruction: string;
}

export interface MemoryCitation {
  segment_id: number;
  session_id: string;
  record_date: string;
  session_title: string;
  wall_start: string;
  speaker_name: string;
  text: string;
}

export interface DaySummaryItem {
  record_date: string;
  session_count: number;
  general_count?: number;
  study_count?: number;
  course_names?: string[];
  total_duration_ms: number;
  speech_duration_ms: number;
  first_time: string;
  last_time: string;
  voice_tag_count: number;
  todo_count: number;
  headline: string;
}

export interface DailyCourseSubjectGroup {
  subject_name: string;
  lecture_count: number;
  total_duration_ms: number;
  lectures: {
    session_id: string;
    title: string;
    lecture_title: string;
    start_time: string;
    duration_ms: number;
    one_line_takeaway: string;
  }[];
  exam_signals: {
    session_id: string;
    session_title: string;
    importance: string;
    point: string;
    pitfall: string;
    time_label: string;
    start_ms: number;
  }[];
  formulas: {
    session_id: string;
    session_title: string;
    name: string;
    latex: string;
    condition: string;
    time_label: string;
    start_ms: number;
  }[];
  assignments: {
    session_id: string;
    session_title: string;
    task: string;
    deadline: string;
    time_label: string;
    start_ms: number;
  }[];
}

export interface DailyCourseRollup {
  lecture_count: number;
  subjects: DailyCourseSubjectGroup[];
}

export interface MindmapNode {
  label: string;
  children?: MindmapNode[];
}

export interface DailyChapter {
  id: string;
  session_id: string;
  start_time: string;
  end_time: string;
  duration_ms: number;
  title: string;
  scene_key: string;
  scene_label: string;
  segment_count: number;
  summary_bullets: string[];
  key_quotes: {
    segment_id: number;
    session_id: string;
    wall_start: string;
    speaker_name: string;
    text: string;
    voice_tag: string;
  }[];
}

export interface DailyCommitmentItem {
  id: string;
  title: string;
  detail: string;
  owner: string;
  session_id: string;
  session_title?: string;
  wall_time: string;
  evidence_quote: string;
}

export interface DailyReport {
  schema: string;
  record_date: string;
  include_study?: boolean;
  headline: string;
  executive_summary: string[];
  metrics: {
    session_count: number;
    segment_count: number;
    total_duration_ms: number;
    speech_duration_ms: number;
    voice_trigger_count: number;
    verified_ratio: number;
    scene_breakdown: {
      scene_key: string;
      label: string;
      duration_ms: number;
      session_count: number;
      ratio: number;
    }[];
    speaker_breakdown: {
      speaker_name: string;
      color: string;
      is_wearer: number;
      duration_ms: number;
      segment_count: number;
      char_count: number;
      ratio: number;
    }[];
  };
  course_rollup?: DailyCourseRollup | null;
  timeline_chapters: DailyChapter[];
  commitments: {
    mine: DailyCommitmentItem[];
    theirs: DailyCommitmentItem[];
  };
  highlights_and_ideas: {
    id: string;
    category: string;
    title: string;
    body: string;
    session_id: string;
    wall_time: string;
    evidence_quote: string;
  }[];
  mindmap_tree: MindmapNode;
  private_diagnostics: {
    focus_audit: string[];
    speech_summary: string;
  };
  llm_pending?: boolean;
  updated_at: string;
}

export interface LlmPreset {
  id: string;
  group?: 'domestic' | 'global';
  label: string;
  base_url: string;
  protocol?: string;
  models: { value: string; label: string }[];
}

export interface LlmSettingsPayload {
  has_key: boolean;
  key_masked: string;
  key_source: 'local_config' | 'env' | 'demo_mode' | 'none';
  base_url: string;
  model: string;
  protocol: string;
  provider_id: string;
  presets: LlmPreset[];
}

export interface BootstrapPayload {
  app_name: string;
  app_version?: string;
  demo_mode?: boolean;
  mods_state?: ModsStatePayload;
  speakers: Speaker[];
  triggers: VoiceTrigger[];
  hotword_rules: HotwordRule[];
  prompt_templates: PromptTemplate[];
  sessions: SessionSummary[];
  days: DaySummaryItem[];
  days_with_study?: DaySummaryItem[];
  inbox_watch_dir: string;
  has_qwen3_asr?: boolean;
  has_qwen3_aligner?: boolean;
  has_glm_asr?: boolean;
  has_sensevoice: boolean;
  has_eres2netv2?: boolean;
  active_sv_model?: string;
  has_firered: boolean;
  has_llm_key: boolean;
  llm_model?: string;
  study_hub?: StudyHubOverview;
  vocab_items?: VocabBookItem[];
  today_hub?: TodayHubPayload;
  active_tasks?: BackgroundTaskItem[];
}

export interface BackgroundTaskItem {
  id: string;
  kind: string;
  title: string;
  status: 'queued' | 'running' | 'done' | 'error';
  stage: string;
  progress_pct: number;
  session_id: string;
  analysis_track: AnalysisTrack;
  subject_name: string;
  error: string;
  created_ts: number;
  updated_ts: number;
  finished_ts?: number | null;
}

export interface ScheduledClassItem {
  course_id: string;
  raw_name: string;
  subject_name: string;
  recommended_template: string;
  is_core_course?: boolean;
  imported_count?: number;
  teacher: string;
  room: string;
  periods: number[];
  start_hm: string;
  end_hm: string;
  start_min: number;
  end_min: number;
}

export interface FreeWindowItem {
  slot_label: string;
  start_hm: string;
  end_hm: string;
  duration_min: number;
  kind: 'deep_work' | 'fragment';
  suggestion: string;
  can_fit_workout: boolean;
  workout_slot_label: string;
  workout_slot_options?: string[];
}

export interface FlexibleBlockItem {
  id: number;
  week_key: string;
  record_date: string;
  slot_label: string;
  kind: string;
  title: string;
  done: number;
}

export interface DayScheduleInfo {
  record_date: string;
  mmdd: string;
  weekday_zh: string;
  is_weekend: boolean;
  week_no: number;
  iso_week_key: string;
  classes: ScheduledClassItem[];
  class_periods_count: number;
  free_windows: FreeWindowItem[];
  flexible_blocks: FlexibleBlockItem[];
  workout_done?: boolean;
  deep_work_hours: number;
  fragment_hours: number;
}

export interface InboxContextLine {
  seg_id: number;
  speaker_name: string;
  time_label: string;
  wall_start: string;
  start_ms: number;
  clip_rel_path: string;
  text: string;
  is_anchor: boolean;
}

export interface InboxItem {
  id: number;
  bucket: 'class_committee' | 'pain_point' | 'personal_todo' | 'agent_task' | 'waiting_external' | string;
  title: string;
  note: string;
  status: 'pending' | 'done' | 'archived' | string;
  priority: string;
  source_session_id: string;
  source_seg_id: number;
  source_start_ms?: number;
  source_time_label?: string;
  source_quote?: string;
  source_title?: string;
  source_subject?: string;
  source_date?: string;
  source_track?: string;
  source_context_lines?: InboxContextLine[];
  archived_at?: string;
  created_at: string;
  updated_at: string;
}

export interface TodayHubPayload {
  today_iso: string;
  selected_date: string;
  selected_day: DayScheduleInfo;
  horizon_days: DayScheduleInfo[];
  workout_summary: {
    week_key: string;
    selected_date?: string;
    selected_day_done?: boolean;
    done_dates?: string[];
    target_count: number;
    planned_count: number;
    done_count: number;
    items: FlexibleBlockItem[];
  };
  focus_card: {
    exists?: boolean;
    file_path?: string;
    mtime_iso?: string;
    focus: {
      doing: string;
      next_step: string;
      deadlines: string;
      blocked: string;
      updated_at: string;
    };
    calendar_notes: string[];
    hard_todos: { item: string; due: string; note: string }[];
    waiting_external: { item: string; missing: string }[];
    recent_flow: string[];
  };
  active_decisions: {
    no: string;
    decision: string;
    date: string;
    overturn_if: string;
  }[];
  projects: {
    title: string;
    what: string;
    owner_scope: string;
    stop_if: string;
  }[];
  inbox_items: InboxItem[];
  archived_inbox_items?: InboxItem[];
  voice_captured_cards: {
    id: number;
    notice_key?: string;
    source_kind?: 'classroom' | 'voice' | string;
    subject_name?: string;
    seg_id?: number;
    start_ms?: number;
    deadline?: string;
    evidence_quote?: string;
    session_id: string;
    category: string;
    title: string;
    body: string;
    wall_time: string;
    record_date: string;
    session_title: string;
  }[];
  indexed_files: { key: string; label: string; path: string; exists: boolean }[];
}

export interface ModManifestItem {
  id: string;
  name: string;
  version: string;
  author: string;
  kind: 'widget' | 'bench' | 'extractor' | 'theme' | string;
  icon: string;
  badge: string;
  scope: 'builtin' | 'private' | string;
  description: string;
  enabled: boolean;
  widget_id?: string;
  theme_preset?: { accent?: string; surface?: string; radius?: string } | null;
  bench_config?: {
    tab_label?: string;
    header_title?: string;
    header_subtitle?: string;
    external_link_label?: string;
    external_link_url?: string;
    search_title?: string;
    search_placeholder?: string;
    quick_tags?: string[];
  } | null;
}

export interface TodayWidgetItem {
  id: 'todo' | 'schedule' | 'focus' | 'vocab_flash' | 'focus_timer' | 'esp32_dock' | string;
  title: string;
  column: 'left' | 'right';
  enabled: boolean;
  builtin?: boolean;
  mod_id?: string;
}

export interface ThemePrefs {
  accent: string;
  surface: 'frosted' | 'subtle' | 'flat' | 'warm' | string;
  radius: 'rounded' | 'sharp' | string;
}

export interface ModsStatePayload {
  mods: ModManifestItem[];
  today_widgets: TodayWidgetItem[];
  theme: ThemePrefs;
  sdk_spec?: {
    plugin_dir: string;
    supported_kinds: string[];
    css_tokens: string[];
  };
}

export interface PersonProfileItem {
  id?: string;
  name: string;
  group: string;
  role: string;
  org?: string;
  comm_rule: string;
  notes: string[];
  tags?: string[];
  archived?: boolean;
  is_wearer?: boolean;
  has_voiceprint?: boolean;
  prototype_count?: number;
  sv_model?: string;
  negative_count?: number;
  speaker_id: string | null;
  color: string;
  sample_count: number;
  utterance_count: number;
  last_record_date: string;
  related_cards: {
    id: number;
    session_id: string;
    record_date: string;
    category: string;
    title: string;
    body: string;
    wall_time: string;
  }[];
}

export interface PeopleHubPayload {
  people: PersonProfileItem[];
  all_commitments: any[];
}

export interface FdeBenchPayload {
  mod_id?: string;
  mod_name?: string;
  bench_config?: any;
  wb_available: boolean;
  wb_briefing: any;
  fde_cards: {
    id: number;
    session_id: string;
    session_title: string;
    record_date: string;
    title: string;
    body: string;
    evidence_quote: string;
    wall_time: string;
    meta?: any;
  }[];
  candidate_sessions: {
    id: string;
    title: string;
    record_date: string;
    duration_ms: number;
    speech_duration_ms: number;
  }[];
}

export interface RoutedAudioItem {
  name: string;
  path: string;
  duration_ms: number;
  record_date: string;
  wall_start: string;
  wall_end: string;
  recommended_track: AnalysisTrack;
  recommended_mode: string;
  subject_name: string;
  subject_template: string;
  matched_course: string;
  suggested_title: string;
  route_reason: string;
}
