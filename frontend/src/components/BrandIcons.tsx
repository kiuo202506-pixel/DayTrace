import React, { useId } from 'react';
import { classifySubjectGlyph, identityColor } from '../identity';

/**
 * DayTrace · 昼迹 定制品牌主标志、四主模块光学图标与学科专属几何徽标
 *
 * 设计语言：
 *   - 昼（日晷天光弧）：圆角深空石墨底板 + 顶部主题强调色星芒散射 + 日行轨迹圆弧
 *   - 迹（非对称谐波声柱）：五根圆头能量柱托起顶部天顶光点，随个性化调色盘实时联动
 */
export const DayTraceLogo: React.FC<{ size?: number; className?: string; tile?: boolean }> = ({
  size = 28,
  className = '',
  tile = true,
}) => {
  const uid = useId().replace(/:/g, '');
  const bgGradId = `dt-bg-${uid}`;
  const auraGradId = `dt-aura-${uid}`;

  if (!tile) {
    return (
      <svg
        width={size}
        height={size}
        viewBox="0 0 24 24"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        aria-hidden="true"
        className={`shrink-0 select-none ${className}`}
      >
        <path d="M4.5 14.5A8.5 8.5 0 0 1 19.5 14.5" stroke="currentColor" strokeOpacity="0.28" strokeWidth="1.4" strokeLinecap="round" />
        <line x1="6.4" y1="13.2" x2="6.4" y2="18.2" stroke="currentColor" strokeOpacity="0.65" strokeWidth="2.1" strokeLinecap="round" />
        <line x1="9.2" y1="9.8" x2="9.2" y2="19.2" stroke="currentColor" strokeOpacity="0.88" strokeWidth="2.1" strokeLinecap="round" />
        <line x1="12" y1="7.8" x2="12" y2="20" stroke="currentColor" strokeWidth="2.25" strokeLinecap="round" />
        <line x1="14.8" y1="10.6" x2="14.8" y2="18.8" stroke="currentColor" strokeOpacity="0.85" strokeWidth="2.1" strokeLinecap="round" />
        <line x1="17.6" y1="12.8" x2="17.6" y2="17.8" stroke="currentColor" strokeOpacity="0.62" strokeWidth="2.1" strokeLinecap="round" />
        <circle cx="12" cy="4.2" r="2" fill="var(--accent)" />
      </svg>
    );
  }

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 36 36"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
      className={`shrink-0 select-none ${className}`}
    >
      <defs>
        <linearGradient id={bgGradId} x1="4" y1="2" x2="32" y2="34" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#2A2E39" />
          <stop offset="55%" stopColor="#171A22" />
          <stop offset="100%" stopColor="#0E1016" />
        </linearGradient>
        <radialGradient id={auraGradId} cx="50%" cy="22%" r="64%">
          <stop offset="0%" stopColor="var(--accent)" stopOpacity="0.42" />
          <stop offset="100%" stopColor="var(--accent)" stopOpacity="0" />
        </radialGradient>
      </defs>

      <rect x="1" y="1" width="34" height="34" rx="9.5" fill={`url(#${bgGradId})`} />
      <rect x="1" y="1" width="34" height="34" rx="9.5" fill={`url(#${auraGradId})`} />
      <rect x="1.5" y="1.5" width="33" height="33" rx="9" stroke="rgba(255,255,255,0.18)" strokeWidth="1" />

      <path
        d="M7.8 20.6A10.6 10.6 0 0 1 28.2 20.6"
        stroke="rgba(255,255,255,0.28)"
        strokeWidth="1.35"
        strokeLinecap="round"
      />

      <line x1="10.2" y1="18.2" x2="10.2" y2="23.4" stroke="rgba(255,255,255,0.68)" strokeWidth="2.15" strokeLinecap="round" />
      <line x1="14.1" y1="14.0" x2="14.1" y2="25.2" stroke="rgba(255,255,255,0.92)" strokeWidth="2.15" strokeLinecap="round" />
      <line x1="18.0" y1="11.2" x2="18.0" y2="26.5" stroke="#FFFFFF" strokeWidth="2.35" strokeLinecap="round" />
      <line x1="21.9" y1="15.2" x2="21.9" y2="24.6" stroke="rgba(255,255,255,0.88)" strokeWidth="2.15" strokeLinecap="round" />
      <line x1="25.8" y1="17.6" x2="25.8" y2="22.8" stroke="rgba(255,255,255,0.64)" strokeWidth="2.15" strokeLinecap="round" />

      <circle cx="18" cy="7.2" r="2.15" fill="var(--accent)" />
      <circle cx="18" cy="7.2" r="0.95" fill="#FFFFFF" fillOpacity="0.9" />
    </svg>
  );
};

