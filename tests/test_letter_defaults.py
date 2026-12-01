"""Tests of the default choice of the profile files (offers.letters.defaults)."""

from pathlib import Path

import pytest

from offers.letters import LettersError
from offers.letters.defaults import (
    clear_selection,
    load_selection,
    save_selection,
    selection_path,
)
from offers.letters.inputs import InputSelection


def test_next_to_the_database():
    assert selection_path(Path("data/offers.db")) == Path("data/letters_inputs.json")


def test_round_trip(tmp_path):
    path = tmp_path / "data" / "letters_inputs.json"
    selection = InputSelection(cvs=("cv é.pdf",), examples=("a.docx", "b.md"))

    save_selection(path, selection)

    assert load_selection(path) == selection
    assert "cv é.pdf" in path.read_text(encoding="utf-8")
    assert [p.name for p in path.parent.iterdir()] == ["letters_inputs.json"]


def test_absent_and_cleared(tmp_path):
    path = tmp_path / "letters_inputs.json"
    assert load_selection(path) is None
    clear_selection(path)

    save_selection(path, InputSelection(cvs=("cv.pdf",)))
    clear_selection(path)

    assert not path.exists()
    assert load_selection(path) is None


@pytest.mark.parametrize("text", ["pas du json", '{"cvs": []}', '{"cvs": 1, "examples": []}'])
def test_unreadable(tmp_path, text):
    path = tmp_path / "letters_inputs.json"
    path.write_text(text, encoding="utf-8")

    with pytest.raises(LettersError, match="Choix par défaut des lettres illisible"):
        load_selection(path)


def test_cannot_save(tmp_path):
    (tmp_path / "data").write_text("pas un dossier")
    with pytest.raises(LettersError, match="Impossible d'enregistrer le choix par défaut"):
        save_selection(tmp_path / "data" / "letters_inputs.json", InputSelection())
