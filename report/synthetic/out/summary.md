# Synthetic column: interpretation scored against known truth

True b = 0.35. Unmodelled high-frequency term as a multiple of the main relaxation at the reference stage.

| HF term | two-term fits | pooled b | b flagged | scenario | expected | verdict | stages tp/fp/fn/tn | robust |
|---|---|---|---|---|---|---|---|---|
| 0 | 0% | 0.36 | no | A_fluid_only | fluid_explains | fluid_explains ✓ | 0/0/0/5 | False |
| 0 | 0% | 0.36 | no | B_surface_only | surface_change_indicated | surface_change_indicated ✓ | 4/0/0/2 | True |
| 0 | 0% | 0.36 | no | C_both | surface_change_indicated | surface_change_indicated ✓ | 3/0/0/2 | True |
| 0 | 0% | 0.36 | no | D_null_noisy | fluid_explains | fluid_explains ✓ | 0/0/0/6 | True |
| 0.25 | 12% | 0.65 | yes | A_fluid_only | fluid_explains | surface_change_indicated ✗ | 0/3/0/2 | True |
| 0.25 | 12% | 0.65 | yes | B_surface_only | surface_change_indicated | surface_change_indicated ✓ | 2/0/2/2 | True |
| 0.25 | 12% | 0.65 | yes | C_both | surface_change_indicated | fluid_explains ✗ | 0/0/3/2 | False |
| 0.25 | 12% | 0.65 | yes | D_null_noisy | fluid_explains | fluid_explains ✓ | 0/0/0/6 | True |
| 0.5 | 11% | 0.82 | yes | A_fluid_only | fluid_explains | fluid_explains ✓ | 0/0/0/5 | False |
| 0.5 | 11% | 0.82 | yes | B_surface_only | surface_change_indicated | surface_change_indicated ✓ | 1/0/3/2 | True |
| 0.5 | 11% | 0.82 | yes | C_both | surface_change_indicated | fluid_explains ✗ | 0/0/3/2 | False |
| 0.5 | 11% | 0.82 | yes | D_null_noisy | fluid_explains | fluid_explains ✓ | 0/0/0/6 | True |
| 1 | 12% | 0.92 | yes | A_fluid_only | fluid_explains | fluid_explains ✓ | 0/0/0/5 | False |
| 1 | 12% | 0.92 | yes | B_surface_only | surface_change_indicated | surface_change_indicated ✓ | 4/1/0/1 | True |
| 1 | 12% | 0.92 | yes | C_both | surface_change_indicated | fluid_explains ✗ | 0/0/3/2 | False |
| 1 | 12% | 0.92 | yes | D_null_noisy | fluid_explains | fluid_explains ✓ | 0/0/0/6 | True |
