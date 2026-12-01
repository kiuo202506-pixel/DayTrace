import React, { useMemo } from 'react';
import { identityColor } from '../identity';

/**
 * 昼迹线 · Acoustic Sundial Ribbon
 * 6:00–23:00 全天声学与课程时间轴：
 *   - 上半轨：真实感多柱谐波声波包络（按学科/音轨着色，悬停浮现标题，点击直达原声）
 *   - 地平线：晨昏刻度线 + 「此刻」呼吸太阳光针
 *   - 下半轨：当日课程时段色带（专业课配学科身份色与课名简标，通识课静默弱化）
 */
export interface RibbonRecording {
  id: string;
  title: string;
  subjectName?: string;
  startMin: number;
  endMin: number;
}

export interface RibbonClass {
  label: string;
  shortName?: string;
  subjectName?: string;
  startMin: number;
  endMin: number;
  muted?: boolean;
}

const DAY_START = 6 * 60;
const DAY_END = 23 * 60;
const SPAN = DAY_END - DAY_START;
const TICKS = [6, 9, 12, 15, 18, 21];

const clampMin = (m: number) => Math.min(Math.max(m, DAY_START), DAY_END);
const pctNum = (min: number) => ((clampMin(min) - DAY_START) / SPAN) * 100;
const pct = (min: number) => `${pctNum(min).toFixed(3)}%`;
const widthPctNum = (a: number, b: number) => Math.max(pctNum(b) - pctNum(a), 0);

/** "10:25" / "10:25:30" → 625 */
export const hmToMin = (hm?: string | null): number | null => {
  if (!hm) return null;
  const m = /^(\d{1,2}):(\d{2})/.exec(hm.trim());
  if (!m) return null;
  return Number(m[1]) * 60 + Number(m[2]);
};

