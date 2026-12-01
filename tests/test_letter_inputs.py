"""Tests of the reading of the profile folder (offers.letters.inputs)."""

import pytest

from offers.config import LettersConfig
from offers.letters import LettersError
from offers.letters.inputs import (
    InputSelection,
    add_file,
    load_inputs,
    profile_files,
    read_text,
)
from tests.letter_files import make_profile, write_docx, write_pdf


def inputs_of(profile):
    return load_inputs(LettersConfig(profile_dir=profile))


def test_complete_profile(tmp_path):
    profile = make_profile(tmp_path)
    (profile / "cv" / "notes.txt").write_text("Anglais courant", encoding="utf-8")

    inputs = inputs_of(profile)

    assert [(cv.name, cv.text.strip()) for cv in inputs.cvs] == [
        ("cv.pdf", "Camille Martin - Data Scientist - Python"),
        ("notes.txt", "Anglais courant"),
    ]
    assert [(e.name, e.text) for e in inputs.examples] == [
        ("lettre_acme.docx", "Madame, Monsieur,\nAncien style.")
    ]
    assert inputs.instructions == "Ton direct, une page."
    assert inputs.ignored == []


def test_optional_parts_may_be_missing(tmp_path):
    profile = make_profile(tmp_path)
    (profile / "consignes.md").unlink()
    (profile / "exemples" / "lettre_acme.docx").unlink()

    inputs = inputs_of(profile)

    assert inputs.examples == [] and inputs.instructions == ""


def test_other_formats_are_ignored_and_listed(tmp_path):
    profile = make_profile(tmp_path)
    (profile / "cv" / "photo.png").write_bytes(b"png")
    (profile / "exemples" / "vieille.odt").write_bytes(b"odt")
    # System and Word lock files are not shown.
    (profile / "cv" / ".DS_Store").write_bytes(b"")
    (profile / "exemples" / "~$ttre.docx").write_bytes(b"")

    inputs = inputs_of(profile)

    assert [path.name for path in inputs.ignored] == ["photo.png", "vieille.odt"]
    assert [cv.name for cv in inputs.cvs] == ["cv.pdf"]


def test_markdown_file(tmp_path):
    path = tmp_path / "cv.md"
    path.write_text("# CV\nPython", encoding="utf-8")
    assert read_text(path) == "# CV\nPython"


def test_missing_profile_folder(tmp_path):
    with pytest.raises(LettersError, match="Dossier du profil introuvable"):
        inputs_of(tmp_path / "profil")


@pytest.mark.parametrize("files", [[], ["photo.png"]])
def test_no_cv(tmp_path, files):
    profile = make_profile(tmp_path)
    (profile / "cv" / "cv.pdf").unlink()
    for name in files:
        (profile / "cv" / name).write_bytes(b"x")

    with pytest.raises(LettersError, match="Aucun CV lisible.*Ajoute ton CV"):
        inputs_of(profile)


def test_unreadable_files(tmp_path):
    broken_pdf = tmp_path / "cv.pdf"
    broken_pdf.write_bytes(b"pas un pdf")
    broken_docx = tmp_path / "lettre.docx"
    broken_docx.write_bytes(b"pas un docx")
    bad_text = tmp_path / "notes.txt"
    bad_text.write_bytes(b"\xff\xfe\xfa")

    for path in (broken_pdf, broken_docx, bad_text):
        with pytest.raises(LettersError, match=f"Impossible de lire .*{path.name}") as error:
            read_text(path)
        assert error.value.__cause__ is not None


def test_file_without_text(tmp_path):
    empty_pdf = tmp_path / "scan.pdf"
    write_pdf(empty_pdf, "")
    empty_docx = tmp_path / "vide.docx"
    write_docx(empty_docx, [])

    for path in (empty_pdf, empty_docx):
        with pytest.raises(LettersError, match="Aucun texte trouvé"):
            read_text(path)


# --- Choice of the files and files sent from the page (T5.11) -----------------


def test_profile_files_lists_without_reading(tmp_path):
    profile = make_profile(tmp_path)
    # Not read: a broken file is still listed.
    (profile / "exemples" / "casse.pdf").write_bytes(b"pas un pdf")
    (profile / "cv" / "photo.png").write_bytes(b"png")

    files = profile_files(LettersConfig(profile_dir=profile))

    assert files.cvs == ("cv.pdf",)
    assert files.examples == ("casse.pdf", "lettre_acme.docx")
    assert [path.name for path in files.ignored] == ["photo.png"]


def test_only_the_selected_files_are_read(tmp_path):
    profile = make_profile(tmp_path)
    (profile / "cv" / "autre.txt").write_text("Autre CV", encoding="utf-8")
    (profile / "exemples" / "casse.pdf").write_bytes(b"pas un pdf")

    inputs = load_inputs(
        LettersConfig(profile_dir=profile), InputSelection(cvs=("autre.txt",), examples=())
    )

    assert [cv.name for cv in inputs.cvs] == ["autre.txt"]
    assert inputs.examples == []
    assert inputs.instructions == "Ton direct, une page."


def test_selected_file_missing(tmp_path):
    profile = make_profile(tmp_path)
    selection = InputSelection(cvs=("cv.pdf",), examples=("partie.docx",))

    with pytest.raises(LettersError, match="Fichier introuvable : .*partie.docx.*décoche"):
        load_inputs(LettersConfig(profile_dir=profile), selection)


def test_no_cv_selected(tmp_path):
    profile = make_profile(tmp_path)
    selection = InputSelection(cvs=(), examples=("lettre_acme.docx",))

    with pytest.raises(LettersError, match="Aucun CV lisible ou coché"):
        load_inputs(LettersConfig(profile_dir=profile), selection)


def test_add_file(tmp_path):
    folder = tmp_path / "profil" / "cv"

    assert add_file(folder, "cv.md", "# CV\nPython".encode()) is False
    assert (folder / "cv.md").read_text(encoding="utf-8") == "# CV\nPython"
    # Same name: replaced, without backup.
    assert add_file(folder, "cv.md", b"Nouveau CV") is True
    assert (folder / "cv.md").read_bytes() == b"Nouveau CV"
    assert [path.name for path in folder.iterdir()] == ["cv.md"]


def test_add_file_keeps_only_the_name(tmp_path):
    folder = tmp_path / "cv"
    add_file(folder, "../../ailleurs.txt", b"CV")
    assert (folder / "ailleurs.txt").exists()


@pytest.mark.parametrize(
    ("name", "content", "message"),
    [
        ("photo.png", b"png", "Format non lu : photo.png"),
        ("cv.pdf", b"pas un pdf", "Impossible de lire cv.pdf"),
        ("vide.txt", b"  ", "Aucun texte trouvé dans vide.txt"),
    ],
)
def test_refused_file_writes_nothing(tmp_path, name, content, message):
    folder = tmp_path / "cv"
    folder.mkdir()
    (folder / "cv.pdf").write_bytes(b"ancien")

    with pytest.raises(LettersError, match=message):
        add_file(folder, name, content)

    # The old file is kept, no temporary file is left.
    assert [path.name for path in folder.iterdir()] == ["cv.pdf"]
    assert (folder / "cv.pdf").read_bytes() == b"ancien"
