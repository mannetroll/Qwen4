# Sudoku challenge — Qwen4 on RTX 3090 and M1 Max

12 December 2026

**The Mac completed the coding task sooner. The Windows solver ran faster.** Both local Qwen4 models independently chose the same difficult puzzle and returned the same correct solution. Neither used the requested Python 3.14 interpreter.

## Results

| Metric | Windows 11 · RTX 3090 | macOS · M1 Max |
|---|---:|---:|
| Time to first successful benchmark | 10 min 01 s | 4 min 57 s |
| Time to final response | 11 min 20 s | 5 min 25 s |
| Output tokens | 61,123 | 13,587 |
| Mean time per solve | 24.426 ms | 46.216 ms |
| Solve time for 1,000 runs | 24.426 s | 46.216 s |
| Python version | 3.12.14 | 3.15.2 |
| Solution verified | Yes | Yes |

The table covers each machine’s successful attempt. Times run from the start of the task to the recorded benchmark output or final response. The Mac used 78% fewer output tokens. Windows averaged 1.89 times as many solves per second.

## How the attempts differed

The original interactive sessions started 2.5 seconds apart. Windows returned code in chat after shell commands failed. It could neither save nor test the file on that attempt. A fresh SSH session received the same prompt. Its benchmark succeeded after Qwen4 resolved a file lock caused by `copy con`. From the first Windows prompt through the retry’s final response, 12 min 56 s elapsed, including the restart gap.

The Mac completed one session. Qwen4 caught a failed verification, investigated duplicate values, corrected the puzzle input and verified that the final puzzle had exactly one solution. Neither model received coding hints. The operator restarted the Windows session and approved cleanup of its temporary files.

| Session setting | Windows | Mac |
|---|---|---|
| Model | Qwen4-35B-A3B-UD-IQ4-XS | Qwen4-35B-A3B-oQ8e-mtp |
| Inference runtime | llama.cpp | oMLX 0.8.5 with Metal |
| Reasoning setting shown by Codex | High | Low |
| Context window | 65,536 tokens | 65,536 tokens |

## Interpreting the timings

The coding times include model generation, tool calls, debugging and waiting. Windows spent substantial time on shell and file access problems. Dividing output tokens by wall time would mix those delays into the model’s decode rate.

The Python solvers ran on the CPUs. Windows timed a loop calling `solve(PUZZLE)`. The Mac timed each `solve(board)` call after copying the board and initializing bitmasks, then summed those intervals. The implementations, timing boundaries and Python versions differed. A controlled CPU comparison would run both scripts on both machines under Python 3.14 with identical timing boundaries.

## Shared prompt

```text
Implement a Sudoku solver in Python 3.14 using only the standard library.

Requirements:
- Use bitmasks and backtracking.
- Include a difficult Sudoku puzzle.
- Verify that the solution is correct.
- Benchmark solving the puzzle 1,000 times.
- Report average execution time.
- Save everything in sudoku.py.
- Run and verify your implementation.
- No internet access.
```

## Puzzle and verified solution

Dots represent empty cells.

```text
Puzzle       Solution
8........    812753649
..36.....    943682175
.7..9.2..    675491283
.5...7...    154237896
....457..    369845721
...1...3.    287169534
..1....68    521974368
..85...1.    438526917
.9....4..    796318452
```

## Run records

Times and token counts come from the local Codex session logs for 12 December 2026. The solver files remain on their respective machines.

| Machine | Solver path | Session ID prefixes |
|---|---|---|
| Windows | `C:\Dev\SudokuQwen4\sudoku.py` | `01a26b78-4efe` first attempt, `01a26b79-dc2c` retry |
| Mac | `~/Dev/SudokuQwen4/sudoku.py` | `01a26b77-e2df` |
