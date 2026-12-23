# Codebase question

1. Find the entry point by structure first, in the order `code-navigation` gives.
2. Trace the real path from the trigger to the effect. Follow the calls that
   run, not the files whose names look right.
3. Cite `path:line` for every step of the path.
4. If a cheap read-only command or existing test shows the behaviour, run it.
   That outranks reading.
5. For "what breaks if Z changes": list the callers, the implementations and
   the covering tests. State the scope you searched.

Good: "`api/orders.py:52` calls `reserve()`, which writes at `stock.py:18`."
Bad: "The orders module probably handles stock."
