import React from 'react';
import { Cpu, Layers, HardDrive, Zap, CheckCircle2, Award, BarChart2, ShieldCheck, GitFork } from 'lucide-react';
import { Badge } from '../ui/Badge';

export const ModelSpecModal: React.FC = () => {
  const specs = [
    { label: 'Active Checkpoint', value: 'v6_dsu_calibrated.pth (MathVision-V6-DSU)', icon: Award },
    { label: 'Encoder Architecture', value: 'MathDenseNetV6 (3 Blocks, 48 Bottleneck Layers, Stride-8)', icon: Layers },
    { label: 'Spatial Feature Grid', value: 'Stride-8 (H/8 × W/8 downsampled grid, d_model=256)', icon: Zap },
    { label: 'Decoder Architecture', value: '3-Layer Fusion Coverage Transformer Decoder (8 Heads, 1024-D FFN)', icon: Cpu },
    { label: 'Uncertainty Estimation', value: 'Dual Dirichlet Evidential Heads (u_sym glyph + u_rel 2D structure)', icon: ShieldCheck },
    { label: 'Decoding Paradigm', value: 'Adaptive USCV: Fast Greedy + AST-Aware Beam-3 & g_φ Reranking', icon: GitFork },
    { label: '2D Geometric Probe (g_φ)', value: '10-D Attention Centroid Descriptors classifying 7 AST relations', icon: Zap },
    { label: 'Vocabulary Size', value: '248 atomic LaTeX Tokens (Unified CROHME + HME100K + MathWriting)', icon: Award },
    { label: 'Training Domains', value: 'CROHME 2023 (Stylus) + HME100K (Phone Photos) + MathWriting (Diverse Inks)', icon: Layers },
    { label: 'Model Footprint', value: '6.60M Parameters (26.4 MB) • Only +1.07% over 6.53M baseline', icon: HardDrive },
    { label: 'Execution Runtime', value: 'FastAPI + Render CPU PyTorch (torch.set_num_threads=2)', icon: Cpu },
    { label: 'Selective Verification', value: 'USCV Threshold: route_risk ≥ 0.35 triggers Beam-3 + g_φ rerank', icon: CheckCircle2 },
  ];

  const benchmarks = [
    {
      domain: 'CROHME 2023 Val',
      split: 'N = 1,702 Stylus Renders',
      expRate: '57.81%',
      le1Err: '67.16%',
      ned: '10.21%',
      auroc: '0.8207',
    },
    {
      domain: 'HME100K',
      split: 'N = 1,000 Phone Photos',
      expRate: '67.40%',
      le1Err: '82.20%',
      ned: '5.48%',
      auroc: '0.8502',
    },
    {
      domain: 'MathWriting',
      split: 'N = 1,000 Online Inks',
      expRate: '65.30%',
      le1Err: '81.40%',
      ned: '6.32%',
      auroc: '0.8049',
    },
  ];

  return (
    <div className="flex flex-col gap-5 p-1 text-sm text-[#F1F5F9]">
      {/* Intro Header */}
      <div className="p-4 rounded-xl bg-[#151B27] border border-[#252D3B]">
        <div className="flex items-center gap-2 mb-2">
          <Award className="w-5 h-5 text-[#8B7CFF]" />
          <h3 className="font-semibold text-sm text-[#F1F5F9]">
            MathVision-V6-DSU Scientific Specification
          </h3>
          <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-[#8B7CFF]/15 text-[#A78BFA] border border-[#8B7CFF]/30 ml-auto">
            Version 6.0
          </span>
        </div>
        <p className="text-xs text-[#94A3B8] leading-relaxed">
          MathVision-V6-DSU is a unified multi-domain Handwritten Mathematical Expression Recognition (HMER) architecture trained across CROHME 2023, HME100K, and MathWriting datasets. It pairs a Stride-8 MathDenseNet visual encoder with a Coverage-Enhanced Transformer decoder, Dual Dirichlet Evidential heads (<code className="text-[#38BDF8]">u_sym</code>, <code className="text-[#38BDF8]">u_rel</code>), and Uncertainty-Guided Selective Candidate Verification (USCV).
        </p>
      </div>

      {/* Architecture Spec Grid */}
      <div className="flex flex-col gap-2">
        <h4 className="text-xs font-semibold uppercase tracking-wider text-[#94A3B8] flex items-center gap-1.5">
          <Cpu className="w-3.5 h-3.5 text-[#38BDF8]" />
          V6 Neural Architecture Breakdown
        </h4>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
          {specs.map((item, idx) => {
            const Icon = item.icon;
            return (
              <div
                key={idx}
                className="flex items-start gap-2.5 p-3 rounded-xl bg-[#090B10] border border-[#252D3B]"
              >
                <div className="p-1.5 rounded-lg bg-[#151B27] text-[#8B7CFF] shrink-0 mt-0.5">
                  <Icon className="w-3.5 h-3.5" />
                </div>
                <div>
                  <div className="text-[11px] text-[#94A3B8]">{item.label}</div>
                  <div className="text-xs font-semibold text-[#F1F5F9] mt-0.5">{item.value}</div>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Multi-Domain Benchmark Performance Table */}
      <div className="flex flex-col gap-2 p-4 rounded-xl bg-[#151B27] border border-[#252D3B]">
        <div className="flex items-center justify-between mb-1">
          <div className="flex items-center gap-2">
            <BarChart2 className="w-4 h-4 text-emerald-400" />
            <h4 className="text-xs font-semibold uppercase tracking-wider text-[#F1F5F9]">
              Unified Multi-Domain Benchmarks (Phase 4 Evaluation)
            </h4>
          </div>
          <Badge variant="success" size="sm">
            Phase 3.5 Calibrated
          </Badge>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs font-mono">
            <thead>
              <tr className="border-b border-[#252D3B] text-[11px] text-[#94A3B8]">
                <th className="py-2 px-2">Domain</th>
                <th className="py-2 px-2">ExpRate ↑</th>
                <th className="py-2 px-2">≤ 1 Error ↑</th>
                <th className="py-2 px-2">NED ↓</th>
                <th className="py-2 px-2">Joint AUROC ↑</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#212836]">
              {benchmarks.map((b, i) => (
                <tr key={i} className="hover:bg-[#1A2234]/50 transition-colors">
                  <td className="py-2.5 px-2">
                    <span className="font-semibold text-[#F8FAFC] block font-sans">{b.domain}</span>
                    <span className="text-[10px] text-[#64748B] block font-sans">{b.split}</span>
                  </td>
                  <td className="py-2.5 px-2 font-bold text-emerald-400">{b.expRate}</td>
                  <td className="py-2.5 px-2 text-[#38BDF8]">{b.le1Err}</td>
                  <td className="py-2.5 px-2 text-[#A78BFA]">{b.ned}</td>
                  <td className="py-2.5 px-2 text-amber-300 font-semibold">{b.auroc}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <p className="text-[10px] text-[#64748B] mt-2 leading-relaxed font-sans">
          <strong>Certified USCV Deployment:</strong> Clean inputs decode via Dirichlet Greedy in &lt;350 ms. When <code className="text-[#38BDF8]">route_risk ≥ 0.35</code>, the engine seamlessly invokes AST-aware Beam-3 reranked by 2D cross-attention geometric probe (<code className="text-[#38BDF8]">g_φ</code>) and vacuity penalties.
        </p>
      </div>
    </div>
  );
};
