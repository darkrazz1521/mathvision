import React from 'react';
import { Activity, GitFork, ShieldCheck, AlertCircle, Info, Zap } from 'lucide-react';
import { Tooltip } from '../ui/Tooltip';
import { cn } from '../../utils/cn';

interface DualUncertaintyGaugesProps {
  uSym?: number;
  uRel?: number;
  avgConfidence: number;
  routeRisk?: number;
  usedUscv?: boolean;
}

export const DualUncertaintyGauges: React.FC<DualUncertaintyGaugesProps> = ({
  uSym,
  uRel,
  avgConfidence,
  routeRisk,
  usedUscv,
}) => {
  if (uSym === undefined && uRel === undefined) {
    return null;
  }

  // Symbol Vacuity status (<0.10 Green, 0.10-0.25 Amber, >0.25 Red)
  const symStatus = uSym === undefined ? 'na' : uSym < 0.10 ? 'reliable' : uSym <= 0.25 ? 'review' : 'error';
  // 2D Relation Vacuity status (<0.18 Green, 0.18-0.35 Amber, >0.35 Red)
  const relStatus = uRel === undefined ? 'na' : uRel < 0.18 ? 'reliable' : uRel <= 0.35 ? 'review' : 'error';
  // Sequence Confidence status (>0.70 Green, 0.35-0.70 Amber, <0.35 Red)
  const confStatus = avgConfidence > 0.70 ? 'reliable' : avgConfidence >= 0.35 ? 'review' : 'error';

  const getStatusColor = (status: 'reliable' | 'review' | 'error' | 'na') => {
    switch (status) {
      case 'reliable':
        return {
          bar: 'bg-emerald-400',
          text: 'text-emerald-400',
          bg: 'bg-emerald-500/10',
          border: 'border-emerald-500/30',
          label: 'Reliable',
        };
      case 'review':
        return {
          bar: 'bg-amber-400',
          text: 'text-amber-400',
          bg: 'bg-amber-500/10',
          border: 'border-amber-500/30',
          label: 'Review Suggested',
        };
      case 'error':
        return {
          bar: 'bg-rose-400',
          text: 'text-rose-400',
          bg: 'bg-rose-500/10',
          border: 'border-rose-500/30',
          label: 'Likely Ambiguity',
        };
      default:
        return {
          bar: 'bg-[#64748B]',
          text: 'text-[#64748B]',
          bg: 'bg-[#182133]',
          border: 'border-[#2B3852]',
          label: 'N/A',
        };
    }
  };

  const symColor = getStatusColor(symStatus);
  const relColor = getStatusColor(relStatus);
  const confColor = getStatusColor(confStatus);

  return (
    <div className="flex flex-col gap-1.5 p-2 rounded-xl bg-[#0D111A] border border-[#212836] shadow-sm select-none">
      {/* Header with Title and USCV Adaptive Decoding Badge */}
      <div className="flex items-center justify-between gap-2 text-xs">
        <span className="font-mono text-[11px] font-semibold text-[#94A3B8] flex items-center gap-1.5 min-w-0 truncate">
          <Activity className="w-3.5 h-3.5 text-[#38BDF8] shrink-0" />
          <span className="truncate">Structural Uncertainty (DSU)</span>
        </span>

        {/* USCV Indicator Pill */}
        {usedUscv !== undefined && (
          <Tooltip
            content={
              usedUscv
                ? `USCV Triggered: route_risk ${(routeRisk ?? 0.35).toFixed(3)} ≥ 0.35 → AST-aware Beam-3 + g_phi geometric reranking evaluated.`
                : `Fast Greedy Path: route_risk ${(routeRisk ?? 0.05).toFixed(3)} < 0.35 → Direct Dirichlet single-pass inference without beam overhead.`
            }
          >
            <span
              className={cn(
                'inline-flex items-center gap-1 px-2 py-0.5 rounded-md font-mono text-[10px] font-semibold border transition-colors whitespace-nowrap shrink-0',
                usedUscv
                  ? 'bg-[#8B7CFF]/15 text-[#A78BFA] border-[#8B7CFF]/30'
                  : 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30'
              )}
            >
              {usedUscv ? (
                <>
                  <GitFork className="w-3 h-3 text-[#A78BFA] shrink-0" />
                  USCV Verified (Beam-3 + g_φ)
                </>
              ) : (
                <>
                  <Zap className="w-3 h-3 text-emerald-400 shrink-0" />
                  Fast Greedy Path
                </>
              )}
            </span>
          </Tooltip>
        )}
      </div>

      {/* Dual Diagnostic Gauges Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
        {/* Gauge 1: Symbol Vacuity (u_sym) */}
        <Tooltip content="Symbol Vacuity (u_sym): Calibrated Dirichlet uncertainty over atomic LaTeX symbols. Higher values indicate handwriting legibility or glyph ambiguity (e.g., x vs \times).">
          <div className="flex flex-col gap-1 p-1.5 px-2 rounded-lg bg-[#080B11] border border-[#212836] cursor-help min-w-0">
            <div className="flex items-center justify-between gap-2 text-[10px] font-mono">
              <span className="text-[#94A3B8] font-medium flex items-center gap-1 min-w-0 truncate">
                <span className="truncate">Symbol</span>
                <span className="text-[#64748B] text-[9px] shrink-0">(u_sym)</span>
              </span>
              <span className={cn('font-bold shrink-0', symColor.text)}>
                {uSym !== undefined ? uSym.toFixed(3) : '—'}
              </span>
            </div>
            <div className="w-full bg-[#1A2234] h-1 rounded-full overflow-hidden">
              <div
                className={cn('h-full rounded-full transition-all duration-300', symColor.bar)}
                style={{ width: `${Math.min(100, Math.max(0, (uSym ?? 0) * 250))}%` }}
              />
            </div>
            <div className="flex items-center justify-between gap-1 text-[9px] font-mono text-[#64748B]">
              <span className="truncate">Legibility</span>
              <span className={cn('shrink-0', symColor.text)}>{symColor.label}</span>
            </div>
          </div>
        </Tooltip>

        {/* Gauge 2: 2D Relation Vacuity (u_rel) */}
        <Tooltip content="2D Relation Vacuity (u_rel): Structural uncertainty over parent-child spatial relations (RIGHT, SUP, SUB, ABOVE, BELOW, INSIDE, ROOT). Higher values indicate layout or nesting ambiguity.">
          <div className="flex flex-col gap-1 p-1.5 px-2 rounded-lg bg-[#080B11] border border-[#212836] cursor-help min-w-0">
            <div className="flex items-center justify-between gap-2 text-[10px] font-mono">
              <span className="text-[#94A3B8] font-medium flex items-center gap-1 min-w-0 truncate">
                <span className="truncate">2D Relation</span>
                <span className="text-[#64748B] text-[9px] shrink-0">(u_rel)</span>
              </span>
              <span className={cn('font-bold shrink-0', relColor.text)}>
                {uRel !== undefined ? uRel.toFixed(3) : '—'}
              </span>
            </div>
            <div className="w-full bg-[#1A2234] h-1 rounded-full overflow-hidden">
              <div
                className={cn('h-full rounded-full transition-all duration-300', relColor.bar)}
                style={{ width: `${Math.min(100, Math.max(0, (uRel ?? 0) * 200))}%` }}
              />
            </div>
            <div className="flex items-center justify-between gap-1 text-[9px] font-mono text-[#64748B]">
              <span className="truncate">Spatial Layout</span>
              <span className={cn('shrink-0', relColor.text)}>{relColor.label}</span>
            </div>
          </div>
        </Tooltip>
      </div>
    </div>
  );
};
