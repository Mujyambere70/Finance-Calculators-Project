"""
mathtools.py - math tools that show every step (version 1.6).

    solve_system(text)   a system of linear equations, solved by Gauss-Jordan elimination
    inverse(text)        the inverse of a square matrix ([A | I] -> [I | A^-1]) and its determinant
    determinant(text)    the determinant, found while making the matrix triangular
    quadratic(a, b, c)   a x^2 + b x + c = 0 with the discriminant; real or complex roots

All the work is done with exact fractions (Python's Fraction), so 1/3 stays 1/3 and nothing is lost to
rounding. A step is one row operation, written the way a teacher writes it on the board: "R2 -> R2 - 3 R1".
"""

import math
import re
from fractions import Fraction

MAX_SIZE = 6


class MathError(ValueError):
    pass


# ------------------------------------------------------------------ reading and writing numbers

def to_fraction(text):
    text = text.strip().replace(",", ".").replace("−", "-")
    if not text:
        raise MathError("A number is missing.")
    try:
        if "/" in text:
            top, bottom = text.split("/", 1)
            value = Fraction(Fraction(top.strip()), Fraction(bottom.strip()))
        else:
            value = Fraction(text)
    except (ValueError, ZeroDivisionError):
        raise MathError(f"'{text}' is not a number.")
    if abs(value.numerator) > 10 ** 12 or value.denominator > 10 ** 12:
        raise MathError("The numbers are too big.")
    return value


def fmt(x):
    """1/3 stays '1/3', 4/2 becomes '2'."""
    return str(x.numerator) if x.denominator == 1 else f"{x.numerator}/{x.denominator}"


def parse_matrix(text, square=False, augmented=False):
    """Rows on separate lines; numbers separated by spaces, ';' or tabs. An augmented matrix may use '|'
    before the last column ('1 2 | 5')."""
    rows = []
    for line in (text or "").strip().splitlines():
        line = line.strip()
        if not line:
            continue
        cells = [c for c in re.split(r"[\s;|\t]+", line) if c]
        rows.append([to_fraction(c) for c in cells])
    if not rows:
        raise MathError("Write the numbers of the matrix, one row per line.")
    width = len(rows[0])
    if any(len(r) != width for r in rows):
        raise MathError("Every row must have the same number of numbers.")
    if len(rows) > MAX_SIZE or width > MAX_SIZE + (1 if augmented else 0):
        raise MathError(f"At most {MAX_SIZE} rows and columns.")
    if square and len(rows) != width:
        raise MathError("The matrix must be square (as many rows as columns).")
    if augmented and width < 2:
        raise MathError("Each row needs the numbers in front of the unknowns and the number after '='.")
    return rows


def snapshot(m):
    return [[fmt(x) for x in row] for row in m]


def _coef(k):
    """How a multiplier looks in a step: 3, -1/2 ..."""
    return fmt(k)


# ------------------------------------------------------------------ elimination

def gauss_jordan(m, cols):
    """Reduced row echelon form of m, working on the first `cols` columns. Returns (rref, steps, pivot columns)."""
    m = [row[:] for row in m]
    steps, pivots, r = [], [], 0
    for c in range(cols):
        if r == len(m):
            break
        pivot = next((i for i in range(r, len(m)) if m[i][c] != 0), None)
        if pivot is None:
            continue
        if pivot != r:
            m[r], m[pivot] = m[pivot], m[r]
            steps.append({"op": f"R{r + 1} ↔ R{pivot + 1}", "why": f"Bring a row that does not start with 0 in column {c + 1} up.",
                          "matrix": snapshot(m)})
        p = m[r][c]
        if p != 1:
            m[r] = [x / p for x in m[r]]
            steps.append({"op": f"R{r + 1} → R{r + 1} ÷ {_coef(p)}", "why": "Make the pivot equal to 1.", "matrix": snapshot(m)})
        for i in range(len(m)):
            if i != r and m[i][c] != 0:
                k = m[i][c]
                m[i] = [a - k * b for a, b in zip(m[i], m[r])]
                sign = "−" if k > 0 else "+"
                steps.append({"op": f"R{i + 1} → R{i + 1} {sign} {_coef(abs(k))}·R{r + 1}",
                              "why": f"Make column {c + 1} zero in row {i + 1}.", "matrix": snapshot(m)})
        pivots.append(c)
        r += 1
    return m, steps, pivots


