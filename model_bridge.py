"""Local-only trained scikit-learn model adapter for ShiftLab Monitor.

Start: python model_bridge.py
Open http://127.0.0.1:8765 and choose a model and feature file.
Only load joblib/pickle files that YOU created or explicitly trust: loading may run code.
"""
from __future__ import annotations

import io
import os
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse

APP_DIR = Path(__file__).resolve().parent
MAX_MODEL = 100 * 1024 * 1024
MAX_DATA = 200 * 1024 * 1024
app = FastAPI(title="ShiftLab local trained-model bridge", docs_url=None, redoc_url=None, openapi_url=None)


def _require_local_request(request: Request):
    # Separate origin and host checks: reject browser cross-site requests and rebinding hosts.
    host = request.headers.get("host", "").split(":", 1)[0].lower()
    if host not in {"127.0.0.1", "localhost"}:
        raise HTTPException(status_code=403, detail="Localhost only")
    if request.method != "GET":
        origin = request.headers.get("origin", "")
        if origin not in {"http://127.0.0.1:8765", "http://localhost:8765"}:
            raise HTTPException(status_code=403, detail="Open the application from http://127.0.0.1:8765")
        if request.headers.get("x-shiftlab-local") != "model-import-v1":
            raise HTTPException(status_code=403, detail="Local request header required")


@app.middleware("http")
async def local_only(request: Request, call_next):
    try:
        _require_local_request(request)
    except HTTPException as exc:
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    return await call_next(request)


@app.get("/")
async def index():
    return FileResponse(APP_DIR / "ShiftLab-Monitor.html", media_type="text/html", headers={"Cache-Control": "no-store"})


async def _read_bounded(file: UploadFile, max_size: int) -> bytes:
    data = await file.read(max_size + 1)
    if len(data) > max_size:
        raise HTTPException(status_code=413, detail=f"{file.filename} is too large")
    if not data:
        raise HTTPException(status_code=422, detail=f"{file.filename} is empty")
    return data


def _column(df, name: str, role: str, required: bool = False):
    name = name.strip()
    if not name:
        if required:
            raise HTTPException(status_code=422, detail=f"Provide the {role} column name")
        return None
    if name not in df.columns:
        raise HTTPException(status_code=422, detail=f"{role} column '{name}' not found in input data")
    return name


def _read_features(data: bytes, filename: str):
    import pandas as pd
    lower = filename.lower()
    try:
        if lower.endswith(".csv"):
            return pd.read_csv(io.BytesIO(data))
        if lower.endswith(".xlsx"):
            return pd.read_excel(io.BytesIO(data))
        if lower.endswith(".parquet"):
            return pd.read_parquet(io.BytesIO(data))
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Unable to read data file: {exc}") from exc
    raise HTTPException(status_code=422, detail="Supported feature files: .csv, .xlsx and .parquet (requires pyarrow)")


def _numeric_features(df, excluded, feature_columns: str = ""):
    import pandas as pd
    import numpy as np
    if feature_columns.strip():
        names = [name.strip() for name in feature_columns.split(",")]
        if not all(names) or len(set(names)) != len(names):
            raise HTTPException(status_code=422, detail="Feature columns must be distinct, non-empty names")
        missing = [name for name in names if name not in df.columns]
        if missing:
            raise HTTPException(status_code=422, detail="Missing feature columns: " + ", ".join(missing[:15]))
    else:
        names = [name for name in df.columns if name not in excluded]
    if not names or set(names).intersection(excluded):
        raise HTTPException(status_code=422, detail="Select feature columns distinct from ID, group and ground truth")
    try:
        x = df[names].apply(pd.to_numeric, errors="raise").to_numpy(dtype=np.float32)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail="ONNX and TorchScript currently require numeric feature columns") from exc
    if not np.isfinite(x).all():
        raise HTTPException(status_code=422, detail="Feature data contains NaN or infinity")
    return names, x


def _tensor_classes(output, n_rows: int):
    import numpy as np
    if isinstance(output, (list, tuple)):
        if len(output) != 1:
            raise HTTPException(status_code=422, detail="Multiple model outputs are ambiguous; export a single class/logit tensor")
        output = output[0]
    if hasattr(output, "detach"):
        output = output.detach().cpu().numpy()
    arr = np.asarray(output)
    if arr.shape[0:1] != (n_rows,):
        raise HTTPException(status_code=422, detail="Model output count differs from dataset rows")
    if arr.ndim == 2 and arr.shape[1] > 1:
        if not np.issubdtype(arr.dtype, np.number):
            raise HTTPException(status_code=422, detail="Class score outputs must be numeric")
        if not np.isfinite(arr).all():
            raise HTTPException(status_code=422, detail="Class scores contain NaN/infinity")
        return arr.argmax(axis=1), "argmax of class scores (indices)"
    if arr.ndim == 2 and arr.shape[1] == 1:
        arr = arr[:, 0]
    if arr.ndim != 1:
        raise HTTPException(status_code=422, detail="Expected (rows,) class labels or (rows,classes) scores")
    if np.issubdtype(arr.dtype, np.floating):
        if not np.isfinite(arr).all():
            raise HTTPException(status_code=422, detail="Output contains NaN/infinity")
        if not (arr == np.rint(arr)).all():
            raise HTTPException(status_code=422, detail="Floating probability/scores cannot be treated as classes; export discrete labels or multi-class logits")
        return arr.astype(np.int64), "discrete numeric class labels"
    return arr, "discrete class labels"


