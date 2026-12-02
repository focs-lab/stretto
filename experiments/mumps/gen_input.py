"""An input for MUMPS's example drivers ?simpletest (the format of examples/input_simpletest_real:
N, NZ, the NZ entries "i j a", then the N right-hand-side values): the 5-point Laplacian of a
G x G grid with a small unsymmetric convection term, and b = A x for x = (1, ..., 1), so that the
driver's printed solution is all ones. With --complex, the values are written "(re,0.0)", the
format of input_simpletest_cmplx, for csimpletest and zsimpletest.
   python3 -I gen_input.py G [--complex] > input_G"""
import sys

g = int(sys.argv[1])
cx = "--complex" in sys.argv[2:]
fmt = (lambda v: f"({v:.17g},0.0)") if cx else (lambda v: f"{v:.17g}")
n = g * g
ent = []
for i in range(g):
    for j in range(g):
        k = i * g + j
        ent.append((k, k, 4.0))
        for di, dj, v in ((-1, 0, -1.0), (1, 0, -1.0), (0, -1, -1.2), (0, 1, -0.8)):
            ii, jj = i + di, j + dj
            if 0 <= ii < g and 0 <= jj < g:
                ent.append((k, ii * g + jj, v))
b = [0.0] * n
for r, c, v in ent:
    b[r] += v
print(n)
print(len(ent))
for r, c, v in ent:
    print(r + 1, c + 1, fmt(v))
for x in b:
    print(fmt(x))
