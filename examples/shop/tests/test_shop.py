from shop import discount, shipping


def test_shipping():
    assert shipping(80) == 0.0
    assert shipping(20) == 4.9


def test_discount():
    assert discount(100, regular=True) == 90
    assert discount(100, regular=False) == 100
