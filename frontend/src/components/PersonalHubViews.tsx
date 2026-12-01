import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  Archive,
  ArchiveRestore,
  AudioWaveform,
  Building2,
  Check,
  CheckCircle2,
  Copy,
  Edit3,
  ExternalLink,
  FileSpreadsheet,
  FileText,
  Loader2,
  MessageSquare,
  Mic,
  Plus,
  Search,
  Sparkles,
  Tag,
  Trash2,
  Upload,
  UserPlus,
  Users,
  X,
} from 'lucide-react';
import { BackgroundTaskItem, FdeBenchPayload, PeopleHubPayload, PersonProfileItem, Speaker } from '../types';
import { apiFetch } from '../api';
import { ModalShell } from './StudioModals';
import { CuteWordSticker } from './CuteWordSticker';

/* ---------- 1. Unified People Dossier & Voiceprint Archive View (人物与声纹一体化档案库) ---------- */
interface PeopleCrmViewProps {
  demoMode?: boolean;
  onOpenVoiceprintModal: () => void;
  onOpenSession: (sessionId: string, seekMs?: number, wallTimeHint?: string) => void;
  onOpenSearchWithQuery?: (q: string) => void;
  onSpeakersUpdated?: (speakers: Speaker[]) => void;
  onUndoableAction?: (message: string, undoToken?: string | null) => void;
  onToast: (msg: string) => void;
}

const PERSON_COLOR_SWATCHES = [
  '#0071E3',
  '#0D9488',
  '#7C3AED',
  '#D97706',
  '#E11D48',
  '#2563EB',
  '#059669',
  '#4F46E5',
];

const QUICK_GROUP_PRESETS = ['家人 / 业务', '导师 / 课程', '课题组 / 团队', '同学 / 协作', '外部访谈'];

function getContextualExampleDraft(person: PersonProfileItem): { label: string; text: string } {
  const blob = `${person.name} ${person.group} ${person.role} ${person.org || ''}`;
  if (blob.includes('管理') || blob.includes('客户') || blob.includes('顾问') || blob.includes('父') || blob.includes('母') || blob.includes('业务')) {
    return {
      label: '填入业务核对示例',
      text: '刚把主力机型的售后登记跟出库明细核对了一遍：近半年真退修单里主要是温控档位说明不够直观，另外底板装配扭矩偏差占质检抽检问题约 8%，下周我去现场跟进验证改进工装。',
    };
  }
  if (blob.includes('导师') || blob.includes('教授') || blob.includes('实验室') || blob.includes('课程')) {
    return {
      label: '填入实验进展示例',
      text: '第二阶段结构装配题的评分细则和提交截止时间已经整理完毕，周四下午先把验收标准同步到群里，实测波形核对完后再向您汇报。',
    };
  }
  return {
    label: '填入项目联调示例',
    text: '硬件端传感器与里程计采样正常，但定位节点尚未发布坐标变换，目前已准备好排查脚本，本周上机实测建图与导航稳定性。',
  };
}

