import React, { useEffect, useRef } from 'react';
import { daylightHue } from '../identity';

/**
 * DayTrace · 昼迹 零安装原生光学玻璃底座（Optical Glass & Specular Engine）
 *
 * 包含三层原生硬件加速能力（零第三方重型包、零 React 渲染抖动）：
 *   1. 内联 SVG 液态透镜微折射滤镜 (#dt-liquid-refract)：供 Chromium backdrop-filter 调用，产生柔和边缘折射弯曲
 *   2. 多源弥散流光底景 (Aurora Prism Stage)：铺设在非长文阅读页底层，穿过卡片边界形成真实冷暖散射折射
 *   3. rAF 鼠标镜面倒角追光引擎：直接向视口内玻璃卡片写入 CSS 变量 (--mx / --my)，驱动 1.25px 倒角高光随光标流转
 */
export const LiquidGlassSvgDefs: React.FC = () => (
  <svg
    width="0"
    height="0"
    aria-hidden="true"
    focusable="false"
    style={{ position: 'absolute', width: 0, height: 0, overflow: 'hidden', pointerEvents: 'none' }}
  >
    <defs>
      <filter
        id="dt-liquid-refract"
        x="-8%"
        y="-8%"
        width="116%"
        height="116%"
        colorInterpolationFilters="sRGB"
      >
        <feTurbulence
          type="fractalNoise"
          baseFrequency="0.013 0.019"
          numOctaves={2}
          seed={11}
          result="rawLens"
        />
        <feGaussianBlur in="rawLens" stdDeviation={3.6} result="smoothLens" />
        <feDisplacementMap
          in="SourceGraphic"
          in2="smoothLens"
          scale={5.5}
          xChannelSelector="R"
          yChannelSelector="G"
        />
      </filter>
    </defs>
  </svg>
);

export const AuroraGlassBackdrop: React.FC<{ active: boolean }> = ({ active }) => {
  if (!active) return null;
  const sky = daylightHue();

  return (
    <div
      aria-hidden="true"
      className="dt-aurora-stage pointer-events-none absolute inset-0 overflow-hidden select-none z-0"
    >
      {/* 主强调色天顶弥散光球（随调色盘 8 色实时联动） */}
      <div
        className="dt-aurora-orb dt-aurora-orb-a"
        style={{
          background: 'radial-gradient(circle, color-mix(in oklab, var(--accent) 44%, transparent) 0%, transparent 68%)',
        }}
      />

      {/* 昼夜时段冷暖交界光球（横跨主声波舱与右侧课程卡片交界处，凸显玻璃折射） */}
      <div
        className="dt-aurora-orb dt-aurora-orb-b"
        style={{
          background: `radial-gradient(circle, color-mix(in oklab, ${sky.primary} 38%, transparent) 0%, transparent 68%)`,
        }}
      />

      {/* 左下辅助青碧散射光池 */}
      <div
        className="dt-aurora-orb dt-aurora-orb-c"
        style={{
          background: `radial-gradient(circle, color-mix(in oklab, ${sky.secondary} 32%, transparent) 0%, transparent 70%)`,
        }}
      />

      {/* 斜向光学棱镜光束：为半透玻璃提供明暗对比锐边 */}
      <div className="dt-prism-beam" />
    </div>
  );
};

/**
 * 零 React 重绘的全局鼠标追光钩子：
 * 仅在流光毛玻璃模式（surface === 'frosted'）且精细指针设备下启用。
 */
export function useSpecularGlassTracker(enabled: boolean, containerRef: React.RefObject<HTMLElement | null>) {
  const rafRef = useRef<number | null>(null);
  const lastPtRef = useRef<{ x: number; y: number } | null>(null);

  useEffect(() => {
    const root = containerRef.current;
    if (!enabled || !root || typeof window === 'undefined') return;
    if (window.matchMedia && !window.matchMedia('(hover: hover) and (pointer: fine)').matches) return;

    const flush = () => {
      rafRef.current = null;
      const pt = lastPtRef.current;
      if (!pt || !containerRef.current) return;
      const cards = containerRef.current.querySelectorAll<HTMLElement>('.dt-glass-card, .apple-glass, .dt-card');
      const radiusPad = 300;
      for (let i = 0; i < cards.length; i++) {
        const el = cards[i];
        const r = el.getBoundingClientRect();
        if (
          pt.x < r.left - radiusPad ||
          pt.x > r.right + radiusPad ||
          pt.y < r.top - radiusPad ||
          pt.y > r.bottom + radiusPad
        ) {
          if (el.style.getPropertyValue('--spot-alpha') !== '0') {
            el.style.setProperty('--spot-alpha', '0');
          }
          continue;
        }
        el.style.setProperty('--mx', `${Math.round(pt.x - r.left)}px`);
        el.style.setProperty('--my', `${Math.round(pt.y - r.top)}px`);
        el.style.setProperty('--spot-alpha', '1');
      }
    };

    const onMove = (e: PointerEvent) => {
      lastPtRef.current = { x: e.clientX, y: e.clientY };
      if (rafRef.current === null) {
        rafRef.current = window.requestAnimationFrame(flush);
      }
    };

    const onLeave = () => {
      lastPtRef.current = null;
      if (!containerRef.current) return;
      const cards = containerRef.current.querySelectorAll<HTMLElement>('.dt-glass-card, .apple-glass, .dt-card');
      for (let i = 0; i < cards.length; i++) {
        cards[i].style.setProperty('--spot-alpha', '0');
      }
    };

    window.addEventListener('pointermove', onMove, { passive: true });
    document.addEventListener('pointerleave', onLeave, { passive: true });
    return () => {
      window.removeEventListener('pointermove', onMove);
      document.removeEventListener('pointerleave', onLeave);
      if (rafRef.current !== null) {
        window.cancelAnimationFrame(rafRef.current);
        rafRef.current = null;
      }
    };
  }, [enabled, containerRef]);
}
