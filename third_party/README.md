# third_party

Unchanged copies of code by the same author (MIT license), pinned to a commit:

| File | From | Commit | Used for |
|---|---|---|---|
| `planner.py` | [ctv-planner-it](https://github.com/elenasorrentino10/ctv-planner-it) | `8530c64` | NBD reach, frequency cap, co-viewing, Sainsbury's formula (`evaluate_plan`, invented history) |
| `curves.py` | [response-curve-sensitivity](https://github.com/elenasorrentino10/response-curve-sensitivity) | `ea4f255` | Hill, log and exponential curves and their least-squares fit (`fit_curve`) |
| `optimizer.py` | [response-curve-sensitivity](https://github.com/elenasorrentino10/response-curve-sensitivity) | `ea4f255` | budget split that maximises combined reach (`optimise_split`, `curve_sensitivity`) |

To update: copy the new files, change the commits above, run `python run.py` and the tests.
