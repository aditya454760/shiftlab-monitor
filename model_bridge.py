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


def _predict(model_bytes: bytes, model_filename: str, data_bytes: bytes, data_filename: str,
             actual_col: str = "", group_col: str = "", id_col: str = "", trust_pickle: bool = False):
    import joblib
    import pandas as pd
    import numpy as np

    if not model_filename.lower().endswith((".joblib", ".pkl", ".pickle")):
        raise HTTPException(status_code=422, detail="Model must be a trusted scikit-learn .joblib, .pkl or .pickle file")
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

    try:
        # SECURITY: joblib.load is intentionally gated by explicit trust confirmation.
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
        x = df[names]
    else:
        # Models fitted with numpy may only expose n_features_in_. Use explicit feature order for safety.
        feature_columns = [c for c in df.columns if c not in excluded]
        expected = getattr(model, "n_features_in_", None)
        if expected is not None and len(feature_columns) != expected:
            raise HTTPException(status_code=422, detail=f"Model expects {expected} features; selected data has {len(feature_columns)}. Provide the correct dataset and role columns")
        x = df[feature_columns]
    if x.shape[1] == 0:
        raise HTTPException(status_code=422, detail="No feature columns remain")
    try:
        prediction = model.predict(x)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Model inference failed: {type(exc).__name__}: {exc}") from exc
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
                        "features": list(x.columns), "actualColumn": actual, "groupColumn": group, "idColumn": identifier,
                        "pending": int((out["actual"] == "").sum()), "adapter": "scikit-learn trusted joblib"}


@app.post("/api/predict")
async def predict(request: Request, model: UploadFile = File(...), dataset: UploadFile = File(...),
                  actual_column: str = Form(""), group_column: str = Form(""),
                  id_column: str = Form(""), trust_pickle: bool = Form(False)):
    model_data = await _read_bounded(model, MAX_MODEL)
    feature_data = await _read_bounded(dataset, MAX_DATA)
    csv, metadata = _predict(model_data, model.filename or "", feature_data, dataset.filename or "",
                             actual_column, group_column, id_column, trust_pickle)
    return {"csv": csv, "metadata": metadata}


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("SHIFTLAB_PORT", "8765"))
    if port != 8765:
        raise SystemExit("Model bridge currently uses port 8765; other ports are not supported")
    print("Open http://127.0.0.1:8765 in your browser. Only load trusted model files.")
    uvicorn.run(app, host="127.0.0.1", port=port, access_log=False)