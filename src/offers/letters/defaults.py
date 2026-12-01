"""Files of the profile used by default for the letters, kept out of git.

Kept next to the database (data/, ignored by git), not in config.yaml,
which is versioned (T5.11).
"""

import json

from offers.backups import write_text_atomically
from offers.letters import LettersError
from offers.letters.inputs import InputSelection

SELECTION_FILE = "letters_inputs.json"


def selection_path(db_path):
    """Return the file of the default choice, next to the database."""
    return db_path.parent / SELECTION_FILE


def load_selection(path):
    """Return the InputSelection saved in path, or None if there is none."""
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return InputSelection(tuple(data["cvs"]), tuple(data["examples"]))
    except (OSError, ValueError, KeyError, TypeError) as err:
        raise LettersError(
            f"Choix par défaut des lettres illisible : {path} ({err}). "
            "Décoche puis recoche « Utiliser par défaut » sur la page Lettres."
        ) from err


def save_selection(path, selection):
    """Write the InputSelection into path, atomically."""
    text = json.dumps(
        {"cvs": list(selection.cvs), "examples": list(selection.examples)},
        ensure_ascii=False,
        indent=2,
    )
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_text_atomically(path, text + "\n")
    except OSError as err:
        raise LettersError(f"Impossible d'enregistrer le choix par défaut : {err}.") from err


def clear_selection(path):
    """Forget the default choice: every file of the profile is used again."""
    try:
        path.unlink(missing_ok=True)
    except OSError as err:
        raise LettersError(f"Impossible d'effacer le choix par défaut : {err}.") from err
