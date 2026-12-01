import React, { useEffect, useState } from 'react';
import {
  ArrowDown,
  ArrowUp,
  BookMarked,
  Check,
  Code2,
  Copy,
  Cpu,
  Eye,
  LayoutGrid,
  Moon,
  Palette,
  Pause,
  Play,
  Puzzle,
  RotateCcw,
  Sparkles,
  Sun,
  Timer,
  Video,
} from 'lucide-react';
import { ModManifestItem, ModsStatePayload, ThemePrefs, TodayWidgetItem, VocabBookItem } from '../types';

export const ACCENT_SWATCHES = [
  { name: '苹果经典蓝', hex: '#0071E3' },
  { name: '翡翠松石青', hex: '#0D9488' },
  { name: '极简石墨黑', hex: '#27272A' },
  { name: '鸢尾星空紫', hex: '#6366F1' },
  { name: '琥珀暖阳橙', hex: '#D97706' },
  { name: '山茶樱桃红', hex: '#E11D48' },
  { name: '远山晴空蓝', hex: '#0284C7' },
  { name: '森系青苔绿', hex: '#16A34A' },
];

const MOD_TEMPLATE_SNIPPET = `{
  "id": "my-custom-mod",
  "name": "我的自定义拓展组件",
  "version": "1.0.0",
  "author": "YourName",
  "kind": "bench",
  "badge": "自定义Mod",
  "enabled_by_default": true,
  "description": "将此文件夹放入 plugins/ 或私有拓展目录即可自动挂载",
  "bench_config": {
    "tab_label": "项目跟进台",
    "header_title": "自定义领域录音核查台",
    "quick_tags": ["里程碑", "阻塞点", "预算", "测试"]
  }
}`;

const CSS_TOKEN_SNIPPET = `:root {
  --bg-sidebar: #EAECEF;       /* 侧边导航云母底 */
  --bg-stage: #F4F5F8;         /* 主舞台雾光画布 */
  --surface-glass: rgba(255, 255, 255, 0.78); /* 一级毛玻璃卡片 */
  --line: rgba(15, 23, 42, 0.072);
  --ink-1: #16181D;  --ink-2: #454A54;  --ink-3: #6E7480;  --ink-4: #A2A8B4;
  --accent: #0071E3;           /* 调色盘动态注入 */
  --r-md: 10px;  --r-lg: 16px;  --r-xl: 20px;
  --font-sans: -apple-system, "SF Pro Text", "Segoe UI Variable", "PingFang SC", "Noto Sans SC", sans-serif;
}`;

/* ============================================================================
 * Pluggable Today Hub Bento Widgets (Unified 1-Layer Frosted Glass Cards)
 * ========================================================================== */
