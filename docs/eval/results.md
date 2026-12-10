# Comparison results

One row per run, never averaged. Built by `eval/report.py`; the rules are in
[eval/PROTOCOL.md](../../eval/PROTOCOL.md). Cost is the agents' tokens at API
prices and leaves out the planner's one-off cost (in each summary.json).

| Size | Cond | Run | Agents | Window | Wall (min) | Final score % | 50% at (min) | 80% at | 95% at | Tokens | Cost $ | Peak ctx | Relays | Compactions | Interventions |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| small | A | 1 | 1 | 1M | 1.5 | 99.4 | 0.5 | 0.5 | 0.9 | 439,299 | 0.2 | 52,488 | 0 | 0 | 0 |
| small | C | 1 | 3 | 1M | 0.7 | 99.4 | 0.6 | 0.6 | 0.6 | 783,087 | 0.37 | 47,691 | 0 | 0 | 0 |
| big | A | 1 | 1 | 1M | 20.3 | 88.3 | 14.0 | 20.3 | - | 5,898,644 | 2.94 | 244,148 | 0 | 0 | 0 |
| big | C | 1 | 3 | 1M | 14.3 | 87.8 | 11.6 | 11.6 | - | 6,064,326 | 3.05 | 155,857 | 1 | 0 | 0 |
| big | A | 2 | 1 | 200k | 18.6 | 87.5 | 12.3 | 18.6 | - | 4,086,477 | 2.5 | 155,117 | 0 | 1 | 0 |
| big | C | 2 | 3 | 200k | 7.8 | 1.5 | - | - | - | 2,515,917 | 1.76 | 98,472 | 0 | 0 | 1 |
| big | C | 3 | 3 | 200k | 17.1 | 86.2 | 15.3 | 15.3 | - | 6,267,273 | 3.26 | 166,356 | 1 | 0 | 0 |
