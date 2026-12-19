"""Chronological hourly forecasting and sensor association."""
from datetime import datetime, timedelta
from math import sin, cos, tau
from statistics import correlation, StatisticsError

import numpy as np


def associations(rows):
    result = []
    for a, b in ((1, 2), (1, 3), (2, 3)):
        try:
            r = correlation([row[a] for row in rows], [row[b] for row in rows])
        except StatisticsError:
            r = None
        result.append(r)
    return result


def forecast(points):
    """Fit on the earliest 80% of eligible hours. Evaluate one step at a time."""
    history = {datetime.fromisoformat(t): np.array(v) for t, v, _ in points if v}
    step = timedelta(hours=1)

    def features(t):
        angle = tau * t.hour / 24
        return np.concatenate([history[t - lag * step] for lag in (1, 2, 3, 24)]
                              + [[sin(angle), cos(angle)]])

    eligible = [t for t in history if t.toordinal() > 1 and
                all(t - lag * step in history for lag in (1, 2, 3, 24))]
    if len(eligible) < 48:
        return None
    split = len(eligible) * 4 // 5
    x = np.stack([features(t) for t in eligible])
    y = np.stack([history[t] for t in eligible])
    center = x[:split].mean(0)
    scale = x[:split].std(0)
    scale[scale < 1e-8] = 1
    z = (x - center) / scale
    offset = y[:split].mean(0)
    train = z[:split]
    weights = np.linalg.solve(train.T @ train + np.eye(train.shape[1]),
                              train.T @ (y[:split] - offset))

    def predict(inputs):
        values = inputs @ weights + offset
        values[..., 1] = np.clip(values[..., 1], 0, 100)
        return values

    test = eligible[split:]
    estimates = predict(z[split:])
    residual = estimates - y[split:]
    baseline = x[split:, 9:12] - y[split:]
    predicted = {t.isoformat(): v.tolist() for t, v in zip(test, estimates)}
    future = []
    t = max(history)
    for _ in range(6):
        try:
            t += step
            history[t] = predict((features(t) - center) / scale)
        except (KeyError, OverflowError):
            break
        future.append([t.isoformat(), history[t].tolist()])
    return dict(train=split, count=len(test), start=test[0].isoformat(),
                mae=np.abs(residual).mean(0).tolist(),
                rmse=np.sqrt((residual ** 2).mean(0)).tolist(),
                baseline=np.abs(baseline).mean(0).tolist(),
                predicted=predicted, future=future)