def _predict_tensor_model(model_bytes: bytes, model_filename: str, df, excluded, feature_columns: str):
    import numpy as np
    names, x = _numeric_features(df, excluded, feature_columns)
    low = model_filename.lower()
    if low.endswith(".onnx"):
        try:
            import onnxruntime as ort
        except ImportError as exc:
            raise HTTPException(status_code=422, detail="ONNX support needs: pip install onnxruntime") from exc
        try:
            session = ort.InferenceSession(model_bytes, providers=["CPUExecutionProvider"])
            inputs = session.get_inputs()
            if len(inputs) != 1 or len(inputs[0].shape) != 2:
                raise HTTPException(status_code=422, detail="ONNX adapter supports a single two-dimensional feature tensor only")
            dim = inputs[0].shape[1]
            if isinstance(dim, int) and dim != x.shape[1]:
                raise HTTPException(status_code=422, detail=f"ONNX model expects {dim} columns; got {x.shape[1]}")
            dtype = inputs[0].type
            if dtype == "tensor(double)":
                x = x.astype(np.float64)
            elif dtype != "tensor(float)":
                raise HTTPException(status_code=422, detail=f"Unsupported ONNX feature input type: {dtype}")
            outputs = session.run(None, {inputs[0].name: x})
            # Typical sklearn ONNX export has labels + probabilities. Labels take precedence.
            if len(outputs) > 1:
                first = np.asarray(outputs[0])
                if first.ndim != 1:
                    raise HTTPException(status_code=422, detail="ONNX outputs are ambiguous; provide a single class/logit output")
                outputs = [first]
            pred, how = _tensor_classes(outputs, len(df))
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"ONNX inference failed: {type(exc).__name__}: {exc}") from exc
        return pred, names, f"ONNX Runtime CPU; {how}"
    if low.endswith((".pt", ".torchscript")):
        try:
            import torch
        except ImportError as exc:
            raise HTTPException(status_code=422, detail="TorchScript support needs: pip install torch") from exc
        try:
            model = torch.jit.load(io.BytesIO(model_bytes), map_location="cpu")
            model.eval()
            with torch.inference_mode():
                output = model(torch.from_numpy(x))
            pred, how = _tensor_classes(output, len(df))
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"TorchScript inference failed: {type(exc).__name__}: {exc}") from exc
        return pred, names, f"TorchScript CPU; {how}"
    raise HTTPException(status_code=422, detail="Supported models: .joblib/.pkl/.pickle (sklearn), .onnx (ONNX Runtime), .pt/.torchscript (TorchScript)")