export const PeopleCrmView: React.FC<PeopleCrmViewProps> = ({
  demoMode = false,
  onOpenVoiceprintModal,
  onOpenSession,
  onOpenSearchWithQuery,
  onSpeakersUpdated,
  onUndoableAction,
  onToast,
}) => {
  const [data, setData] = useState<PeopleHubPayload | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [groupFilter, setGroupFilter] = useState<string>('all');
  const [rosterQuery, setRosterQuery] = useState<string>('');
  const [selectedName, setSelectedName] = useState<string>('');
  const [rawDraft, setRawDraft] = useState<string>('');
  const [translatedMsg, setTranslatedMsg] = useState<string>('');
  const [adjustNote, setAdjustNote] = useState<string>('');
  const [translating, setTranslating] = useState(false);

  // Person Create / Edit Modal state
  const [editorOpen, setEditorOpen] = useState(false);
  const [editorMode, setEditorMode] = useState<'create' | 'edit'>('create');
  const [prevNameDraft, setPrevNameDraft] = useState('');
  const [nameDraft, setNameDraft] = useState('');
  const [groupDraft, setGroupDraft] = useState('同学 / 协作');
  const [roleDraft, setRoleDraft] = useState('');
  const [orgDraft, setOrgDraft] = useState('');
  const [tagsDraft, setTagsDraft] = useState('');
  const [commRuleDraft, setCommRuleDraft] = useState('');
  const [notesDraft, setNotesDraft] = useState('');
  const [colorDraft, setColorDraft] = useState(PERSON_COLOR_SWATCHES[0]);
  const [wearerDraft, setWearerDraft] = useState(false);
  const [archivedDraft, setArchivedDraft] = useState(false);
  const [modalVoiceFile, setModalVoiceFile] = useState<File | null>(null);
  const [savingProfile, setSavingProfile] = useState(false);

  // Inline Voiceprint Mic / Upload state inside Person Detail
  const [inlineRecording, setInlineRecording] = useState(false);
  const [inlineRecSec, setInlineRecSec] = useState(0);
  const [uploadingVoice, setUploadingVoice] = useState(false);
  const inlineRecRef = useRef<MediaRecorder | null>(null);
  const inlineTimerRef = useRef<number | null>(null);

  const reloadPeople = async (preferredName?: string) => {
    const res = await apiFetch<PeopleHubPayload>(`/api/personal/people${demoMode ? '?demo=1' : ''}`);
    setData(res);
    if (preferredName) {
      setSelectedName(preferredName);
    } else if (!selectedName && res.people.length > 0) {
      const firstActive = res.people.find((p) => !p.archived && Boolean(p.comm_rule)) || res.people.find((p) => !p.archived) || res.people[0];
      if (firstActive) setSelectedName(firstActive.name);
    }
  };

  useEffect(() => {
    setLoading(true);
    apiFetch<PeopleHubPayload>(`/api/personal/people${demoMode ? '?demo=1' : ''}`)
      .then((res) => {
        setData(res);
        const defaultTarget =
          res.people.find((p) => !p.archived && Boolean(p.comm_rule)) ||
          res.people.find((p) => !p.archived) ||
          res.people[0];
        if (defaultTarget) setSelectedName(defaultTarget.name);
      })
      .catch(() => {})
      .finally(() => setLoading(false));
    return () => {
      if (inlineRecRef.current?.state === 'recording') inlineRecRef.current.stop();
      if (inlineTimerRef.current) window.clearInterval(inlineTimerRef.current);
    };
  }, [demoMode]);

  const people = data?.people || [];
  const activeRoster = useMemo(() => people.filter((p) => !p.archived), [people]);
  const archivedRoster = useMemo(() => people.filter((p) => Boolean(p.archived)), [people]);
  const groups = useMemo(
    () => Array.from(new Set(activeRoster.map((p) => p.group).filter(Boolean))),
    [activeRoster]
  );

  const visiblePeople = useMemo(() => {
    const base =
      groupFilter === 'archived'
        ? archivedRoster
        : groupFilter === 'all'
        ? activeRoster
        : activeRoster.filter((p) => p.group === groupFilter);
    const q = rosterQuery.trim().toLowerCase();
    if (!q) return base;
    return base.filter((p) => {
      const hay = [p.name, p.group, p.role, p.org || '', p.comm_rule, ...(p.tags || []), ...(p.notes || [])]
        .join(' ')
        .toLowerCase();
      return hay.includes(q);
    });
  }, [activeRoster, archivedRoster, groupFilter, rosterQuery]);

  const activePerson: PersonProfileItem | undefined =
    visiblePeople.find((p) => p.name === selectedName) ||
    (groupFilter !== 'archived' ? activeRoster.find((p) => p.name === selectedName) : archivedRoster.find((p) => p.name === selectedName)) ||
    visiblePeople[0] ||
    activeRoster[0] ||
    people[0];

  const exampleDraft = activePerson ? getContextualExampleDraft(activePerson) : null;

  const openCreateModal = () => {
    setEditorMode('create');
    setPrevNameDraft('');
    setNameDraft('');
    setGroupDraft(groupFilter !== 'all' && groupFilter !== 'archived' ? groupFilter : '同学 / 协作');
    setRoleDraft('');
    setOrgDraft('');
    setTagsDraft('');
    setCommRuleDraft('');
    setNotesDraft('');
    setColorDraft(PERSON_COLOR_SWATCHES[people.length % PERSON_COLOR_SWATCHES.length]);
    setWearerDraft(false);
    setArchivedDraft(false);
    setModalVoiceFile(null);
    setEditorOpen(true);
  };

  const openEditModal = (p: PersonProfileItem) => {
    setEditorMode('edit');
    setPrevNameDraft(p.name);
    setNameDraft(p.name);
    setGroupDraft(p.group || '协作联系人');
    setRoleDraft(p.role || '');
    setOrgDraft(p.org || '');
    setTagsDraft((p.tags || []).join('，'));
    setCommRuleDraft(p.comm_rule || '');
    setNotesDraft((p.notes || []).join('\n'));
    setColorDraft(p.color || PERSON_COLOR_SWATCHES[0]);
    setWearerDraft(Boolean(p.is_wearer));
    setArchivedDraft(Boolean(p.archived));
    setModalVoiceFile(null);
    setEditorOpen(true);
  };

  const handleSavePersonProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanName = nameDraft.trim();
    if (!cleanName) {
      onToast('请填写人物姓名或称呼');
      return;
    }
    const parsedTags = tagsDraft
      .split(/[,，;；\s]+/)
      .map((t) => t.trim())
      .filter(Boolean);
    const parsedNotes = notesDraft
      .split(/\r?\n/)
      .map((n) => n.replace(/^[-•*]\s*/, '').trim())
      .filter(Boolean);

    setSavingProfile(true);
    try {
      if (demoMode) {
        setData((prev) => {
          const list = prev?.people || [];
          const existingIdx = list.findIndex((x) => x.name === (prevNameDraft || cleanName));
          const updatedItem: PersonProfileItem =
            existingIdx >= 0
              ? {
                  ...list[existingIdx],
                  name: cleanName,
                  group: groupDraft.trim() || '协作联系人',
                  role: roleDraft.trim(),
                  org: orgDraft.trim(),
                  tags: parsedTags,
                  comm_rule: commRuleDraft.trim(),
                  notes: parsedNotes,
                  color: colorDraft,
                  is_wearer: wearerDraft,
                  archived: archivedDraft,
                  has_voiceprint: list[existingIdx].has_voiceprint || Boolean(modalVoiceFile),
                  sample_count: list[existingIdx].sample_count + (modalVoiceFile ? 1 : 0),
                }
              : {
                  id: `demo_person_${Date.now()}`,
                  name: cleanName,
                  group: groupDraft.trim() || '协作联系人',
                  role: roleDraft.trim(),
                  org: orgDraft.trim(),
                  tags: parsedTags,
                  comm_rule: commRuleDraft.trim(),
                  notes: parsedNotes,
                  color: colorDraft,
                  is_wearer: wearerDraft,
                  archived: archivedDraft,
                  speaker_id: modalVoiceFile ? `spk_demo_${Date.now()}` : null,
                  has_voiceprint: Boolean(modalVoiceFile),
                  prototype_count: modalVoiceFile ? 1 : 0,
                  sample_count: modalVoiceFile ? 1 : 0,
                  utterance_count: 0,
                  last_record_date: '',
                  related_cards: [],
                };
          const nextPeople =
            existingIdx >= 0
              ? list.map((it, i) => (i === existingIdx ? updatedItem : it))
              : [updatedItem, ...list];
          return { people: nextPeople, all_commitments: prev?.all_commitments || [] };
        });
        setSelectedName(cleanName);
        setEditorOpen(false);
        onToast(editorMode === 'create' ? `已新建人物档案「${cleanName}」（演示预览）` : `已更新「${cleanName}」档案（演示预览）`);
        return;
      }

      // 1. If user also attached a voiceprint audio sample in the modal, enroll speaker first
      let enrolledSpeakerId = activePerson?.name === prevNameDraft ? activePerson?.speaker_id || '' : '';
      if (modalVoiceFile) {
        const fd = new FormData();
        fd.append('name', cleanName);
        fd.append('role', roleDraft.trim());
        fd.append('comm_note', commRuleDraft.trim());
        fd.append('is_wearer', wearerDraft ? '1' : '0');
        fd.append('sample_file', modalVoiceFile);
        const spkRes = await apiFetch<{ speaker: Speaker; speakers: Speaker[] }>('/api/speakers', {
          method: 'POST',
          body: fd,
        });
        if (spkRes.speaker?.id) enrolledSpeakerId = spkRes.speaker.id;
        onSpeakersUpdated?.(spkRes.speakers);
      }

      // 2. Upsert full person profile & sync speaker metadata
      const res = await apiFetch<{ people_hub: PeopleHubPayload; speakers: Speaker[] }>('/api/personal/people', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: cleanName,
          prev_name: editorMode === 'edit' ? prevNameDraft : '',
          group: groupDraft.trim() || '协作联系人',
          role: roleDraft.trim(),
          org: orgDraft.trim(),
          comm_rule: commRuleDraft.trim(),
          notes: parsedNotes,
          tags: parsedTags,
          color: colorDraft,
          speaker_id: enrolledSpeakerId || '',
          is_wearer: wearerDraft,
          archived: archivedDraft,
        }),
      });
      setData(res.people_hub);
      if (res.speakers) onSpeakersUpdated?.(res.speakers);
      setSelectedName(cleanName);
      if (archivedDraft && groupFilter !== 'archived') {
        setGroupFilter('archived');
      }
      setEditorOpen(false);
      onToast(editorMode === 'create' ? `已新建人物档案「${cleanName}」` : `已保存「${cleanName}」的人物资料`);
    } catch (err: any) {
      onToast(`保存失败：${err.message}`);
    } finally {
      setSavingProfile(false);
    }
  };

  const handleToggleArchive = async (person: PersonProfileItem, nextArchived: boolean) => {
    try {
      if (demoMode) {
        setData((prev) =>
          prev
            ? {
                ...prev,
                people: prev.people.map((p) => (p.name === person.name ? { ...p, archived: nextArchived } : p)),
              }
            : prev
        );
        if (nextArchived && groupFilter !== 'archived') {
          const nextCandidate = activeRoster.find((p) => p.name !== person.name);
          if (nextCandidate) setSelectedName(nextCandidate.name);
        }
        onToast(nextArchived ? `已归档「${person.name}」（演示预览）` : `已恢复「${person.name}」至在用（演示预览）`);
        return;
      }
      const res = await apiFetch<{ people_hub: PeopleHubPayload; speakers: Speaker[] }>('/api/personal/people/archive', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: person.name,
          archived: nextArchived,
          group: person.group,
          role: person.role,
          comm_rule: person.comm_rule,
          notes: person.notes,
          color: person.color,
        }),
      });
      setData(res.people_hub);
      if (res.speakers) onSpeakersUpdated?.(res.speakers);
      if (nextArchived && groupFilter !== 'archived') {
        const nextCandidate = res.people_hub.people.find((p) => !p.archived && p.name !== person.name);
        if (nextCandidate) setSelectedName(nextCandidate.name);
      } else if (!nextArchived && groupFilter === 'archived') {
        setGroupFilter('all');
        setSelectedName(person.name);
      }
      onToast(nextArchived ? `已将「${person.name}」移入归档库` : `已将「${person.name}」恢复至在用列表`);
    } catch (err: any) {
      onToast(`操作失败：${err.message}`);
    }
  };

  const enrollVoiceBlobForPerson = async (person: PersonProfileItem, sample: Blob | File, filename?: string) => {
    if (demoMode) {
      setData((prev) =>
        prev
          ? {
              ...prev,
              people: prev.people.map((p) =>
                p.name === person.name
                  ? {
                      ...p,
                      speaker_id: p.speaker_id || `spk_demo_${Date.now()}`,
                      has_voiceprint: true,
                      prototype_count: Math.min(4, (p.prototype_count || 0) + 1),
                      sample_count: (p.sample_count || 0) + 1,
                    }
                  : p
              ),
            }
          : prev
      );
      onToast(`已将声纹样本并入「${person.name}」档案（演示预览）`);
      return;
    }

    setUploadingVoice(true);
    try {
      const fd = new FormData();
      fd.append('name', person.name);
      fd.append('role', person.role || '');
      fd.append('comm_note', person.comm_rule || '');
      fd.append('is_wearer', person.is_wearer ? '1' : '0');
      if (filename) fd.append('sample_file', sample, filename);
      else fd.append('sample_file', sample);

      const spkRes = await apiFetch<{ speaker: Speaker; speakers: Speaker[] }>('/api/speakers', {
        method: 'POST',
        body: fd,
      });
      onSpeakersUpdated?.(spkRes.speakers);
      await reloadPeople(person.name);
      onToast(`已提取 192 维声纹并归入「${person.name}」档案`);
    } catch (err: any) {
      onToast(`声纹录入失败：${err.message}`);
    } finally {
      setUploadingVoice(false);
    }
  };

  const toggleInlineMicForPerson = async (person: PersonProfileItem) => {
    if (inlineRecording && inlineRecRef.current) {
      inlineRecRef.current.stop();
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const chunks: BlobPart[] = [];
      const rec = new MediaRecorder(stream);
      inlineRecRef.current = rec;
      setInlineRecording(true);
      setInlineRecSec(0);
      const t0 = Date.now();
      inlineTimerRef.current = window.setInterval(() => {
        setInlineRecSec(Math.floor((Date.now() - t0) / 1000));
      }, 250);

      rec.ondataavailable = (e) => {
        if (e.data.size > 0) chunks.push(e.data);
      };
      rec.onstop = () => {
        const blob = new Blob(chunks, { type: rec.mimeType || 'audio/webm' });
        setInlineRecording(false);
        if (inlineTimerRef.current) window.clearInterval(inlineTimerRef.current);
        stream.getTracks().forEach((t) => t.stop());
        if (blob.size > 512) {
          void enrollVoiceBlobForPerson(person, blob, `enroll_${Date.now()}.webm`);
        }
      };
      rec.start();
    } catch (err: any) {
      onToast(`无法调用麦克风：${err.message}`);
    }
  };

  const handleUnbindVoiceprint = async (person: PersonProfileItem) => {
    if (!person.speaker_id) return;
    if (demoMode) {
      setData((prev) =>
        prev
          ? {
              ...prev,
              people: prev.people.map((p) =>
                p.name === person.name
                  ? { ...p, speaker_id: null, has_voiceprint: false, sample_count: 0, prototype_count: 0 }
                  : p
              ),
            }
          : prev
      );
      onToast(`已移除「${person.name}」的声纹样本（人物文字档案已保留）`);
      return;
    }
    try {
      // Ensure text profile is persisted in people_profiles first so removing speaker row doesn't lose dossier!
      await apiFetch('/api/personal/people', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: person.name,
          group: person.group,
          role: person.role,
          org: person.org || '',
          comm_rule: person.comm_rule,
          notes: person.notes,
          tags: person.tags || [],
          color: person.color,
          speaker_id: '',
          is_wearer: Boolean(person.is_wearer),
          archived: Boolean(person.archived),
        }),
      });
      const res = await apiFetch<{ speakers: Speaker[]; undo_token?: string }>(
        `/api/speakers/${encodeURIComponent(person.speaker_id)}`,
        { method: 'DELETE' }
      );
      onSpeakersUpdated?.(res.speakers);
      await reloadPeople(person.name);
      if (onUndoableAction) {
        onUndoableAction(`已解绑「${person.name}」的声纹样本（文字档案仍保留）`, res.undo_token);
      } else {
        onToast(`已解绑「${person.name}」的声纹样本`);
      }
    } catch (err: any) {
      onToast(`解绑声纹失败：${err.message}`);
    }
  };

  const runTranslate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activePerson || !rawDraft.trim()) return;
    setTranslating(true);
    try {
      const res = await apiFetch<{ message: string; key_adjustment: string }>('/api/personal/people/translate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          person_name: activePerson.name,
          comm_rule: activePerson.comm_rule,
          role_desc: [activePerson.role, activePerson.org].filter(Boolean).join(' · '),
          raw_tech_note: rawDraft,
        }),
      });
      setTranslatedMsg(res.message);
      setAdjustNote(res.key_adjustment);
    } catch (err: any) {
      onToast(`改写失败：${err.message}`);
    } finally {
      setTranslating(false);
    }
  };

  const voiceCount = useMemo(
    () => activeRoster.filter((p) => p.has_voiceprint || p.sample_count > 0).length,
    [activeRoster]
  );

  return (
    <div className="mx-auto max-w-[1120px] px-5 sm:px-10 pt-7 pb-16 space-y-6">
      {/* Header + Primary Create & Voiceprint Overview Actions */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="text-display text-[var(--ink-primary)]">人物与声纹档案</h1>
            <span className="rounded-full bg-[var(--accent-tint)] px-2.5 py-0.5 text-[12px] font-medium text-[var(--accent-ink)]">
              在用 {activeRoster.length} · 已录声纹 {voiceCount}
            </span>
          </div>
          <p className="text-[13px] text-[var(--ink-tertiary)] mt-1">
            将长期声纹识别、人物背景备忘与汇报转译合为一处，支持随时新增、编辑资料与归档封存
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={onOpenVoiceprintModal}
            className="btn-secondary !h-8 !text-[12px]"
            title="查看全局声学多原型聚类矩阵"
          >
            <AudioWaveform className="w-3.5 h-3.5" />
            <span>声纹总览表</span>
          </button>
          <button
            type="button"
            onClick={openCreateModal}
            className="btn-primary !h-8 !px-3.5 !text-[12px]"
          >
            <UserPlus className="w-3.5 h-3.5" />
            <span>新建人物建档</span>
          </button>
        </div>
      </div>

      {/* Group & Archive Filter Strip + Quick Search */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5">
          {[
            { id: 'all', label: `在用全部 (${activeRoster.length})` },
            ...groups.map((g) => ({
              id: g,
              label: `${g} (${activeRoster.filter((p) => p.group === g).length})`,
            })),
            { id: 'archived', label: `已归档 (${archivedRoster.length})` },
          ].map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setGroupFilter(tab.id)}
              className={`h-7 rounded-lg px-2.5 text-[12px] inline-flex items-center gap-1 transition-colors cursor-pointer ${
                groupFilter === tab.id
                  ? 'bg-[var(--surface-selected)] text-[var(--ink-primary)] font-semibold shadow-[inset_0_0_0_1px_var(--line-strong)]'
                  : 'text-[var(--ink-tertiary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink-primary)]'
              }`}
            >
              {tab.id === 'archived' && <Archive className="w-3 h-3 opacity-75" />}
              <span>{tab.label}</span>
            </button>
          ))}
        </div>

        <div className="relative w-full sm:w-60">
          <Search className="w-3.5 h-3.5 text-[var(--ink-tertiary)] absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="search"
            value={rosterQuery}
            onChange={(e) => setRosterQuery(e.target.value)}
            placeholder="筛选姓名、角色、标签…"
            className="w-full h-8 rounded-xl bg-[var(--surface-1)] border border-[var(--line)] pl-8 pr-3 text-[12px] text-[var(--ink-primary)] placeholder:text-[var(--ink-4)] focus:outline-none focus:border-[var(--accent)]"
          />
        </div>
      </div>

      {loading ? (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 animate-pulse">
          <div className="lg:col-span-5 h-80 rounded-2xl bg-[var(--surface-1)]" />
          <div className="lg:col-span-7 h-80 rounded-2xl bg-[var(--surface-1)]" />
        </div>
      ) : visiblePeople.length === 0 ? (
        <div className="dt-glass-card p-8 text-center space-y-3">
          <div className="text-[15px] font-semibold text-[var(--ink-primary)]">
            {groupFilter === 'archived'
              ? '归档库暂无封存人物'
              : rosterQuery.trim()
              ? `未找到匹配「${rosterQuery}」的人物档案`
              : '尚未建立人物与声纹档案'}
          </div>
          <p className="text-[13px] text-[var(--ink-tertiary)] max-w-md mx-auto">
            {groupFilter === 'archived'
              ? '暂时不需要展示在常用列表中的历史访谈对象或往期课程讲师，可在其档案卡片右上角点「归档」移入此处，声纹与历史原声关联仍完整保留。'
              : '新建人物档案后可同步绑定 5 秒声纹样本、记录相处细节与汇报偏好，后续录音分轨会自动认出对方。'}
          </p>
          {groupFilter !== 'archived' && !rosterQuery.trim() && (
            <button type="button" onClick={openCreateModal} className="btn-primary mt-1">
              <UserPlus className="w-3.5 h-3.5" />
              <span>创建第一位人物档案</span>
            </button>
          )}
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          {/* Left Roster */}
          <div className="lg:col-span-5 dt-glass-card p-2 space-y-1 max-h-[76dvh] overflow-y-auto thin-scroll">
            {visiblePeople.map((p) => {
              const active = activePerson?.name === p.name;
              const hasVp = Boolean(p.has_voiceprint || p.sample_count > 0);
              return (
                <button
                  key={p.name}
                  type="button"
                  onClick={() => {
                    setSelectedName(p.name);
                    setTranslatedMsg('');
                  }}
                  className={`w-full text-left rounded-xl px-3 py-3 transition-all cursor-pointer ${
                    active ? 'bg-[var(--surface-raised)] shadow-[var(--shadow-card)]' : 'hover:bg-[var(--surface-hover)]'
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-start gap-2.5 min-w-0">
                      <span
                        className="mt-0.5 w-8 h-8 rounded-full text-white text-[13px] font-bold flex items-center justify-center shrink-0 shadow-sm"
                        style={{ backgroundColor: p.color }}
                      >
                        {p.name.slice(0, 1)}
                      </span>
                      <div className="min-w-0">
                        <div className="text-[14px] font-semibold text-[var(--ink-primary)] flex flex-wrap items-center gap-1.5">
                          <span className="truncate">{p.name}</span>
                          {p.is_wearer && (
                            <span className="rounded-md bg-[var(--accent-tint)] text-[var(--accent-ink)] px-1.5 py-0.2 text-[10px] font-medium">
                              佩戴者
                            </span>
                          )}
                          {p.archived && (
                            <span className="rounded-md bg-[var(--surface-1)] text-[var(--ink-tertiary)] px-1.5 py-0.2 text-[10px]">
                              已归档
                            </span>
                          )}
                        </div>
                        <div className="mt-0.5 text-[12px] text-[var(--ink-tertiary)] truncate">
                          {[p.group, p.role || '协作联系人', p.org].filter(Boolean).join(' · ')}
                        </div>
                      </div>
                    </div>

                    <div className="flex flex-col items-end gap-1 shrink-0">
                      {hasVp ? (
                        <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/12 text-emerald-700 dark:text-emerald-300 px-2 py-0.5 text-[11px] font-medium">
                          <AudioWaveform className="w-3 h-3" />
                          <span>声纹 {p.sample_count || 1}</span>
                        </span>
                      ) : (
                        <span className="rounded-full bg-[var(--surface-1)] text-[var(--ink-4)] px-2 py-0.5 text-[11px]">
                          待录声纹
                        </span>
                      )}
                      {p.utterance_count > 0 && (
                        <span className="font-mono-tabular text-[11px] text-[var(--ink-tertiary)]">
                          {p.utterance_count} 句原声
                        </span>
                      )}
                    </div>
                  </div>

                  {(p.tags && p.tags.length > 0) && (
                    <div className="mt-2 pl-[42px] flex flex-wrap gap-1">
                      {p.tags.slice(0, 4).map((t, idx) => (
                        <span
                          key={idx}
                          className="rounded-md bg-[var(--surface-1)] px-1.5 py-0.5 text-[11px] text-[var(--ink-secondary)]"
                        >
                          #{t}
                        </span>
                      ))}
                    </div>
                  )}

                  {p.comm_rule && (
                    <div className="mt-1.5 pl-[42px] text-[12.5px] leading-5 text-[var(--ink-secondary)] line-clamp-2">
                      <span className="text-[var(--ink-tertiary)]">准则：</span>
                      {p.comm_rule}
                    </div>
                  )}
                </button>
              );
            })}
          </div>

          {/* Right Detail: 1) Dossier & Notes + Edit/Archive, 2) Merged Voiceprint Card, 3) Report Translator, 4) Related Records */}
          <div className="lg:col-span-7 space-y-4">
            {activePerson && (
              <>
                {/* 1. 人物核心建档卡片 */}
                <section className="dt-glass-card p-5 sm:p-6 space-y-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="flex items-center gap-3.5 min-w-0">
                      <span
                        className="w-11 h-11 rounded-2xl text-white text-[17px] font-bold flex items-center justify-center shrink-0 shadow-sm"
                        style={{ backgroundColor: activePerson.color }}
                      >
                        {activePerson.name.slice(0, 1)}
                      </span>
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <h2 className="text-[18px] font-semibold text-[var(--ink-primary)]">
                            {activePerson.name}
                          </h2>
                          <span className="rounded-md bg-[var(--surface-1)] px-2 py-0.5 text-[11px] font-medium text-[var(--ink-secondary)]">
                            {activePerson.group || '协作联系人'}
                          </span>
                          {activePerson.is_wearer && (
                            <span className="rounded-md bg-[var(--accent-tint)] px-2 py-0.5 text-[11px] font-medium text-[var(--accent-ink)]">
                              佩戴者本人
                            </span>
                          )}
                          {activePerson.archived && (
                            <span className="rounded-md bg-[var(--warn-tint)] px-2 py-0.5 text-[11px] font-medium text-[var(--warn)]">
                              已归档
                            </span>
                          )}
                        </div>
                        <div className="mt-0.5 text-[13px] text-[var(--ink-secondary)] flex flex-wrap items-center gap-x-2 gap-y-0.5">
                          <span>{activePerson.role || '尚未填写具体角色职务'}</span>
                          {activePerson.org && (
                            <>
                              <span className="text-[var(--ink-4)]">·</span>
                              <span className="inline-flex items-center gap-1 text-[var(--ink-tertiary)]">
                                <Building2 className="w-3 h-3" />
                                {activePerson.org}
                              </span>
                            </>
                          )}
                          {activePerson.last_record_date && (
                            <>
                              <span className="text-[var(--ink-4)]">·</span>
                              <span className="font-mono-tabular text-[12px] text-[var(--ink-tertiary)]">
                                最近同框 {activePerson.last_record_date}
                              </span>
                            </>
                          )}
                        </div>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                      {onOpenSearchWithQuery && (
                        <button
                          type="button"
                          onClick={() => onOpenSearchWithQuery(activePerson.name)}
                          className="btn-secondary !h-7 !px-2.5 !text-[12px]"
                        >
                          <Search className="w-3.5 h-3.5" />
                          <span>搜原话</span>
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => openEditModal(activePerson)}
                        className="btn-secondary !h-7 !px-2.5 !text-[12px]"
                      >
                        <Edit3 className="w-3.5 h-3.5" />
                        <span>编辑资料</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => handleToggleArchive(activePerson, !activePerson.archived)}
                        className="btn-ghost !h-7 !px-2.5 !text-[12px] !text-[var(--ink-secondary)] hover:!text-[var(--ink-primary)]"
                        title={activePerson.archived ? '恢复至在用人物列表' : '归档此人物（保留声纹与历史关联）'}
                      >
                        {activePerson.archived ? (
                          <>
                            <ArchiveRestore className="w-3.5 h-3.5" />
                            <span>恢复在用</span>
                          </>
                        ) : (
                          <>
                            <Archive className="w-3.5 h-3.5" />
                            <span>归档</span>
                          </>
                        )}
                      </button>
                    </div>
                  </div>

                  {activePerson.tags && activePerson.tags.length > 0 && (
                    <div className="relative z-10 flex flex-wrap items-center gap-1.5">
                      {activePerson.tags.map((tag, idx) => (
                        <span
                          key={idx}
                          className="inline-flex items-center gap-1 rounded-full bg-[var(--surface-1)] px-2.5 py-0.5 text-[12px] text-[var(--ink-secondary)]"
                        >
                          <Tag className="w-3 h-3 text-[var(--ink-tertiary)]" />
                          <span>{tag}</span>
                        </span>
                      ))}
                    </div>
                  )}

                  <div className="pt-3 border-t border-[var(--line)] space-y-3 text-[13px]">
                    <div className="grid grid-cols-[68px_minmax(0,1fr)] gap-2.5 items-start">
                      <CuteWordSticker text="准则" tone="accent" compact />
                      <p className="text-[var(--ink-primary)] leading-[22px] pt-0.5">
                        {activePerson.comm_rule || (
                          <span className="text-[var(--ink-tertiary)]">
                            尚未设置专属沟通偏好，点击右上角「编辑资料」可补充汇报侧重点与禁忌词
                          </span>
                        )}
                      </p>
                    </div>

                    <div className="grid grid-cols-[68px_minmax(0,1fr)] gap-2.5 items-start">
                      <CuteWordSticker text="备忘" tone="amber" compact />
                      {activePerson.notes && activePerson.notes.length > 0 ? (
                        <ul className="space-y-1 text-[var(--ink-secondary)] leading-[22px] pt-0.5 list-disc pl-4">
                          {activePerson.notes.map((n, idx) => (
                            <li key={idx}>{n}</li>
                          ))}
                        </ul>
                      ) : (
                        <p className="text-[var(--ink-tertiary)] leading-[22px] pt-0.5">
                          暂无长期备忘，可在「编辑资料」中记录对方的负责范围、出题习惯或协作约定
                        </p>
                      )}
                    </div>
                  </div>
                </section>

                {/* 2. 内置声纹声学档案模块（声纹直接并入人物建档！） */}
                <section className="dt-glass-card p-5 sm:p-6 space-y-3.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <AudioWaveform className="w-4 h-4 text-[var(--accent)]" />
                      <h3 className="dt-section-title">声纹声学档案</h3>
                      {activePerson.has_voiceprint || activePerson.sample_count > 0 ? (
                        <span className="rounded-full bg-emerald-500/14 text-emerald-700 dark:text-emerald-300 px-2.5 py-0.5 text-[11px] font-medium">
                          ERes2NetV2 · {activePerson.prototype_count || 1} 原型 · {activePerson.sample_count || 1} 样本
                        </span>
                      ) : (
                        <span className="rounded-full bg-[var(--surface-1)] text-[var(--ink-tertiary)] px-2.5 py-0.5 text-[11px]">
                          待录入声纹
                        </span>
                      )}
                    </div>

                    {activePerson.speaker_id && (
                      <button
                        type="button"
                        onClick={() => handleUnbindVoiceprint(activePerson)}
                        className="btn-ghost !h-7 !px-2 !text-[12px] !text-[var(--ink-tertiary)] hover:!text-[var(--danger)]"
                        title="移除绑定的声纹样本（5 秒内可撤销，人物文字档案保留）"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                        <span>解绑声纹</span>
                      </button>
                    )}
                  </div>

                  <p className="text-[12.5px] leading-5 text-[var(--ink-secondary)]">
                    {activePerson.has_voiceprint || activePerson.sample_count > 0
                      ? `已累计命中 ${activePerson.utterance_count} 句课堂/日常原声（负向排斥样本 ${activePerson.negative_count || 0} 条）。可随时追加不同环境下的清晰语音，扩充最多 4 个声学子中心。`
                      : `当前仅有文字建档，尚未采集「${activePerson.name}」的声纹。现场读 5 秒或上传一段 TA 的清晰音频即可完成声纹并档。`}
                  </p>

                  <div className="flex flex-wrap items-center gap-2 pt-0.5">
                    <button
                      type="button"
                      disabled={uploadingVoice}
                      onClick={() => toggleInlineMicForPerson(activePerson)}
                      className={`h-8 rounded-xl px-3 inline-flex items-center gap-1.5 text-[12px] font-medium transition-colors cursor-pointer ${
                        inlineRecording
                          ? 'bg-[var(--danger)] text-white shadow-sm'
                          : 'bg-[var(--surface-1)] hover:bg-[var(--surface-hover)] text-[var(--ink-primary)] border border-[var(--line)]'
                      }`}
                    >
                      {uploadingVoice ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      ) : (
                        <Mic className="w-3.5 h-3.5" />
                      )}
                      <span>
                        {inlineRecording
                          ? `录制中 ${inlineRecSec}s · 点击完成入档`
                          : activePerson.has_voiceprint || activePerson.sample_count > 0
                          ? '麦克风补录 5 秒样本'
                          : '麦克风读 5 秒录声纹'}
                      </span>
                    </button>

                    <label className="h-8 rounded-xl px-3 inline-flex items-center gap-1.5 text-[12px] font-medium bg-[var(--surface-1)] hover:bg-[var(--surface-hover)] text-[var(--ink-secondary)] hover:text-[var(--ink-primary)] border border-[var(--line)] cursor-pointer transition-colors">
                      <Upload className="w-3.5 h-3.5" />
                      <span>{uploadingVoice ? '提取 192 维特征中…' : '上传音频片段提声纹'}</span>
                      <input
                        type="file"
                        accept="audio/*"
                        disabled={uploadingVoice}
                        onChange={(e) => {
                          const f = e.target.files?.[0];
                          if (f) void enrollVoiceBlobForPerson(activePerson, f);
                          e.currentTarget.value = '';
                        }}
                        className="sr-only"
                      />
                    </label>
                  </div>
                </section>

                {/* 3. 按人物背景改写汇报 */}
                <section className="dt-glass-card p-5 sm:p-6 space-y-4">
                  <div>
                    <h3 className="dt-section-title">给{activePerson.name}写汇报</h3>
                    <p className="text-[13px] leading-5 text-[var(--ink-secondary)] mt-1">
                      {activePerson.comm_rule || '自动按对方角色去掉专业术语，只保留直观现象、结果与下一步时间点'}
                    </p>
                  </div>

                  <form onSubmit={runTranslate} className="space-y-3">
                    <textarea
                      rows={4}
                      value={rawDraft}
                      onChange={(e) => setRawDraft(e.target.value)}
                      placeholder="粘贴工程记录或周报草稿…"
                      className="w-full rounded-xl bg-[var(--surface-1)] border border-[var(--line)] focus:bg-[var(--surface-raised)] focus:border-[var(--accent)] px-3.5 py-2.5 text-[14px] leading-[24px] text-[var(--ink-primary)] placeholder:text-[var(--ink-4)] focus:outline-none resize-none transition-colors"
                    />
                    <div className="flex items-center justify-between gap-2">
                      {exampleDraft && (
                        <button
                          type="button"
                          onClick={() => setRawDraft(exampleDraft.text)}
                          className="btn-ghost !h-7 -ml-2 !text-[12px] !text-[var(--ink-secondary)]"
                        >
                          {exampleDraft.label}
                        </button>
                      )}
                      <button
                        type="submit"
                        disabled={translating || !rawDraft.trim()}
                        className="btn-primary ml-auto"
                      >
                        {translating ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
                        <span>按 TA 的背景改写</span>
                      </button>
                    </div>
                  </form>

                  {translatedMsg && (
                    <div className="dt-quote space-y-2">
                      <div className="flex items-center justify-between text-[12px] text-[var(--ink-tertiary)]">
                        <span className="font-semibold">{adjustNote}</span>
                        <button
                          type="button"
                          onClick={async () => {
                            await navigator.clipboard.writeText(translatedMsg);
                            onToast('已复制改写后的消息');
                          }}
                          className="inline-flex items-center gap-1 font-semibold hover:underline cursor-pointer"
                        >
                          <Copy className="w-3 h-3" />
                          <span>复制消息</span>
                        </button>
                      </div>
                      <p className="text-[15px] leading-[26px] text-[var(--ink-primary)] whitespace-pre-line">{translatedMsg}</p>
                    </div>
                  )}
                </section>

                {/* 4. 关联录音卡片记录 */}
                <section className="dt-glass-card p-5 sm:p-6 space-y-2.5">
                  <h3 className="dt-section-title">关联承诺与原声卡片</h3>
                  {activePerson.related_cards.length === 0 ? (
                    <div className="text-[13px] text-[var(--ink-tertiary)]">
                      暂未检索到关联的口头承诺或核查卡片
                    </div>
                  ) : (
                    <div className="divide-y divide-[var(--line)]">
                      {activePerson.related_cards.map((c) => (
                        <button
                          key={c.id}
                          type="button"
                          onClick={() => onOpenSession(c.session_id, undefined, c.wall_time)}
                          className="w-full text-left py-2.5 first:pt-1 last:pb-0.5 hover:opacity-85 text-[13px] cursor-pointer"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-semibold text-[var(--ink-primary)]">{c.title}</span>
                            <span className="font-mono-tabular text-[11px] text-[var(--ink-tertiary)] shrink-0">
                              {c.record_date} {c.wall_time}
                            </span>
                          </div>
                          <p className="mt-1 text-[var(--ink-secondary)] line-clamp-2">{c.body}</p>
                        </button>
                      ))}
                    </div>
                  )}
                </section>
              </>
            )}
          </div>
        </div>
      )}

      {/* Create / Edit Person Profile Modal */}
      <ModalShell
        open={editorOpen}
        onClose={() => setEditorOpen(false)}
        wide
        title={editorMode === 'create' ? '新建人物与声纹档案' : `编辑人物资料 · ${prevNameDraft}`}
        subtitle="修改姓名将自动同步关联的长期声纹库与历史录音说话人标记"
      >
        <form onSubmit={handleSavePersonProfile} className="space-y-4 text-[13px]">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
            <div>
              <label className="block text-[12px] font-medium text-[var(--ink-secondary)] mb-1">
                姓名 / 常用称呼 <span className="text-[var(--danger)]">*</span>
              </label>
              <input
                type="text"
                required
                value={nameDraft}
                onChange={(e) => setNameDraft(e.target.value)}
                placeholder="如：王教授 / 林工 / 陈主管"
                className="w-full rounded-xl bg-[var(--surface-1)] border border-[var(--line)] px-3 py-2 text-[13px] text-[var(--ink-primary)] focus:outline-none focus:border-[var(--accent)]"
              />
            </div>

            <div>
              <label className="block text-[12px] font-medium text-[var(--ink-secondary)] mb-1">归属分组</label>
              <input
                type="text"
                value={groupDraft}
                onChange={(e) => setGroupDraft(e.target.value)}
                placeholder="如：导师 / 课程"
                className="w-full rounded-xl bg-[var(--surface-1)] border border-[var(--line)] px-3 py-2 text-[13px] text-[var(--ink-primary)] focus:outline-none focus:border-[var(--accent)]"
              />
              <div className="mt-1.5 flex flex-wrap gap-1">
                {QUICK_GROUP_PRESETS.map((g) => (
                  <button
                    key={g}
                    type="button"
                    onClick={() => setGroupDraft(g)}
                    className={`rounded-md px-2 py-0.5 text-[11px] cursor-pointer transition-colors ${
                      groupDraft === g
                        ? 'bg-[var(--accent-tint)] text-[var(--accent-ink)] font-medium'
                        : 'bg-[var(--surface-1)] text-[var(--ink-tertiary)] hover:text-[var(--ink-primary)]'
                    }`}
                  >
                    {g}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <label className="block text-[12px] font-medium text-[var(--ink-secondary)] mb-1">角色 / 职务</label>
              <input
                type="text"
                value={roleDraft}
                onChange={(e) => setRoleDraft(e.target.value)}
                placeholder="如：专业课主讲讲师 / 生产车间主管"
                className="w-full rounded-xl bg-[var(--surface-1)] border border-[var(--line)] px-3 py-2 text-[13px] text-[var(--ink-primary)] focus:outline-none focus:border-[var(--accent)]"
              />
            </div>

            <div>
              <label className="block text-[12px] font-medium text-[var(--ink-secondary)] mb-1">所属单位 / 院系团队</label>
              <input
                type="text"
                value={orgDraft}
                onChange={(e) => setOrgDraft(e.target.value)}
                placeholder="如：机械工程学院 / 硬件研发组 / 制造车间"
                className="w-full rounded-xl bg-[var(--surface-1)] border border-[var(--line)] px-3 py-2 text-[13px] text-[var(--ink-primary)] focus:outline-none focus:border-[var(--accent)]"
              />
            </div>
          </div>

          <div>
            <label className="block text-[12px] font-medium text-[var(--ink-secondary)] mb-1">
              特征标签（逗号或空格分隔）
            </label>
            <input
              type="text"
              value={tagsDraft}
              onChange={(e) => setTagsDraft(e.target.value)}
              placeholder="如：全英授课，板书推导细，期末笔试出题人"
              className="w-full rounded-xl bg-[var(--surface-1)] border border-[var(--line)] px-3 py-2 text-[13px] text-[var(--ink-primary)] focus:outline-none focus:border-[var(--accent)]"
            />
          </div>

          <div>
            <label className="block text-[12px] font-medium text-[var(--ink-secondary)] mb-1">沟通与汇报准则</label>
            <input
              type="text"
              value={commRuleDraft}
              onChange={(e) => setCommRuleDraft(e.target.value)}
              placeholder="如：汇报只报直观现象与实测数据，不甩底层术语；数字必须经得起口算核对"
              className="w-full rounded-xl bg-[var(--surface-1)] border border-[var(--line)] px-3 py-2 text-[13px] text-[var(--ink-primary)] focus:outline-none focus:border-[var(--accent)]"
            />
          </div>

          <div>
            <label className="block text-[12px] font-medium text-[var(--ink-secondary)] mb-1">
              长期备忘录（每行一条，支持随时增删修改）
            </label>
            <textarea
              rows={4}
              value={notesDraft}
              onChange={(e) => setNotesDraft(e.target.value)}
              placeholder={'每行记录一条关键信息，例如：\n1. 第 14–15 周集中授课，考前重点看正交规范基与力矩三重积手算\n2. 提问时先用法语或英语说清受力参考系原点'}
              className="w-full rounded-xl bg-[var(--surface-1)] border border-[var(--line)] px-3 py-2 text-[13px] leading-[21px] text-[var(--ink-primary)] focus:outline-none focus:border-[var(--accent)] resize-y"
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-4 pt-1">
            <div className="flex items-center gap-2">
              <span className="text-[12px] text-[var(--ink-secondary)]">代表色：</span>
              {PERSON_COLOR_SWATCHES.map((c) => (
                <button
                  key={c}
                  type="button"
                  onClick={() => setColorDraft(c)}
                  aria-label={`选择代表色 ${c}`}
                  style={{ backgroundColor: c }}
                  className={`w-5 h-5 rounded-full transition-transform cursor-pointer flex items-center justify-center ${
                    colorDraft.toLowerCase() === c.toLowerCase()
                      ? 'scale-115 ring-2 ring-offset-2 ring-offset-[var(--surface-raised)] ring-[var(--ink-primary)]'
                      : 'opacity-80 hover:opacity-100'
                  }`}
                >
                  {colorDraft.toLowerCase() === c.toLowerCase() && <Check className="w-3 h-3 text-white stroke-[3]" />}
                </button>
              ))}
            </div>

            <div className="flex flex-wrap items-center gap-4 text-[12px] text-[var(--ink-secondary)]">
              <label className="inline-flex items-center gap-1.5 cursor-pointer">
                <input
                  type="checkbox"
                  checked={wearerDraft}
                  onChange={(e) => setWearerDraft(e.target.checked)}
                  className="rounded accent-[var(--accent)]"
                />
                <span>设为随身录音佩戴者本人</span>
              </label>

              <label className="inline-flex items-center gap-1.5 cursor-pointer">
                <input
                  type="checkbox"
                  checked={archivedDraft}
                  onChange={(e) => setArchivedDraft(e.target.checked)}
                  className="rounded accent-[var(--accent)]"
                />
                <span>归档封存</span>
              </label>
            </div>
          </div>

          {/* Optional one-step voiceprint sample attachment right in modal */}
          <div className="rounded-xl bg-[var(--surface-1)] border border-[var(--line)] px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2">
            <div className="text-[12px] text-[var(--ink-secondary)] flex items-center gap-2">
              <AudioWaveform className="w-4 h-4 text-[var(--accent)] shrink-0" />
              <span>
                {modalVoiceFile
                  ? `已选择声纹样本：${modalVoiceFile.name}`
                  : '可选：顺带附一段音频同步录入/更新 192 维声纹（保存后也可在详情页用麦克风读 5 秒录入）'}
              </span>
            </div>
            <label className="btn-secondary !h-7 !px-2.5 !text-[12px] cursor-pointer">
              <Upload className="w-3 h-3" />
              <span>{modalVoiceFile ? '更换音频' : '附带声纹音频'}</span>
              <input
                type="file"
                accept="audio/*"
                onChange={(e) => setModalVoiceFile(e.target.files?.[0] || null)}
                className="sr-only"
              />
            </label>
          </div>

          <div className="flex items-center justify-end gap-2 pt-3 border-t border-[var(--line)]">
            <button
              type="button"
              onClick={() => setEditorOpen(false)}
              className="btn-ghost !h-8 !px-3.5 !text-[12px]"
            >
              取消
            </button>
            <button
              type="submit"
              disabled={savingProfile}
              className="btn-primary !h-8 !px-4 !text-[12px]"
            >
              {savingProfile && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
              <span>{savingProfile ? '保存中…' : '保存人物档案'}</span>
            </button>
          </div>
        </form>
      </ModalShell>
    </div>
  );
};

/* ---------- 2. Pluggable Domain Interview Fact-Check Bench (Driven by Mod manifest.json) ---------- */
interface FdeBenchViewProps {
  modId?: string;
  demoMode?: boolean;
  onOpenSession: (sessionId: string, seekMs?: number, wallTimeHint?: string) => void;
  onToast: (msg: string) => void;
  onUndoableAction?: (message: string, undoToken?: string | null) => void;
}

function fmtWanYuan(yuan?: number): string {
  if (typeof yuan !== 'number' || !Number.isFinite(yuan)) return '—';
  if (Math.abs(yuan) >= 10000) return `${(yuan / 10000).toFixed(1)} 万`;
  return `¥${yuan.toLocaleString('zh-CN', { maximumFractionDigits: 0 })}`;
}

const StructuredEntityCard: React.FC<{ entity: any; query: string }> = ({ entity, query }) => {
  if (!entity || typeof entity !== 'object') return null;
  const cp = entity.copilot_card && typeof entity.copilot_card === 'object' ? entity.copilot_card : null;
  const products: any[] = Array.isArray(entity.products) ? entity.products : [];
  const issues: any[] = Array.isArray(entity.fde_issues) ? entity.fde_issues : [];
  const aftersales: any[] = Array.isArray(entity.aftersales_matches) ? entity.aftersales_matches : [];
  const erpParties: any[] = Array.isArray(entity.counterparties_erp_and_ar) ? entity.counterparties_erp_and_ar : [];
  const docs: any[] = Array.isArray(entity.archive_docs) ? entity.archive_docs : [];
  const csvs: any[] = Array.isArray(entity.raw_csv_tables) ? entity.raw_csv_tables : [];
  const localHits: any[] = Array.isArray(entity.local_transcript_hits) ? entity.local_transcript_hits : [];

  const hasAny =
    Boolean(cp?.QuickPitch || cp?.label) ||
    products.length > 0 ||
    issues.length > 0 ||
    aftersales.length > 0 ||
    erpParties.length > 0 ||
    docs.length > 0 ||
    csvs.length > 0 ||
    localHits.length > 0;

  if (!hasAny) {
    return (
      <div className="rounded-2xl border border-dashed border-[var(--border-hairline)] p-4 text-xs text-[var(--ink-secondary)]">
        当前数据源与本地录音记忆中暂未查到「<strong>{query}</strong>」的直接匹配记录。
      </div>
    );
  }

  return (
    <div className="rounded-2xl bg-[var(--surface-subtle)] p-4 space-y-3.5 text-xs">
      {localHits.length > 0 && (
        <div className="space-y-1.5">
          <div className="font-semibold text-[var(--ink-primary)]">本地历史录音原话命中 ({localHits.length})</div>
          {localHits.slice(0, 5).map((h, i) => (
            <div key={i} className="rounded-xl bg-[var(--surface-raised)] px-3 py-2 space-y-0.5">
              <div className="text-[11px] text-[var(--ink-tertiary)]">
                {h.record_date} · {h.session_title} · {h.speaker_name} [{h.wall_start}]
              </div>
              <div className="text-[var(--ink-primary)]">{h.text}</div>
            </div>
          ))}
        </div>
      )}
      {/* 1. Product Copilot QuickPitch */}
      {cp && (cp.label || cp.QuickPitch) && (
        <div className="rounded-xl border border-[var(--line)] bg-[var(--accent-tint)] p-3 space-y-1">
          <div className="font-bold text-[var(--accent-ink)]">{cp.label || query}</div>
          {cp.QuickPitch && <p className="text-[var(--ink-2)] leading-relaxed">{cp.QuickPitch}</p>}
          {cp.service_tips && <p className="text-[11px] text-[var(--ink-3)]">售后提示：{cp.service_tips}</p>}
        </div>
      )}

      {/* 2. Product Tier Pricing Table */}
      {products.length > 0 && (
        <div className="space-y-1.5">
          <div className="text-[11px] font-bold text-[var(--ink-3)]">主数据与三档阶梯报价 ({products.length})</div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
            {products.slice(0, 6).map((p, idx) => (
              <div
                key={idx}
                className="rounded-xl border border-[var(--line)] bg-[var(--surface-raised)] px-3 py-2 flex items-center justify-between gap-2"
              >
                <div className="min-w-0">
                  <div className="font-bold text-[var(--ink-1)] truncate">
                    {p.display_name || p.model_code}
                  </div>
                  <div className="text-[11px] text-[var(--ink-3)] truncate">
                    型号 {p.model_code}
                    {p.series_group ? ` · ${p.series_group}` : ''}
                  </div>
                </div>
                <div className="text-right font-mono-tabular text-[11px] shrink-0">
                  <div className="font-semibold text-[var(--accent-ink)]">
                    {Object.entries(p)
                      .filter(([k, v]) => k.endsWith('_yuan') && k !== 'retail_yuan' && typeof v === 'number' && v > 0)
                      .slice(0, 2)
                      .map(([k, v]) => `${k.replace('_yuan', '')} ¥${v}`)
                      .join(' / ') || '—'}
                  </div>
                  {p.retail_yuan ? <div className="text-[var(--ink-3)]">零售 ¥{p.retail_yuan}</div> : null}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* 3. FDE Field Contradictions & Workshop Issues */}
      {issues.length > 0 && (
        <div className="space-y-1.5">
          <div className="text-[11px] font-bold text-[var(--warn)] flex items-center gap-1">
            <AlertTriangle className="w-3.5 h-3.5" />
            <span>工作台已登记现场矛盾 / 待核事项 ({issues.length})</span>
          </div>
          <div className="space-y-1.5">
            {issues.slice(0, 4).map((iss, idx) => (
              <div
                key={idx}
                className="rounded-xl border border-[var(--line)] bg-[var(--warn-tint)] px-3 py-2 flex items-start justify-between gap-2"
              >
                <div className="text-[var(--ink-1)] leading-snug">
                  <span className="font-mono-tabular font-bold text-[var(--warn)] mr-1.5">
                    [{iss.issue_id}]
                  </span>
                  <span>{iss.title}</span>
                </div>
                {iss.status && (
                  <span className="shrink-0 rounded bg-[var(--surface-raised)] px-1.5 py-0.5 text-[11px] font-semibold text-[var(--warn)]">
                    {iss.status}
                  </span>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* 4. After-Sales RMA & Counterparties (Strictly distinguishing 客户 vs 工厂!) */}
      {(aftersales.length > 0 || erpParties.length > 0) && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {aftersales.length > 0 && (
            <div className="space-y-1">
              <div className="text-[11px] font-bold text-[var(--ink-3)]">
                售后退修往来明细（严格区分真客退与工厂转修）
              </div>
              <div className="space-y-1">
                {aftersales.slice(0, 4).map((a, idx) => (
                  <div
                    key={idx}
                    className="rounded-lg bg-[var(--surface-raised)] border border-[var(--line)] px-2.5 py-1.5 flex items-center justify-between gap-2"
                  >
                    <div className="min-w-0 flex items-center gap-1.5">
                      <span
                        className={`rounded px-1.5 py-0.5 text-[11px] font-semibold shrink-0 ${
                          a.party_kind === '工厂'
                            ? 'bg-[var(--surface-1)] text-[var(--ink-2)]'
                            : 'bg-[var(--danger-tint)] text-[var(--danger)]'
                        }`}
                      >
                        {a.party_kind || '往来'}
                      </span>
                      <span className="truncate font-medium text-[var(--ink-1)]">{a.party}</span>
                    </div>
                    <span className="font-mono-tabular text-[11px] text-[var(--ink-3)] shrink-0">
                      {a.rows} 单 · {a.total_qty} 台
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {erpParties.length > 0 && (
            <div className="space-y-1">
              <div className="text-[11px] font-bold text-[var(--ink-3)]">ERP 客户出库与应收记录 ({erpParties.length})</div>
              <div className="space-y-1">
                {erpParties.slice(0, 4).map((ep, idx) => (
                  <div
                    key={idx}
                    className="rounded-lg bg-[var(--surface-raised)] border border-[var(--line)] px-2.5 py-1.5 flex items-center justify-between gap-2"
                  >
                    <span className="truncate font-medium text-[var(--ink-1)]">
                      {ep.customer_name || ep.party_name || ep.name || '往来客户'}
                    </span>
                    <span className="font-mono-tabular text-[11px] text-[var(--ink-3)] shrink-0">
                      {ep.sales_out_yuan ? fmtWanYuan(ep.sales_out_yuan) : ''}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* 5. Internal Archive Docs & Raw CSV Evidence */}
      {(docs.length > 0 || csvs.length > 0) && (
        <div className="pt-2 border-t border-[var(--line)] flex flex-wrap gap-2 text-[11px]">
          {docs.slice(0, 3).map((d, idx) => (
            <span
              key={`d-${idx}`}
              title={d.snippet || ''}
              className="inline-flex items-center gap-1 rounded-lg bg-[var(--surface-raised)] border border-[var(--line)] px-2.5 py-1 text-[var(--ink-2)]"
            >
              <FileText className="w-3 h-3 text-[var(--accent-ink)] shrink-0" />
              <span className="truncate max-w-[240px]">{d.doc_name}</span>
            </span>
          ))}
          {csvs.slice(0, 3).map((c, idx) => (
            <span
              key={`c-${idx}`}
              title={c.rel_path || ''}
              className="inline-flex items-center gap-1 rounded-lg bg-[var(--surface-raised)] border border-[var(--line)] px-2.5 py-1 text-[var(--ink-2)]"
            >
              <FileSpreadsheet className="w-3 h-3 text-[var(--accent-ink)] shrink-0" />
              <span className="truncate max-w-[240px]">{c.file_name}</span>
              {c.row_count ? <span className="font-mono-tabular text-[var(--ink-3)]">({c.row_count}行)</span> : null}
            </span>
          ))}
        </div>
      )}
    </div>
  );
};

export const FdeBenchView: React.FC<FdeBenchViewProps> = ({
  modId = '',
  demoMode = false,
  onOpenSession,
  onToast,
  onUndoableAction,
}) => {
  const [bench, setBench] = useState<FdeBenchPayload | null>(null);
  const [loadingBench, setLoadingBench] = useState<boolean>(true);
  const [entityQuery, setEntityQuery] = useState('');
  const [lastSearchedQuery, setLastSearchedQuery] = useState('');
  const [entityRes, setEntityRes] = useState<any>(null);
  const [searchingEntity, setSearchingEntity] = useState(false);
  const [checkingSid, setCheckingSid] = useState<string | null>(null);

  useEffect(() => {
    setLoadingBench(true);
    const qs = new URLSearchParams();
    if (modId) qs.set('mod_id', modId);
    if (demoMode) qs.set('demo', '1');
    apiFetch<FdeBenchPayload>(`/api/personal/fde?${qs.toString()}`)
      .then((res) => {
        setBench(res);
        const firstTag = res.bench_config?.quick_tags?.[0] || '';
        setEntityQuery(firstTag);
        setEntityRes(null);
      })
      .catch(() => {})
      .finally(() => setLoadingBench(false));
  }, [modId, demoMode]);

  const searchEntity = async (qOverride?: string) => {
    const q = (qOverride ?? entityQuery).trim();
    if (!q) return;
    setSearchingEntity(true);
    try {
      const qs = new URLSearchParams({ q });
      if (modId) qs.set('mod_id', modId);
      if (demoMode) qs.set('demo', '1');
      const res = await apiFetch<{ query: string; entity: any }>(`/api/personal/fde/entity?${qs.toString()}`);
      setLastSearchedQuery(res.query);
      setEntityRes(res.entity);
    } catch (err: any) {
      onToast(`查询失败：${err.message}`);
    } finally {
      setSearchingEntity(false);
    }
  };

  const handleDeleteFdeCard = async (cardId: number, cardTitle: string) => {
    if (demoMode) {
      setBench((prev) =>
        prev ? { ...prev, fde_cards: prev.fde_cards.filter((c) => c.id !== cardId) } : prev
      );
      onToast(`已移除核查卡「${cardTitle.slice(0, 16)}」（演示预览）`);
      return;
    }
    try {
      const res = await apiFetch<{ ok: boolean; undo_token?: string }>(`/api/insights/${cardId}`, {
        method: 'DELETE',
      });
      setBench((prev) =>
        prev ? { ...prev, fde_cards: prev.fde_cards.filter((c) => c.id !== cardId) } : prev
      );
      if (onUndoableAction) {
        onUndoableAction(`已移除核查卡「${cardTitle.slice(0, 16)}」`, res.undo_token);
      } else {
        onToast('已移除核查卡');
      }
    } catch (err: any) {
      onToast(`移除失败：${err.message}`);
    }
  };

  const vh = bench?.wb_briefing?.verified_headlines;
  const bcfg = bench?.bench_config || {};
  const quickTags: string[] = bcfg.quick_tags || ['核心痛点', '成本', '交付周期', '接口'];

  return (
    <div className="mx-auto max-w-[1240px] px-4 sm:px-8 py-6 space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[18px] font-semibold text-[var(--ink-primary)]">
            {bcfg.header_title || bench?.mod_name || '访谈与需求核查台'}
          </h1>
          <p className="text-[13px] text-[var(--ink-secondary)] mt-0.5">
            {bcfg.header_subtitle || '将访谈录音原话与客观数据源或历史记忆交叉核对'}
          </p>
        </div>
        {bcfg.external_link_url && (
          <a
            href={bcfg.external_link_url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1.5 rounded-full apple-glass px-3.5 py-2 text-xs font-medium text-[var(--ink-primary)] hover:bg-[var(--surface-hover)]"
          >
            <Building2 className="w-3.5 h-3.5 text-[var(--accent)]" />
            <span>{bcfg.external_link_label || '打开关联数据工作台'}</span>
            <ExternalLink className="w-3 h-3 text-[var(--ink-tertiary)]" />
          </a>
        )}
      </div>

      {/* Optional External Connector Verified Baseline Strip */}
      {vh && (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <div className="rounded-2xl apple-glass px-4 py-3">
            <div className="text-[12px] text-[var(--ink-tertiary)]">阶段会计营收 / 净利</div>
            <div className="mt-0.5 font-mono-tabular text-sm font-semibold text-[var(--ink-primary)]">
              {fmtWanYuan(vh.acct_2026_jul_oct_revenue_yuan)} /{' '}
              <span className="text-[var(--accent-ink)]">{fmtWanYuan(vh.acct_2026_jul_oct_net_profit_yuan)}</span>
            </div>
          </div>
          <div className="rounded-2xl apple-glass px-4 py-3">
            <div className="text-[12px] text-[var(--ink-tertiary)]">线下销售出库（Top3 占 {vh.offline_top3_customer_share_pct}%）</div>
            <div className="mt-0.5 font-mono-tabular text-sm font-semibold text-[var(--ink-primary)]">
              {fmtWanYuan(vh.offline_erp_sales_out_yuan)}
            </div>
          </div>
          <div className="rounded-2xl apple-glass px-4 py-3">
            <div className="text-[12px] text-[var(--ink-tertiary)]">线上渠道 GMV · 扣运费净利率</div>
            <div className="mt-0.5 font-mono-tabular text-sm font-semibold text-[var(--ink-primary)]">
              {fmtWanYuan(vh.doudian_gmv_yuan)} · {vh.doudian_net_margin_after_freight_pct}%
            </div>
          </div>
          <div className="rounded-2xl apple-glass px-4 py-3">
            <div className="text-[12px] text-[var(--ink-tertiary)]">质检不良率 · 客户真退修</div>
            <div className="mt-0.5 font-mono-tabular text-sm font-semibold text-[var(--ink-primary)]">
              {vh.workshop_qc?.qc_step_defect_rate_pct}% · {vh.rma_split_2019_2025?.customer_real_rma} 单
            </div>
          </div>
        </div>
      )}

      {/* Entity 1-Hop Lookup Bar */}
      <section className="rounded-3xl apple-glass p-5 space-y-3.5">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div className="text-[15px] font-semibold text-[var(--ink-primary)]">
            {bcfg.search_title || '跨会话检索关键实体与数据底数'}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {quickTags.map((kw) => (
              <button
                key={kw}
                type="button"
                onClick={() => {
                  setEntityQuery(kw);
                  searchEntity(kw);
                }}
                className={`rounded-full px-2.5 py-1 text-[12px] font-medium transition-colors cursor-pointer ${
                  lastSearchedQuery === kw
                    ? 'bg-[var(--accent)] text-white'
                    : 'bg-[var(--surface-subtle)] hover:bg-[var(--surface-hover)] text-[var(--ink-primary)]'
                }`}
              >
                {kw}
              </button>
            ))}
          </div>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            searchEntity();
          }}
          className="flex gap-2"
        >
          <div className="relative flex-1">
            <Search className="w-3.5 h-3.5 text-[var(--ink-tertiary)] absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={entityQuery}
              onChange={(e) => setEntityQuery(e.target.value)}
              placeholder={bcfg.search_placeholder || '输入检索关键词、型号或议题…'}
              className="w-full rounded-xl bg-[var(--surface-subtle)] pl-9 pr-3 py-2 text-xs focus:outline-none"
            />
          </div>
          <button
            type="submit"
            disabled={searchingEntity}
            className="rounded-full bg-[var(--accent)] hover:opacity-90 text-white px-4 py-2 text-xs font-medium cursor-pointer"
          >
            {searchingEntity ? '查询中…' : '穿透核查'}
          </button>
          {entityRes && (
            <button
              type="button"
              onClick={() => {
                setEntityRes(null);
                setLastSearchedQuery('');
              }}
              className="rounded-full bg-[var(--surface-subtle)] px-3 py-2 text-xs text-[var(--ink-secondary)] hover:text-[var(--ink-primary)] cursor-pointer"
            >
              收起
            </button>
          )}
        </form>

        {entityRes && <StructuredEntityCard entity={entityRes} query={lastSearchedQuery || entityQuery} />}
      </section>

      {/* Candidate Interview Sessions + Factcheck Cards */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-5 rounded-3xl apple-glass p-5 space-y-3">
          <div>
            <div className="text-[15px] font-semibold text-[var(--ink-primary)]">对访谈音轨执行交叉核实</div>
            <p className="text-[12px] text-[var(--ink-tertiary)] mt-0.5">自动排除课堂录音，仅展示日常沟通与业务访谈</p>
          </div>
          <div className="space-y-2">
            {loadingBench ? (
              <div className="h-32 rounded-2xl bg-[var(--surface-subtle)] animate-pulse" />
            ) : (bench?.candidate_sessions || []).length === 0 ? (
              <div className="py-6 text-center text-xs text-[var(--ink-tertiary)]">暂无日常或业务访谈录音</div>
            ) : (
              (bench?.candidate_sessions || []).map((s) => (
                <div
                  key={s.id}
                  className="rounded-2xl bg-[var(--surface-subtle)] p-3 flex items-center justify-between gap-2 text-xs"
                >
                  <button
                    type="button"
                    onClick={() => onOpenSession(s.id)}
                    className="min-w-0 text-left cursor-pointer hover:text-[var(--accent)]"
                  >
                    <div className="font-medium text-[var(--ink-primary)] truncate">{s.title}</div>
                    <div className="text-[11px] font-mono-tabular text-[var(--ink-tertiary)]">{s.record_date}</div>
                  </button>
                  <button
                    type="button"
                    disabled={checkingSid === s.id}
                    onClick={async () => {
                      setCheckingSid(s.id);
                      try {
                        const qs = modId ? `?mod_id=${encodeURIComponent(modId)}` : '';
                        const res = await apiFetch<{ created_count: number; fde_bench: FdeBenchPayload }>(
                          `/api/personal/fde/check/${encodeURIComponent(s.id)}${qs}`,
                          { method: 'POST' }
                        );
                        setBench(res.fde_bench);
                        onToast(`已生成 ${res.created_count} 张交叉核查卡`);
                      } catch (err: any) {
                        onToast(`核查异常：${err.message}`);
                      } finally {
                        setCheckingSid(null);
                      }
                    }}
                    className="shrink-0 rounded-full bg-[var(--accent-soft)] text-[var(--accent)] px-3 py-1.5 text-[11px] font-medium cursor-pointer"
                  >
                    {checkingSid === s.id ? '核查中…' : '交叉核实'}
                  </button>
                </div>
              ))
            )}
          </div>
        </div>

        <div className="lg:col-span-7 rounded-3xl apple-glass p-5 space-y-3">
          <div className="text-[15px] font-semibold text-[var(--ink-primary)]">
            已沉淀的原话交叉核查卡 ({bench?.fde_cards.length || 0})
          </div>
          {(bench?.fde_cards || []).length === 0 ? (
            <div className="py-10 text-center text-xs text-[var(--ink-tertiary)]">
              点击左侧访谈录音的「交叉核实」，自动提取关键判断并生成核查卡片
            </div>
          ) : (
            <div className="space-y-2.5">
              {bench?.fde_cards.map((c) => (
                <div
                  key={c.id}
                  className="rounded-2xl bg-[var(--surface-subtle)] p-3.5 space-y-2 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-[var(--ink-primary)]">{c.title}</span>
                    <div className="flex items-center gap-2 shrink-0">
                      <button
                        type="button"
                        onClick={() => onOpenSession(c.session_id, undefined, c.wall_time)}
                        className="font-mono-tabular text-[11px] text-[var(--accent)] hover:underline cursor-pointer"
                      >
                        跳回原声 {c.wall_time} →
                      </button>
                      <button
                        type="button"
                        onClick={async () => {
                          await navigator.clipboard.writeText(`${c.title}\n${c.evidence_quote}\n${c.body}`);
                          onToast('已复制对账卡片内容');
                        }}
                        title="复制对账结论"
                        className="p-1 rounded-lg text-[var(--ink-3)] hover:text-[var(--ink-2)] cursor-pointer"
                      >
                        <Copy className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => handleDeleteFdeCard(c.id, c.title)}
                        title="删除对账卡（支持 5 秒撤销）"
                        className="p-1 rounded-lg text-[var(--ink-3)] hover:text-[var(--danger)] cursor-pointer"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                  {c.evidence_quote && (
                    <div className="rounded-lg bg-[var(--warn-tint)] px-2.5 py-1.5 text-[11px] text-[var(--warn)]">
                      录音原话：{c.evidence_quote}
                    </div>
                  )}
                  <div className="whitespace-pre-wrap font-sans text-[var(--ink-2)] leading-relaxed">
                    {c.body}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

/* ---------- 3. Non-Blocking Bottom-Left Background Queue Pill ---------- */
interface BackgroundTasksPillProps {
  tasks: BackgroundTaskItem[];
  onOpenSession: (sessionId: string, track: any) => void;
  onDismissTask: (taskId: string) => void;
}

export const BackgroundTasksPill: React.FC<BackgroundTasksPillProps> = ({
  tasks,
  onOpenSession,
  onDismissTask,
}) => {
  if (!tasks.length) return null;

  return (
    <div className="fixed bottom-4 left-4 z-[130] w-80 max-w-[calc(100vw-2rem)] space-y-2 pointer-events-none">
      {tasks.slice(0, 3).map((t) => {
        const isRunning = t.status === 'running' || t.status === 'queued';
        const isDone = t.status === 'done';
        return (
          <div
            key={t.id}
            className="pointer-events-auto rounded-2xl border border-[var(--line)] bg-[var(--surface-raised)] backdrop-blur-md p-3 shadow-xl text-xs space-y-1.5"
          >
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 min-w-0">
                {isRunning ? (
                  <Loader2 className="w-3.5 h-3.5 text-[var(--accent-ink)] animate-spin shrink-0" />
                ) : isDone ? (
                  <CheckCircle2 className="w-3.5 h-3.5 text-[var(--accent-ink)] shrink-0" />
                ) : (
                  <Users className="w-3.5 h-3.5 text-[var(--danger)] shrink-0" />
                )}
                <span className="font-bold text-[var(--ink-1)] truncate">{t.title}</span>
              </div>
              {!isRunning && (
                <button
                  type="button"
                  onClick={() => onDismissTask(t.id)}
                  className="p-0.5 rounded text-[var(--ink-3)] hover:text-[var(--ink-2)] cursor-pointer"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              )}
            </div>

            <div className="text-[11px] text-[var(--ink-3)] truncate">
              {t.error ? `失败：${t.error}` : t.stage}
            </div>

            {isRunning && (
              <div className="h-1.5 w-full rounded-full bg-[var(--surface-selected)] overflow-hidden">
                <div
                  style={{ width: `${t.progress_pct}%` }}
                  className="h-full bg-[var(--accent)] transition-all duration-300 rounded-full"
                />
              </div>
            )}

            {isDone && t.session_id && (
              <button
                type="button"
                onClick={() => {
                  onOpenSession(t.session_id, t.analysis_track);
                  onDismissTask(t.id);
                }}
                className="w-full rounded-lg bg-[var(--accent)] hover:opacity-90 text-white py-1 text-[11px] font-semibold cursor-pointer"
              >
                打开刚生成的纪要 →
              </button>
            )}
          </div>
        );
      })}
    </div>
  );
};
