"""« Entrées » of the « Lettres » page: add files to the profile, choose which ones serve.

The files sent are copied into cv/ or exemples/ of the profile folder.
The choice is kept in the session; « Utiliser par défaut » saves it next
to the database (letters/defaults.py), out of git.
"""

from pathlib import Path

import streamlit as st

from offers.letters import LettersError
from offers.letters.defaults import clear_selection, load_selection, save_selection
from offers.letters.inputs import (
    CV_DIR,
    EXAMPLES_DIR,
    INSTRUCTIONS_FILE,
    READERS,
    InputSelection,
    add_file,
    profile_files,
)

CV = "cv"
EXAMPLES = "examples"
FOLDERS = {CV: CV_DIR, EXAMPLES: EXAMPLES_DIR}
TITLES = {CV: "CV", EXAMPLES: "Anciennes lettres"}
UPLOAD_LABELS = {CV: "Ajouter un CV", EXAMPLES: "Ajouter des anciennes lettres"}
UPLOAD_TYPES = sorted(suffix.lstrip(".") for suffix in READERS)
DEFAULT_KEY = "letters_use_default"
# Values of the checkboxes, kept when another page is shown.
CHOICE_KEY = "letters_inputs_choice"
# Initial state read once per session, from the default choice.
LOADED_KEY = "letters_inputs_loaded"
MISSING_KEY = "letters_inputs_missing"
MESSAGES_KEY = "letters_inputs_messages"
ERROR_KEY = "letters_inputs_error"
# A new key empties the upload widget once its files are copied.
UPLOAD_ROUND_KEY = "letters_upload_round"


def use_key(kind, name):
    return f"letters_use_{kind}_{name}"


def upload_key(kind):
    return f"letters_upload_{kind}_{st.session_state.get(UPLOAD_ROUND_KEY, 0)}"


def checked(key, default):
    """Value of a checkbox, kept across the pages of the app.

    Streamlit forgets the state of a widget not shown on a run (another
    page): it is also kept under CHOICE_KEY.
    """
    if key in st.session_state:
        return st.session_state[key]
    return st.session_state.get(CHOICE_KEY, {}).get(key, default)


def set_checked(key, value):
    st.session_state[key] = value
    st.session_state.setdefault(CHOICE_KEY, {})[key] = value


def checkbox(label, key, default, **options):
    """st.checkbox whose value survives a change of page."""
    if key not in st.session_state:
        st.session_state[key] = checked(key, default)
    value = st.checkbox(label, key=key, **options)
    st.session_state.setdefault(CHOICE_KEY, {})[key] = value
    return value


def init_choice(files, default_path):
    """First run of the session: check the files of the default choice, else all."""
    if st.session_state.get(LOADED_KEY):
        return
    st.session_state[LOADED_KEY] = True
    try:
        default = load_selection(default_path)
    except LettersError as err:
        st.session_state[ERROR_KEY] = str(err)
        default = None
    set_checked(DEFAULT_KEY, default is not None)
    chosen = default or files.selection()
    for kind, names, wanted in (
        (CV, files.cvs, chosen.cvs),
        (EXAMPLES, files.examples, chosen.examples),
    ):
        for name in names:
            set_checked(use_key(kind, name), name in wanted)
    if default:
        present = set(files.cvs) | set(files.examples)
        missing = [n for n in default.cvs + default.examples if n not in present]
        st.session_state[MISSING_KEY] = missing


def new_file_checked():
    """A file found later is checked, unless a default choice is kept (as the CLI)."""
    return not checked(DEFAULT_KEY, False)


def current_choice(files):
    """InputSelection of the files checked."""
    new = new_file_checked()
    return InputSelection(
        tuple(n for n in files.cvs if checked(use_key(CV, n), new)),
        tuple(n for n in files.examples if checked(use_key(EXAMPLES, n), new)),
    )


def save_choice(letters_config, default_path):
    """Write the files checked as the default choice."""
    save_selection(default_path, current_choice(profile_files(letters_config)))


def save_if_default(letters_config, default_path):
    """Callback of a file checkbox: the default choice follows it, when it is on."""
    if not checked(DEFAULT_KEY, False):
        return
    try:
        save_choice(letters_config, default_path)
    except LettersError as err:
        st.session_state[ERROR_KEY] = str(err)


