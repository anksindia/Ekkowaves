import React from 'react';

/**
 * EkkoWaves vector mark: an acoustic waveform signature representing sound,
 * voice, and echo harmonics.
 * Recognizable at 16x16, 24x24, 32x32 and titlebar scale without generic stars or sparkles.
 */
export default function EkkoWavesMark({ className = '', title, ...props }) {
  return (
    <svg
      viewBox="0 0 64 64"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      role={title ? 'img' : undefined}
      aria-hidden={title ? undefined : true}
      {...props}
    >
      {title ? <title>{title}</title> : null}
      {/* 5-bar harmonic frequency wave with acoustic echo balance */}
      <rect x="8" y="24" width="6" height="16" rx="3" fill="currentColor" opacity="0.6" />
      <rect x="18" y="15" width="6" height="34" rx="3" fill="currentColor" opacity="0.85" />
      <rect x="28" y="8" width="6" height="48" rx="3" fill="currentColor" />
      <rect x="38" y="13" width="6" height="38" rx="3" fill="currentColor" opacity="0.9" />
      <rect x="48" y="22" width="6" height="20" rx="3" fill="currentColor" opacity="0.65" />
      {/* Outer echo acoustic arcs */}
      <path
        d="M58 24c3 4 3 12 0 16"
        stroke="currentColor"
        strokeWidth="3.5"
        strokeLinecap="round"
        opacity="0.4"
      />
    </svg>
  );
}
