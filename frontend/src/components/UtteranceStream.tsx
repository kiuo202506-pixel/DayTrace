import React, { useEffect, useRef, useState } from 'react';
import { Check, CheckCircle2, Copy, Pause, Play, Scissors, Sparkles, Zap } from 'lucide-react';
import { Segment, Speaker } from '../types';
import { formatDurationClock, resolveSpeakerColor } from '../api';

interface UtteranceStreamProps {
  segments: Segment[];
  allSegments: Segment[];
  speakers: Speaker[];
  playingSegId: number | null;
  isPlaying: boolean;
  clipProgress: number;
  selectedIds: Set<number>;
  searchQuery: string;
  triageMode: boolean;
  showRawAsr?: boolean;
  onPlayToggle: (seg: Segment) => void;
  onToggleSelect: (segId: number, shiftKey: boolean) => void;
  onHoverSeg: (segId: number | null) => void;
  onOpenReassign: (rect: DOMRect, seg: Segment) => void;
  onQuickAcceptSuggest: (seg: Segment) => void;
  onQuickAssignSpeaker: (seg: Segment, speakerId: string) => void;
  onOpenSplitEditor: (seg: Segment) => void;
  onCopySegment: (seg: Segment) => void;
}

function renderHighlighted(text: string, query: string): React.ReactNode {
  const q = query.trim();
  if (!q) return text;
  const lower = text.toLowerCase();
  const qLower = q.toLowerCase();
  const parts: React.ReactNode[] = [];
  let pos = 0;
  let k = 0;
  while (pos < text.length) {
    const idx = lower.indexOf(qLower, pos);
    if (idx < 0) {
      parts.push(text.slice(pos));
      break;
    }
    if (idx > pos) parts.push(text.slice(pos, idx));
    parts.push(
      <mark key={k++} className="rounded bg-[var(--warn-tint)] text-inherit px-0.5">
        {text.slice(idx, idx + q.length)}
      </mark>
    );
    pos = idx + q.length;
  }
  return parts;
}