def solve_system(text):
    """Each line: the coefficients of the unknowns and then the right-hand side, e.g. '2 1 -1 | 8'."""
    m = parse_matrix(text, augmented=True)
    n = len(m[0]) - 1
    names = ["x", "y", "z", "u", "v", "w"][:n] if n <= 6 else [f"x{i + 1}" for i in range(n)]
    rref, steps, pivots = gauss_jordan(m, n)
    inconsistent = any(all(x == 0 for x in row[:n]) and row[n] != 0 for row in rref)
    out = {"start": snapshot(m), "steps": steps, "result": snapshot(rref), "unknowns": names}
    if inconsistent:
        out.update(kind="none", text="The system has no solution: one row says 0 = a number that is not 0.")
        return out
    if len(pivots) < n:
        free = [names[c] for c in range(n) if c not in pivots]
        lines = []
        for i, c in enumerate(pivots):
            terms = [fmt(rref[i][n])]
            for f in range(n):
                if f not in pivots and rref[i][f] != 0:
                    k = -rref[i][f]
                    terms.append(("+ " if k > 0 else "− ") + (fmt(abs(k)) + "·" if abs(k) != 1 else "") + names[f])
            lines.append(f"{names[c]} = " + " ".join(terms))
        out.update(kind="many", free=free, solution=lines,
                   text="The system has infinitely many solutions. Free unknowns: " + ", ".join(free) + ".")
        return out
    values = {names[c]: rref[i][n] for i, c in enumerate(pivots)}
    out.update(kind="one", solution=[f"{k} = {fmt(v)}" + (f" ≈ {float(v):.6g}" if v.denominator != 1 else "")
                                     for k, v in values.items()],
               check=_check(m, [values[k] for k in names]), text="The system has exactly one solution.")
    return out


def _check(m, xs):
    """Put the answer back into every equation (the teacher's favourite step)."""
    lines = []
    for row in m:
        left = sum(a * x for a, x in zip(row[:-1], xs))
        lines.append({"left": fmt(left), "right": fmt(row[-1]), "ok": left == row[-1]})
    return lines


def determinant(text=None, m=None):
    m = [row[:] for row in (m or parse_matrix(text, square=True))]
    n, det, steps = len(m), Fraction(1), []
    for c in range(n):
        pivot = next((i for i in range(c, n) if m[i][c] != 0), None)
        if pivot is None:
            steps.append({"op": f"Column {c + 1} has only zeros under the diagonal", "why": "So the determinant is 0.",
                          "matrix": snapshot(m)})
            return {"det": "0", "steps": steps, "start": snapshot(m)}
        if pivot != c:
            m[c], m[pivot] = m[pivot], m[c]
            det = -det
            steps.append({"op": f"R{c + 1} ↔ R{pivot + 1}", "why": "A swap changes the sign of the determinant.", "matrix": snapshot(m)})
        for i in range(c + 1, n):
            if m[i][c] != 0:
                k = m[i][c] / m[c][c]
                m[i] = [a - k * b for a, b in zip(m[i], m[c])]
                steps.append({"op": f"R{i + 1} → R{i + 1} {'−' if k > 0 else '+'} {_coef(abs(k))}·R{c + 1}",
                              "why": "This does not change the determinant.", "matrix": snapshot(m)})
        det *= m[c][c]
    diag = " × ".join(f"({fmt(m[i][i])})" for i in range(n))
    steps.append({"op": "Multiply the diagonal", "why": diag + (" × (−1 for the swaps)" if det != 0 and _sign_flipped(steps) else ""),
                  "matrix": snapshot(m)})
    return {"det": fmt(det), "steps": steps}


