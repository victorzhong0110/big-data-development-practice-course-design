"""One paired pass over all t80 evaluation requests, no early termination."""

from fraction import Fraction
from timing import bench

if __name__ == "__main__":
    p = Fraction(80)
    p.keys = ["locked", "budget", "sticky", "target"]
    bench(p, 80, size=6542, reps=1)