interface ModuleIconProps {
  active?: boolean;
  className?: string;
}

/** 1. 今日：晨昏地平线 + 升起日盘 */
export const ModuleTodayIcon: React.FC<ModuleIconProps> = ({ active = false, className = 'w-4 h-4' }) => (
  <svg viewBox="0 0 18 18" fill="none" aria-hidden="true" className={`shrink-0 ${className}`}>
    <path d="M2.6 12.6H15.4" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
    <path
      d="M5.4 12.6A3.6 3.6 0 0 1 12.6 12.6"
      fill="currentColor"
      fillOpacity={active ? 0.26 : 0.08}
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
    />
    <path d="M9 4.1V5.7" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
    <path d="M4.3 6.8L5.4 7.9" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
    <path d="M13.7 6.8L12.6 7.9" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
  </svg>
);

/** 1b. 待办：圆角核对清单 + 对勾高亮章 */
export const ModuleTodoIcon: React.FC<ModuleIconProps> = ({ active = false, className = 'w-4 h-4' }) => (
  <svg viewBox="0 0 18 18" fill="none" aria-hidden="true" className={`shrink-0 ${className}`}>
    <rect
      x="2.5"
      y="2.6"
      width="13"
      height="12.8"
      rx="3.2"
      fill="currentColor"
      fillOpacity={active ? 0.24 : 0.07}
      stroke="currentColor"
      strokeWidth="1.55"
    />
    <path
      d="M5.7 9.1L7.85 11.25L12.35 6.55"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
);

/** 2. 复盘：双轨声学切片 + 游标轴 */
export const ModuleReviewIcon: React.FC<ModuleIconProps> = ({ active = false, className = 'w-4 h-4' }) => (
  <svg viewBox="0 0 18 18" fill="none" aria-hidden="true" className={`shrink-0 ${className}`}>
    <rect
      x="2.2"
      y="3.8"
      width="8.2"
      height="3.6"
      rx="1.6"
      fill="currentColor"
      fillOpacity={active ? 0.24 : 0.06}
      stroke="currentColor"
      strokeWidth="1.55"
    />
    <rect
      x="2.2"
      y="10.6"
      width="6.2"
      height="3.6"
      rx="1.6"
      fill="currentColor"
      fillOpacity={active ? 0.16 : 0.04}
      stroke="currentColor"
      strokeWidth="1.55"
    />
    <path d="M13.5 3.1V14.9" stroke="currentColor" strokeWidth="1.55" strokeLinecap="round" />
    <circle
      cx="13.5"
      cy="8.4"
      r="1.8"
      fill="currentColor"
      fillOpacity={active ? 0.34 : 0.12}
      stroke="currentColor"
      strokeWidth="1.5"
    />
  </svg>
);

/** 3. 学习：对称展开讲义册 + 丝带书签 */
export const ModuleStudyIcon: React.FC<ModuleIconProps> = ({ active = false, className = 'w-4 h-4' }) => (
  <svg viewBox="0 0 18 18" fill="none" aria-hidden="true" className={`shrink-0 ${className}`}>
    <path
      d="M9 4.5C7.35 3.55 4.85 3.45 2.35 4.15V13.85C4.85 13.15 7.35 13.25 9 14.2C10.65 13.25 13.15 13.15 15.65 13.85V4.15C13.15 3.45 10.65 3.55 9 4.5Z"
      fill="currentColor"
      fillOpacity={active ? 0.22 : 0.06}
      stroke="currentColor"
      strokeWidth="1.55"
      strokeLinejoin="round"
    />
    <path d="M9 4.6V14.1" stroke="currentColor" strokeWidth="1.45" strokeLinecap="round" />
    <path d="M12.4 3.9V7.8" stroke="currentColor" strokeWidth="1.55" strokeLinecap="round" />
  </svg>
);

