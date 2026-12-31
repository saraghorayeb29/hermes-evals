# ctsubmit v2 Multi-Model Hierarchical Report

## Model: `claude-sonnet-4-6`

| Arm | Trajs | Pass rate [95% H-CI] | Minus floor [95% H-CI] | Rule used (unassessed=0) | Reviews/30 | Final skill bytes |
|---|---:|---|---|---|---:|---:|
| `floor` | - | 23% [13%, 35%] | - | 0% (0%) | - | - |
| `ceiling` | - | 100% [100%, 100%] | - | 100% (100%) | - | - |
| Arm `A` | 3 | 23% [13%, 35%] | +0% [+0%, +0%] | 35% (35%) | 30.0 | 13,201 |
| Arm `B` | 3 | 41% [23%, 58%] | +18% [+0%, +35%] | 65% (59%) | 30.0 | 15,083 |
| Arm `C` | 3 | 41% [23%, 58%] | +18% [+0%, +35%] | 21% (21%) | 30.0 | 3,279 |

`floor` is no notes and `ceiling` is the correct notes. Arm A is notes without feedback, B is notes with feedback, and C is B with the notes limited to 3.5 kB.