export const VocabFlashWidgetCard: React.FC<{
  items: VocabBookItem[];
  onOpenVocabBook: () => void;
}> = ({ items, onOpenVocabBook }) => {
  const [idx, setIdx] = useState(0);
  const [revealed, setRevealed] = useState(false);
  const pool = items.filter((v) => v.mastery < 2);
  const activeList = pool.length > 0 ? pool : items;
  const cur = activeList.length > 0 ? activeList[idx % activeList.length] : null;

  return (
    <section className="dt-glass-card p-5 sm:p-6 space-y-3">
      <div className="flex items-center justify-between">
        <h2 className="dt-section-title flex items-center">
          课堂生词
          {items.length > 0 && <span className="dt-count">{items.length}</span>}
        </h2>
        <button
          type="button"
          onClick={onOpenVocabBook}
          className="btn-ghost !h-7 -mr-2 !text-[12px] !text-[var(--ink-tertiary)] hover:!text-[var(--ink-primary)]"
        >
          单词本 ›
        </button>
      </div>

      {!cur ? (
        <div className="py-4 text-[13px] text-[var(--ink-tertiary)]">
          单词本暂空，可在课堂讲义词汇旁点「+」收入
        </div>
      ) : (
        <div
          onClick={() => setRevealed((r) => !r)}
          role="button"
          tabIndex={0}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault();
              setRevealed((r) => !r);
            }
          }}
          className="pt-1 cursor-pointer select-none space-y-2 rounded-xl focus:outline-none"
        >
          <div className="flex items-center justify-between text-[12px] text-[var(--ink-tertiary)]">
            <span className="rounded-md bg-[var(--accent-tint)] px-2 py-0.5 text-[11px] font-medium text-[var(--accent-ink)]">
              {cur.subject_name || '外语词汇'}
            </span>
            <span>{revealed ? '点击隐藏释义' : '点击揭晓释义'}</span>
          </div>
          <div className="pt-0.5 text-[21px] leading-7 font-semibold tracking-tight text-[var(--ink-primary)]">
            {cur.term}{' '}
            {cur.phonetic && (
              <span className="text-[13px] font-normal text-[var(--ink-tertiary)]">{cur.phonetic}</span>
            )}
          </div>
          {revealed ? (
            <div className="pt-1 text-[13px] text-[var(--ink-secondary)] space-y-0.5 border-t border-[var(--line)]">
              <div className="pt-2 font-medium text-[var(--ink-primary)]">{cur.meaning}</div>
              {cur.collocation && <div className="text-[12px]">{cur.collocation}</div>}
            </div>
          ) : (
            <div className="text-[13px] text-[var(--ink-tertiary)]">先默想中文含义，再点开核对</div>
          )}
          {activeList.length > 1 && (
            <div className="pt-2 border-t border-[var(--line)] flex items-center justify-between text-[12px] text-[var(--ink-tertiary)]">
              <span className="font-mono-tabular">
                进度 {(idx % activeList.length) + 1} / {activeList.length}
              </span>
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  setRevealed(false);
                  setIdx((i) => (i + 1) % activeList.length);
                }}
                className="btn-ghost !h-7 -mr-2 !text-[12px]"
              >
                下一个 →
              </button>
            </div>
          )}
        </div>
      )}
    </section>
  );
};

export const FocusTimerWidgetCard: React.FC = () => {
  const [presetMin, setPresetMin] = useState<25 | 45>(25);
  const [secLeft, setSecLeft] = useState(25 * 60);
  const [running, setRunning] = useState(false);

  useEffect(() => {
    if (!running) return;
    const t = window.setInterval(() => {
      setSecLeft((s) => {
        if (s <= 1) {
          setRunning(false);
          return 0;
        }
        return s - 1;
      });
    }, 1000);
    return () => window.clearInterval(t);
  }, [running]);

  const mm = String(Math.floor(secLeft / 60)).padStart(2, '0');
  const ss = String(secLeft % 60).padStart(2, '0');

  return (
    <section className="dt-glass-card p-5 sm:p-6 space-y-3.5">
      <div className="flex items-center justify-between">
        <h2 className="dt-section-title">专注计时</h2>
        <div className="inline-flex rounded-lg bg-[var(--surface-1)] p-0.5 text-[12px]">
          {([25, 45] as const).map((m) => (
            <button
              key={m}
              type="button"
              onClick={() => {
                setRunning(false);
                setPresetMin(m);
                setSecLeft(m * 60);
              }}
              className={`rounded-md px-2.5 py-0.5 cursor-pointer ${
                presetMin === m
                  ? 'bg-[var(--surface-raised)] text-[var(--ink-primary)] font-medium shadow-[0_1px_2px_rgba(0,0,0,0.06)]'
                  : 'text-[var(--ink-tertiary)]'
              }`}
            >
              {m}m
            </button>
          ))}
        </div>
      </div>

      <div className="flex items-center justify-between pt-1">
        <div className="font-mono-tabular text-figure font-semibold text-[var(--ink-primary)]">
          {mm}:{ss}
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setRunning((r) => !r)}
            className="btn-primary !h-8 !px-3.5"
          >
            {running ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
            <span>{running ? '暂停' : '开始'}</span>
          </button>
          <button
            type="button"
            onClick={() => {
              setRunning(false);
              setSecLeft(presetMin * 60);
            }}
            title="重置计时"
            className="btn-icon"
          >
            <RotateCcw className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    </section>
  );
};

