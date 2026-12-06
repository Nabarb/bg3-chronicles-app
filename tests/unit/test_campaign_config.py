"""Campaign configuration: ``campaign.toml`` round trip, validation, candidates (M1-15)."""

from __future__ import annotations

from pathlib import Path

import pytest

from bg3chronicles.campaign import (
    FILENAME,
    CampaignConfig,
    CampaignConfigError,
    Character,
    Player,
    candidates,
    load,
    save,
    validate,
)

T_NAB, T_LAE, T_VAR = "tpl-nab", "tpl-laezel", "tpl-varanna"


def sample() -> CampaignConfig:
    return CampaignConfig(
        name=' Campagna "Onore" ',
        players=[Player("nabarb", "nabarb#1"), Player("Calcalaida")],
        characters=[
            Character(T_NAB, "Nab", "player", "nabarb"),
            Character(T_VAR, "Varanna Sunblossom", "hireling", None),
        ],
        export_dir=r"C:\Users\me\Obsidian\BG3",
    )


def test_missing_file_is_none(tmp_path: Path) -> None:
    assert load(tmp_path) is None


def test_round_trip(tmp_path: Path) -> None:
    written = save(sample(), tmp_path)
    assert written.name == 'Campagna "Onore"'
    assert load(tmp_path) == written
    text = (tmp_path / FILENAME).read_text(encoding="utf-8")
    assert "schema_version = 1" in text and "[[characters]]" in text
    assert not list(tmp_path.glob("*.tmp"))


def test_minimal_round_trip(tmp_path: Path) -> None:
    save(CampaignConfig(), tmp_path)
    assert load(tmp_path) == CampaignConfig()


@pytest.mark.parametrize(
    ("content", "code"),
    [
        ("not toml = = =", "campaign_config_unreadable"),
        ("schema_version = 99", "campaign_config_unreadable"),
    ],
)
def test_unreadable(tmp_path: Path, content: str, code: str) -> None:
    (tmp_path / FILENAME).write_text(content, encoding="utf-8")
    with pytest.raises(CampaignConfigError) as err:
        load(tmp_path)
    assert err.value.code == code


def test_lenient_reading(tmp_path: Path) -> None:
    """Hand edits with odd values are tolerated: unknown kinds become player, junk is skipped."""
    (tmp_path / FILENAME).write_text(
        'schema_version = 1\nname = 3\nplayers = "x"\n'
        '[[characters]]\ntemplate = "t"\nname = "A"\nkind = "boss"\n',
        encoding="utf-8",
    )
    cfg = load(tmp_path)
    assert cfg == CampaignConfig(characters=[Character("t", "A", "player", None)])


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (lambda c: c.players.append(Player("  ")), "player_without_nickname"),
        (lambda c: c.players.append(Player("NABARB")), "duplicate_player"),
        (lambda c: c.characters.append(Character(T_NAB, "Copia")), "duplicate_character"),
        (lambda c: c.characters.append(Character("", "Vuoto")), "duplicate_character"),
        (lambda c: c.characters.append(Character("x", "X", "boss")), "unknown_character_kind"),
        (lambda c: c.characters.append(Character("x", "X", "player", "nessuno")), "unknown_player"),
        (lambda c: setattr(c, "export_dir", "relativa/cartella"), "path_not_absolute"),
    ],
)
def test_validation(change: object, code: str) -> None:
    cfg = sample()
    change(cfg)  # type: ignore[operator]
    with pytest.raises(CampaignConfigError) as err:
        validate(cfg)
    assert err.value.code == code


def test_posix_export_dir_is_accepted() -> None:
    cfg = sample()
    cfg.export_dir = "/home/me/vault"
    assert validate(cfg).export_dir == "/home/me/vault"


def test_candidates_merge_config_and_roster() -> None:
    roster = [
        {"template": T_NAB, "name": "Nab", "kind": "player", "level": 6, "classes": []},
        {"template": T_LAE, "name": "Lae'zel", "kind": "companion", "level": 6, "classes": None},
        {"template": "tpl-anon", "name": None, "internal": "S_X", "kind": "odd", "level": None},
        {"template": None, "name": "senza modello"},
    ]
    out = candidates(sample(), roster)
    keys = ("name", "kind", "player", "configured", "in_snapshot")
    assert [tuple(c[k] for k in keys) for c in out] == [
        ("Nab", "player", "nabarb", True, True),
        ("Varanna Sunblossom", "hireling", None, True, False),
        ("Lae'zel", "companion", None, False, True),
        ("S_X", "player", None, False, True),
    ]
    assert out[0]["level"] == 6 and out[1]["level"] is None


def test_candidates_without_config_or_roster() -> None:
    assert candidates(None, None) == []


def test_journal_language(tmp_path: Path) -> None:
    save(CampaignConfig(name="x", journal_language="en"), tmp_path)
    assert 'journal_language = "en"' in (tmp_path / "campaign.toml").read_text("utf-8")
    assert load(tmp_path).journal_language == "en"  # type: ignore[union-attr]
    save(CampaignConfig(name="x", journal_language="fr"), tmp_path)  # unknown: dropped
    got = load(tmp_path)
    assert got is not None and got.journal_language is None
