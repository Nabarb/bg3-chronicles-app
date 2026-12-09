"""A prompt package (M2-08): the prompt as files, to paste into any chat, and the reply read back.

Layout of a package folder::

    LEGGIMI.md / README.md     # what to do, in the interface language
    istruzioni.md              # the instructions (system prompt) and the request
    <attachment name>          # each attachment as its own file
    risposta.md                # where the user pastes the reply (empty at first)

The file names are fixed whatever the language, so :func:`read_reply` finds them.
"""

from __future__ import annotations

import re
from pathlib import Path

from bg3chronicles.i18n import Locale, t
from bg3chronicles.write.llm import Prompt

INSTRUCTIONS = "istruzioni.md"
REPLY = "risposta.md"
README = {"it": "LEGGIMI.md", "en": "README.md"}
_SAFE = re.compile(r"[^\w.\-]+")


def _name(name: str) -> str:
    """An attachment name usable as a file name, never a path."""
    clean = _SAFE.sub("_", Path(name).name).strip("._") or "allegato.txt"
    return clean if clean not in (INSTRUCTIONS, REPLY, *README.values()) else f"_{clean}"


def write(prompt: Prompt, folder: Path, lang: Locale = "it") -> list[str]:
    """Write the package into ``folder`` (created); returns the files written."""
    folder.mkdir(parents=True, exist_ok=True)
    names: list[str] = []
    for a in prompt.attachments:
        name = _name(a.name)
        while name in names:  # two attachments with one name: keep both
            name = f"_{name}"
        names.append(name)
    files = {
        README[lang]: t(
            "llm_package_readme" if names else "llm_package_readme_single",
            lang,
            instructions=INSTRUCTIONS,
            reply=REPLY,
            attachments=", ".join(names),
        )
        + "\n",
        INSTRUCTIONS: f"{prompt.system.rstrip()}\n\n---\n\n{prompt.user.rstrip()}\n",
        **{n: a.text for n, a in zip(names, prompt.attachments, strict=True)},
    }
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")
    reply = folder / REPLY
    if not reply.exists():
        reply.write_text("", encoding="utf-8")
    return [*files, REPLY]


def read_reply(folder: Path) -> str | None:
    """The reply pasted into the package, or None while it is empty."""
    try:
        text = (folder / REPLY).read_text(encoding="utf-8-sig").strip()
    except OSError:
        return None
    return text or None