export const Esp32DockWidgetCard: React.FC = () => {
  return (
    <section className="dt-glass-card p-5 sm:p-6 space-y-3">
      <div className="flex items-center justify-between">
        <h2 className="dt-section-title">ESP32 桌面底座</h2>
        <span className="inline-flex items-center gap-1.5 rounded-full bg-[var(--accent-tint)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--accent-ink)]">
          <span className="w-1.5 h-1.5 rounded-full bg-[var(--accent)]" />
          接口就绪
        </span>
      </div>
      <p className="text-[13px] text-[var(--ink-secondary)] leading-relaxed">
        墨水屏拉取与实体按键打标接口已开放，焊接联调时直接请求本机 <code>8320</code> 端口即可联动待办。
      </p>
      <div className="pt-2 border-t border-[var(--line)] text-[12px] leading-5 text-[var(--ink-secondary)] space-y-1">
        <div><code>GET /api/widget/summary</code> · 精简课表与待办</div>
        <div><code>POST /api/hardware/bookmark</code> · 静默时间戳打标</div>
      </div>
    </section>
  );
};

/* ============================================================================
 * Main Mod Marketplace, Bento Layout Composer & Theme Palette Studio
 * ========================================================================== */
interface ModAndThemeHubViewProps {
  modsState: ModsStatePayload | null;
  dark?: boolean;
  demoMode: boolean;
  onToggleDark?: () => void;
  onToggleDemoMode: (next: boolean) => void;
  onToggleMod: (modId: string, enabled: boolean) => Promise<void>;
  onUpdatePreferences: (payload: {
    today_widgets?: TodayWidgetItem[];
    theme?: Partial<ThemePrefs>;
  }) => Promise<void>;
  onOpenBenchMod?: (modId: string) => void;
  onToast: (msg: string) => void;
}

