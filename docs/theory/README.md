# Theory notes (audit of 5 Dec 2026)

These are LaTeX fragments in the notation of the paper's proof appendix, to be ported into the
paper. Each fragment states its results precisely and proves them in full.

| File | Content | Code and tests |
|---|---|---|
| `fast-check.tex` | The fast check equals the generic check on any closed prefix (theorem F). Its acceptances are therefore sound whenever its closure is closed, and it never rejects conservatively. The section also gives the cost of making the generic check the default, with a recommendation. | `tests/test_least.py::FastGraphStepExact` |
| `single-change-class.tex` | Single-change witnesses, and the least-closure check that decides them exactly. Shows that rule H6 is stronger than necessary and that its weak form H6w is sound. | `stretto/least.py`, `tests/test_least.py::LeastClosure` |
| `complexity.tex` | One release horizon is shared by all steals of eager messages at a receive, and these horizons can be computed by chaining. The section also records the status of the several-changes problem (in NP, hardness open). | none |
| `explorer-reduction.tex` | The explorer's persistent-set reduction is sound under premises P1 to P4. Includes the gaps found and their counterexamples. | `tests/test_explorer_reduction.py` (gaps as expected failures), `tests/fuzz_explorer_reduction.py` |
| `thread-numbers.md` | Every thread macro of the paper, traced to its CSV and to the commit of its rows, and compared with the proof fixes of 6 Nov. | none |

The tests ran on 5 Dec 2026 in `stretto-exp:24.04` on the second machine:

```
cd analysis && python3 -m unittest tests.test_least tests.test_explorer_reduction
```