def _sign_flipped(steps):
    return sum(1 for s in steps if "↔" in s["op"]) % 2 == 1


def inverse(text):
    a = parse_matrix(text, square=True)
    n = len(a)
    det = determinant(m=a)["det"]
    if det == "0":
        return {"det": "0", "invertible": False, "steps": [],
                "text": "The determinant is 0, so this matrix has no inverse."}
    aug = [row + [Fraction(int(i == j)) for j in range(n)] for i, row in enumerate(a)]
    rref, steps, _ = gauss_jordan(aug, n)
    inv = [row[n:] for row in rref]
    product = [[sum(a[i][k] * inv[k][j] for k in range(n)) for j in range(n)] for i in range(n)]
    return {"det": det, "invertible": True, "start": snapshot(aug), "steps": steps, "inverse": snapshot(inv),
            "decimal": [[f"{float(x):.6g}" for x in row] for row in inv],
            "check": all(product[i][j] == (1 if i == j else 0) for i in range(n) for j in range(n)),
            "text": "A · A⁻¹ = I, so the answer is right."}


# ------------------------------------------------------------------ quadratic equation

def quadratic(a, b, c):
    a, b, c = (to_fraction(str(v)) for v in (a, b, c))
    steps = []
    if a == 0:
        if b == 0:
            return {"kind": "none" if c != 0 else "all", "steps": [],
                    "text": "There is no x in the equation." + (" It is never true." if c != 0 else " It is always true.")}
        x = -c / b
        return {"kind": "linear", "roots": [fmt(x)], "steps": [f"a = 0, so this is the line {fmt(b)}x + {fmt(c)} = 0",
                                                              f"x = −c ÷ b = {fmt(x)}"], "text": "One root (a straight line)."}
    d = b * b - 4 * a * c
    steps.append(f"D = b² − 4ac = ({fmt(b)})² − 4·({fmt(a)})·({fmt(c)}) = {fmt(d)}")
    vertex = (-b / (2 * a), c - b * b / (4 * a))
    if d > 0:
        root = _exact_sqrt(d)
        if root is not None:
            x1, x2 = (-b - root) / (2 * a), (-b + root) / (2 * a)
            roots = sorted([x1, x2])
            steps.append(f"√D = {fmt(root)}; x = (−b ± √D) ÷ 2a")
            out = [fmt(r) for r in roots]
        else:
            s = math.sqrt(d)
            roots = sorted([(-float(b) - s) / (2 * float(a)), (-float(b) + s) / (2 * float(a))])
            steps.append(f"√D = √{fmt(d)} ≈ {s:.6g}; x = (−b ± √D) ÷ 2a")
            out = [f"{r:.6g}" for r in roots]
        text = "D > 0: two different real roots."
    elif d == 0:
        out = [fmt(-b / (2 * a))]
        steps.append("D = 0, so x = −b ÷ 2a")
        text = "D = 0: one real root (the parabola touches the x axis)."
    else:
        re_, im = -float(b) / (2 * float(a)) + 0.0, math.sqrt(-d) / (2 * abs(float(a)))
        out = [f"{re_:.6g} − {im:.6g}i", f"{re_:.6g} + {im:.6g}i"]
        steps.append(f"D < 0, √D = i·√{fmt(-d)}; x = (−b ± √D) ÷ 2a")
        text = "D < 0: no real roots, two complex roots."
    return {"kind": "quadratic", "d": fmt(d), "roots": out, "steps": steps, "text": text,
            "vertex": [fmt(vertex[0]), fmt(vertex[1])], "a": float(a), "b": float(b), "c": float(c)}


def _exact_sqrt(q):
    """sqrt of a fraction when it is a fraction itself (9/4 -> 3/2), else None."""
    n, d = math.isqrt(q.numerator), math.isqrt(q.denominator)
    return Fraction(n, d) if n * n == q.numerator and d * d == q.denominator else None
