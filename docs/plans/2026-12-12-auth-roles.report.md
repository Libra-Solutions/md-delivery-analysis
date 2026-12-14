# superlite build report

projection: fixed forecast saved at lint 2026-12-12T16:13:00 (plan edited since)

                         Projected    Actual  Delta
wall-clock (min)              12.9       7.5  -5.4 (-42%)
agent cost (USD, +rework)      0.74      1.11  +0.37 (+50%)
task-minutes                  44.4       8.3  -36.1 (-81%)
agents                           7        12  +5 (+71%)
feature flow (auth-roles): two builds
  prototype   time 12.9 -> 64.3 min, cost $0.60 -> $1.91 (172% of the integration, cap 25%)
  integration time 12.9 -> 7.5 min, cost $0.74 -> $1.11
cost split: agents $0.86, rework $0.24, coordinator $12.09, total $13.20
concurrency: peak 4 at once (projected 5); critical path actual T1 T2; projected T1 > T2 (12.9 min)
model mix: haiku 1 tasks $0.01, sonnet 5 tasks $1.10, coordinator opus $12.09
quality: tests 202 passed, 0 failed; first-time pass n/a; rework dispatches 3; open incidents 71

task  model      pred  actual  delta             cost
T3    sonnet      6.2     0.4  -5.8 (-93%)     $0.070
T7    sonnet      6.4     0.9  -5.5 (-85%)     $0.103
T2    sonnet      6.5     1.1  -5.4 (-82%)     $0.191
T4    sonnet      6.3     1.7  -4.6 (-73%)     $0.199
T1    sonnet      6.4     2.8  -3.6 (-56%)     $0.536
(+1 smaller misses; `superlite-cli report --json` lists all)

agent cost table:
| agent | model | wall_min | tokens | usd |
| --- | --- | --- | --- | --- |
| a24e047fbf8925c4a | sonnet | 1.0371 | 230394 | 0.1478 |
| a37a9a2128d0e0cf3 | sonnet | 29951781.7497 | 0 | 0.0 |
| a673475eeeff985c3 | sonnet | 2.372 | 261786 | 0.1616 |
| a770721c938cff507 | sonnet | 0.5479 | 102782 | 0.0592 |
| aa139b69bd1ed2e92 | sonnet | 29951834.5912 | 0 | 0.0 |
| aa7d00b3b1de1d2b2 | sonnet | 0.793 | 161411 | 0.1078 |
| ab5195c19b55cd988 | sonnet | 0.966 | 164604 | 0.1027 |
| abb2541982b849dba | opus | 0.3599 | 46840 | 0.2089 |
| abf762c15608aec17 | sonnet | 0.3892 | 152746 | 0.0798 |
| ad11613f27f30d92a | sonnet | 3.0571 | 740346 | 0.3362 |
| aee383efdd3c9747e | sonnet | 0.7275 | 175811 | 0.1048 |
| afe35cb93293f35f0 | haiku | 1.3116 | 233455 | 0.0088 |
| totals |  | 59903627.9022 | 2270175 | 1.3176 |
cost source: est

trend (last 2 runs): first-time pass n/a -> n/a; findings 0 -> 0; rework+fixer cost 36% -> 22%
lessons: 6 cached, 0 proven
takeaway: ran 42% faster than projected; cost 50% over; biggest miss T3
