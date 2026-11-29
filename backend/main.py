import os
import io
import json
import base64
import time
import socket
import uuid
import logging
import cv2

logger = logging.getLogger("mathvision")
import numpy as np
import onnxruntime as ort
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Response
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from sympy.parsing.latex import parse_latex
import sympy as sp
import torch

# Optimize CPU execution on cloud VMs / Render CPU (prevent OpenMP thread contention)
try:
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
except Exception:
    pass

app = FastAPI(title="MathVision HMER API", version="4.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 1. Load Vocabulary & INT8 ONNX Sessions (V4-Final DenseNet121-S8 + Coverage Multi-Head Attention)
BASE_DIR   = os.path.dirname(os.path.abspath(__file__))
VOCAB_PATH = os.path.join(BASE_DIR, "vocab.json")
if not os.path.exists(VOCAB_PATH):
    VOCAB_PATH = os.path.join(BASE_DIR, "..", "crohme23_packed", "vocab.json")

# Primary: backend/models/encoder_int8.onnx (v4_final INT8)
ENC_PATH   = os.path.join(BASE_DIR, "models", "encoder_int8.onnx")
DEC_PATH   = os.path.join(BASE_DIR, "models", "decoder_int8.onnx")

# Fallback: checkpoints/encoder_v4_int8.onnx or checkpoints/encoder_v3_int8.onnx
if not os.path.exists(ENC_PATH):
    for candidate in ["encoder_v4_int8.onnx", "encoder_int8.onnx", "encoder_v3_int8.onnx"]:
        alt_enc = os.path.join(BASE_DIR, "..", "checkpoints", candidate)
        if os.path.exists(alt_enc):
            ENC_PATH = alt_enc
            break

if not os.path.exists(DEC_PATH):
    for candidate in ["decoder_v4_int8.onnx", "decoder_int8.onnx", "decoder_v3_int8.onnx"]:
        alt_dec = os.path.join(BASE_DIR, "..", "checkpoints", candidate)
        if os.path.exists(alt_dec):
            DEC_PATH = alt_dec
            break

MODEL_VERSION = "v4_final"
MODEL_CHECKPOINT = "mathvision_v4_final.pth"

# 1.0 V6-DSU PyTorch Inference Engine (MathVision V6-DSU Dual Dirichlet Evidential + USCV)
v6_dsu_engine = None
V6_CKPT_PATH = os.path.join(BASE_DIR, "models", "v6_dsu_calibrated.pth")
V6_VOCAB_PATH = os.path.join(BASE_DIR, "models", "vocab_v6.json")

try:
    from .v6_dsu_engine import MathVisionV6DSUEngine
except ImportError:
    try:
        from v6_dsu_engine import MathVisionV6DSUEngine
    except ImportError:
        MathVisionV6DSUEngine = None

if MathVisionV6DSUEngine is not None and os.path.exists(V6_CKPT_PATH) and os.path.exists(V6_VOCAB_PATH):
    try:
        v6_dsu_engine = MathVisionV6DSUEngine(V6_CKPT_PATH, V6_VOCAB_PATH, device="cpu")
        MODEL_VERSION = "MathVision-V6-DSU"
        MODEL_CHECKPOINT = os.path.basename(V6_CKPT_PATH)
        print(f"Loaded MathVision-V6-DSU Engine from {V6_CKPT_PATH}")
    except Exception as e:
        print(f"Warning: Failed to load V6-DSU engine ({e}), falling back to V5/V4")

# 1.1 V5 PyTorch Inference Engine (MathVision V5 BiBeam Deployment)
v5_engine = None
V5_CKPT_PATH = os.path.join(BASE_DIR, "models", "mathvision_v5_deploy.pt")
if not os.path.exists(V5_CKPT_PATH):
    alt_v5 = os.path.join(BASE_DIR, "..", "checkpoints", "mathvision_v5_deploy.pt")
    if os.path.exists(alt_v5):
        V5_CKPT_PATH = alt_v5

try:
    from .v5_engine import MathVisionV5Engine
except ImportError:
    try:
        from v5_engine import MathVisionV5Engine
    except ImportError:
        MathVisionV5Engine = None

if MathVisionV5Engine is not None and os.path.exists(V5_CKPT_PATH):
    try:
        v5_engine = MathVisionV5Engine(V5_CKPT_PATH, device="cpu")
        if v6_dsu_engine is None:
            MODEL_VERSION = "MathVision-V5-BiBeam"
            MODEL_CHECKPOINT = os.path.basename(V5_CKPT_PATH)
        print(f"Loaded MathVision V5 Inference Engine from {V5_CKPT_PATH}")
    except Exception as e:
        print(f"Warning: Failed to load V5 engine ({e}), falling back to V4 ONNX")

with open(VOCAB_PATH, "r", encoding="utf-8") as f:
    vocab_data = json.load(f)

VOCAB  = vocab_data["vocab"]
TOK2ID = vocab_data["tok2id"]
PAD_ID, SOS_ID, EOS_ID, UNK_ID = TOK2ID["<PAD>"], TOK2ID["<SOS>"], TOK2ID["<EOS>"], TOK2ID["<UNK>"]
OPEN_B, CLOSE_B = TOK2ID.get("{", -1), TOK2ID.get("}", -1)

opts = ort.SessionOptions()
opts.intra_op_num_threads = 2
opts.inter_op_num_threads = 1
opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL

enc_sess = ort.InferenceSession(ENC_PATH, sess_options=opts, providers=["CPUExecutionProvider"])
dec_sess = ort.InferenceSession(DEC_PATH, sess_options=opts, providers=["CPUExecutionProvider"])

enc_in_name  = enc_sess.get_inputs()[0].name
enc_out_name = enc_sess.get_outputs()[0].name

dec_inputs   = [i.name for i in dec_sess.get_inputs()]
dec_tgt_name = "tgt" if "tgt" in dec_inputs else ("ys" if "ys" in dec_inputs else dec_inputs[0])
dec_mem_name = "memory" if "memory" in dec_inputs else dec_inputs[1]
dec_out_name = dec_sess.get_outputs()[0].name
dec_has_attn = len(dec_sess.get_outputs()) > 1

# 2. Dual-Mode Image Preprocessing (Returns model tensor + displayable base64 PNG)
def preprocess_image(image_bytes: bytes, mode: str = "canvas", target_h: int = 128, max_w: int = 768):
    arr = np.frombuffer(image_bytes, np.uint8)
    bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if bgr is None:
        raise ValueError("Invalid image file.")

    max_dim = 1200
    h0, w0 = bgr.shape[:2]
    if max(h0, w0) > max_dim:
        scale0 = max_dim / max(h0, w0)
        bgr = cv2.resize(bgr, (int(w0 * scale0), int(h0 * scale0)), interpolation=cv2.INTER_AREA)

    if mode == "photo":
        # 1. Suppress blue notebook lines (use red channel where blue ink/lines fade)
        b, g, r = cv2.split(bgr)
        gray = np.minimum(r, g) if np.mean(b) > np.mean(r) + 5 else cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)

        # 2. Adaptive background normalization (removes shadows/folds)
        bg = cv2.GaussianBlur(gray, (51, 51), 0)
        norm = np.clip((gray.astype(np.float32) / (bg.astype(np.float32) + 1e-5)) * 255.0, 0, 255).astype(np.uint8)

        # 3. Auto-tight bounding box crop around handwriting
        ink_mask = norm < 210
        if np.any(ink_mask):
            ys, xs = np.where(ink_mask)
            y1, y2 = max(0, ys.min() - 8), min(norm.shape[0], ys.max() + 8)
            x1, x2 = max(0, xs.min() - 8), min(norm.shape[1], xs.max() + 8)
            cropped = norm[y1:y2, x1:x2]
        else:
            cropped = norm
    else:
        # Digital canvas mode
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        if np.mean(gray) < 127:
            gray = 255 - gray
        _, bin_img = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY)
        ink_coords = np.column_stack(np.where(bin_img < 200))
        if len(ink_coords) > 0:
            y_min, x_min = ink_coords.min(axis=0)
            y_max, x_max = ink_coords.max(axis=0)
            pad = 12
            y_min, x_min = max(0, y_min - pad), max(0, x_min - pad)
            y_max, x_max = min(bin_img.shape[0], y_max + pad), min(bin_img.shape[1], x_max + pad)
            cropped = bin_img[y_min:y_max, x_min:x_max]
        else:
            cropped = bin_img

    ink_density = float(np.mean(cropped < 200)) if cropped.size > 0 else 0.0

    # Resize to fixed height=128 (V5 Stride-8 optimal), preserving aspect ratio
    ch, cw = cropped.shape
    new_w = max(16, min(max_w, int(round(cw * (target_h / max(ch, 1))))))
    resized = cv2.resize(cropped, (new_w, target_h), interpolation=cv2.INTER_AREA)

    padded_w = ((new_w + 15) // 16) * 16
    canvas = np.full((target_h, padded_w), 255, dtype=np.uint8)
    canvas[:, :new_w] = resized

    # Invert & normalize to [0, 1] for DenseNet
    tensor = (1.0 - (canvas.astype(np.float32) / 255.0))[None, None, :, :]

    # Encode preprocessed canvas for frontend overlay alignment
    _, png_buf = cv2.imencode(".png", canvas)
    b64_img = "data:image/png;base64," + base64.b64encode(png_buf).decode("utf-8")
    return tensor, b64_img, target_h, padded_w, ink_density, canvas

def softmax(x):
    e = np.exp(x - np.max(x))
    return e / (np.sum(e) + 1e-12)

def log_softmax(x):
    x = x - np.max(x)
    return x - np.log(np.sum(np.exp(x)) + 1e-12)

def check_latex_syntax(tokens):
    balance = 0
    for t in tokens:
        if t == "{": balance += 1
        elif t == "}": balance -= 1
        if balance < 0: return False
    return balance == 0

def verify_with_sympy(latex_str: str):
    try:
        expr = parse_latex(latex_str)
        simplified = sp.latex(sp.simplify(expr))
        return {"valid": True, "simplified": simplified}
    except Exception:
        return {"valid": False, "simplified": None}

# 3. Syntax-Constrained Beam Search with Dynamic V4 Coverage Attention & Confidence
def decode_beam_search(memory, hp: int, wp: int, beam_width: int = 5, max_len: int = 80, alpha: float = 0.6):
    # Each beam: (score, token_ids, open_braces, finished, token_meta_list)
    beams = [(0.0, [SOS_ID], 0, False, [])]
    completed = []

    for _ in range(max_len):
        candidates = []
        all_done = True
        for score, seq, br, done, meta in beams:
            if done:
                candidates.append((score, seq, br, True, meta))
                continue
            all_done = False

            tgt = np.array([seq], dtype=np.int64)
            if dec_has_attn:
                res = dec_sess.run(None, {dec_tgt_name: tgt, dec_mem_name: memory})
                raw_logits = res[0]
                attn_map = res[1][0].reshape(hp, wp)
                peak_idx = int(np.argmax(attn_map))
                py, px = divmod(peak_idx, wp)
                norm_x = round((px + 0.5) / wp, 4)
                norm_y = round((py + 0.5) / hp, 4)
            else:
                raw_logits = dec_sess.run([dec_out_name], {dec_tgt_name: tgt, dec_mem_name: memory})[0]
                norm_x = None
                norm_y = None

            step_logits = raw_logits[0, -1, :] if raw_logits.ndim == 3 else raw_logits[0]
            step_logits_copy = step_logits.copy()

            # LaTeX Syntax Constraints:
            if br <= 0 and CLOSE_B >= 0:
                step_logits_copy[CLOSE_B] = -1e9  # Prevent unmatched '}'
            if br > 0:
                step_logits_copy[EOS_ID] = -1e9   # Prevent premature EOS with unclosed '{'

            probs = softmax(step_logits)
            lprobs = log_softmax(step_logits_copy)

            top_ids = np.argpartition(lprobs, -beam_width)[-beam_width:]
            top_ids = top_ids[np.argsort(lprobs[top_ids])[::-1]]

            alts = [
                {"token": VOCAB[int(i)], "prob": round(float(probs[int(i)]), 4)}
                for i in top_ids if int(i) not in (PAD_ID, SOS_ID, EOS_ID)
            ]

            for tid in top_ids:
                tid = int(tid)
                p = float(probs[tid])
                new_score = score + float(lprobs[tid])
                new_br = br + (1 if tid == OPEN_B else (-1 if tid == CLOSE_B else 0))
                is_eos = (tid == EOS_ID)

                new_meta = meta + [{
                    "token": VOCAB[tid],
                    "confidence": round(p, 4),
                    "x": norm_x,
                    "y": norm_y,
                    "alternatives": alts[:3],
                }]
                candidates.append((new_score, seq + [tid], new_br, is_eos, new_meta))

        if all_done:
            break

        candidates.sort(key=lambda x: x[0] / ((len(x[1]) ** alpha) + 1e-5), reverse=True)
        beams = candidates[:beam_width]

        if all(b[3] for b in beams):
            completed.extend(beams)
            break

    all_cands = completed if completed else beams
    all_cands.sort(key=lambda x: x[0] / ((len(x[1]) ** alpha) + 1e-5), reverse=True)

    # Top-k Reranking with LaTeX syntax & SymPy validation bonus
    reranked = []
    for score, seq, br, done, meta in all_cands[:beam_width]:
        norm_score = score / ((len(seq) ** alpha) + 1e-5)
        cand_meta = [m for tid, m in zip(seq[1:], meta) if tid not in (PAD_ID, SOS_ID, EOS_ID)]
        cand_tokens = [m["token"] for m in cand_meta]
        cand_latex = " ".join(cand_tokens)

        bonus = 0.0
        if check_latex_syntax(cand_tokens):
            bonus += 0.15
            sympy_res = verify_with_sympy(cand_latex)
            if sympy_res.get("valid", False):
                bonus += 0.10

        reranked.append((norm_score + bonus, seq, meta, cand_latex, cand_meta))

    reranked.sort(key=lambda x: x[0], reverse=True)
    _, best_seq, best_meta, latex_str, clean_meta = reranked[0]

    # Assign smooth progressive L2R coordinates if no raw attention map was returned
    N = len(clean_meta)
    if N > 0:
        for idx, m in enumerate(clean_meta):
            if m.get("x") is None or m.get("y") is None:
                m["x"] = round(0.08 + 0.84 * (idx + 0.5) / max(1, N), 3)
                m["y"] = 0.50

    return latex_str, clean_meta

# 4. API Endpoints
@app.api_route("/", methods=["GET", "HEAD"])
def root():
    return {
        "status": "ok",
        "service": "MathVision HMER API",
        "version": "6.0",
        "model_version": MODEL_VERSION,
        "checkpoint": MODEL_CHECKPOINT,
        "params": "6.60M",
        "size_mb": 26.4,
        "timestamp": time.time(),
    }

@app.api_route("/health", methods=["GET", "HEAD"])
def health():
    vocab_sz = v6_dsu_engine.vocab_size if v6_dsu_engine is not None else len(VOCAB)
    return {
        "status": "ok",
        "service": "MathVision HMER API",
        "version": "6.0",
        "model_version": MODEL_VERSION,
        "checkpoint": MODEL_CHECKPOINT,
        "vocab_size": vocab_sz,
        "models_loaded": v6_dsu_engine is not None or v5_engine is not None or (enc_sess is not None and dec_sess is not None),
        "params": "6.60M",
        "size_mb": 26.4,
        "metrics": {
            "crohme_exprate": "57.81%",
            "hme100k_exprate": "67.40%",
            "mathwriting_exprate": "65.30%",
            "dsu_auroc": "0.8502",
        },
        "timestamp": time.time(),
    }

@app.api_route("/alive", methods=["GET", "HEAD"])
def alive():
    return {
        "status": "alive",
        "uptime": "ok",
        "model_version": MODEL_VERSION,
        "timestamp": time.time(),
    }

@app.post("/predict")
async def predict(
    file: UploadFile = File(...),
    mode: str = Form("canvas"),
    beam_width: int = Form(3),
):
    t0 = time.time()
    try:
        image_bytes = await file.read()
        tensor, b64_img, h, w, ink_density, canvas = preprocess_image(image_bytes, mode=mode, target_h=128)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # Priority 1: MathVision-V6-DSU (Dual Dirichlet Evidential + USCV Selective Beam-3 + g_phi)
    if v6_dsu_engine is not None:
        try:
            is_notebook = (mode == "photo")
            dsu_res = v6_dsu_engine.predict(canvas, is_photo=is_notebook, beam_size=min(max(beam_width, 1), 3))
            latex_str = dsu_res["latex"]
            token_meta = dsu_res["tokens"]
            tokens = [m["token"] for m in token_meta]
            syntax_ok = check_latex_syntax(tokens)
            sympy_info = verify_with_sympy(latex_str) if syntax_ok else {"valid": False, "simplified": None}
            seq_conf = dsu_res["confidence"]

            STRUCTURAL_TOKENS = {"{", "}", "(", ")", "\\left", "\\right"}
            content_metas = [m for m in token_meta if m["token"] not in STRUCTURAL_TOKENS]
            content_confidence = (
                round(float(np.mean([m["confidence"] for m in content_metas])), 4)
                if content_metas else seq_conf
            )
            is_ood = bool(seq_conf < 0.30 or dsu_res["u_sym"] > 0.55 or ink_density > 0.55)
            warning = (
                "High structural/symbol uncertainty — please verify highlighted tokens."
                if is_ood else None
            )

            return {
                "latex": latex_str,
                "tokens": token_meta,
                "avg_confidence": seq_conf,
                "content_confidence": content_confidence,
                "u_sym": dsu_res["u_sym"],
                "u_rel": dsu_res["u_rel"],
                "route_risk": dsu_res["route_risk"],
                "used_uscv": dsu_res["used_uscv"],
                "is_ood": is_ood,
                "warning": warning,
                "syntax_valid": syntax_ok,
                "sympy": sympy_info,
                "preprocessed_image": b64_img,
                "model_version": dsu_res["model_version"],
                "latency_ms": round((time.time() - t0) * 1000, 1),
            }
        except Exception as err:
            print(f"Warning: V6-DSU inference failed ({err}), falling back to V5/V4")

    # Priority 2: High-Performance V5 Engine (MathVision V5 BiBeam)
    if v5_engine is not None:
        try:
            # Pass clean preprocessed canvas (blue lines suppressed & tight ink crop)
            # Cap beam to 3 for sub-2.5s CPU latency on Render
            effective_beam = min(max(beam_width, 1), 3)
            use_bi = (effective_beam >= 2)
            v5_res = v5_engine.predict(canvas, is_photo=False, bidirectional=use_bi, beam_size=effective_beam)

            latex_str = v5_res["latex"]
            token_meta = v5_res["tokens"]
            # Ensure each alternative token has both prob and confidence fields
            for m in token_meta:
                for alt in m.get("alternatives", []):
                    if "prob" not in alt:
                        alt["prob"] = alt.get("confidence", 0.0)

            tokens = [m["token"] for m in token_meta]
            syntax_ok = check_latex_syntax(tokens)
            sympy_info = verify_with_sympy(latex_str) if syntax_ok else {"valid": False, "simplified": None}
            avg_conf = v5_res["confidence"]

            STRUCTURAL_TOKENS = {"{", "}", "(", ")", "\\left", "\\right"}
            content_metas = [m for m in token_meta if m["token"] not in STRUCTURAL_TOKENS]
            if content_metas:
                content_confidences = [m["confidence"] for m in content_metas]
                content_confidence = round(float(np.mean(content_confidences)), 4)
                low_conf_ratio = round(float(np.mean([1.0 if c < 0.50 else 0.0 for c in content_confidences])), 4)
            else:
                content_confidence = avg_conf
                low_conf_ratio = 0.0

            is_ood = bool(content_confidence < 0.45 or low_conf_ratio > 0.45 or ink_density > 0.55)
            warning = (
                "Low confidence — input may not be a valid mathematical expression."
                if is_ood else None
            )

            return {
                "latex": latex_str,
                "tokens": token_meta,
                "avg_confidence": avg_conf,
                "content_confidence": content_confidence,
                "is_ood": is_ood,
                "warning": warning,
                "syntax_valid": syntax_ok,
                "sympy": sympy_info,
                "preprocessed_image": b64_img,
                "model_version": v5_res["model_version"],
                "latency_ms": round((time.time() - t0) * 1000, 1),
            }
        except Exception as err:
            print(f"Warning: V5 inference failed ({err}), falling back to V4 ONNX: {err}")

    # Fallback: V4 INT8 ONNX Engine
    memory = enc_sess.run(None, {"img": tensor})[0]
    hp, wp = h // 8, w // 8  # Stride-8 DenseNet feature grid

    latex_str, token_meta = decode_beam_search(memory, hp, wp, beam_width=beam_width)
    tokens = [m["token"] for m in token_meta]
    syntax_ok = check_latex_syntax(tokens)
    sympy_info = verify_with_sympy(latex_str) if syntax_ok else {"valid": False, "simplified": None}

    avg_conf = round(float(np.mean([m["confidence"] for m in token_meta])), 4) if token_meta else 0.0

    # OOD / Non-Math Scribble Guard
    STRUCTURAL_TOKENS = {"{", "}", "(", ")", "\\left", "\\right"}
    content_metas = [m for m in token_meta if m["token"] not in STRUCTURAL_TOKENS]
    if content_metas:
        content_confidences = [m["confidence"] for m in content_metas]
        content_confidence = round(float(np.mean(content_confidences)), 4)
        low_conf_ratio = round(float(np.mean([1.0 if c < 0.50 else 0.0 for c in content_confidences])), 4)
    else:
        content_confidence = avg_conf
        low_conf_ratio = 0.0

    is_ood = bool(content_confidence < 0.55 or low_conf_ratio > 0.35 or ink_density > 0.45)
    warning = (
        "Low confidence — input may not be a valid mathematical expression."
        if is_ood else None
    )

    return {
        "latex": latex_str,
        "tokens": token_meta,
        "avg_confidence": avg_conf,
        "content_confidence": content_confidence,
        "is_ood": is_ood,
        "warning": warning,
        "syntax_valid": syntax_ok,
        "sympy": sympy_info,
        "preprocessed_image": b64_img,
        "model_version": MODEL_VERSION,
        "latency_ms": round((time.time() - t0) * 1000, 1),
    }

# 5. Mobile Phone Camera QR Sync Endpoints
ACTIVE_SESSIONS = {}

def cleanup_stale_sessions():
    now = time.time()
    stale_keys = [k for k, v in ACTIVE_SESSIONS.items() if now - v.get("timestamp", 0) > 900]
    for k in stale_keys:
        ACTIVE_SESSIONS.pop(k, None)

def get_all_ips():
    ips = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        routed = s.getsockname()[0]
        s.close()
        if routed and not routed.startswith("127."):
            ips.append(routed)
    except Exception:
        pass

    try:
        _, _, host_ips = socket.gethostbyname_ex(socket.gethostname())
        for ip in host_ips:
            if ip not in ips and not ip.startswith("127."):
                ips.append(ip)
    except Exception:
        pass

    return ips

def get_lan_ip():
    ips = get_all_ips()
    return ips[0] if ips else "127.0.0.1"

@app.get("/system/network-info")
def network_info():
    ips = get_all_ips()
    primary = ips[0] if ips else "127.0.0.1"
    return {
        "lan_ip": primary,
        "available_ips": ips,
        "hostname": socket.gethostname(),
        "timestamp": time.time(),
    }

@app.post("/session/create")
def create_session():
    cleanup_stale_sessions()
    session_id = uuid.uuid4().hex[:8]
    ACTIVE_SESSIONS[session_id] = {
        "has_image": False,
        "image_b64": None,
        "filename": None,
        "timestamp": time.time(),
    }
    return {"session_id": session_id, "created_at": time.time()}

@app.post("/session/{session_id}/upload")
async def upload_to_session(session_id: str, file: UploadFile = File(...)):
    cleanup_stale_sessions()
    if session_id not in ACTIVE_SESSIONS:
        ACTIVE_SESSIONS[session_id] = {
            "has_image": False,
            "image_b64": None,
            "filename": None,
            "timestamp": time.time(),
        }

    image_bytes = await file.read()
    if not image_bytes:
        raise HTTPException(status_code=400, detail="Empty image uploaded.")

    content_type = "image/jpeg"
    # Normalize, auto-orient, and downscale massive mobile camera photos
    # to clean high-quality JPEG (max dimension 1600px)
    try:
        nparr = np.frombuffer(image_bytes, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        if img is not None and img.size > 0:
            h, w = img.shape[:2]
            max_dim = 1600
            if max(h, w) > max_dim:
                scale = max_dim / max(h, w)
                img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
            
            encode_params = [int(cv2.IMWRITE_JPEG_QUALITY), 85]
            success, enc_buf = cv2.imencode(".jpg", img, encode_params)
            if success:
                image_bytes = enc_buf.tobytes()
    except Exception as e:
        logger.warning(f"Image normalization warning in mobile upload: {e}")

    b64 = base64.b64encode(image_bytes).decode("utf-8")
    data_url = f"data:{content_type};base64,{b64}"

    ACTIVE_SESSIONS[session_id] = {
        "has_image": True,
        "image_b64": data_url,
        "filename": "phone_capture.jpg",
        "timestamp": time.time(),
        "size": len(image_bytes),
    }
    return {"status": "ok", "session_id": session_id, "size": len(image_bytes)}

@app.get("/session/{session_id}/status")
def get_session_status(session_id: str):
    cleanup_stale_sessions()
    session = ACTIVE_SESSIONS.get(session_id)
    if not session:
        return {"has_image": False, "image_b64": None, "session_found": False}
    return {
        "has_image": session.get("has_image", False),
        "image_b64": session.get("image_b64"),
        "filename": session.get("filename"),
        "session_found": True,
    }

@app.delete("/session/{session_id}")
def clear_session(session_id: str):
    ACTIVE_SESSIONS.pop(session_id, None)
    return {"status": "cleared"}


@app.get("/capture", response_class=HTMLResponse)
def mobile_capture_page(session: str = ""):
    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
  <title>MathVision Camera Sync</title>
  <style>
    * {{
      box-sizing: border-box;
      margin: 0;
      padding: 0;
      -webkit-tap-highlight-color: transparent;
    }}
    body {{
      background-color: #090B10;
      color: #F1F5F9;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
      min-height: 100vh;
      display: flex;
      flex-direction: column;
      align-items: center;
      padding: 20px 16px;
    }}
    .container {{
      width: 100%;
      max-width: 440px;
      display: flex;
      flex-direction: column;
      gap: 16px;
    }}
    .header {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 12px 16px;
      background: #10141D;
      border: 1px solid #252D3B;
      border-radius: 16px;
    }}
    .logo-group {{
      display: flex;
      align-items: center;
      gap: 10px;
    }}
    .logo-icon {{
      width: 32px;
      height: 32px;
      background: linear-gradient(135deg, #8B7CFF, #38BDF8);
      border-radius: 8px;
      display: flex;
      align-items: center;
      justify-content: center;
      font-weight: 800;
      font-size: 16px;
      color: #090B10;
    }}
    .title {{
      font-size: 15px;
      font-weight: 700;
      letter-spacing: -0.3px;
    }}
    .badge {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
      background: rgba(56, 189, 248, 0.12);
      border: 1px solid rgba(56, 189, 248, 0.3);
      color: #38BDF8;
      padding: 4px 10px;
      border-radius: 9999px;
      font-size: 11px;
      font-family: monospace;
      font-weight: 600;
    }}
    .card {{
      background: #10141D;
      border: 1px solid #252D3B;
      border-radius: 20px;
      padding: 24px 20px;
      display: flex;
      flex-direction: column;
      align-items: center;
      text-align: center;
      box-shadow: 0 10px 30px rgba(0,0,0,0.4);
    }}
    .icon-circle {{
      width: 64px;
      height: 64px;
      background: rgba(139, 124, 255, 0.12);
      border: 1px solid rgba(139, 124, 255, 0.25);
      border-radius: 50%;
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 28px;
      margin-bottom: 16px;
    }}
    h1 {{
      font-size: 18px;
      font-weight: 700;
      margin-bottom: 8px;
    }}
    p.desc {{
      font-size: 13px;
      color: #94A3B8;
      line-height: 1.5;
      margin-bottom: 24px;
    }}
    .btn {{
      width: 100%;
      padding: 14px 20px;
      border-radius: 14px;
      font-size: 14px;
      font-weight: 600;
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 8px;
      cursor: pointer;
      border: none;
      transition: all 0.2s;
    }}
    .btn-primary {{
      background: linear-gradient(135deg, #8B7CFF, #6D5BFA);
      color: white;
      box-shadow: 0 4px 15px rgba(139, 124, 255, 0.35);
    }}
    .btn-secondary {{
      background: #151B27;
      color: #CBD5E1;
      border: 1px solid #252D3B;
      margin-top: 10px;
    }}
    .btn:active {{
      transform: scale(0.98);
    }}
    .preview-box {{
      width: 100%;
      border-radius: 14px;
      overflow: hidden;
      border: 1px solid #252D3B;
      margin-bottom: 16px;
      background: #000;
      display: none;
    }}
    .preview-box img {{
      width: 100%;
      max-height: 280px;
      object-fit: contain;
      display: block;
    }}
    .success-box {{
      display: none;
      background: rgba(52, 211, 153, 0.1);
      border: 1px solid rgba(52, 211, 153, 0.3);
      border-radius: 16px;
      padding: 24px 16px;
      text-align: center;
      color: #34D399;
      width: 100%;
    }}
    .error-box {{
      display: none;
      background: rgba(251, 113, 133, 0.1);
      border: 1px solid rgba(251, 113, 133, 0.3);
      color: #FB7185;
      padding: 12px 14px;
      border-radius: 12px;
      font-size: 12px;
      margin-top: 12px;
      width: 100%;
    }}
    .tip-box {{
      background: #151B27;
      border: 1px solid #252D3B;
      border-radius: 14px;
      padding: 14px 16px;
      font-size: 12px;
      color: #94A3B8;
      display: flex;
      flex-direction: column;
      gap: 6px;
      text-align: left;
    }}
    .tip-box div {{
      display: flex;
      align-items: flex-start;
      gap: 8px;
    }}
  </style>
</head>
<body>
  <div class="container">
    <div class="header">
      <div class="logo-group">
        <div class="logo-icon">&sum;</div>
        <div>
          <div class="title">MathVision</div>
          <div style="font-size: 10px; color: #94A3B8;">Camera Sync v2.0</div>
        </div>
      </div>
      <div class="badge" id="sessionBadge">Session: {session[:8] if session else "Ready"}</div>
    </div>

    <div class="card" id="mainCard">
      <div id="initialState">
        <div class="icon-circle">&#128247;</div>
        <h1>Take Photo of Equation</h1>
        <p class="desc">Point your phone camera straight at the handwritten mathematical expression in your notebook.</p>

        <input type="file" id="cameraInput" accept="image/*" capture="environment" style="display: none;">
        <input type="file" id="fileInput" accept="image/*" style="display: none;">

        <button class="btn btn-primary" onclick="document.getElementById('cameraInput').click()">
          &#128248; Open Camera (Snap)
        </button>
        <button class="btn btn-secondary" onclick="document.getElementById('fileInput').click()">
          &#128193; Choose from Gallery
        </button>
      </div>

      <div id="previewState" style="display: none; width: 100%;">
        <div class="preview-box" id="previewContainer">
          <img id="previewImg" src="" alt="Preview">
        </div>
        <button class="btn btn-primary" id="uploadBtn" onclick="uploadPhoto()">
          &#128640; Send to MathVision Desktop
        </button>
        <button class="btn btn-secondary" onclick="retakePhoto()">
          &#8634; Retake Photo
        </button>
      </div>

      <div id="successState" class="success-box">
        <div style="font-size: 36px; margin-bottom: 8px;">&#10004;</div>
        <h2 style="font-size: 16px; font-weight: 700; margin-bottom: 6px; color: #F1F5F9;">Sent to Desktop!</h2>
        <p style="font-size: 13px; color: #94A3B8; margin-bottom: 16px;">
          Your photo has been transferred to your MathVision workspace and is being recognized.
        </p>
        <button class="btn btn-secondary" onclick="retakePhoto()">
          &#128247; Snap Another Equation
        </button>
      </div>

      <div class="error-box" id="errorBox"></div>
    </div>

    <div class="tip-box">
      <div style="font-weight: 600; color: #CBD5E1; margin-bottom: 2px;">Tips for best recognition:</div>
      <div><span>&#10003;</span> Hold phone parallel to avoid angled perspective</div>
      <div><span>&#10003;</span> Ensure sufficient lighting with no heavy hand shadows</div>
      <div><span>&#10003;</span> Ruled and grid notebook papers are supported</div>
    </div>
  </div>

  <script>
    const urlParams = new URLSearchParams(window.location.search);
    const sessionId = urlParams.get('session') || "{session}";
    let selectedFile = null;

    const cameraInput = document.getElementById('cameraInput');
    const fileInput = document.getElementById('fileInput');
    const previewContainer = document.getElementById('previewContainer');
    const previewImg = document.getElementById('previewImg');
    const initialState = document.getElementById('initialState');
    const previewState = document.getElementById('previewState');
    const successState = document.getElementById('successState');
    const errorBox = document.getElementById('errorBox');
    const uploadBtn = document.getElementById('uploadBtn');

    function handleFile(file) {{
      if (!file) return;
      uploadBtn.disabled = true;
      uploadBtn.innerHTML = '&#9203; Processing Photo...';

      const reader = new FileReader();
      reader.onload = function(e) {{
        const img = new Image();
        img.onload = function() {{
          try {{
            const maxDim = 1600;
            let w = img.width;
            let h = img.height;
            if (w > maxDim || h > maxDim) {{
              if (w > h) {{
                h = Math.round((h * maxDim) / w);
                w = maxDim;
              }} else {{
                w = Math.round((w * maxDim) / h);
                h = maxDim;
              }}
            }}
            const canvas = document.createElement('canvas');
            canvas.width = w;
            canvas.height = h;
            const ctx = canvas.getContext('2d');
            ctx.drawImage(img, 0, 0, w, h);
            canvas.toBlob(function(blob) {{
              if (blob) {{
                selectedFile = new File([blob], "phone_capture.jpg", {{ type: "image/jpeg" }});
                previewImg.src = canvas.toDataURL('image/jpeg', 0.85);
              }} else {{
                selectedFile = file;
                previewImg.src = e.target.result;
              }}
              previewContainer.style.display = 'block';
              initialState.style.display = 'none';
              successState.style.display = 'none';
              previewState.style.display = 'block';
              errorBox.style.display = 'none';
              uploadBtn.disabled = false;
              uploadBtn.innerHTML = '&#128640; Send to MathVision Desktop';
            }}, 'image/jpeg', 0.85);
          }} catch(err) {{
            selectedFile = file;
            previewImg.src = e.target.result;
            previewContainer.style.display = 'block';
            initialState.style.display = 'none';
            successState.style.display = 'none';
            previewState.style.display = 'block';
            errorBox.style.display = 'none';
            uploadBtn.disabled = false;
            uploadBtn.innerHTML = '&#128640; Send to MathVision Desktop';
          }}
        }};
        img.onerror = function() {{
          selectedFile = file;
          previewImg.src = e.target.result;
          previewContainer.style.display = 'block';
          initialState.style.display = 'none';
          previewState.style.display = 'block';
          uploadBtn.disabled = false;
          uploadBtn.innerHTML = '&#128640; Send to MathVision Desktop';
        }};
        img.src = e.target.result;
      }};
      reader.readAsDataURL(file);
    }}

    cameraInput.addEventListener('change', (e) => handleFile(e.target.files[0]));
    fileInput.addEventListener('change', (e) => handleFile(e.target.files[0]));

    function retakePhoto() {{
      selectedFile = null;
      cameraInput.value = '';
      fileInput.value = '';
      initialState.style.display = 'block';
      previewState.style.display = 'none';
      successState.style.display = 'none';
      errorBox.style.display = 'none';
    }}

    async function uploadPhoto() {{
      if (!selectedFile) return;
      if (!sessionId) {{
        showError('No active session ID provided in link.');
        return;
      }}

      uploadBtn.disabled = true;
      uploadBtn.innerHTML = '&#9203; Uploading to Desktop...';

      const formData = new FormData();
      formData.append('file', selectedFile);

      try {{
        const res = await fetch('/session/' + encodeURIComponent(sessionId) + '/upload', {{
          method: 'POST',
          body: formData,
        }});

        if (res.ok) {{
          previewState.style.display = 'none';
          successState.style.display = 'block';
        }} else {{
          const data = await res.json().catch(() => ({{}}));
          showError(data.detail || 'Failed to upload photo. Please try again.');
          uploadBtn.disabled = false;
          uploadBtn.innerHTML = '&#128640; Send to MathVision Desktop';
        }}
      }} catch (err) {{
        showError('Network error connecting to MathVision server.');
        uploadBtn.disabled = false;
        uploadBtn.innerHTML = '&#128640; Send to MathVision Desktop';
      }}
    }}

    function showError(msg) {{
      errorBox.textContent = msg;
      errorBox.style.display = 'block';
    }}
  </script>
</body>
</html>
"""
    return HTMLResponse(content=html_content)
