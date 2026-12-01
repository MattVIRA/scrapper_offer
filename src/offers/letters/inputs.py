"""Read what a cover letter is written from: the files of the profile folder."""

import os
import zipfile
from dataclasses import dataclass
from pathlib import Path

import docx
from docx.opc.exceptions import PackageNotFoundError
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from offers.letters import LettersError

# Layout of the profile folder (LettersConfig.profile_dir).
CV_DIR = "cv"
EXAMPLES_DIR = "exemples"
INSTRUCTIONS_FILE = "consignes.md"
TEXT_SUFFIXES = {".md", ".txt"}
# System files and Word lock files, never shown as ignored.
HIDDEN_PREFIXES = (".", "~$")


@dataclass(frozen=True)
class Document:
    """Text read from a file of the profile."""

    name: str
    text: str


@dataclass(frozen=True)
class InputSelection:
    """Files of cv/ and exemples/ a letter is written from, by file name."""

    cvs: tuple[str, ...] = ()
    examples: tuple[str, ...] = ()


@dataclass(frozen=True)
class ProfileFiles:
    """Files found in cv/ and exemples/, by file name."""

    cvs: tuple[str, ...]
    examples: tuple[str, ...]
    # Files in a format that cannot be read.
    ignored: tuple[Path, ...]

    def selection(self):
        """Every readable file: what is used when nothing is chosen."""
        return InputSelection(self.cvs, self.examples)


@dataclass(frozen=True)
class LetterInputs:
    """Everything a letter is written from, read from the profile folder."""

    cvs: list[Document]
    # Old letters, for the style.
    examples: list[Document]
    # Empty when consignes.md does not exist.
    instructions: str
    # Files of cv/ and exemples/ in a format that cannot be read.
    ignored: list[Path]


def load_inputs(letters_config, selection=None):
    """Read the profile folder; raise LettersError if something is missing.

    selection: the files of cv/ and exemples/ to read (InputSelection);
    None reads every readable file of both folders.
    """
    profile_dir = check_profile_dir(letters_config)
    files = profile_files(letters_config)
    selection = selection or files.selection()
    cvs = read_documents(profile_dir / CV_DIR, selection.cvs)
    if not cvs:
        raise LettersError(
            f"Aucun CV lisible ou coché dans {profile_dir / CV_DIR}. "
            "Ajoute ton CV en .pdf, .docx, .md ou .txt depuis la page Lettres, ou coche-le."
        )
    examples = read_documents(profile_dir / EXAMPLES_DIR, selection.examples)
    instructions_path = profile_dir / INSTRUCTIONS_FILE
    instructions = read_text(instructions_path) if instructions_path.exists() else ""
    return LetterInputs(
        cvs=cvs,
        examples=examples,
        instructions=instructions.strip(),
        ignored=list(files.ignored),
    )


def check_profile_dir(letters_config):
    """Return the profile folder; raise LettersError if it does not exist."""
    profile_dir = Path(letters_config.profile_dir)
    if not profile_dir.is_dir():
        raise LettersError(
            f"Dossier du profil introuvable : {profile_dir}. Crée-le avec dedans {CV_DIR}/ "
            f"et {EXAMPLES_DIR}/ (voir « letters » dans config.yaml)."
        )
    return profile_dir


def profile_files(letters_config):
    """Return the ProfileFiles of cv/ and exemples/, without reading them."""
    profile_dir = Path(letters_config.profile_dir)
    cvs, ignored_cvs = list_folder(profile_dir / CV_DIR)
    examples, ignored_examples = list_folder(profile_dir / EXAMPLES_DIR)
    return ProfileFiles(tuple(cvs), tuple(examples), tuple(ignored_cvs + ignored_examples))


def list_folder(folder):
    """Return (names of the readable files, paths of the others) of a folder, sorted.

    A missing folder has no files.
    """
    if not folder.is_dir():
        return [], []
    readable, ignored = [], []
    for path in sorted(folder.iterdir()):
        if path.name.startswith(HIDDEN_PREFIXES) or not path.is_file():
            continue
        if is_readable_format(path.name):
            readable.append(path.name)
        else:
            ignored.append(path)
    return readable, ignored


def read_documents(folder, names):
    """Read these files of folder; raise LettersError if one is missing."""
    documents = []
    for name in names:
        path = folder / name
        if not path.is_file():
            raise LettersError(
                f"Fichier introuvable : {path} (déplacé ou supprimé ?). "
                "Ajoute-le de nouveau depuis la page Lettres, ou décoche-le."
            )
        documents.append(Document(name, read_text(path)))
    return documents


def is_readable_format(name):
    return Path(name).suffix.lower() in READERS


def add_file(folder, name, content):
    """Write an uploaded file into folder; return True if it replaced one.

    The text is checked before anything is replaced; a file of the same
    name is replaced, without backup (decided with the user, T5.11).
    """
    name = Path(name).name
    if not is_readable_format(name):
        raise LettersError(f"Format non lu : {name}. Envoie un fichier .pdf, .docx, .md ou .txt.")
    path = folder / name
    # Hidden name with the same suffix: read as the final file, never listed.
    temporary = folder / f".envoi_{name}"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        temporary.write_bytes(content)
        read_text(temporary, shown_as=name)
        replaced = path.exists()
        os.replace(temporary, path)
    except OSError as err:
        raise LettersError(f"Impossible d'enregistrer {path} : {err}.") from err
    finally:
        temporary.unlink(missing_ok=True)
    return replaced


def read_text(path, shown_as=None):
    """Return the text of a .pdf, .docx, .md or .txt file.

    shown_as: what the error messages call the file (default: its path).
    """
    shown_as = shown_as or path
    reader = READERS.get(path.suffix.lower(), read_plain_text)
    try:
        text = reader(path)
    except (
        OSError,
        UnicodeDecodeError,
        PyPdfError,
        PackageNotFoundError,
        zipfile.BadZipFile,
    ) as err:
        raise LettersError(
            f"Impossible de lire {shown_as} : {err}. Vérifie que le fichier s'ouvre, "
            "ou enregistre-le dans un autre format (.pdf, .docx, .md, .txt)."
        ) from err
    if not text.strip():
        raise LettersError(
            f"Aucun texte trouvé dans {shown_as} (PDF scanné ?). "
            "Enregistre-le en .docx ou .txt, ou retire-le du dossier."
        )
    return text


def read_pdf(path):
    """Return the text of the pages of a PDF file."""
    return "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)


def read_docx(path):
    """Return the text of the paragraphs of a Word file."""
    return "\n".join(paragraph.text for paragraph in docx.Document(str(path)).paragraphs)


def read_plain_text(path):
    """Return the text of a .md or .txt file."""
    return path.read_text(encoding="utf-8")


READERS = {".pdf": read_pdf, ".docx": read_docx} | {
    suffix: read_plain_text for suffix in TEXT_SUFFIXES
}
