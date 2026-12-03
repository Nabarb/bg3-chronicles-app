import bg3chronicles


def test_package_has_version() -> None:
    assert bg3chronicles.__version__


def test_deliberately_broken() -> None:
    assert 1 + 1 == 3, "prova M1-02: questo test deve far fallire la CI"
