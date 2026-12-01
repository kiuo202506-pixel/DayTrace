import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Headphones, Users } from 'lucide-react';
import { Segment, Speaker, WaveformBar } from '../types';
import { formatDurationClock, resolveSpeakerColor } from '../api';

interface WaveformScrubberProps {
  bars: WaveformBar[];
  totalMs: number;
  segments: Segment[];
  speakers: Speaker[];
  playingSegId: number | null;
  clipProgress: number;
  soloSpeaker: string | null;
  speakerFilter: string | null;
  onToggleSolo: (speakerName: string) => void;
  onToggleSpeakerFilter: (speakerName: string) => void;
  onOpenTrackReassign: (anchorRect: DOMRect, speakerName: string, count: number) => void;
  onSeekToSegment: (seg: Segment) => void;
}

export const WaveformScrubber: React.FC<WaveformScrubberProps> = ({
  bars,
  totalMs,
  segments,
  speakers,
  playingSegId,
  clipProgress,
  soloSpeaker,
  speakerFilter,
  onToggleSolo,
  onToggleSpeakerFilter,
  onOpenTrackReassign,
  onSeekToSegment,
}) => {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const wrapRef = useRef<HTMLDivElement>(null);
  const [hoverInfo, setHoverInfo] = useState<{ x: number; label: string } | null>(null);
  const [canvasWidth, setCanvasWidth] = useState(720);

  // Current playhead position in ms
  const playheadMs = useMemo(() => {
    if (!playingSegId) return -1;
    const seg = segments.find((s) => s.id === playingSegId);
    if (!seg) return -1;
    return seg.start_ms + (seg.end_ms - seg.start_ms) * Math.min(Math.max(clipProgress, 0), 1);
  }, [playingSegId, clipProgress, segments]);

  // Aggregate speaker summary pills
  const speakerTracks = useMemo(() => {
    const map = new Map<string, { name: string; speakerId: string | null; count: number; durMs: number }>();
    for (const s of segments) {
      const key = s.speaker_name || '未分轨';
      const cur = map.get(key) || { name: key, speakerId: s.speaker_id, count: 0, durMs: 0 };
      cur.count += 1;
      cur.durMs += Math.max(s.end_ms - s.start_ms, 0);
      map.set(key, cur);
    }
    return Array.from(map.values());
  }, [segments]);

  useEffect(() => {
    const node = wrapRef.current;
    if (!node) return;
    const ro = new ResizeObserver((entries) => {
      const w = entries[0]?.contentRect.width;
      if (w && w > 80) setCanvasWidth(Math.floor(w));
    });
    ro.observe(node);
    return () => ro.disconnect();
  }, []);

  // High-DPI Retina Waveform Render
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !bars.length) return;
    const dpr = window.devicePixelRatio || 1;
    const height = 64;
    canvas.width = canvasWidth * dpr;
    canvas.height = height * dpr;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.scale(dpr, dpr);
    ctx.clearRect(0, 0, canvasWidth, height);

    const isDark = document.documentElement.classList.contains('dark');
    const n = bars.length;
    const step = canvasWidth / n;
    const barW = Math.max(Math.min(step * 0.58, 3.2), 1.6);
    const centerY = height / 2;

    for (let i = 0; i < n; i++) {
      const b = bars[i];
      const x = i * step + (step - barW) / 2;
      const ampH = Math.max(4, b.peak * (height - 14));
      const y = centerY - ampH / 2;

      const isActiveFilter = !speakerFilter || b.speaker_name === speakerFilter;
      const isPlayed = playheadMs >= 0 && b.ms <= playheadMs;

      if (!b.seg_id) {
        ctx.fillStyle = isDark ? 'rgba(255,255,255,0.07)' : 'rgba(15,23,42,0.07)';
      } else {
        const spkColor = resolveSpeakerColor(speakers, b.speaker_id, b.speaker_name);
        ctx.fillStyle = spkColor;
        ctx.globalAlpha = !isActiveFilter ? 0.16 : isPlayed ? 1.0 : 0.42;
      }

      ctx.beginPath();
      ctx.roundRect(x, y, barW, ampH, barW / 2);
      ctx.fill();
      ctx.globalAlpha = 1.0;

      // Subtle amber dot above voice-command bars
      if (b.voice_tag) {
        ctx.fillStyle = '#F59E0B';
        ctx.beginPath();
        ctx.arc(x + barW / 2, 4, 2, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    // Draw crisp playhead needle synced with --accent
    if (playheadMs >= 0 && totalMs > 0) {
      const px = Math.min(Math.max((playheadMs / totalMs) * canvasWidth, 1), canvasWidth - 1);
      const cssAccent = getComputedStyle(document.documentElement).getPropertyValue('--accent').trim();
      ctx.fillStyle = cssAccent || (isDark ? '#60A5FA' : '#0071E3');
      ctx.fillRect(px - 0.75, 2, 1.5, height - 4);
      ctx.beginPath();
      ctx.arc(px, 4, 3.2, 0, Math.PI * 2);
      ctx.fill();
    }
  }, [bars, canvasWidth, playheadMs, totalMs, speakers, speakerFilter]);

  const handlePointerMove = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!wrapRef.current || !bars.length) return;
    const rect = wrapRef.current.getBoundingClientRect();
    const ratio = Math.min(Math.max((e.clientX - rect.left) / rect.width, 0), 0.999);
    const bar = bars[Math.floor(ratio * bars.length)];
    const clock = bar?.wall_start || formatDurationClock(ratio * totalMs);
    const who = bar?.speaker_name ? ` · ${bar.speaker_name}` : '';
    setHoverInfo({ x: e.clientX - rect.left, label: `${clock}${who}` });
  };

  const handleClickWaveform = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!wrapRef.current || !segments.length) return;
    const rect = wrapRef.current.getBoundingClientRect();
    const targetMs = ((e.clientX - rect.left) / rect.width) * totalMs;
    const nearest = segments.reduce((best, cur) =>
      Math.abs(cur.start_ms - targetMs) < Math.abs(best.start_ms - targetMs) ? cur : best
    );
    if (nearest) onSeekToSegment(nearest);
  };

  const startLabel = segments[0]?.wall_start || '00:00';
  const endLabel = segments[segments.length - 1]?.wall_end || formatDurationClock(totalMs);

  return (
    <div className="rounded-2xl bg-[var(--surface-subtle)] border border-[var(--border-hairline)] px-5 py-4 transition-colors">
      {/* Waveform Canvas Area */}
      <div
        ref={wrapRef}
        onMouseMove={handlePointerMove}
        onMouseLeave={() => setHoverInfo(null)}
        onClick={handleClickWaveform}
        className="relative h-16 w-full cursor-pointer select-none"
      >
        <canvas ref={canvasRef} className="w-full h-16 block" />
        {hoverInfo && (
          <div
            style={{ left: Math.min(Math.max(hoverInfo.x, 42), canvasWidth - 42) }}
            className="pointer-events-none absolute -top-2 -translate-x-1/2 -translate-y-full px-2 py-0.5 rounded-md bg-[var(--ink-1)] text-[var(--bg-canvas)] text-[11px] font-mono-tabular shadow-md whitespace-nowrap"
          >
            {hoverInfo.label}
          </div>
        )}
      </div>

      {/* Time Endpoints & Minimalist Speaker Legend Strip */}
      <div className="mt-2.5 pt-2.5 border-t border-[var(--line)] flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5">
          {speakerTracks.map((trk) => {
            const color = resolveSpeakerColor(speakers, trk.speakerId, trk.name);
            const isFiltered = speakerFilter === trk.name;
            const isSolo = soloSpeaker === trk.name;
            return (
              <div
                key={trk.name}
                className={`inline-flex items-center rounded-full border text-xs transition-all ${
                  isFiltered
                    ? 'border-[var(--ink-1)] bg-[var(--ink-1)] text-[var(--bg-canvas)]'
                    : 'border-[var(--line)] bg-[var(--surface-raised)] text-[var(--ink-2)]'
                }`}
              >
                <button
                  type="button"
                  onClick={() => onToggleSpeakerFilter(trk.name)}
                  title="点击只看此人对话"
                  className="inline-flex items-center gap-1.5 pl-2.5 pr-1.5 py-1 cursor-pointer font-medium"
                >
                  <span className="w-2 h-2 rounded-full shrink-0" style={{ backgroundColor: color }} />
                  <span>{trk.name}</span>
                  <span className="opacity-55 font-mono-tabular text-[11px]">{trk.count}</span>
                </button>

                <button
                  type="button"
                  onClick={() => onToggleSolo(trk.name)}
                  title={`独奏模式：连续联播只听「${trk.name}」`}
                  className={`px-1.5 py-1 border-l border-[var(--line)] cursor-pointer transition-colors ${
                    isSolo ? 'text-[var(--warn)] font-semibold' : 'opacity-55 hover:opacity-100'
                  }`}
                >
                  <Headphones className="w-3 h-3" />
                </button>

                <button
                  type="button"
                  onClick={(e) =>
                    onOpenTrackReassign(e.currentTarget.getBoundingClientRect(), trk.name, trk.count)
                  }
                  title={`将「${trk.name}」整轨归入其他声纹人物`}
                  className="pr-2 pl-1 py-1 opacity-55 hover:opacity-100 cursor-pointer"
                >
                  <Users className="w-3 h-3" />
                </button>
              </div>
            );
          })}
        </div>

        <div className="text-[11px] font-mono-tabular text-[var(--ink-3)] ml-auto">
          {startLabel} — {endLabel}
        </div>
      </div>
    </div>
  );
};