export const UtteranceStream: React.FC<UtteranceStreamProps> = ({
  segments,
  allSegments,
  speakers,
  playingSegId,
  isPlaying,
  clipProgress,
  selectedIds,
  searchQuery,
  triageMode,
  showRawAsr = false,
  onPlayToggle,
  onToggleSelect,
  onHoverSeg,
  onOpenReassign,
  onQuickAcceptSuggest,
  onQuickAssignSpeaker,
  onOpenSplitEditor,
  onCopySegment,
}) => {
  const unverifiedQueue = allSegments.filter((s) => s.is_manual_verified === 0);
  const currentTriage = unverifiedQueue[0] || null;
  const [visibleLimit, setVisibleLimit] = useState(80);
  const sentinelRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setVisibleLimit(searchQuery.trim() ? segments.length : 80);
  }, [segments, searchQuery]);

  useEffect(() => {
    if (playingSegId != null) {
      const idx = segments.findIndex((s) => s.id === playingSegId);
      if (idx >= visibleLimit) setVisibleLimit(idx + 60);
    }
  }, [playingSegId, segments, visibleLimit]);

  useEffect(() => {
    const el = sentinelRef.current;
    if (!el || visibleLimit >= segments.length) return;
    const obs = new IntersectionObserver(
      (entries) => {
        if (entries[0]?.isIntersecting) {
          setVisibleLimit((prev) => Math.min(prev + 100, segments.length));
        }
      },
      { rootMargin: '360px' }
    );
    obs.observe(el);
    return () => obs.disconnect();
  }, [visibleLimit, segments.length]);

  const renderedSegments = segments.slice(0, visibleLimit);

  return (
    <div className="space-y-1 pb-24">
      {/* Triage Spotlight Card */}
      {triageMode && (
        <div className="mb-5 rounded-2xl border border-[var(--line)] bg-[var(--accent-tint)] p-4">
          {currentTriage ? (
            <div className="space-y-3">
              <div className="flex items-center justify-between text-xs">
                <span className="inline-flex items-center gap-1.5 font-semibold text-[var(--accent-ink)]">
                  <Zap className="w-3.5 h-3.5" />
                  极速声纹分拣 · 待确认 {unverifiedQueue.length} 句
                </span>
                <span className="text-[var(--ink-3)] font-mono-tabular">按 Space 试听 · 按 1–9 秒归属</span>
              </div>
              <p className="text-[15px] font-medium text-[var(--ink-1)] leading-relaxed">
                <span className="font-mono-tabular text-xs text-[var(--ink-3)] mr-2">[{currentTriage.wall_start}]</span>
                {currentTriage.text}
              </p>
              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => onPlayToggle(currentTriage)}
                  className="inline-flex items-center gap-1.5 rounded-full bg-[var(--ink-1)] text-[var(--bg-canvas)] px-3 py-1 text-xs font-medium cursor-pointer"
                >
                  <Play className="w-3 h-3 fill-current" />
                  试听原声
                </button>
                {speakers.slice(0, 9).map((spk, idx) => (
                  <button
                    key={spk.id}
                    type="button"
                    onClick={() => onQuickAssignSpeaker(currentTriage, spk.id)}
                    className="inline-flex items-center gap-1.5 rounded-full border border-[var(--line)] bg-[var(--surface-raised)] hover:border-[var(--accent)] px-2.5 py-1 text-xs font-medium text-[var(--ink-2)] cursor-pointer"
                  >
                    <kbd className="font-mono-tabular text-[11px] text-[var(--ink-3)]">{idx + 1}</kbd>
                    <span className="w-2 h-2 rounded-full" style={{ backgroundColor: spk.color }} />
                    <span>{spk.name}</span>
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="flex items-center gap-2 text-xs font-medium text-[var(--accent-ink)]">
              <CheckCircle2 className="w-4 h-4" />
              本场所有对话语句均已完成声纹核准。
            </div>
          )}
        </div>
      )}

      {segments.length === 0 ? (
        <div className="py-16 text-center text-sm text-[var(--ink-3)]">
          当前筛选条件下没有匹配的对话语句
        </div>
      ) : (
        renderedSegments.map((seg) => {
          const isThisPlaying = playingSegId === seg.id;
          const isSelected = selectedIds.has(seg.id);
          const color = resolveSpeakerColor(speakers, seg.speaker_id, seg.speaker_name);
          const spkKeyIdx = speakers.findIndex((s) => s.id === seg.speaker_id);

          return (
            <article
              key={seg.id}
              id={`seg-item-${seg.id}`}
              onMouseEnter={() => onHoverSeg(seg.id)}
              onMouseLeave={() => onHoverSeg(null)}
              className={`group relative flex items-start gap-3.5 rounded-2xl px-3.5 py-3 transition-colors ${
                isThisPlaying
                  ? 'bg-[var(--accent-tint)]'
                  : isSelected
                    ? 'bg-[var(--surface-1)]'
                    : seg.match_state === 'suggest'
                      ? 'bg-[var(--warn-tint)] hover:bg-[var(--warn-tint)]'
                      : 'hover:bg-[var(--surface-hover)]'
              }`}
            >
              {/* Subtle Playback Progress Hairline */}
              {isThisPlaying && (
                <div
                  style={{ width: `${Math.min(clipProgress * 100, 100)}%` }}
                  className="pointer-events-none absolute bottom-0 left-4 h-[1.5px] bg-[var(--accent-tint)] rounded-full transition-[width] duration-100"
                />
              )}

              {/* Left Margin: Checkbox + Timestamp Play Trigger */}
              <div className="flex items-center gap-2 pt-0.5 shrink-0 w-[96px]">
                <button
                  type="button"
                  onClick={(e) => onToggleSelect(seg.id, e.shiftKey)}
                  aria-label="选择该句"
                  className={`w-4 h-4 shrink-0 rounded-md border flex items-center justify-center transition-opacity cursor-pointer ${
                    isSelected
                      ? 'opacity-100 bg-[var(--accent)] border-[var(--accent)] text-white'
                      : 'hover-reveal border-[var(--line-strong)] hover:border-[var(--accent)]'
                  }`}
                >
                  {isSelected && <Check className="w-2.5 h-2.5 stroke-[3]" />}
                </button>

                <button
                  type="button"
                  onClick={() => onPlayToggle(seg)}
                  title="点击回放本句原声"
                  className={`inline-flex items-center gap-1 whitespace-nowrap shrink-0 font-mono-tabular text-xs transition-colors cursor-pointer ${
                    isThisPlaying && isPlaying
                      ? 'text-[var(--accent)] font-semibold'
                      : 'text-[var(--ink-tertiary)] hover:text-[var(--ink-primary)]'
                  }`}
                >
                  {isThisPlaying && isPlaying ? (
                    <Pause className="w-3 h-3 fill-current shrink-0" />
                  ) : (
                    <Play className="w-2.5 h-2.5 fill-current opacity-0 group-hover:opacity-100 transition-opacity shrink-0" />
                  )}
                  <span>{seg.wall_start || formatDurationClock(seg.start_ms)}</span>
                </button>
              </div>

              {/* Right Editorial Content */}
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2 mb-1">
                  {/* Speaker Pill */}
                  <button
                    type="button"
                    onClick={(e) => onOpenReassign(e.currentTarget.getBoundingClientRect(), seg)}
                    title="点击切换说话人（或悬停按数字键 1–9 极速归属）"
                    className="inline-flex items-center gap-1.5 rounded-full py-0.5 pr-2 pl-1 -ml-1 hover:bg-[var(--surface-selected)] text-[13px] font-semibold text-[var(--ink-1)] transition-colors cursor-pointer"
                  >
                    <span className="w-2 h-2 rounded-full shrink-0" style={{ backgroundColor: color }} />
                    <span>{seg.speaker_name || '未识别'}</span>
                    {spkKeyIdx >= 0 && spkKeyIdx < 9 && (
                      <span className="text-[11px] font-mono-tabular font-normal text-[var(--ink-3)]">
                        {spkKeyIdx + 1}
                      </span>
                    )}
                  </button>

                  {/* Suggest Quick-Confirm */}
                  {seg.match_state === 'suggest' && seg.suggested_speaker_name && (
                    <button
                      type="button"
                      onClick={() => onQuickAcceptSuggest(seg)}
                      className="inline-flex items-center gap-1 rounded-full bg-[var(--warn-tint)] hover:bg-[var(--warn-tint)] text-[var(--warn)] px-2 py-0.5 text-[11px] font-medium transition-colors cursor-pointer"
                    >
                      疑似「{seg.suggested_speaker_name}」· 确认
                    </button>
                  )}

                  {/* Voice Trigger Tag */}
                  {seg.voice_tag && (
                    <span className="inline-flex items-center gap-1 rounded-full bg-[var(--warn-tint)] text-[var(--warn)] px-2 py-0.5 text-[11px] font-medium">
                      <Sparkles className="w-2.5 h-2.5" />
                      {seg.voice_tag}
                    </span>
                  )}

                  {/* SenseVoice Emotion / Acoustic Event Tag */}
                  {seg.emotion_tag && (
                    <span className="inline-flex items-center rounded-full bg-[var(--accent-tint)] text-[var(--accent-ink)] px-2 py-0.5 text-[11px] font-medium">
                      {seg.emotion_tag}
                    </span>
                  )}

                  {/* Manual Verified Subtle Check */}
                  {seg.is_manual_verified === 1 && (
                    <span className="text-[11px] text-[var(--accent-ink)] font-medium">
                      已入声纹库
                    </span>
                  )}

                  {!showRawAsr && seg.raw_asr_text && seg.raw_asr_text !== seg.text && (
                    <span
                      title={`声学初稿：${seg.raw_asr_text}`}
                      className="rounded-md bg-[var(--surface-1)] text-[var(--ink-2)] px-1.5 py-0.2 text-[11px] font-medium cursor-help"
                    >
                      已精修
                    </span>
                  )}

                  {/* Subtle Right Actions (visible on hover, focus, and touch screens) */}
                  <div className="hover-reveal ml-auto flex items-center gap-1">
                    <button
                      type="button"
                      onClick={() => onOpenSplitEditor(seg)}
                      className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11px] font-medium text-[var(--ink-3)] hover:text-[var(--ink-1)] hover:bg-[var(--surface-selected)] transition-colors cursor-pointer"
                    >
                      <Scissors className="w-3 h-3" />
                      校对 / 切句
                    </button>
                    <button
                      type="button"
                      onClick={() => onCopySegment(seg)}
                      title="复制本句"
                      className="p-1 rounded-lg text-[var(--ink-3)] hover:text-[var(--ink-1)] hover:bg-[var(--surface-selected)] transition-colors cursor-pointer"
                    >
                      <Copy className="w-3 h-3" />
                    </button>
                  </div>
                </div>

                {/* Editorial Prose */}
                <p className="text-[15px] leading-[1.75] text-[var(--ink-2)] break-words">
                  {renderHighlighted(showRawAsr && seg.raw_asr_text ? seg.raw_asr_text : seg.text, searchQuery)}
                </p>
              </div>
            </article>
          );
        })
      )}
      {visibleLimit < segments.length && (
        <div ref={sentinelRef} className="py-4 text-center text-xs text-[var(--ink-3)]">
          已展示前 {visibleLimit} / {segments.length} 句，下滑自动加载更多…
        </div>
      )}
    </div>
  );
};