/** 4. 人物与拓展：人物圆核 + 模块化积木矩阵 */
export const ModuleExtendIcon: React.FC<ModuleIconProps> = ({ active = false, className = 'w-4 h-4' }) => (
  <svg viewBox="0 0 18 18" fill="none" aria-hidden="true" className={`shrink-0 ${className}`}>
    <circle
      cx="5.6"
      cy="5.6"
      r="2.6"
      fill="currentColor"
      fillOpacity={active ? 0.26 : 0.06}
      stroke="currentColor"
      strokeWidth="1.55"
    />
    <rect x="2.9" y="10.3" width="5.0" height="4.8" rx="1.5" stroke="currentColor" strokeWidth="1.55" />
    <rect x="10.2" y="10.3" width="4.9" height="4.8" rx="1.5" stroke="currentColor" strokeWidth="1.55" />
    <rect
      x="10.3"
      y="3.0"
      width="4.7"
      height="4.7"
      rx="1.45"
      transform="rotate(12 12.65 5.35)"
      fill="currentColor"
      fillOpacity={active ? 0.3 : 0.1}
      stroke="currentColor"
      strokeWidth="1.5"
    />
  </svg>
);

/**
 * 学科专属双色调几何图形徽标（彻底告别钉钉通讯录式的「力 / 嵌 / 英」单字方块）
 */