def toggle_default(letters_config, default_path):
    """Callback of « Utiliser par défaut »: save the choice, or forget it."""
    try:
        if st.session_state[DEFAULT_KEY]:
            save_choice(letters_config, default_path)
        else:
            clear_selection(default_path)
            st.session_state.pop(MISSING_KEY, None)
    except LettersError as err:
        st.session_state[ERROR_KEY] = str(err)


def store_uploads(kind, letters_config, default_path):
    """Callback of an upload widget: copy the files sent into the profile, check them."""
    folder = Path(letters_config.profile_dir) / FOLDERS[kind]
    messages = []
    for upload in st.session_state.get(upload_key(kind)) or []:
        try:
            replaced = add_file(folder, upload.name, upload.getvalue())
        except LettersError as err:
            st.session_state[ERROR_KEY] = str(err)
            continue
        name = Path(upload.name).name
        set_checked(use_key(kind, name), True)
        verb = "remplacé" if replaced else "ajouté"
        messages.append(f"{name} {verb} dans {folder}.")
    st.session_state[MESSAGES_KEY] = messages
    st.session_state[UPLOAD_ROUND_KEY] = st.session_state.get(UPLOAD_ROUND_KEY, 0) + 1
    if messages:
        save_if_default(letters_config, default_path)


def show_files(kind, names, letters_config, default_path):
    """Checkboxes of the files of one folder."""
    st.markdown(f"**{TITLES[kind]}**")
    if not names:
        st.caption("Aucun fichier.")
    for name in names:
        checkbox(
            name,
            use_key(kind, name),
            new_file_checked(),
            on_change=save_if_default,
            args=(letters_config, default_path),
        )


def show_upload(kind, letters_config, default_path):
    st.file_uploader(
        UPLOAD_LABELS[kind],
        type=UPLOAD_TYPES,
        accept_multiple_files=True,
        key=upload_key(kind),
        on_change=store_uploads,
        args=(kind, letters_config, default_path),
        help="Le fichier est copié dans le dossier du profil ; "
        "un fichier du même nom est remplacé.",
    )


def show_inputs(letters_config, files, default_path, error):
    """Files the letters are written from: checkboxes, uploads, default choice.

    files: ProfileFiles of the profile folder; error: message of the
    inputs that cannot be read, or None.
    """
    st.subheader("Entrées")
    st.caption(
        f"Dossier du profil : {letters_config.profile_dir} ({CV_DIR}/, {EXAMPLES_DIR}/, "
        f"{INSTRUCTIONS_FILE}). Coche les fichiers qui servent aux lettres."
    )
    columns = st.columns(2)
    for column, (kind, names) in zip(
        columns, ((CV, files.cvs), (EXAMPLES, files.examples)), strict=True
    ):
        with column:
            show_files(kind, names, letters_config, default_path)
            show_upload(kind, letters_config, default_path)
    instructions = Path(letters_config.profile_dir) / INSTRUCTIONS_FILE
    st.caption(f"Consignes : {INSTRUCTIONS_FILE if instructions.exists() else 'aucune'}")
    checkbox(
        "Utiliser par défaut",
        DEFAULT_KEY,
        False,
        on_change=toggle_default,
        args=(letters_config, default_path),
        help="Garde les fichiers cochés pour les prochaines ouvertures (dans le dossier "
        "de la base, hors git). Décoché : tous les fichiers du profil servent.",
    )
    show_messages(files, error)


def show_messages(files, error):
    for message in st.session_state.pop(MESSAGES_KEY, []):
        st.success(message, icon=":material/check_circle:")
    action_error = st.session_state.pop(ERROR_KEY, None)
    if action_error:
        st.error(action_error, icon=":material/error:")
    missing = st.session_state.get(MISSING_KEY)
    if missing:
        st.warning(
            "Fichiers du choix par défaut introuvables (déplacés ou supprimés) : "
            f"{', '.join(missing)}. Ajoute-les de nouveau, ou décoche puis recoche "
            "« Utiliser par défaut ».",
            icon=":material/warning:",
        )
    if files.ignored:
        names = ", ".join(path.name for path in files.ignored)
        st.warning(
            f"Fichiers ignorés (format non lu : .pdf, .docx, .md ou .txt) : {names}",
            icon=":material/warning:",
        )
    if error:
        st.error(error, icon=":material/error:")
