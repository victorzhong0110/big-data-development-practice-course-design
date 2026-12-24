"""Filter run logs to aggregate records; never include machine paths or user IDs."""

import re
import sys
from pathlib import Path

prefixes = set(
    """50 TAGS FULL GRAM CHOLESKY INVERSE DONE START CACHE TRAIN WINDOW POLICY
ALLOCATION SEGMENT ALL_MINUS_LIGHT POOL FIT ARM FREEZE DELTA GROUP COALITION
REORDER EXTRA MARGINAL TILT GROUP_LOW CHOSEN PAIR VERSUS_FIXED RERANK LOCK DISPLAY PREFIX PREFIX_LOCK SEG_PREFIX SEG_CHECK""".split()
)
for file in sys.argv[1:]:
    for line in Path(file).read_text().splitlines():
        if not line or line.split()[0] not in prefixes:
            continue
        if re.search(r"(/tmp/|/workspace/|/Volumes/|userId=|uid=|https?://)", line):
            raise ValueError("Unexpected path or identifier")
        print(line)
