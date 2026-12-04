"""Campaign-specific constants carried over unchanged from the legacy ``bg3save.py``.

They describe the first campaign that used the tool (three players, their characters and the
companions) and are kept only so that the port produces the same ``state.json``. The players
and characters of a campaign live in ``campaign.toml`` (M1-15, ``bg3chronicles.campaign``): the
exports and the diary read them from there, not from these constants.
"""

from __future__ import annotations

# main class of a party member -> player nickname
PLAYERS = {"Barbarian": "nabarb", "Sorcerer": "Calcalaida", "Bard": "Condorello"}

# main class -> character name used in the party list
PARTY_NAMES = {"Barbarian": "Nab", "Sorcerer": "Annie", "Bard": "Condorello", "Fighter": "Lae'zel"}

# player shown for an origin companion in the active party
ORIGIN_COMPANION_PLAYER = "Calcalaida (compagno)"

# character GUID prefix -> (name, player); ``CustomIconImg`` in dialog lines carries it
CHARS = {
    "7c237c1b": ("Nab", "nabarb"),
    "1ac052fd": ("Annie", "Calcalaida"),
    "932480d0": ("Condorello", "Condorello"),
    "d61d12ad": ("Varanna Sunblossom (mercenaria)", "nabarb"),
    "58a69333": ("Lae'zel", "compagna"),
    "3ed74f06": ("Shadowheart", "compagna"),
    "2c76687d": ("Karlach", "compagna"),
    "ad9af97d": ("Gale", "compagno"),
    "c7c13742": ("Astarion", "compagno"),
    "c774d764": ("Wyll", "compagno"),
}
