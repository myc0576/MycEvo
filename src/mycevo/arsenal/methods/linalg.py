"""Small dense real matrices. Orthogonal Jacobi rotations avoid normal equations."""

from math import copysign, fsum, hypot, sqrt


def dot(x, y):
    return fsum(a * b for a, b in zip(x, y, strict=True))


def transpose(a):
    return [list(row) for row in zip(*a, strict=True)]


def mv(a, x):
    return [dot(row, x) for row in a]


def mm(a, b):
    return [mv(transpose(b), row) for row in a]


def eye(n):
    return [[float(i == j) for j in range(n)] for i in range(n)]


def _rotation(a, b, cross):
    tau = (b - a) / (2 * cross)
    t = copysign(1.0, tau) / (abs(tau) + hypot(1, tau))
    c = 1 / hypot(1, t)
    return c, t * c


def _rotate(rows, i, j, c, s):
    for k, (x, y) in enumerate(zip(rows[i], rows[j])):
        rows[i][k], rows[j][k] = c * x - s * y, s * x + c * y


def svd(a):
    """Return (singular value, A v, v) in decreasing order, including null vectors."""
    cols = transpose(a)
    vectors = eye(len(cols))
    scale = max(hypot(*col) for col in cols)
    for _ in range(80):
        changed = False
        for i, x in enumerate(cols):
            for j in range(i + 1, len(cols)):
                y = cols[j]
                u, v = hypot(*x), hypot(*y)
                cross = dot(x, y)
                if min(u, v) <= scale * 1e-15 or abs(cross) <= 1e-15 * u * v:
                    continue
                c, s = _rotation(dot(x, x), dot(y, y), cross)
                _rotate(cols, i, j, c, s)
                _rotate(vectors, i, j, c, s)
                changed = True
        if not changed:
            break
    else:
        raise ValueError("invalid_input")
    return sorted(((hypot(*x), x, v) for x, v in zip(cols, vectors)),
                  key=lambda mode: -mode[0])


def fit(modes, b, penalty=0):
    cutoff = modes[0][0] * 1e-12
    return [fsum(dot(av, b) * v[i] / (sigma * sigma + penalty)
                 for sigma, av, v in modes if sigma > cutoff or penalty)
            for i in range(len(modes))]


def symmetric_eigen(a):
    """Two-sided rotations for a real symmetric matrix, ascending spectrum."""
    a = [row.copy() for row in a]
    n = len(a)
    vectors = eye(n)
    if n == 1:
        return [(a[0][0], vectors[0])]
    scale = max(abs(x) for row in a for x in row)
    pairs = [(i, j) for i in range(n) for j in range(i + 1, n)]
    for _ in range(80 * n * n):
        i, j = max(pairs, key=lambda p: abs(a[p[0]][p[1]]))
        if abs(a[i][j]) <= scale * 1e-15:
            break
        c, s = _rotation(a[i][i], a[j][j], a[i][j])
        _rotate(a, i, j, c, s)
        a = transpose(a)
        _rotate(a, i, j, c, s)
        _rotate(vectors, i, j, c, s)
        a[i][j] = a[j][i] = 0.0
    else:
        raise ValueError("invalid_input")
    return sorted((a[i][i], vectors[i]) for i in range(n))


def cholesky(a):
    if not a or any(len(row) != len(a) for row in a) or a != transpose(a):
        raise ValueError("invalid_input")
    # Compare the pivot before sqrt, independently of the physics tolerance.
    floor = max(1e-12 * max(row[i] for i, row in enumerate(a)), 1e-15)
    lower = [[0.0] * len(a) for _ in a]
    for i, row in enumerate(a):
        for j in range(i + 1):
            d = row[j] - dot(lower[i][:j], lower[j][:j])
            if i == j and not d > floor:
                raise ValueError("invalid_input")
            lower[i][j] = sqrt(d) if i == j else d / lower[j][j]
    return lower


def lower_solve(lower, b):
    x = []
    for i, row in enumerate(lower):
        x.append((b[i] - dot(row[:i], x)) / row[i])
    return x


def generalized(k, m):
    lower = cholesky(m)
    inverse_t = [lower_solve(lower, e) for e in eye(len(k))]
    reduced = mm(mm(transpose(inverse_t), k), inverse_t)
    return [(value, mv(inverse_t, v)) for value, v in symmetric_eigen(reduced)]
