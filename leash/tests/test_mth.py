import hashlib

from app.audit.service import mth


def H(data):
    return hashlib.sha256(data).digest()


def node(left, right):
    return H(b"\x01" + left + right)


a, b, c, d, e = (H(x) for x in (b"a", b"b", b"c", b"d", b"e"))


def test_empty_log():
    assert mth([]) == H(b"")


def test_one_leaf_is_its_own_root():
    assert mth([a]) == a


def test_two_leaves():
    assert mth([a, b]) == node(a, b)


def test_three_leaves():
    assert mth([a, b, c]) == node(node(a, b), c)


def test_five_leaves():
    assert mth([a, b, c, d, e]) == node(node(node(a, b), node(c, d)), e)
