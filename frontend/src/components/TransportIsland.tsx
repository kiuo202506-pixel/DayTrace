import React from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { GitMerge, Headphones, Pause, Play, SkipBack, SkipForward, Trash2, UserCheck, X } from 'lucide-react';
import { Segment } from '../types';

interface TransportIslandProps {
  activeSeg: Segment | null;
  isPlaying: boolean;
  speed: number;
  autoAdvance: boolean;
  soloSpeaker: string | null;
  selectedCount: number;
  onTogglePlay: () => void;
  onStep: (delta: number) => void;
  onCycleSpeed: () => void;
  onToggleAutoAdvance: () => void;
  onClearSolo: () => void;
  onBatchReassign: (rect: DOMRect) => void;
  onBatchMerge: () => void;
  onBatchDelete: () => void;
  onClearSelection: () => void;
}

export const TransportIsland: React.FC<TransportIslandProps> = ({
  activeSeg,
  isPlaying,
  speed,
  autoAdvance,
  soloSpeaker,
  selectedCount,
  onTogglePlay,
  onStep,
  onCycleSpeed,
  onToggleAutoAdvance,
  onClearSolo,
  onBatchReassign,
  onBatchMerge,
  onBatchDelete,
  onClearSelection,
}) => {
  return (
    <div className="pointer-events-none absolute bottom-[4.5rem] md:bottom-5 inset-x-0 z-30 flex justify-center px-4">
      <AnimatePresence mode="wait">
        {selectedCount > 0 ? (
          <motion.div
            key="batch-island"
            initial={{ opacity: 0, y: 16, scale: 0.96 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 12, scale: 0.96 }}
            transition={{ type: 'spring', stiffness: 460, damping: 32 }}
            className="pointer-events-auto flex items-center gap-3 rounded-2xl dt-float text-[var(--ink-primary)] px-3 py-2"
          >
            <span className="text-xs font-medium pl-1">
              已选 <strong className="font-mono-tabular">{selectedCount}</strong> 句
            </span>
            <div className="h-4 w-px bg-[var(--line)]" />
            <button
              type="button"
              onClick={(e) => onBatchReassign(e.currentTarget.getBoundingClientRect())}
              className="btn-primary !h-7 !px-2.5 !text-[12px]"
            >
              <UserCheck className="w-3.5 h-3.5" />
              批量归属说话人
            </button>
            <button
              type="button"
              disabled={selectedCount < 2}
              onClick={onBatchMerge}
              className="btn-ghost !h-7 !text-[12px] disabled:opacity-40"
            >
              <GitMerge className="w-3.5 h-3.5" />
              合并连句
            </button>
            <button
              type="button"
              onClick={onBatchDelete}
              className="btn-ghost !h-7 !text-[12px] !text-[var(--danger)]"
            >
              <Trash2 className="w-3.5 h-3.5" />
              移除
            </button>
            <button
              type="button"
              onClick={onClearSelection}
              aria-label="取消多选"
              className="btn-icon !w-7 !h-7"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </motion.div>
        ) : (
          <motion.div
            key="player-island"
            initial={{ opacity: 0, y: 16, scale: 0.96 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 12, scale: 0.96 }}
            transition={{ type: 'spring', stiffness: 460, damping: 32 }}
            className="pointer-events-auto flex items-center gap-3 rounded-2xl dt-float text-[var(--ink-primary)] pl-2 pr-3 py-2 max-w-2xl w-full sm:w-auto"
          >
            {/* Playback Controls */}
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => onStep(-1)}
                title="上一句 (K)"
                className="btn-icon"
              >
                <SkipBack className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={onTogglePlay}
                title="播放 / 暂停原声 (Space)"
                className="w-8 h-8 rounded-full bg-[var(--ink-primary)] text-[var(--bg-canvas)] hover:opacity-90 flex items-center justify-center transition-opacity cursor-pointer"
              >
                {isPlaying ? <Pause className="w-3.5 h-3.5 fill-current" /> : <Play className="w-3.5 h-3.5 fill-current ml-0.5" />}
              </button>
              <button
                type="button"
                onClick={() => onStep(1)}
                title="下一句 (J)"
                className="btn-icon"
              >
                <SkipForward className="w-3.5 h-3.5" />
              </button>
            </div>

            {/* Live Subtitle Readout */}
            <div className="min-w-0 flex-1 sm:w-72 md:w-88">
              <div className="flex items-center gap-2 text-[11px]">
                <span className="font-mono-tabular text-[var(--ink-tertiary)]">
                  {activeSeg?.wall_start || '00:00:00'}
                </span>
                <span className="font-medium text-[var(--ink-secondary)] truncate">
                  {activeSeg?.speaker_name || '就绪'}
                </span>
                {soloSpeaker && (
                  <span className="inline-flex items-center gap-1 text-[11px] text-[var(--ink-secondary)]">
                    <Headphones className="w-2.5 h-2.5" />
                    {soloSpeaker}
                    <button type="button" onClick={onClearSolo} className="hover:text-[var(--ink-primary)] ml-0.5 cursor-pointer">
                      ×
                    </button>
                  </span>
                )}
              </div>
              <div className="text-[13px] text-[var(--ink-primary)] truncate">
                {activeSeg ? activeSeg.text : '按 Space 或点选任意句子试听原声'}
              </div>
            </div>

            <div className="h-4 w-px bg-[var(--line)] hidden sm:block" />

            {/* Speed & Continuous Toggle */}
            <div className="hidden sm:flex items-center gap-1.5">
              <button
                type="button"
                onClick={onToggleAutoAdvance}
                className={`h-7 px-2.5 rounded-md text-[12px] transition-colors cursor-pointer ${
                  autoAdvance ? 'bg-[var(--surface-selected)] text-[var(--ink-primary)]' : 'text-[var(--ink-tertiary)] hover:text-[var(--ink-primary)]'
                }`}
              >
                连播
              </button>
              <button
                type="button"
                onClick={onCycleSpeed}
                className="h-7 px-2 rounded-md hover:bg-[var(--surface-hover)] text-[12px] font-mono-tabular text-[var(--ink-secondary)] cursor-pointer"
              >
                {speed.toFixed(speed % 1 === 0 ? 1 : 2)}×
              </button>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
};
