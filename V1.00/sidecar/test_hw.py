from hw import _num


def test_num():
    assert _num("8151") == 8151
    assert _num("57.16") == 57.16
    assert _num("x") is None
