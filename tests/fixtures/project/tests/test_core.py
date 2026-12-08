import pytest

from pkg.core import Store, add, clamp


def test_add():
    assert add(1, 2) == 3


def test_clamp():
    assert clamp(5, 0, 3) == 3
    assert clamp(-1, 0, 3) == 0


def test_store_path():
    store = Store("/tmp")
    assert store.path("x") == "/tmp/x"


def test_add_rejects_none():
    with pytest.raises(TypeError):
        add(None, 1)
