import type { CSSProperties } from 'react';
export const INK = '#161311';
export const PAPER = '#F2EDE4';
export const CREAM = '#EFE7DB';
export const AMBER = '#D9A441';
export const GOLD = '#D9C9A8';
export const cream = (alpha: number) => `rgba(239,231,219,${alpha})`;
export const serif = "'Cormorant Garamond', serif";
export const mono = "'Fragment Mono', monospace";
export const sans = "'Archivo', sans-serif";
export const monoLabel = (size = 8.5, alpha = 0.45, spacing = 0.24): CSSProperties => ({
    font: `${size}px ${mono}`,
    letterSpacing: `${spacing}em`,
    color: cream(alpha),
});
export const systemPill: CSSProperties = {
    cursor: 'pointer', display: 'flex', alignItems: 'center', gap: 7,
    font: `8.5px ${mono}`, letterSpacing: '.14em', color: cream(0.55),
    background: 'rgba(29,25,22,.72)', border: `1px solid ${cream(0.12)}`,
    padding: '5px 13px', borderRadius: 99,
};
export const pillOn: CSSProperties = {
    cursor: 'pointer',
    font: `600 9px ${mono}`,
    letterSpacing: '.12em',
    padding: '5px 12px',
    borderRadius: 99,
    color: INK,
    background: CREAM,
    border: `1px solid ${CREAM}`,
};
export const pillOff: CSSProperties = {
    ...pillOn,
    color: cream(0.55),
    background: 'transparent',
    border: `1px solid ${cream(0.18)}`,
};
export const primaryBtn: CSSProperties = {
    cursor: 'pointer',
    font: `600 9.5px ${mono}`,
    letterSpacing: '.12em',
    color: INK,
    background: CREAM,
    padding: '9px 16px',
    borderRadius: 99,
    border: 'none',
};
export const ghostBtn: CSSProperties = {
    cursor: 'pointer',
    font: `600 9px ${mono}`,
    letterSpacing: '.12em',
    color: cream(0.6),
    background: 'transparent',
    border: `1px solid ${cream(0.2)}`,
    padding: '8px 14px',
    borderRadius: 99,
};
export const disabledBtn: CSSProperties = {
    ...primaryBtn,
    cursor: 'not-allowed',
    color: cream(0.3),
    background: cream(0.08),
};
export const focusRing = '0 0 0 4px rgba(239,231,219,.09)';
export const amberBox: CSSProperties = {
    border: `1px solid rgba(217,164,65,.45)`,
    background: 'rgba(217,164,65,.1)',
    borderRadius: 6,
    padding: '11px 14px',
    font: `10.5px/1.6 ${mono}`,
    color: AMBER,
};
export const fieldInput: CSSProperties = {
    width: '100%',
    boxSizing: 'border-box',
    marginTop: 5,
    background: 'transparent',
    border: 'none',
    borderBottom: `1px solid ${cream(0.14)}`,
    color: CREAM,
    font: `400 14px ${sans}`,
    padding: '4px 0',
};
export const briefArea: CSSProperties = {
    width: '100%',
    boxSizing: 'border-box',
    minHeight: 90,
    background: cream(0.04),
    border: `1px solid ${cream(0.14)}`,
    borderRadius: 6,
    color: CREAM,
    font: `italic 400 15px/1.55 ${serif}`,
    padding: '12px 14px',
};
export const drawerShell: CSSProperties = {
    position: 'absolute',
    top: 0,
    right: 0,
    bottom: 0,
    background: '#1D1916',
    borderLeft: `1px solid ${cream(0.14)}`,
    boxShadow: '-24px 0 60px rgba(0,0,0,.5)',
    overflow: 'auto',
    padding: '24px 26px 50px',
    boxSizing: 'border-box',
};
export function placeholderGrad(seedText: string): string {
    let h = 0;
    for (let i = 0; i < seedText.length; i++)
        h = (h * 31 + seedText.charCodeAt(i)) >>> 0;
    const hue = h % 50;
    const x = 30 + (h % 40);
    const y = 20 + ((h >> 4) % 30);
    return (`radial-gradient(100% 85% at ${x}% ${y}%, rgba(${180 + (h % 60)},${160 + (h % 40)},${140 + (h % 30)},.5), transparent 62%),` +
        `linear-gradient(172deg, hsl(${hue} 20% 26%), hsl(${hue} 24% 9%) 82%)`);
}
