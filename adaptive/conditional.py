"""Is targeting stronger than allocating the same seats in history strata?"""

import numpy as np
from compare import delta
from gate import Gate, read


def conditional(take, group):
    counts = np.bincount(group)
    return (np.bincount(group, weights=take) / counts.clip(min=1))[group]


def run(w, gates):
    x = read(w, "local")["ctx"]
    a, b = read(w, "DST"), read(w, "full")
    scores = {k: g.batch(x) for k, g in gates.items()}
    for p in [25, 50, 75]:
        take = (scores["primary"] >= gates["primary"].cut[p]) | (x[:, 5] == 0)
        k = take.sum()
        # Equal-count comparisons are offline controls, not deployable thresholds.
        controls = {
            "shortest": -x[:, 0],
            "history": scores["history"],
            "probe": scores["probe"],
        }
        for key, v in list(controls.items()):
            order = np.lexsort(
                (np.random.default_rng(42).permutation(len(x)), -v, x[:, 5] > 0)
            )
            controls[key] = np.argsort(order) < k
        for name, g in [
            ("broad", np.digitize(x[:, 0], [21, 51])),
            ("fine", np.floor(3 * np.log2(x[:, 0])).astype(int)),
        ]:
            controls[name] = conditional(take, g)
        controls["full"] = np.ones(len(x))
        for key, v in controls.items():
            assert key == "full" or np.isclose(v.sum(), k)
            # mean and matched difference, conditioning on the original allocation.
            report = []
            for metric in ("n", "r"):
                gain = b[metric] - a[metric]
                report.extend(
                    [
                        round((a[metric] + v * gain).mean(), 7),
                        delta((take.astype(float) - v) * gain),
                    ]
                )
            print("MATCH", w, p, key, k, *report)
        if p == 50:
            for label, m in [("expand", take), ("keep", ~take)]:
                print(
                    "MARGINAL",
                    w,
                    label,
                    m.sum(),
                    *[delta((b[f] - a[f])[m]) for f in ("n", "r")],
                )


if __name__ == "__main__":
    gates = {k: Gate(k) for k in ["primary", "history", "probe"]}
    for w in [70, 80]:
        run(w, gates)
