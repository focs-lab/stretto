#!/usr/bin/env python3
"""The connected components of the symmetrised pattern of Harwell-Boeing matrices (SuperLU_DIST's
shipped EXAMPLE matrices). A matrix with one component is irreducible, its elimination tree a
single tree, so the 3D solve's L- and U-solve loops do not run over independent subtrees at once
(the condition of the 3D-solve bug, experiments/superlu3d/run.sh). Reads the pattern only.

  components.py MATRIX.rua ...
"""
import re
import sys


def ints(lines, fmt):
    w = int(re.search(r"[Ii](\d+)", fmt).group(1))
    out = []
    for ln in lines:
        ln = ln.rstrip("\n")
        for i in range(0, len(ln), w):
            s = ln[i:i + w].strip()
            if s:
                out.append(int(s))
    return out


def main(paths):
    for path in paths:
        L = open(path).read().split("\n")
        ptrc, indc = (int(x) for x in L[1].split()[1:3])
        ncol, nnz = (int(x) for x in L[2].split()[2:4])
        fmts = L[3].split()
        start = 5 if L[1].split()[4:] and int(L[1].split()[4]) > 0 else 4
        ptr = ints(L[start:start + ptrc], fmts[0])
        ind = ints(L[start + ptrc:start + ptrc + indc], fmts[1])
        adj = [set() for _ in range(ncol)]
        for j in range(ncol):
            for k in range(ptr[j] - 1, ptr[j + 1] - 1):
                i = ind[k] - 1
                if i != j:
                    adj[i].add(j)
                    adj[j].add(i)
        seen, comp = [-1] * ncol, 0
        for s in range(ncol):
            if seen[s] >= 0:
                continue
            stack, seen[s] = [s], comp
            while stack:
                u = stack.pop()
                for v in adj[u]:
                    if seen[v] < 0:
                        seen[v] = comp
                        stack.append(v)
            comp += 1
        print("%s: %d columns, %d entries, %d component(s)" % (path.split("/")[-1], ncol, nnz, comp))


if __name__ == "__main__":
    main(sys.argv[1:])
