# superlite build report

projection: fixed forecast saved at lint 2026-12-29T14:46:16 (plan edited since)

                         Projected    Actual  Delta
wall-clock (min)              13.9       9.2  -4.7 (-34%)
agent cost (USD, +rework)      0.61      1.91  +1.30 (+214%)
task-minutes                  61.4      18.2  -43.2 (-70%)
agents                           5        11  +6 (+120%)
cost split: agents $1.91, rework $0.00, coordinator $4.87, total $6.78
concurrency: peak 5 at once (projected 5); critical path actual T1; projected T5 (13.9 min)
model mix: haiku 2 tasks $0.02, sonnet 7 tasks $1.90, coordinator opus $4.87
quality: tests 643 passed, 0 failed; first-time pass 2/2 (100%); rework dispatches 0; open incidents 55

task  model      pred  actual  delta             cost
T2    sonnet     13.6     2.2  -11.4 (-84%)    $0.327
T1    sonnet     13.8     4.0  -9.8 (-71%)     $0.524
T3    sonnet      7.1     3.1  -4.0 (-57%)     $0.317
T0    haiku       n/a     1.8  n/a             $0.013
T10   haiku       n/a     0.2  n/a             $0.002
(+4 smaller misses; `superlite-cli report --json` lists all)

agent cost table:
| agent | model | wall_min | tokens | usd |
| --- | --- | --- | --- | --- |
| a0e637ebc141afb72 | sonnet | 1.2574 | 305072 | 0.2186 |
| a19f967c8997b0c7e | sonnet | 1.2648 | 309228 | 0.1514 |
| a230c9f3a89a0548d | opus | 0.4502 | 43741 | 0.2054 |
| a3b806382fa9688ed | sonnet | 3.0951 | 598695 | 0.3174 |
| a47f74ba0d6b528d8 | sonnet | 29976231.5917 | 0 | 0.0 |
| a92c412fe55cfa81c | sonnet | 0.7985 | 208818 | 0.1566 |
| a9b51b67e2d82d6da | sonnet | 3.1106 | 564986 | 0.2916 |
| ab02cca95ba25c444 | sonnet | 1.0288 | 158944 | 0.1082 |
| ab31969400dc13ba3 | sonnet | 2.0964 | 548875 | 0.2746 |
| ac32348ed2128cab1 | sonnet | 5.7106 | 923150 | 0.3772 |
| adf5a9d8dad93ef42 | haiku | 4.6126 | 566483 | 0.0152 |
| totals |  | 29976255.0167 | 4227992 | 2.1162 |
cost source: est

trend (last 3 runs): first-time pass n/a -> n/a -> 100%; findings 0 -> 0 -> 2; rework+fixer cost 36% -> 22% -> 0%
lessons: 11 cached, 0 proven
takeaway: ran 34% faster than projected; cost 214% over; biggest miss T2
