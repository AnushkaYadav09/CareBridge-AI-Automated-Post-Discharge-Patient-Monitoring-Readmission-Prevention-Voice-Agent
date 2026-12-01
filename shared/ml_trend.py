from __future__ import annotations

from functools import lru_cache
from typing import Any

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


def _generate_training_cohort(n_samples: int = 800, seed: int = 42) -> tuple[np.ndarray, np.ndarray]:
    """Generate a clinically plausible synthetic cohort for post-discharge deterioration trends.

    Features:
      0: weight_delta_kg (latest - baseline)
      1: temp_delta_c (latest - prior)
      2: pain_delta (latest - prior)
      3: latest_temp_c
      4: latest_pain (0..10)
      5: breathlessness (0..10)
      6: missed_meds_streak (0..5)
      7: missed_checkins (0..3)
      8: latest_spo2 (80..100)
    """
    rng = np.random.default_rng(seed)
    n_pos = n_samples // 2
    n_neg = n_samples - n_pos

    # Stable / recovering patients
    neg = np.column_stack([
        rng.normal(0.0, 0.35, n_neg),          # weight_delta_kg
        rng.normal(0.0, 0.2, n_neg),           # temp_delta_c
        rng.normal(-0.5, 0.8, n_neg),          # pain_delta
        rng.normal(36.8, 0.3, n_neg),          # latest_temp_c
        np.clip(rng.normal(2.2, 1.3, n_neg), 0, 10),
        np.clip(rng.normal(1.2, 1.0, n_neg), 0, 10),
        rng.integers(0, 2, n_neg) * 0.3,       # rare missed med
        np.zeros(n_neg),                       # missed checkins
        np.clip(rng.normal(97.2, 1.2, n_neg), 88, 100),
    ])

    # Deteriorating patients (gradual weight rise, creeping fever, rising pain, missed meds/checkins)
    pos = np.column_stack([
        rng.normal(1.4, 0.7, n_pos),           # weight_delta_kg
        rng.normal(0.7, 0.4, n_pos),           # temp_delta_c
        rng.normal(1.8, 1.2, n_pos),           # pain_delta
        rng.normal(37.9, 0.6, n_pos),          # latest_temp_c
        np.clip(rng.normal(5.8, 1.8, n_pos), 0, 10),
        np.clip(rng.normal(5.0, 2.0, n_pos), 0, 10),
        rng.integers(1, 4, n_pos),             # missed meds streak
        rng.integers(0, 3, n_pos),             # missed checkins
        np.clip(rng.normal(92.5, 2.5, n_pos), 82, 99),
    ])

    X = np.vstack([neg, pos])
    y = np.concatenate([np.zeros(n_neg, dtype=int), np.ones(n_pos, dtype=int)])
    return X, y


@lru_cache(maxsize=1)
def get_trend_model() -> Pipeline:
    X, y = _generate_training_cohort()
    model = Pipeline([
        ("scaler", StandardScaler()),
        ("clf", LogisticRegression(max_iter=500, random_state=42)),
    ])
    model.fit(X, y)
    return model


def extract_trend_features(
    current: dict[str, Any],
    history: list[dict[str, Any]] | None = None,
    missed_checkins: int = 0,
) -> np.ndarray:
    history = history or []
    weights = [h["weight_kg"] for h in history if h.get("weight_kg") is not None]
    temps = [h["temperature_c"] for h in history if h.get("temperature_c") is not None]
    pains = [h["pain_score"] for h in history if h.get("pain_score") is not None]

    cur_w = current.get("weight_kg")
    cur_t = current.get("temperature_c")
    cur_p = current.get("pain_score")
    cur_b = current.get("breathlessness")
    cur_spo2 = current.get("spo2")

    baseline_w = weights[0] if weights else cur_w
    prev_t = temps[-1] if temps else cur_t
    prev_p = pains[-1] if pains else cur_p

    weight_delta = (float(cur_w) - float(baseline_w)) if (cur_w is not None and baseline_w is not None) else 0.0
    temp_delta = (float(cur_t) - float(prev_t)) if (cur_t is not None and prev_t is not None) else 0.0
    pain_delta = (float(cur_p) - float(prev_p)) if (cur_p is not None and prev_p is not None) else 0.0

    missed_meds_streak = 0
    if current.get("med_adherence") is False:
        missed_meds_streak += 1
    for h in reversed(history):
        if h.get("med_adherence") is False:
            missed_meds_streak += 1
        elif h.get("med_adherence") is True:
            break

    features = np.array([[
        weight_delta,
        temp_delta,
        pain_delta,
        float(cur_t) if cur_t is not None else 36.8,
        float(cur_p) if cur_p is not None else 2.0,
        float(cur_b) if cur_b is not None else 1.0,
        float(missed_meds_streak),
        float(missed_checkins),
        float(cur_spo2) if cur_spo2 is not None else 97.0,
    ]], dtype=float)
    return features


def predict_trend_probability(
    current: dict[str, Any],
    history: list[dict[str, Any]] | None = None,
    missed_checkins: int = 0,
) -> float:
    model = get_trend_model()
    features = extract_trend_features(current, history=history, missed_checkins=missed_checkins)
    prob = float(model.predict_proba(features)[0, 1])
    return round(max(0.0, min(1.0, prob)), 4)