export const ModAndThemeHubView: React.FC<ModAndThemeHubViewProps> = ({
  modsState,
  dark = false,
  demoMode,
  onToggleDark,
  onToggleDemoMode,
  onToggleMod,
  onUpdatePreferences,
  onOpenBenchMod,
  onToast,
}) => {
  const [kindFilter, setKindFilter] = useState<'all' | 'widget' | 'bench' | 'extractor' | 'theme'>('all');

  const theme = modsState?.theme || { accent: '#0071E3', surface: 'frosted', radius: 'rounded' };
  const widgets = modsState?.today_widgets || [];
  const mods = modsState?.mods || [];

  const filteredMods = mods.filter((m) => kindFilter === 'all' || m.kind === kindFilter);

  const moveWidgetInColumn = async (idx: number, dir: -1 | 1) => {
    const cur = widgets[idx];
    if (!cur) return;
    let peerIdx = idx + dir;
    while (peerIdx >= 0 && peerIdx < widgets.length && widgets[peerIdx].column !== cur.column) {
      peerIdx += dir;
    }
    if (peerIdx < 0 || peerIdx >= widgets.length) return;
    const copy = [...widgets];
    const tmp = copy[idx];
    copy[idx] = copy[peerIdx];
    copy[peerIdx] = tmp;
    await onUpdatePreferences({ today_widgets: copy });
  };

  const toggleWidget = async (wid: string) => {
    const copy = widgets.map((w) => (w.id === wid ? { ...w, enabled: !w.enabled } : w));
    await onUpdatePreferences({ today_widgets: copy });
  };

  const flipWidgetColumn = async (wid: string) => {
    const copy = widgets.map((w) =>
      w.id === wid ? { ...w, column: w.column === 'left' ? ('right' as const) : ('left' as const) } : w
    );
    await onUpdatePreferences({ today_widgets: copy });
  };

  const segBtn = (active: boolean) =>
    `h-7 px-3 rounded-md text-[12px] cursor-pointer transition-colors ${
      active
        ? 'bg-[var(--surface-raised)] text-[var(--ink-primary)] font-medium shadow-[0_0_0_0.5px_var(--line-strong),0_1px_2px_rgba(0,0,0,0.06)]'
        : 'text-[var(--ink-tertiary)] hover:text-[var(--ink-primary)]'
    }`;

  return (
    <div className="mx-auto max-w-[1120px] px-5 sm:px-8 pt-7 pb-24 space-y-8">
      <div>
        <h1 className="text-display text-[var(--ink-primary)]">外观与拓展</h1>
        <p className="mt-1 text-[13px] text-[var(--ink-tertiary)]">个性调色盘、表面材质、首页小组件编排与声明式 Mod 插件</p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* 外观：一层毛玻璃控制舱 */}
        <section className="lg:col-span-6 dt-glass-card p-5 sm:p-6">
          <div className="flex items-baseline justify-between mb-4">
            <h2 className="dt-section-title">外观定制</h2>
            <button
              type="button"
              onClick={async () => {
                await onUpdatePreferences({
                  theme: { accent: '#0071E3', surface: 'frosted', radius: 'rounded' },
                });
                onToast('已恢复默认外观');
              }}
              className="btn-ghost !h-7 -mr-2 !text-[12px] !text-[var(--ink-tertiary)]"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              <span>恢复默认</span>
            </button>
          </div>

          <div className="grid grid-cols-[72px_minmax(0,1fr)] gap-x-4 gap-y-4 items-center pt-1">
            <span className="text-[13px] text-[var(--ink-secondary)]">强调色</span>
            <div className="flex flex-wrap items-center gap-2">
              {ACCENT_SWATCHES.map((sw) => {
                const active = theme.accent.toLowerCase() === sw.hex.toLowerCase();
                return (
                  <button
                    key={sw.hex}
                    type="button"
                    title={sw.name}
                    aria-label={sw.name}
                    aria-pressed={active}
                    onClick={() => onUpdatePreferences({ theme: { accent: sw.hex } })}
                    style={{ backgroundColor: sw.hex }}
                    className={`w-6 h-6 rounded-full cursor-pointer transition-shadow ${
                      active
                        ? 'ring-2 ring-offset-2 ring-offset-[var(--bg-canvas)] ring-[var(--ink-primary)]'
                        : 'hover:ring-2 hover:ring-offset-2 hover:ring-offset-[var(--bg-canvas)] hover:ring-[var(--line-strong)]'
                    }`}
                  />
                );
              })}
              <label
                title="自定义任意强调色"
                className="ml-1 inline-flex items-center gap-1.5 h-7 px-2 rounded-md text-[12px] text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] cursor-pointer"
              >
                <input
                  type="color"
                  value={theme.accent.startsWith('#') && theme.accent.length === 7 ? theme.accent : '#0071E3'}
                  onChange={(e) => onUpdatePreferences({ theme: { accent: e.target.value } })}
                  className="w-4 h-4 rounded-full border-0 bg-transparent cursor-pointer"
                />
                <span>自选</span>
              </label>
            </div>

            <span className="text-[13px] text-[var(--ink-secondary)]">材质</span>
            <div className="inline-flex flex-wrap w-fit rounded-lg bg-[var(--surface-selected)] p-0.5" role="radiogroup">
              {[
                { id: 'frosted', title: '流光玻璃', desc: '液态微折射 + 弥散流光底 + 鼠标镜面追光' },
                { id: 'subtle', title: '静谧磨砂', desc: '柔和静态半透毛玻璃，关闭流光球与鼠标追光' },
                { id: 'flat', title: '实色', desc: '零模糊实色纸面，低配核显满帧省电' },
                { id: 'warm', title: '宣纸', desc: '暖米色低蓝光纸面，长文精读护眼' },
              ].map((s) => (
                <button
                  key={s.id}
                  type="button"
                  role="radio"
                  aria-checked={theme.surface === s.id}
                  title={s.desc}
                  onClick={() => onUpdatePreferences({ theme: { surface: s.id } })}
                  className={segBtn(theme.surface === s.id)}
                >
                  {s.title}
                </button>
              ))}
            </div>

            <span className="text-[13px] text-[var(--ink-secondary)]">圆角</span>
            <div className="inline-flex w-fit rounded-lg bg-[var(--surface-selected)] p-0.5" role="radiogroup">
              {[
                { id: 'rounded', label: '圆润' },
                { id: 'sharp', label: '利落' },
              ].map((r) => (
                <button
                  key={r.id}
                  type="button"
                  role="radio"
                  aria-checked={theme.radius === r.id}
                  onClick={() => onUpdatePreferences({ theme: { radius: r.id } })}
                  className={segBtn(theme.radius === r.id)}
                >
                  {r.label}
                </button>
              ))}
            </div>

            {onToggleDark && (
              <>
                <span className="text-[13px] text-[var(--ink-secondary)]">明暗</span>
                <div className="inline-flex w-fit rounded-lg bg-[var(--surface-selected)] p-0.5" role="radiogroup">
                  <button
                    type="button"
                    role="radio"
                    aria-checked={!dark}
                    onClick={() => dark && onToggleDark()}
                    className={segBtn(!dark)}
                  >
                    浅色
                  </button>
                  <button
                    type="button"
                    role="radio"
                    aria-checked={dark}
                    onClick={() => !dark && onToggleDark()}
                    className={segBtn(dark)}
                  >
                    深色
                  </button>
                </div>
              </>
            )}

            <span className="text-[13px] text-[var(--ink-secondary)]">演示模式</span>
            <div className="flex items-center gap-3">
              <button
                type="button"
                role="switch"
                aria-checked={demoMode}
                aria-label="演示模式"
                onClick={() => onToggleDemoMode(!demoMode)}
                className={`relative inline-flex w-9 h-5 shrink-0 rounded-full transition-colors cursor-pointer ${
                  demoMode ? 'bg-[var(--accent)]' : 'bg-[var(--line-strong)]'
                }`}
              >
                <span
                  className={`absolute top-0.5 w-4 h-4 rounded-full bg-white shadow-[0_1px_2px_rgba(0,0,0,0.2)] transition-all ${
                    demoMode ? 'left-[18px]' : 'left-0.5'
                  }`}
                />
              </button>
              <span className="text-[12px] text-[var(--ink-tertiary)]">用脱敏数据替换全部视图，适合录屏</span>
            </div>
          </div>
        </section>

        {/* 首页模块编排 */}
        <section className="lg:col-span-6 dt-glass-card p-5 sm:p-6">
          <div className="flex items-baseline justify-between mb-3">
            <h2 className="dt-section-title">首页模块编排</h2>
            <span className="text-[12px] text-[var(--ink-tertiary)]">勾选启停 · 左右调栏 · 上下排序</span>
          </div>

          <div className="divide-y divide-[var(--line)]">
            {widgets.map((w, idx) => {
              const hasPrevInCol = widgets.slice(0, idx).some((x) => x.column === w.column);
              const hasNextInCol = widgets.slice(idx + 1).some((x) => x.column === w.column);
              return (
                <div
                  key={w.id}
                  className="group h-11 flex items-center justify-between gap-2"
                >
                  <label className="flex items-center gap-2.5 min-w-0 cursor-pointer flex-1">
                    <input
                      type="checkbox"
                      checked={w.enabled}
                      onChange={() => toggleWidget(w.id)}
                      className="rounded accent-[var(--accent)] w-4 h-4 cursor-pointer"
                    />
                    <span
                      className={`text-[14px] truncate ${
                        w.enabled ? 'text-[var(--ink-primary)]' : 'text-[var(--ink-tertiary)]'
                      }`}
                    >
                      {w.title}
                    </span>
                  </label>

                  <div className="flex items-center gap-1 shrink-0">
                    <div className="inline-flex rounded-md bg-[var(--surface-1)] p-0.5" title="放在左栏 / 右栏">
                      <button
                        type="button"
                        onClick={() => w.column !== 'left' && flipWidgetColumn(w.id)}
                        className={`h-6 px-2 rounded text-[12px] cursor-pointer ${
                          w.column === 'left'
                            ? 'bg-[var(--surface-raised)] text-[var(--ink-primary)] shadow-[0_0_0_0.5px_var(--line-strong)]'
                            : 'text-[var(--ink-tertiary)]'
                        }`}
                      >
                        左
                      </button>
                      <button
                        type="button"
                        onClick={() => w.column !== 'right' && flipWidgetColumn(w.id)}
                        className={`h-6 px-2 rounded text-[12px] cursor-pointer ${
                          w.column === 'right'
                            ? 'bg-[var(--surface-raised)] text-[var(--ink-primary)] shadow-[0_0_0_0.5px_var(--line-strong)]'
                            : 'text-[var(--ink-tertiary)]'
                        }`}
                      >
                        右
                      </button>
                    </div>
                    <button
                      type="button"
                      disabled={!hasPrevInCol}
                      onClick={() => moveWidgetInColumn(idx, -1)}
                      aria-label="在当前分栏上移"
                      className="btn-icon !w-6 !h-6 disabled:opacity-25"
                    >
                      <ArrowUp className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      disabled={!hasNextInCol}
                      onClick={() => moveWidgetInColumn(idx, 1)}
                      aria-label="在当前分栏下移"
                      className="btn-icon !w-6 !h-6 disabled:opacity-25"
                    >
                      <ArrowDown className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      </div>

      {/* Mod 与插件：这里的卡片是合理的——每个 Mod 是能单独启停的独立物件 */}
      <section>
        <div className="flex flex-wrap items-baseline justify-between gap-3 mb-5">
          <div>
            <h2 className="dt-section-title flex items-baseline">
              Mod 与插件
              <span className="dt-count">{mods.length}</span>
            </h2>
            <p className="mt-1 text-[12px] text-[var(--ink-tertiary)]">
              自动扫描 <code>plugins/</code> 与本地私有拓展目录，启用后立即挂载
            </p>
          </div>

          <div className="inline-flex flex-wrap rounded-lg bg-[var(--surface-1)] p-0.5">
            {[
              { id: 'all' as const, label: '全部' },
              { id: 'widget' as const, label: '首页小组件' },
              { id: 'bench' as const, label: '工作台' },
              { id: 'extractor' as const, label: '提炼模板' },
              { id: 'theme' as const, label: '主题' },
            ].map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setKindFilter(tab.id)}
                className={segBtn(kindFilter === tab.id)}
              >
                {tab.label}
              </button>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {filteredMods.map((m: ModManifestItem) => (
            <div
              key={m.id}
              className="dt-card p-5 flex flex-col justify-between gap-4"
            >
              <div className="space-y-1.5">
                <div className="text-[15px] leading-[22px] font-semibold text-[var(--ink-primary)]">{m.name}</div>
                <div className="text-[12px] text-[var(--ink-tertiary)]">
                  <span className="font-mono-tabular">v{m.version}</span> · {m.author} · {m.badge}
                </div>
                <p className="pt-1 text-[13px] leading-[21px] text-[var(--ink-secondary)]">{m.description}</p>
              </div>

              <div className="flex items-center justify-between gap-2">
                {m.kind === 'bench' && m.enabled && onOpenBenchMod ? (
                  <button
                    type="button"
                    onClick={() => onOpenBenchMod(m.id)}
                    className="btn-ghost !h-7 -ml-2 !text-[12px]"
                  >
                    <span>打开工作台 ›</span>
                  </button>
                ) : (
                  <span className="text-[12px] text-[var(--ink-4)] font-mono-tabular truncate">{m.id}</span>
                )}

                <button
                  type="button"
                  role="switch"
                  aria-checked={m.enabled}
                  aria-label={m.enabled ? `停用 ${m.name}` : `启用 ${m.name}`}
                  onClick={() => onToggleMod(m.id, !m.enabled)}
                  className={`relative inline-flex w-9 h-5 shrink-0 rounded-full transition-colors cursor-pointer ${
                    m.enabled ? 'bg-[var(--accent)]' : 'bg-[var(--line-strong)]'
                  }`}
                >
                  <span
                    className={`absolute top-0.5 w-4 h-4 rounded-full bg-white shadow-[0_1px_2px_rgba(0,0,0,0.2)] transition-all ${
                      m.enabled ? 'left-[18px]' : 'left-0.5'
                    }`}
                  />
                </button>
              </div>
            </div>
          ))}
        </div>

        {/* 开发者：Mod 模板与 CSS 变量 */}
        <details className="group mt-8">
          <summary className="list-none inline-flex items-center gap-1.5 cursor-pointer text-[13px] text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]">
            <span>写一个自己的 Mod</span>
            <span className="text-[var(--ink-tertiary)] transition-transform group-open:rotate-90">›</span>
          </summary>
          <div className="mt-4 grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
            <div className="lg:col-span-5 text-[13px] text-[var(--ink-secondary)] space-y-2 leading-[21px]">
              <p>
                1. <strong>公开共享 Mod</strong>：在仓库 <code>plugins/&lt;你的mod名&gt;/</code> 下新建 <code>manifest.json</code>，刷新页面即可在上方一键开关。
              </p>
              <p>
                2. <strong>仅自己可见的私有 Mod</strong>：在 <code>config.local.json</code> 配置 <code>private_plugins_dir</code> 指向仓库外的私有目录，本地正常加载，<code>git push</code> 时天然隔离。
              </p>
              <button
                type="button"
                onClick={async () => {
                  await navigator.clipboard.writeText(MOD_TEMPLATE_SNIPPET);
                  onToast('已复制 manifest.json 开发模板');
                }}
                className="btn-secondary !h-7 !text-[12px]"
              >
                <Copy className="w-3.5 h-3.5" />
                <span>复制 manifest.json 模板</span>
              </button>
            </div>
            <pre className="lg:col-span-7 rounded-xl bg-[var(--surface-1)] p-4 text-[12px] overflow-x-auto leading-relaxed">
              <code>{MOD_TEMPLATE_SNIPPET}</code>
            </pre>
          </div>
        </details>

        <details className="group mt-3">
          <summary className="list-none inline-flex items-center gap-1.5 cursor-pointer text-[13px] text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]">
            <span>CSS 变量表（二次开发换肤）</span>
            <span className="text-[var(--ink-tertiary)] transition-transform group-open:rotate-90">›</span>
          </summary>
          <div className="mt-4 space-y-2">
            <pre className="rounded-xl bg-[var(--surface-1)] p-4 text-[12px] overflow-x-auto leading-relaxed">
              <code>{CSS_TOKEN_SNIPPET}</code>
            </pre>
            <button
              type="button"
              onClick={async () => {
                await navigator.clipboard.writeText(CSS_TOKEN_SNIPPET);
                onToast('已复制 CSS 主题变量模板');
              }}
              className="btn-secondary !h-7 !text-[12px]"
            >
              <Copy className="w-3.5 h-3.5" />
              <span>复制 CSS 变量模板</span>
            </button>
          </div>
        </details>
      </section>
    </div>
  );
};