def _predict(model_bytes: bytes, model_filename: str, data_bytes: bytes, data_filename: str,
             actual_col: str = "", group_col: str = "", id_col: str = "", trust_pickle: bool = False,
             feature_columns: str = ""):
    import joblib
    import pandas as pd
    import numpy as np

    model_type = model_filename.lower()
    is_sklearn = model_type.endswith((".joblib", ".pkl", ".pickle"))
    if not is_sklearn and not model_type.endswith((".onnx", ".pt", ".torchscript")):
        raise HTTPException(status_code=422, detail="Supported models: .joblib/.pkl/.pickle, .onnx, .pt/.torchscript")
    if not trust_pickle:
        raise HTTPException(status_code=422, detail="Confirm that you trust the model source: loading pickle/joblib can execute arbitrary code")
    df = _read_features(data_bytes, data_filename)
    if df.empty:
        raise HTTPException(status_code=422, detail="Dataset contains no rows")
    if not df.columns.is_unique:
        raise HTTPException(status_code=422, detail="Dataset has duplicate column names")
    if len(df) > 1_250_000:
        raise HTTPException(status_code=413, detail="Too many rows; use batches of at most 1,250,000")

    actual = _column(df, actual_col, "Ground truth")
    group = _column(df, group_col, "Group")
    identifier = _column(df, id_col, "ID")
    excluded = {x for x in [actual, group, identifier] if x is not None}

    if is_sklearn:
        try:
            # SECURITY: sklearn joblib/pickle is intentionally gated by explicit trust confirmation.
            model = joblib.load(io.BytesIO(model_bytes))
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Could not load model: {type(exc).__name__}: {exc}") from exc
        if not callable(getattr(model, "predict", None)):
            raise HTTPException(status_code=422, detail="The uploaded object has no predict() method")
        feature_names = getattr(model, "feature_names_in_", None)
        if feature_names is not None:
            names = [str(x) for x in feature_names]
            if excluded.intersection(names):
                raise HTTPException(status_code=422, detail="A model input feature is also assigned as an ID, group or ground-truth column")
            missing = [c for c in names if c not in df.columns]
            if missing:
                raise HTTPException(status_code=422, detail="Missing model features: " + ", ".join(missing[:15]))
            if feature_columns.strip():
                ordered = [name.strip() for name in feature_columns.split(',')]
                if names != ordered:
                    raise HTTPException(status_code=422, detail="Feature order must match fitted sklearn model feature order")
            features = df[names]
        else:
            # Fitted on a plain array: no stored names, so use the listed feature
            # columns in the given order, or else every column not assigned a role.
            if feature_columns.strip():
                names = [name.strip() for name in feature_columns.split(',')]
                if not all(names) or len(set(names)) != len(names):
                    raise HTTPException(status_code=422, detail="Feature columns must be distinct, non-empty names")
                missing = [name for name in names if name not in df.columns]
                if missing:
                    raise HTTPException(status_code=422, detail="Missing feature columns: " + ", ".join(missing[:15]))
                if excluded.intersection(names):
                    raise HTTPException(status_code=422, detail="Select feature columns distinct from ID, group and ground truth")
            else:
                names = [c for c in df.columns if c not in excluded]
            expected = getattr(model, "n_features_in_", None)
            if expected is not None and len(names) != expected:
                raise HTTPException(status_code=422, detail=f"Model expects {expected} features; selected data has {len(names)}. List the feature columns in training order, or provide the correct dataset and role columns")
            # Pass an array, as at fit time, so sklearn does not warn about feature names.
            features = df[names].to_numpy()
        if not names:
            raise HTTPException(status_code=422, detail="No feature columns remain")
        try:
            prediction = model.predict(features)
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Model inference failed: {type(exc).__name__}: {exc}") from exc
        adapter = "scikit-learn trusted joblib"
    else:
        prediction, names, adapter = _predict_tensor_model(model_bytes, model_filename, df, excluded, feature_columns)
    if len(prediction) != len(df):
        raise HTTPException(status_code=422, detail="Model returned the wrong number of predictions")

    def cls(v):
        if pd.isna(v):
            return ""
        if isinstance(v, (int, float, np.integer, np.floating)) and float(v).is_integer():
            return str(int(v))
        return str(v)

    out = pd.DataFrame({
        "id": (df[identifier].map(cls).tolist() if identifier else [str(i+1) for i in range(len(df))]),
        "prediction": [cls(v) for v in prediction],
        "actual": (df[actual].map(cls).tolist() if actual else [""] * len(df)),
        "group": (df[group].map(cls).tolist() if group else [""] * len(df)),
    })
    if any(v == "" for v in out["prediction"]):
        raise HTTPException(status_code=422, detail="Model generated a missing/empty class label")
    if any(v == "" for v in out["id"]) or out["id"].duplicated().any():
        raise HTTPException(status_code=422, detail="Input IDs must be present and unique")
    # Represent all model outputs through the same reviewed CSV pathway as the CLI.
    result_csv = out.to_csv(index=False, lineterminator="\n")
    return result_csv, {"model": model_filename, "dataset": data_filename, "rows": len(df),
                        "features": names, "actualColumn": actual, "groupColumn": group, "idColumn": identifier,
                        "pending": int((out["actual"] == "").sum()), "adapter": adapter}


@app.post("/api/predict")
async def predict(request: Request, model: UploadFile = File(...), dataset: UploadFile = File(...),
                  actual_column: str = Form(""), group_column: str = Form(""),
                  id_column: str = Form(""), feature_columns: str = Form(""), trust_pickle: bool = Form(False)):
    model_data = await _read_bounded(model, MAX_MODEL)
    feature_data = await _read_bounded(dataset, MAX_DATA)
    csv, metadata = _predict(model_data, model.filename or "", feature_data, dataset.filename or "",
                             actual_column, group_column, id_column, trust_pickle, feature_columns)
    return {"csv": csv, "metadata": metadata}


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("SHIFTLAB_PORT", "8765"))
    if port != 8765:
        raise SystemExit("Model bridge currently uses port 8765; other ports are not supported")
    print("Open http://127.0.0.1:8765 in your browser. Only load trusted model files.")
    uvicorn.run(app, host="127.0.0.1", port=port, access_log=False)