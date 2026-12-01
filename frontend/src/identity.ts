import type React from 'react';

/**
 * 学科与声纹稳定身份色（精选高辨识度 Apple 光学色相，兼顾浅色与深色对比度）
 */
const IDENTITY_PALETTE = [
  '#2563EB', // 皇家蓝 · 工程力学 / 数理
  '#0D9488', // 翡翠青 · 英语 / 外语
  '#7C3AED', // 鸢尾紫 · 嵌入式 / 芯片
  '#D97706', // 琥珀金 · 制图 / 结构
  '#0284C7', // 晴空蓝 · 控制 / 算法
  '#E11D48', // 山茶红 · 重点研讨
  '#4F46E5', // 靛青蓝 · 线代 / 几何
  '#15803D', // 松林绿 · 实验实训
];

export type SubjectGlyphKind = 'mechanics' | 'embedded' | 'language' | 'drawing' | 'math' | 'general';

export const classifySubjectGlyph = (name: string): SubjectGlyphKind => {
  const s = name || '';
  if (/力学|物理|动力学|静力|热学|流体/i.test(s)) return 'mechanics';
  if (/嵌入|单片|ESP|STM|电路|电子|芯片|硬件|射频|PCB|传感器|控制|自动/i.test(s)) return 'embedded';
  if (/英语|法语|外语|听说|精听|四级|六级|阅读|词汇|口语/i.test(s)) return 'language';
  if (/制图|CAD|机械|结构|公差|工艺|制造|装配|SolidWorks/i.test(s)) return 'drawing';
  if (/代数|高数|微积分|矩阵|概率|统计|数学|几何|算法/i.test(s)) return 'math';
  return 'general';
};

export const identityColor = (name: string): string => {
  const s = name || '';
  if (/力学|物理/.test(s)) return '#2563EB';
  if (/嵌入|ESP|电路|硬件|芯片/.test(s)) return '#7C3AED';
  if (/英语|法语|听说|精听|四级/.test(s)) return '#0D9488';
  if (/制图|机械|结构|制造/.test(s)) return '#D97706';
  if (/代数|数学|微积分|矩阵/.test(s)) return '#4F46E5';
  let h = 0;
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) | 0;
  return IDENTITY_PALETTE[Math.abs(h) % IDENTITY_PALETTE.length];
};

export const monogramChar = (name: string): string => {
  const skip = new Set(['高', '等', '大', '学', '的', '与', '《', '》', ' ']);
  const keyMap: Record<string, string> = { 工程力学: '力', 力学: '力', 英语: '英', 线性代数: '线', 机械制图: '图' };
  for (const k of Object.keys(keyMap)) if (name.includes(k)) return keyMap[k];
  for (const ch of name) if (!skip.has(ch)) return ch;
  return name.slice(0, 1) || '·';
};

export const monogramStyle = (name: string): React.CSSProperties => {
  const c = identityColor(name);
  return {
    color: c,
    background: `linear-gradient(145deg, color-mix(in oklab, ${c} 16%, transparent) 0%, color-mix(in oklab, ${c} 8%, transparent) 100%)`,
    boxShadow: `inset 0 0 0 1px color-mix(in oklab, ${c} 22%, transparent), inset 0 1px 0 rgba(255,255,255,0.45)`,
  };
};

/** 昼：按当前时段生成柔和天光氛围层（为毛玻璃卡片提供真实的底部折射环境光） */
export const daylightHue = (d = new Date()): { primary: string; secondary: string; label: string } => {
  const h = d.getHours() + d.getMinutes() / 60;
  if (h >= 5 && h < 9.5) {
    return { primary: '#F59E0B', secondary: '#38BDF8', label: '晨光时段' };
  }
  if (h >= 9.5 && h < 16.5) {
    return { primary: '#3B82F6', secondary: '#14B8A6', label: '日间专注' };
  }
  if (h >= 16.5 && h < 20) {
    return { primary: '#8B5CF6', secondary: '#F97316', label: '暮色复盘' };
  }
  return { primary: '#6366F1', secondary: '#0EA5E9', label: '夜间沉淀' };
};

export const daylightBackground = (info = daylightHue()): string =>
  `radial-gradient(68% 95% at 10% -8%, color-mix(in oklab, var(--accent) 16%, transparent) 0%, transparent 64%),` +
  `radial-gradient(58% 85% at 88% -12%, color-mix(in oklab, ${info.primary} 14%, transparent) 0%, transparent 66%),` +
  `radial-gradient(45% 70% at 52% 18%, color-mix(in oklab, ${info.secondary} 8%, transparent) 0%, transparent 72%)`;