export const minToHm = (min: number): string => {
  const h = Math.floor(min / 60);
  const m = Math.round(min % 60);
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`;
};

/** 基于录音 ID 生成稳定的自然语音能量起伏曲线（有语句峰谷与气口停顿，彻底告别呆板等高条形码） */
function buildAcousticEnvelope(seedStr: string, barCount: number): number[] {
  let seed = 2166136261;
  for (let i = 0; i < seedStr.length; i++) {
    seed ^= seedStr.charCodeAt(i);
    seed = Math.imul(seed, 16777619);
  }
  const out: number[] = [];
  for (let i = 0; i < barCount; i++) {
    seed ^= seed << 13;
    seed ^= seed >>> 17;
    seed ^= seed << 5;
    const rand = ((seed >>> 0) % 1000) / 1000;
    const t = barCount > 1 ? i / (barCount - 1) : 0.5;
    // 自然课堂开场渐入 + 中段高能推导 + 气口低谷 + 尾声收束
    const edgeFade = Math.sin(Math.PI * Math.min(Math.max(t, 0.06), 0.94)) ** 0.45;
    const phraseWave = 0.58 + 0.28 * Math.sin(i * 0.85) + 0.14 * Math.cos(i * 1.9);
    const pauseDip = i % 7 === 4 ? 0.48 : 1;
    const val = Math.min(1, Math.max(0.24, edgeFade * (0.45 * phraseWave + 0.55 * rand) * pauseDip));
    out.push(val);
  }
  return out;
}

export const DayRibbon: React.FC<{
  recordings?: RibbonRecording[];
  classes?: RibbonClass[];
  nowMin?: number | null;
  onOpenRecording?: (id: string) => void;
  className?: string;
}> = ({ recordings = [], classes = [], nowMin = null, onOpenRecording, className = '' }) => {
  const renderedRecordings = useMemo(
    () =>
      recordings.map((r) => {
        const end = Math.max(r.endMin, r.startMin + 12);
        const wPct = Math.max(widthPctNum(r.startMin, end), 1.4);
        const barCount = Math.max(6, Math.min(34, Math.round(wPct * 2.2)));
        const bars = buildAcousticEnvelope(`${r.id}:${r.title}`, barCount);
        const tone = r.subjectName ? identityColor(r.subjectName) : 'var(--accent)';
        return { ...r, end, wPct, bars, tone };
      }),
    [recordings]
  );

  const showNow = nowMin !== null && nowMin >= DAY_START && nowMin <= DAY_END;

  return (
    <div className={`relative select-none ${className}`} aria-label="昼迹线：当天录音与课程时间分布">
      {/* 上半轨：声波能量包络 */}
      <div className="relative h-10">
        {/* 细微背景参考网格点 */}
        {TICKS.map((h) => (
          <span
            key={`grid-${h}`}
            aria-hidden="true"
            className="pointer-events-none absolute top-1 bottom-0 w-px bg-[var(--line)] opacity-55"
            style={{ left: pct(h * 60) }}
          />
        ))}

        {renderedRecordings.length === 0 && (
          <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
            <span className="text-[11px] text-[var(--ink-4)]">当日尚无录音轨迹 · 导入课堂或随身音频后自动点亮声波</span>
          </div>
        )}

        {renderedRecordings.map((r) => (
          <button
            key={r.id}
            type="button"
            onClick={() => onOpenRecording?.(r.id)}
            title={`${minToHm(r.startMin)}–${minToHm(r.end)} · ${r.title}（点击打开原声讲义）`}
            aria-label={`打开录音：${r.title}`}
            style={{
              left: pct(r.startMin),
              width: `${r.wPct}%`,
              minWidth: 18,
              background: `linear-gradient(180deg, color-mix(in oklab, ${r.tone} 13%, transparent) 0%, color-mix(in oklab, ${r.tone} 5%, transparent) 100%)`,
              boxShadow: `inset 0 0 0 1px color-mix(in oklab, ${r.tone} 20%, transparent)`,
            }}
            className="group absolute bottom-0.5 h-8 rounded-lg px-1 pt-1 pb-0.5 flex items-end justify-between gap-[1.5px] cursor-pointer transition-all hover:-translate-y-0.5"
          >
            {r.bars.map((amp, bIdx) => (
              <span
                key={bIdx}
                style={{
                  height: `${Math.round(amp * 100)}%`,
                  backgroundColor: r.tone,
                  opacity: 0.68 + amp * 0.32,
                }}
                className="flex-1 min-w-[1.5px] max-w-[3px] rounded-full transition-opacity group-hover:opacity-100"
              />
            ))}
          </button>
        ))}

        {/* 此刻光针（呼吸光晕 + 太阳圆核） */}
        {showNow && (
          <div
            aria-hidden="true"
            className="pointer-events-none absolute top-0.5 bottom-[-4px] z-10"
            style={{ left: pct(nowMin!) }}
          >
            <span
              className="absolute inset-y-0 -translate-x-1/2 w-[1.5px] rounded-full"
              style={{
                background: 'linear-gradient(180deg, transparent 0%, var(--accent) 30%, var(--accent) 100%)',
              }}
            />
            <span
              className="dt-pulse-ring absolute bottom-0 left-0 w-3.5 h-3.5 rounded-full bg-[var(--accent)]"
            />
            <span
              className="absolute bottom-[1px] left-0 -translate-x-1/2 w-2.5 h-2.5 rounded-full bg-[var(--accent)]"
              style={{ boxShadow: '0 0 0 2px var(--surface-raised), 0 0 8px var(--accent)' }}
              title={`当前时刻 ${minToHm(nowMin!)}`}
            />
          </div>
        )}
      </div>

      {/* 地平基准线 */}
      <div className="h-px bg-[var(--line-strong)]" />

      {/* 下半轨：当日课程时段色带 */}
      {classes.length > 0 && (
        <div className="relative h-5 mt-1.5">
          {classes.map((c, i) => {
            const wPct = widthPctNum(c.startMin, c.endMin);
            const tone = !c.muted && c.subjectName ? identityColor(c.subjectName) : undefined;
            return (
              <span
                key={`${c.label}-${i}`}
                title={c.label}
                style={
                  tone
                    ? {
                        left: pct(c.startMin),
                        width: `${Math.max(wPct, 1.2)}%`,
                        background: `color-mix(in oklab, ${tone} 14%, transparent)`,
                        color: tone,
                        boxShadow: `inset 0 0 0 1px color-mix(in oklab, ${tone} 24%, transparent)`,
                      }
                    : {
                        left: pct(c.startMin),
                        width: `${Math.max(wPct, 1.2)}%`,
                      }
                }
                className={`absolute top-0 h-[18px] rounded-md px-1.5 inline-flex items-center overflow-hidden whitespace-nowrap text-[10px] font-medium ${
                  tone ? '' : 'bg-[var(--surface-1)] text-[var(--ink-4)]'
                }`}
              >
                {wPct >= 6.2 && <span className="truncate">{c.shortName || c.subjectName || c.label}</span>}
              </span>
            );
          })}
        </div>
      )}

      {/* 时间刻度尺 */}
      <div className="relative h-4 mt-1.5">
        {TICKS.map((h) => (
          <span
            key={h}
            className="absolute -translate-x-1/2 text-[11px] leading-4 font-mono-tabular text-[var(--ink-tertiary)]"
            style={{ left: pct(h * 60) }}
          >
            {h}:00
          </span>
        ))}
      </div>
    </div>
  );
};