export const SubjectEmblem: React.FC<{ name: string; size?: 'sm' | 'md' | 'lg'; className?: string }> = ({
  name,
  size = 'md',
  className = '',
}) => {
  const kind = classifySubjectGlyph(name);
  const color = identityColor(name);
  const dimCls =
    size === 'sm'
      ? 'w-7 h-7 rounded-[8px]'
      : size === 'lg'
      ? 'w-11 h-11 rounded-[13px]'
      : 'w-10 h-10 rounded-[12px]';
  const svgSize = size === 'sm' ? 15 : size === 'lg' ? 22 : 20;

  return (
    <span
      aria-hidden="true"
      style={{
        color,
        background: `linear-gradient(145deg, color-mix(in oklab, ${color} 18%, var(--surface-raised)) 0%, color-mix(in oklab, ${color} 8%, var(--surface-raised)) 100%)`,
        boxShadow: `inset 0 0 0 1px color-mix(in oklab, ${color} 22%, transparent), inset 0 1px 0 rgba(255,255,255,0.6), 0 2px 6px -1px color-mix(in oklab, ${color} 16%, transparent)`,
      }}
      className={`inline-flex items-center justify-center shrink-0 select-none ${dimCls} ${className}`}
    >
      {kind === 'mechanics' && (
        /* 三维正交力矢坐标系 + 力矩旋转弧 */
        <svg width={svgSize} height={svgSize} viewBox="0 0 20 20" fill="none">
          <path d="M10 10V3.2M10 3.2L8.1 5.1M10 3.2L11.9 5.1" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" />
          <path d="M10 10L16.2 13.6M16.2 13.6L15.4 11.1M16.2 13.6L13.7 14.1" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" />
          <path d="M10 10L4.0 13.8" stroke="currentColor" strokeOpacity="0.65" strokeWidth="1.6" strokeLinecap="round" />
          <path d="M6.8 6.4A4.4 4.4 0 0 1 13.8 7.2" stroke="currentColor" strokeOpacity="0.45" strokeWidth="1.4" strokeLinecap="round" />
          <circle cx="10" cy="10" r="1.6" fill="currentColor" />
        </svg>
      )}
      {kind === 'embedded' && (
        /* QFN 芯片封装核 + 射频引脚脉冲 */
        <svg width={svgSize} height={svgSize} viewBox="0 0 20 20" fill="none">
          <rect x="5.2" y="5.2" width="9.6" height="9.6" rx="2.4" fill="currentColor" fillOpacity="0.16" stroke="currentColor" strokeWidth="1.6" />
          <rect x="8" y="8" width="4" height="4" rx="0.9" fill="currentColor" />
          <path d="M8 2.6V5.0M12 2.6V5.0M8 15.0V17.4M12 15.0V17.4M2.6 8H5.0M2.6 12H5.0M15.0 8H17.4M15.0 12H17.4" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
        </svg>
      )}
      {kind === 'language' && (
        /* 语篇声波包络 + 双语声韵圆环 */
        <svg width={svgSize} height={svgSize} viewBox="0 0 20 20" fill="none">
          <rect x="2.6" y="3.4" width="14.8" height="11.4" rx="3.8" fill="currentColor" fillOpacity="0.14" stroke="currentColor" strokeWidth="1.55" />
          <path d="M6.8 14.8L5.2 17.2L8.8 14.8" stroke="currentColor" strokeWidth="1.55" strokeLinecap="round" strokeLinejoin="round" />
          <path d="M6.6 9.1V9.9M9.0 7.1V11.9M11.4 8.0V11.0M13.6 9.0V10.0" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" />
        </svg>
      )}
      {kind === 'drawing' && (
        /* 机械工程图圆规基准线与正交投影 */
        <svg width={svgSize} height={svgSize} viewBox="0 0 20 20" fill="none">
          <circle cx="10" cy="10" r="6.2" fill="currentColor" fillOpacity="0.12" stroke="currentColor" strokeWidth="1.55" />
          <path d="M10 2.5V17.5M2.5 10H17.5" stroke="currentColor" strokeOpacity="0.55" strokeWidth="1.3" strokeLinecap="round" />
          <circle cx="10" cy="10" r="2.2" stroke="currentColor" strokeWidth="1.55" />
        </svg>
      )}
      {kind === 'math' && (
        /* 线性空间矩阵括号 + 特征曲线 */
        <svg width={svgSize} height={svgSize} viewBox="0 0 20 20" fill="none">
          <path d="M6.2 4H4.2C3.65 4 3.2 4.45 3.2 5V15C3.2 15.55 3.65 16 4.2 16H6.2" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" />
          <path d="M13.8 4H15.8C16.35 4 16.8 4.45 16.8 5V15C16.8 15.55 16.35 16 15.8 16H13.8" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" />
          <path d="M6.8 12.8C8.4 12.8 9.2 7.2 10.8 7.2C12.0 7.2 12.5 9.8 13.4 9.8" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" />
          <circle cx="7.5" cy="7.5" r="1.1" fill="currentColor" />
          <circle cx="12.5" cy="12.6" r="1.1" fill="currentColor" />
        </svg>
      )}
      {kind === 'general' && (
        <svg width={svgSize} height={svgSize} viewBox="0 0 20 20" fill="none">
          <path
            d="M10 5.2C8.1 4.1 5.3 4.0 2.8 4.7V15.3C5.3 14.6 8.1 14.7 10 15.8C11.9 14.7 14.7 14.6 17.2 15.3V4.7C14.7 4.0 11.9 4.1 10 5.2Z"
            fill="currentColor"
            fillOpacity="0.15"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinejoin="round"
          />
          <path d="M10 5.3V15.6" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
        </svg>
      )}
    </span>
  );
};

/** 侧边栏动态收起/展开图标 */
export const SidebarToggleIcon: React.FC<{ open: boolean; className?: string }> = ({
  open,
  className = 'w-4 h-4',
}) => (
  <svg viewBox="0 0 18 18" fill="none" aria-hidden="true" className={`shrink-0 ${className}`}>
    <rect x="2" y="3" width="14" height="12" rx="2.8" stroke="currentColor" strokeWidth="1.5" />
    <line
      x1={open ? '6.6' : '4.6'}
      y1="3.4"
      x2={open ? '6.6' : '4.6'}
      y2="14.6"
      stroke="currentColor"
      strokeWidth="1.5"
      className="transition-all duration-200 ease-out"
    />
    <path
      d={open ? 'M11.6 7.3L9.7 9L11.6 10.7' : 'M9.2 7.3L11.1 9L9.2 10.7'}
      stroke="currentColor"
      strokeWidth="1.45"
      strokeLinecap="round"
      strokeLinejoin="round"
      className="transition-all duration-200 ease-out"
    />
  </svg>
);
