/**
 * Backend API Type Definitions matching FastAPI schemas in backend/main.py
 */

export interface HealthResponse {
  status: string;
  service?: string;
  vocab_size: number;
  version?: string;
  model_version?: string;
  checkpoint?: string;
  params?: string;
  size_mb?: number;
  metrics?: {
    crohme_exprate?: string;
    hme100k_exprate?: string;
    mathwriting_exprate?: string;
    dsu_auroc?: string;
    strict_exprate?: string;
    brace_norm_exprate?: string;
    le1_error?: string;
    tta_exprate?: string;
  };
}

export interface TokenAlternative {
  token: string;
  prob?: number;
  confidence?: number;
}

export interface TokenMetadata {
  token: string;
  confidence: number;
  u_sym?: number; // Dual Dirichlet Symbol Uncertainty (DSU)
  u_rel?: number; // Dual Dirichlet Relation Uncertainty (DSU)
  x: number; // normalized peak X coordinate [0.0, 1.0]
  y: number; // normalized peak Y coordinate [0.0, 1.0]
  alternatives: TokenAlternative[];
}

export interface SympyVerification {
  valid: boolean;
  simplified: string | null;
}

export interface PredictResponse {
  latex: string;
  tokens: TokenMetadata[];
  avg_confidence: number;
  content_confidence?: number;
  u_sym?: number;
  u_rel?: number;
  route_risk?: number;
  used_uscv?: boolean;
  is_ood?: boolean;
  warning?: string | null;
  syntax_valid: boolean;
  sympy: SympyVerification;
  preprocessed_image: string; // Base64 data URL
  model_version?: string;
  latency_ms: number;
}

export interface PredictRequestOptions {
  file: Blob | File;
  mode: 'canvas' | 'photo';
  beam_width?: number;
}

export interface ApiError {
  message: string;
  statusCode?: number;
  isBackendOffline?: boolean;
}
