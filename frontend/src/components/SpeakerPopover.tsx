import React, { useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { Plus, UserCheck } from 'lucide-react';
import { Speaker } from '../types';

export interface ReassignTargetContext {
  anchorRect: DOMRect;
  segmentIds: number[] | null;
  clusterLabel: string | null;
  summary: string;
  prevSnapshot: { id: number; speaker_id: string | null; speaker_name: string }[];
}

interface SpeakerPopoverProps {
  context: ReassignTargetContext | null;
  speakers: Speaker[];
  onClose: () => void;
  onSelectExisting: (speakerId: string) => void;
  onCreateAndAssign: (name: string, role: string, isWearer: boolean) => void;
}

export const SpeakerPopover: React.FC<SpeakerPopoverProps> = ({
  context,
  speakers,
  onClose,
  onSelectExisting,
  onCreateAndAssign,
}) => {
  const cardRef = useRef<HTMLDivElement>(null);
  const [newName, setNewName] = useState('');
  const [newRole, setNewRole] = useState('');
  const [isWearer, setIsWearer] = useState(false);
  const [coords, setCoords] = useState<{ top: number; left: number }>({ top: 120, left: 240 });

  useEffect(() => {
    if (!context) return;
    const r = context.anchorRect;
    const width = 316;
    const estHeight = 270;
    const fitsBelow = r.bottom + 8 + estHeight <= window.innerHeight - 16;
    const top = fitsBelow ? r.bottom + 8 : Math.max(16, r.top - estHeight - 8);
    const left = Math.max(16, Math.min(r.left, window.innerWidth - width - 16));
    setCoords({ top, left });

    const onDown = (e: PointerEvent) => {
      if (cardRef.current && !cardRef.current.contains(e.target as Node)) {
        onClose();
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        e.stopImmediatePropagation();
        onClose();
        return;
      }
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA') return;
      if (e.key === ' ') {
        e.stopImmediatePropagation();
        return;
      }
      if (/^[1-9]$/.test(e.key)) {
        const idx = parseInt(e.key, 10) - 1;
        if (speakers[idx]) {
          e.preventDefault();
          e.stopImmediatePropagation();
          onSelectExisting(speakers[idx].id);
        }
      }
    };
    window.addEventListener('pointerdown', onDown);
    window.addEventListener('keydown', onKey, true);
    return () => {
      window.removeEventListener('pointerdown', onDown);
      window.removeEventListener('keydown', onKey, true);
    };
  }, [context, onClose, onSelectExisting, speakers]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim()) return;
    onCreateAndAssign(newName.trim(), newRole.trim(), isWearer);
    setNewName('');
    setNewRole('');
    setIsWearer(false);
  };

  return (
    <AnimatePresence>
      {context && (
        <motion.div
          ref={cardRef}
          role="dialog"
          aria-label="归属说话人"
          style={{ top: coords.top, left: coords.left }}
          initial={{ opacity: 0, scale: 0.95, y: 4 }}
          animate={{ opacity: 1, scale: 1, y: 0 }}
          exit={{ opacity: 0, scale: 0.96, y: 3 }}
          transition={{ type: 'spring', stiffness: 480, damping: 34 }}
          className="fixed z-50 w-[316px] rounded-2xl apple-popover p-4"
        >
          <div className="flex items-center gap-2 text-xs font-semibold text-[var(--ink-primary)]">
            <UserCheck className="w-3.5 h-3.5 text-[var(--accent)] shrink-0" />
            <span className="truncate">{context.summary}</span>
          </div>
          <p className="mt-1 text-[11px] text-[var(--ink-tertiary)] leading-relaxed">
            支持按数字键 1–9 快速归属；声纹正样本自动并入目标人物。
          </p>

          {speakers.length > 0 && (
            <div className="mt-3 flex flex-wrap gap-1.5">
              {speakers.map((spk, idx) => (
                <button
                  key={spk.id}
                  type="button"
                  onClick={() => onSelectExisting(spk.id)}
                  className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border-hairline)] bg-[var(--surface-subtle)] hover:border-[var(--accent)] hover:bg-[var(--accent-soft)] px-2.5 py-1 text-xs font-medium text-[var(--ink-primary)] transition-colors cursor-pointer"
                >
                  {idx < 9 && (
                    <span className="font-mono-tabular text-[11px] text-[var(--ink-tertiary)]">{idx + 1}</span>
                  )}
                  <span className="w-2 h-2 rounded-full" style={{ backgroundColor: spk.color }} />
                  <span>{spk.name}</span>
                  {spk.is_wearer === 1 && <span className="text-[11px] text-[var(--accent)]">本人</span>}
                </button>
              ))}
            </div>
          )}

          <form onSubmit={handleSubmit} className="mt-3 pt-3 border-t border-[var(--border-hairline)] space-y-2">
            <input
              type="text"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="或输入新人物姓名（如：林工 / 陈老师）"
              className="w-full rounded-xl border border-[var(--border-hairline)] bg-[var(--surface-subtle)] px-3 py-1.5 text-xs text-[var(--ink-primary)] placeholder:text-[var(--ink-tertiary)] focus:outline-none focus:border-[var(--accent)]"
            />
            <div className="flex items-center gap-2">
              <input
                type="text"
                value={newRole}
                onChange={(e) => setNewRole(e.target.value)}
                placeholder="角色备注（可选）"
                className="flex-1 rounded-xl border border-[var(--border-hairline)] bg-[var(--surface-subtle)] px-3 py-1.5 text-xs text-[var(--ink-primary)] placeholder:text-[var(--ink-tertiary)] focus:outline-none focus:border-[var(--accent)]"
              />
              <label className="inline-flex items-center gap-1.5 text-[11px] text-[var(--ink-secondary)] cursor-pointer shrink-0">
                <input
                  type="checkbox"
                  checked={isWearer}
                  onChange={(e) => setIsWearer(e.target.checked)}
                  className="rounded accent-[var(--accent)]"
                />
                本人
              </label>
            </div>
            <button
              type="submit"
              disabled={!newName.trim()}
              className="w-full inline-flex items-center justify-center gap-1.5 rounded-xl bg-[var(--accent)] text-white disabled:opacity-40 py-1.5 text-xs font-medium hover:opacity-90 transition-opacity cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5" />
              新建人物并归属
            </button>
          </form>
        </motion.div>
      )}
    </AnimatePresence>
  );
};
