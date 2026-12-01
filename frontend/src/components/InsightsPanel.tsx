import React, { useMemo, useState } from 'react';
import { motion } from 'framer-motion';
import { Check, CheckCheck, Copy, Edit3, FileText, Play, Plus, RefreshCw, Settings2, Trash2 } from 'lucide-react';
import { InsightCard, PromptTemplate } from '../types';
import { CustomSelect } from './CustomSelect';

interface InsightsPanelProps {
  cards: InsightCard[];
  templates: PromptTemplate[];
  sceneValue: string;
  reanalyzing: boolean;
  onSceneChange: (val: string) => void;
  onReanalyze: () => void;
  onOpenTemplates: () => void;
  onOpenNewCard: () => void;
  onToggleApprove: (card: InsightCard) => void;
  onSaveEdit: (card: InsightCard, title: string, body: string) => void;
  onDeleteCard: (cardId: number) => void;
  onCopyCard: (card: InsightCard) => void;
  onJumpToQuote: (wallTime: string, quote: string) => void;
  onToggleApproveAll: () => void;
  onOpenExport: () => void;
}

const CAT_GROUP: Record<string, string> = {
  daily_review: 'review',
  focus_audit: 'review',
  todo: 'action',
  commitment: 'action',
  agent_task: 'action',
  idea: 'action',
  course_card: 'course',
  fde_factcheck: 'course',
  highlight: 'course',
  speech_coach: 'coach',
};

const CAT_LABEL: Record<string, string> = {
  daily_review: '每日复盘',
  focus_audit: '偏航审计',
  todo: '待办事项',
  commitment: '双向承诺',
  agent_task: 'Agent 工单',
  idea: '灵感选题',
  course_card: '课堂重点',
  fde_factcheck: '数仓核验',
  highlight: '口令重点',
  speech_coach: '表达诊断',
};

const TABS = [
  { id: 'all', label: '全部' },
  { id: 'review', label: '复盘' },
  { id: 'action', label: '待办承诺' },
  { id: 'course', label: '核查重点' },
  { id: 'coach', label: '表达' },
];

