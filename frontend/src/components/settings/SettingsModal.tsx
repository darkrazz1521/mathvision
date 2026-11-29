import React, { useState } from 'react';
import { getApiBaseUrl, setApiBaseUrl, checkApiHealth } from '../../services/api';
import { Button } from '../ui/Button';
import { Badge } from '../ui/Badge';
import { useToast } from '../ui/Toast';
import { Server, CheckCircle2, XCircle, Sliders, RefreshCw } from 'lucide-react';
import { cn } from '../../utils/cn';

interface SettingsModalProps {
  beamWidth: number;
  onBeamWidthChange: (w: number) => void;
  isBackendConnected: boolean;
  onRefreshConnection: () => void;
}

export const SettingsModal: React.FC<SettingsModalProps> = ({
  beamWidth,
  onBeamWidthChange,
  isBackendConnected,
  onRefreshConnection,
}) => {
  const { success, error } = useToast();
  const [apiUrl, setApiUrl] = useState(getApiBaseUrl());
  const [isTesting, setIsTesting] = useState(false);
  const [healthStatus, setHealthStatus] = useState<{
    tested: boolean;
    ok: boolean;
    vocabSize?: number;
    latencyMs?: number;
    error?: string;
  } | null>(null);

  const handleTestConnection = async () => {
    setIsTesting(true);
    setApiBaseUrl(apiUrl);
    const res = await checkApiHealth(apiUrl);
    setIsTesting(false);
    setHealthStatus({
      tested: true,
      ok: res.ok,
      vocabSize: res.vocabSize,
      latencyMs: res.latencyMs,
      error: res.error,
    });

    if (res.ok) {
      success('Connected to Backend', `FastAPI backend active (vocab: ${res.vocabSize} tokens, latency: ${res.latencyMs}ms)`);
      onRefreshConnection();
    } else {
      error('Backend Unreachable', res.error || 'Could not connect to FastAPI server.');
    }
  };

  return (
    <div className="flex flex-col gap-5 p-1 text-sm text-[#F1F5F9]">
      {/* Backend API Connection Section */}
      <div className="flex flex-col gap-3 p-4 rounded-xl bg-[#151B27] border border-[#252D3B]">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Server className="w-4 h-4 text-[#8B7CFF]" />
            <span className="font-semibold text-xs uppercase tracking-wider text-[#94A3B8]">
              FastAPI Inference Server
            </span>
          </div>

          <Badge variant={isBackendConnected ? 'success' : 'warning'} dot size="sm">
            {isBackendConnected ? 'Connected' : 'Offline / Standalone'}
          </Badge>
        </div>

        <div className="flex flex-col gap-1.5">
          <label className="text-xs text-[#94A3B8]">Backend API Base URL</label>
          <div className="flex gap-2">
            <input
              type="text"
              value={apiUrl}
              onChange={(e) => setApiUrl(e.target.value)}
              placeholder="http://localhost:8000"
              className="flex-1 bg-[#090B10] border border-[#252D3B] rounded-lg px-3 py-1.5 text-xs text-[#F1F5F9] font-mono focus:border-[#8B7CFF] focus:outline-none"
            />
            <Button
              size="sm"
              variant="primary"
              onClick={handleTestConnection}
              isLoading={isTesting}
              icon={<RefreshCw className="w-3.5 h-3.5" />}
            >
              Test
            </Button>
          </div>
        </div>

        {healthStatus && healthStatus.tested && (
          <div
            className={cn(
              'p-2.5 rounded-lg border text-xs flex items-center justify-between',
              healthStatus.ok
                ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-400'
                : 'bg-rose-500/10 border-rose-500/30 text-rose-400'
            )}
          >
            <div className="flex items-center gap-2">
              {healthStatus.ok ? (
                <CheckCircle2 className="w-4 h-4 shrink-0" />
              ) : (
                <XCircle className="w-4 h-4 shrink-0" />
              )}
              <span>
                {healthStatus.ok
                  ? `Health Check OK — Vocab: ${healthStatus.vocabSize} atomic tokens`
                  : `Connection Failed: ${healthStatus.error}`}
              </span>
            </div>
            {healthStatus.latencyMs !== undefined && (
              <span className="font-mono text-[11px]">{healthStatus.latencyMs} ms</span>
            )}
          </div>
        )}
      </div>

      {/* Inference Decoding & USCV Mode Configuration */}
      <div className="flex flex-col gap-3 p-4 rounded-xl bg-[#151B27] border border-[#252D3B]">
        <div className="flex items-center gap-2">
          <Sliders className="w-4 h-4 text-[#38BDF8]" />
          <span className="font-semibold text-xs uppercase tracking-wider text-[#94A3B8]">
            Decoding Strategy & USCV Verification
          </span>
        </div>

        {/* Quick Mode Toggle Buttons */}
        <div className="grid grid-cols-2 gap-2">
          <button
            type="button"
            onClick={() => onBeamWidthChange(3)}
            className={cn(
              'p-2.5 rounded-lg border text-left transition-colors flex flex-col gap-1',
              beamWidth >= 3
                ? 'bg-[#8B7CFF]/15 border-[#8B7CFF] text-[#F1F5F9]'
                : 'bg-[#090B10] border-[#252D3B] text-[#94A3B8] hover:border-[#38BDF8]/40'
            )}
          >
            <div className="flex items-center justify-between">
              <span className="font-bold text-xs">Smart USCV Mode</span>
              <Badge variant="cyan" size="sm">Default</Badge>
            </div>
            <span className="text-[10px] text-[#94A3B8] leading-tight">
              Fast Greedy + AST-aware Beam-3 & g_φ rerank when route_risk ≥ 0.35
            </span>
          </button>

          <button
            type="button"
            onClick={() => onBeamWidthChange(1)}
            className={cn(
              'p-2.5 rounded-lg border text-left transition-colors flex flex-col gap-1',
              beamWidth === 1
                ? 'bg-emerald-500/15 border-emerald-500 text-[#F1F5F9]'
                : 'bg-[#090B10] border-[#252D3B] text-[#94A3B8] hover:border-[#38BDF8]/40'
            )}
          >
            <div className="flex items-center justify-between">
              <span className="font-bold text-xs">Fast Mode</span>
              <Badge variant="success" size="sm">&lt;200ms</Badge>
            </div>
            <span className="text-[10px] text-[#94A3B8] leading-tight">
              Pure single-pass greedy Dirichlet decoding with zero beam overhead
            </span>
          </button>
        </div>

        <div className="flex flex-col gap-1.5 pt-1">
          <div className="flex items-center justify-between text-xs">
            <label className="text-[#94A3B8]">Manual Beam Width (k):</label>
            <span className="font-mono text-[#8B7CFF] font-semibold">{beamWidth}</span>
          </div>
          <input
            type="range"
            min="1"
            max="3"
            step="1"
            value={beamWidth}
            onChange={(e) => onBeamWidthChange(parseInt(e.target.value, 10))}
            className="accent-[#8B7CFF] cursor-pointer w-full"
          />
          <div className="flex justify-between text-[10px] text-[#64748B] font-mono">
            <span>1 (Fast Greedy)</span>
            <span>2 (Light USCV)</span>
            <span>3 (Optimal USCV + g_φ)</span>
          </div>
        </div>
      </div>

      {/* Model Spec Summary Box */}
      <div className="flex flex-col gap-2 p-3.5 rounded-xl bg-[#090B10] border border-[#252D3B] text-xs text-[#94A3B8]">
        <div className="flex items-center justify-between">
          <span className="font-medium text-[#F1F5F9]">Deployed Architecture:</span>
          <span className="font-mono text-[#8B7CFF]">MathDenseNetV6 + Coverage Trans</span>
        </div>
        <div className="flex items-center justify-between">
          <span className="font-medium text-[#F1F5F9]">Inference Engine:</span>
          <span className="font-mono text-[#38BDF8]">MathVision-V6-DSU (PyTorch CPU)</span>
        </div>
        <div className="flex items-center justify-between">
          <span className="font-medium text-[#F1F5F9]">Combined Footprint:</span>
          <span className="font-mono text-emerald-400">6.60M Params • 248 Tokens</span>
        </div>
      </div>
    </div>
  );
};
