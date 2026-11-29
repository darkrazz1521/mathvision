import { HealthResponse, PredictRequestOptions, PredictResponse } from '../types/api';

const DEFAULT_API_BASE = import.meta.env.VITE_API_BASE_URL || 'https://mathvision-7zta.onrender.com';
const STORAGE_API_KEY = 'mathvision_api_base_url';

export function getApiBaseUrl(): string {
  try {
    const saved = localStorage.getItem(STORAGE_API_KEY);
    if (!saved || saved === 'http://localhost:8000' || saved === 'http://127.0.0.1:8000') {
      return DEFAULT_API_BASE;
    }
    return saved;
  } catch {
    return DEFAULT_API_BASE;
  }
}

export function setApiBaseUrl(url: string): void {
  try {
    localStorage.setItem(STORAGE_API_KEY, url.trim().replace(/\/+$/, ''));
  } catch (e) {
    console.error('Failed to save API base URL:', e);
  }
}

/**
 * Checks connection health to the FastAPI backend
 */
export async function checkApiHealth(
  baseUrl: string = getApiBaseUrl()
): Promise<{ ok: boolean; vocabSize?: number; error?: string; latencyMs?: number; healthData?: HealthResponse }> {
  const t0 = performance.now();
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), 15000);

  try {
    const res = await fetch(`${baseUrl}/health`, {
      method: 'GET',
      headers: { Accept: 'application/json' },
      signal: controller.signal,
    });
    clearTimeout(timeoutId);

    const latencyMs = Math.round(performance.now() - t0);

    if (!res.ok) {
      return { ok: false, error: `HTTP ${res.status}: ${res.statusText}`, latencyMs };
    }

    const data: HealthResponse = await res.json();
    return { ok: data.status === 'ok', vocabSize: data.vocab_size, latencyMs, healthData: data };
  } catch (err: unknown) {
    clearTimeout(timeoutId);
    const latencyMs = Math.round(performance.now() - t0);
    const msg = err instanceof Error ? err.message : 'Connection failed';
    return { ok: false, error: msg, latencyMs };
  }
}

/**
 * Fast lightweight HEAD ping for health check / keepalive
 */
export async function pingAlive(baseUrl: string = getApiBaseUrl()): Promise<boolean> {
  try {
    const res = await fetch(`${baseUrl}/alive`, { method: 'HEAD' });
    return res.ok;
  } catch {
    return false;
  }
}

/**
 * Predicts mathematical expression using the FastAPI backend /predict endpoint
 */
export async function predictEquation(
  options: PredictRequestOptions,
  signal?: AbortSignal,
  maxRetries: number = 2
): Promise<PredictResponse> {
  let lastError: Error | null = null;
  const baseUrl = getApiBaseUrl();

  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    const formData = new FormData();
    const filename = options.file instanceof File ? options.file.name : 'expression.png';
    formData.append('file', options.file, filename);
    formData.append('mode', options.mode);
    formData.append('beam_width', (options.beam_width || 3).toString());

    const controller = new AbortController();
    // Extended timeout for Render CPU inference and cold-start wakeup (65s)
    const internalTimeout = setTimeout(() => controller.abort(), 65000);

    // Link external signal if provided
    if (signal) {
      signal.addEventListener('abort', () => controller.abort());
    }

    try {
      const res = await fetch(`${baseUrl}/predict`, {
        method: 'POST',
        body: formData,
        signal: controller.signal,
      });
      clearTimeout(internalTimeout);

      if (!res.ok) {
        let detail = `Error ${res.status}`;
        try {
          const errorJson = await res.json();
          detail = errorJson.detail || detail;
        } catch {
          // use default detail
        }
        throw new Error(detail);
      }

      const data: PredictResponse = await res.json();
      return data;
    } catch (err: unknown) {
      clearTimeout(internalTimeout);
      if (err instanceof Error) {
        if (err.name === 'AbortError') {
          throw new Error('Recognition request timed out. Please try again.');
        }
        // Auto-retry on transient network drop or Render instance wakeup
        if (err.message.includes('fetch') && attempt < maxRetries) {
          lastError = err;
          await new Promise((r) => setTimeout(r, 2200));
          continue;
        }
        if (err.message.includes('fetch')) {
          throw new Error('Backend server is waking up or reconnecting. Please try again in a few moments.');
        }
        throw err;
      }
      throw new Error('An unexpected network error occurred while communicating with backend.');
    }
  }

  throw lastError || new Error('Backend server unavailable.');
}

/**
 * Fetch LAN IP info from backend for seamless mobile QR connectivity
 */
export async function getNetworkInfo(): Promise<{ lan_ip: string; available_ips?: string[]; hostname: string } | null> {
  const baseUrl = getApiBaseUrl();
  try {
    const res = await fetch(`${baseUrl}/system/network-info`, {
      method: 'GET',
      headers: { Accept: 'application/json' },
    });
    if (res.ok) {
      return await res.json();
    }
    return null;
  } catch {
    return null;
  }
}

/**
 * Create a mobile sync session for phone camera uploads
 */
export async function createMobileSession(): Promise<{ session_id: string }> {
  const baseUrl = getApiBaseUrl();
  try {
    const res = await fetch(`${baseUrl}/session/create`, {
      method: 'POST',
      headers: { Accept: 'application/json' },
    });
    if (res.ok) {
      return await res.json();
    }
    // Fallback: generate local session id if backend unavailable
    return { session_id: Math.random().toString(36).substring(2, 10) };
  } catch {
    return { session_id: Math.random().toString(36).substring(2, 10) };
  }
}

/**
 * Check if the mobile phone has uploaded a photo to the session
 */
export async function checkMobileSessionStatus(
  sessionId: string,
  customBaseUrl?: string
): Promise<{ has_image: boolean; image_b64: string | null; filename: string | null }> {
  const baseUrl = customBaseUrl || getApiBaseUrl();
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), 6000);

  try {
    const res = await fetch(`${baseUrl}/session/${sessionId}/status`, {
      method: 'GET',
      headers: { Accept: 'application/json' },
      signal: controller.signal,
    });
    clearTimeout(timeoutId);
    if (res.ok) {
      return await res.json();
    }
    return { has_image: false, image_b64: null, filename: null };
  } catch {
    clearTimeout(timeoutId);
    return { has_image: false, image_b64: null, filename: null };
  }
}

/**
 * Upload photo taken on mobile phone to the active session
 */
export async function uploadMobilePhoto(
  sessionId: string,
  file: File | Blob,
  filename: string = 'phone_capture.jpg',
  customBaseUrl?: string
): Promise<{ ok: boolean; error?: string }> {
  const baseUrl = customBaseUrl || getApiBaseUrl();
  const formData = new FormData();
  formData.append('file', file, filename);

  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), 30000);

  try {
    const res = await fetch(`${baseUrl}/session/${sessionId}/upload`, {
      method: 'POST',
      body: formData,
      signal: controller.signal,
    });
    clearTimeout(timeoutId);
    if (res.ok) {
      return { ok: true };
    }
    const errData = await res.json().catch(() => ({}));
    return { ok: false, error: errData.detail || 'Upload failed' };
  } catch (err: unknown) {
    clearTimeout(timeoutId);
    const msg = err instanceof Error ? err.message : 'Network error';
    return { ok: false, error: msg };
  }
}