export const InsightsPanel: React.FC<InsightsPanelProps> = ({
  cards,
  templates,
  sceneValue,
  reanalyzing,
  onSceneChange,
  onReanalyze,
  onOpenTemplates,
  onOpenNewCard,
  onToggleApprove,
  onSaveEdit,
  onDeleteCard,
  onCopyCard,
  onJumpToQuote,
  onToggleApproveAll,
  onOpenExport,
}) => {
  const [activeTab, setActiveTab] = useState('all');
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editTitle, setEditTitle] = useState('');
  const [editBody, setEditBody] = useState('');

  const sceneOptions = useMemo(
    () => [
      { value: 'auto', label: '自动识别场景（课表 + 语音口令）' },
      ...templates.map((t) => ({ value: t.key, label: t.name, sub: t.description })),
    ],
    [templates]
  );

  const visibleCards = useMemo(() => {
    if (activeTab === 'all') return cards;
    return cards.filter((c) => (CAT_GROUP[c.category] || 'review') === activeTab);
  }, [cards, activeTab]);

  const approvedCount = cards.filter((c) => c.approved === 1).length;

  return (
    <div className="flex flex-col h-full">
      {/* Top Scene & Action Strip */}
      <div className="flex items-center gap-2 mb-3">
        <CustomSelect
          value={sceneValue}
          onChange={onSceneChange}
          options={sceneOptions}
          size="sm"
          className="flex-1 min-w-0"
          ariaLabel="选择复盘场景模式"
        />
        <button
          type="button"
          onClick={onOpenTemplates}
          title="自定义场景提示词模板"
          className="p-1.5 rounded-xl border border-[var(--line)] text-[var(--ink-3)] hover:text-[var(--ink-1)] hover:bg-[var(--surface-hover)] transition-colors cursor-pointer"
        >
          <Settings2 className="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          onClick={onReanalyze}
          disabled={reanalyzing}
          title="按所选场景重新提炼"
          className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--line)] bg-[var(--surface-raised)] hover:bg-[var(--surface-hover)] px-2.5 py-1.5 text-xs font-medium text-[var(--ink-2)] disabled:opacity-50 transition-colors cursor-pointer"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${reanalyzing ? 'animate-spin text-[var(--accent-ink)]' : ''}`} />
          <span>提炼</span>
        </button>
        <button
          type="button"
          onClick={onOpenNewCard}
          title="手动补充卡片"
          className="p-1.5 rounded-xl border border-[var(--line)] text-[var(--ink-3)] hover:text-[var(--ink-1)] hover:bg-[var(--surface-hover)] transition-colors cursor-pointer"
        >
          <Plus className="w-3.5 h-3.5" />
        </button>
      </div>

      {/* Segmented Category Bar with Framer Motion Sliding Pill */}
      <div className="flex items-center gap-1 p-1 rounded-xl bg-[var(--surface-1)] mb-3">
        {TABS.map((t) => {
          const isActive = activeTab === t.id;
          return (
            <button
              key={t.id}
              type="button"
              onClick={() => setActiveTab(t.id)}
              className={`relative flex-1 py-1 px-2 rounded-lg text-xs font-medium whitespace-nowrap transition-colors cursor-pointer ${
                isActive ? 'text-[var(--ink-1)]' : 'text-[var(--ink-3)] hover:text-[var(--ink-1)]'
              }`}
            >
              {isActive && (
                <motion.span
                  layoutId="insightSegmentPill"
                  transition={{ type: 'spring', stiffness: 500, damping: 36 }}
                  className="absolute inset-0 rounded-lg bg-[var(--surface-raised)] shadow-[0_1px_2px_rgba(0,0,0,0.06)]"
                />
              )}
              <span className="relative z-10">{t.label}</span>
            </button>
          );
        })}
      </div>

      {/* Inline Approval & Obsidian Export Bar (zero bottom-capsule collision) */}
      <div className="flex items-center justify-between gap-2 mb-3 px-0.5">
        <button
          type="button"
          onClick={onToggleApproveAll}
          className="inline-flex items-center gap-1.5 rounded-lg px-2 py-1 text-xs font-medium text-[var(--ink-3)] hover:text-[var(--ink-1)] hover:bg-[var(--surface-hover)] transition-colors cursor-pointer"
        >
          <CheckCheck className="w-3.5 h-3.5 text-[var(--accent-ink)]" />
          <span>全选归档 ({approvedCount}/{cards.length})</span>
        </button>
        <button
          type="button"
          onClick={onOpenExport}
          className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--ink-1)] text-[var(--bg-canvas)] py-1 px-3 text-xs font-semibold hover:opacity-90 transition-opacity cursor-pointer shadow-2xs"
        >
          <FileText className="w-3 h-3" />
          <span>导出 Obsidian 报告</span>
        </button>
      </div>

      {/* Cards Stream */}
      <div className="space-y-3 flex-1 pb-24">
        {visibleCards.length === 0 ? (
          <div className="py-12 text-center text-xs text-[var(--ink-3)]">
            暂无该分类卡片，可点击右上角「提炼」或手动添加
          </div>
        ) : (
          visibleCards.map((card) => {
            const isEditing = editingId === card.id;
            const isApproved = card.approved === 1;
            const lines = card.body
              .split('\n')
              .map((l) => l.trim())
              .filter(Boolean);

            return (
              <div
                key={card.id}
                className={`group rounded-2xl border p-4 transition-all ${
                  isApproved
                    ? 'border-[var(--line)] bg-[var(--accent-tint)]'
                    : 'border-[var(--line)] bg-[var(--surface-raised)] hover:border-[var(--line-strong)]'
                }`}
              >
                <div className="flex items-start gap-2.5">
                  <button
                    type="button"
                    onClick={() => onToggleApprove(card)}
                    title={isApproved ? '已核准归档（点击取消）' : '点击核准归档'}
                    className={`mt-0.5 w-4 h-4 rounded-full border flex items-center justify-center shrink-0 transition-colors cursor-pointer ${
                      isApproved
                        ? 'bg-[var(--accent)] border-[var(--accent)] text-white'
                        : 'border-[var(--line-strong)] hover:border-[var(--accent)]'
                    }`}
                  >
                    {isApproved && <Check className="w-2.5 h-2.5 stroke-[3]" />}
                  </button>

                  <div className="min-w-0 flex-1">
                    <div className="flex items-start justify-between gap-2">
                      <h3 className="text-[14px] font-semibold text-[var(--ink-1)] leading-snug">
                        {card.title}
                      </h3>
                      <span className="shrink-0 rounded-md bg-[var(--surface-1)] px-2 py-0.5 text-[11px] font-medium text-[var(--ink-3)]">
                        {CAT_LABEL[card.category] || card.category}
                      </span>
                    </div>

                    {isEditing ? (
                      <div className="mt-2.5 space-y-2">
                        <input
                          type="text"
                          value={editTitle}
                          onChange={(e) => setEditTitle(e.target.value)}
                          className="w-full rounded-xl border border-[var(--line)] bg-[var(--surface-1)] px-3 py-1.5 text-xs"
                        />
                        <textarea
                          rows={4}
                          value={editBody}
                          onChange={(e) => setEditBody(e.target.value)}
                          className="w-full rounded-xl border border-[var(--line)] bg-[var(--surface-1)] px-3 py-2 text-xs leading-relaxed"
                        />
                        <div className="flex justify-end gap-2">
                          <button
                            type="button"
                            onClick={() => setEditingId(null)}
                            className="px-2.5 py-1 text-xs text-[var(--ink-3)] cursor-pointer"
                          >
                            取消
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              onSaveEdit(card, editTitle, editBody);
                              setEditingId(null);
                            }}
                            className="rounded-lg bg-[var(--accent)] text-white px-3 py-1 text-xs font-medium cursor-pointer"
                          >
                            保存
                          </button>
                        </div>
                      </div>
                    ) : (
                      <div className="mt-2 space-y-1 text-[13px] leading-relaxed text-[var(--ink-2)]">
                        {lines.map((ln, idx) => (
                          <p key={idx} className={/^[•\-*]/.test(ln) ? 'pl-3 -indent-3' : ''}>
                            {ln}
                          </p>
                        ))}
                      </div>
                    )}

                    {card.evidence_quote && !isEditing && (
                      <button
                        type="button"
                        onClick={() => onJumpToQuote(card.wall_time, card.evidence_quote)}
                        className="mt-2.5 w-full flex items-center gap-2 rounded-xl bg-[var(--surface-subtle)] hover:bg-[var(--accent-soft)] px-3 py-1.5 text-left text-[12px] text-[var(--ink-secondary)] hover:text-[var(--accent)] transition-colors cursor-pointer"
                      >
                        <Play className="w-2.5 h-2.5 fill-current shrink-0" />
                        <span className="truncate">
                          {card.wall_time ? `${card.wall_time} · ` : ''}
                          {card.evidence_quote}
                        </span>
                      </button>
                    )}

                    {!isEditing && (
                      <div className="hover-reveal mt-2 flex items-center justify-end gap-1">
                        <button
                          type="button"
                          onClick={() => {
                            setEditingId(card.id);
                            setEditTitle(card.title);
                            setEditBody(card.body);
                          }}
                          className="p-1 rounded-md text-[var(--ink-3)] hover:text-[var(--ink-2)] cursor-pointer"
                          title="编辑卡片"
                        >
                          <Edit3 className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() => onCopyCard(card)}
                          className="p-1 rounded-md text-[var(--ink-3)] hover:text-[var(--ink-2)] cursor-pointer"
                          title="复制卡片文本"
                        >
                          <Copy className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() => onDeleteCard(card.id)}
                          className="p-1 rounded-md text-[var(--ink-3)] hover:text-[var(--danger)] cursor-pointer"
                          title="删除卡片"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
};
