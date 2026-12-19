"""Checks on the evaluation script's own logic (no network)."""
import random

import pytest

import evaluate as ev
from helpers import make_hospital


def test_shifted_weights_still_sum_to_one():
    base = {"match": 0.4, "resources": 0.25, "time": 0.2, "freshness": 0.15}
    for key in base:
        for delta in (-0.1, 0.1):
            w = ev.shifted_weights(base, key, delta)
            assert sum(w.values()) == pytest.approx(1.0)
            assert w[key] == pytest.approx(base[key] + delta)


def test_simulated_flow_is_reproducible_with_the_same_seed():
    hospitals = {i: make_hospital(i, icu_beds_free=i % 3) for i in range(1, 8)}
    runs = []
    for _ in range(2):
        flow, end = ev.simulate_flow(list(hospitals), 99, hospitals, True, random.Random(7))
        runs.append((flow.status, flow.confirmed_id, end, [r.state for r in flow.requests]))
    assert runs[0] == runs[1]


def test_full_hospitals_accept_less_often():
    rng = random.Random(1)
    def accept_rate(beds):
        h = make_hospital(1, icu_beds_free=beds)
        return sum(ev.draw_reply(h, True, rng, 0)[0] == "accept" for _ in range(2000)) / 2000
    assert accept_rate(0) < accept_rate(3)
