"""Command line: python -m offers collect | export | duplicates | letters | ui."""

import argparse
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

from offers.config import load_config
from offers.errors import OffersError
from offers.letters.defaults import load_selection, selection_path
from offers.letters.generate import has_letter, letters_to_write, run_letters
from offers.letters.inputs import profile_files
from offers.pipeline import export_workbook, run_collect
from offers.sources import SOURCES, source_label
from offers.storage.database import backup_database, connect, probable_duplicates
from offers.summary import (
    collect_summary,
    excel_summary,
    inputs_line,
    letter_line,
    letters_total,
)

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "config.yaml"
DEFAULT_EXCEL = ROOT / "output" / "offres_vie.xlsx"
DEFAULT_DB = ROOT / "data" / "offers.db"
UI_APP = Path(__file__).resolve().parent / "ui" / "app.py"
# The interface never listens on the local network.
STREAMLIT_OPTIONS = ["--server.address=localhost", "--browser.gatherUsageStats=false"]
YES_ANSWERS = {"o", "oui", "y", "yes"}


def build_parser():
    """Return the command line parser."""
    parser = argparse.ArgumentParser(prog="offers", description="Collecte des offres d'emploi.")
    commands = parser.add_subparsers(dest="command", required=True)
    collect = commands.add_parser(
        "collect",
        help="récupère les offres, met à jour la base et régénère l'Excel",
        description="Interroge les sources activées dans config.yaml, met à jour la base "
        "et régénère l'Excel.",
    )
    add_config_option(collect)
    add_excel_option(collect)
    add_db_option(collect)
    export = commands.add_parser(
        "export",
        help="régénère l'Excel à partir de la base, sans interroger les sites",
        description="Réécrit l'Excel avec les offres de la base et leur suivi, hors corbeille.",
    )
    add_db_option(export)
    add_excel_option(export)
    duplicates = commands.add_parser(
        "duplicates",
        help="affiche les doublons probables (même entreprise, même titre)",
        description="Affiche les offres en ligne de même entreprise et de même titre.",
    )
    add_db_option(duplicates)
    letters = commands.add_parser(
        "letters",
        help="écrit les lettres des offres « À rédiger », avec Claude Code",
        description="Écrit une lettre .docx pour chaque offre dont la lettre est « À rédiger », "
        "après confirmation. Chaque lettre utilise le forfait Claude.",
    )
    add_db_option(letters)
    add_config_option(letters)
    letters.add_argument("--yes", action="store_true", help="ne pas demander de confirmation")
    letters.add_argument(
        "--replace",
        action="store_true",
        help="remplacer les lettres déjà écrites (l'ancienne est gardée dans lettres/backup/)",
    )
    ui = commands.add_parser(
        "ui",
        help="ouvre l'interface dans le navigateur",
        description="Ouvre l'interface sur http://localhost:8501, visible seulement depuis ce Mac.",
    )
    add_db_option(ui)
    add_config_option(ui)
    add_excel_option(ui)
    return parser


def add_config_option(parser):
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG,
        help=f"fichier de réglages (défaut : {DEFAULT_CONFIG})",
    )


def add_excel_option(parser):
    parser.add_argument(
        "--excel",
        type=Path,
        default=DEFAULT_EXCEL,
        help=f"fichier Excel (défaut : {DEFAULT_EXCEL})",
    )


def add_db_option(parser):
    parser.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB,
        help=f"base des offres (défaut : {DEFAULT_DB})",
    )


def collect(args):
    """Run a collection and print its summary."""
    config = load_config(str(args.config), set(SOURCES))
    report = run_collect(config, str(args.db), str(args.excel), datetime.now())
    for line in collect_summary(report, args.excel):
        print(line)


def export(args):
    """Write the Excel file again from the database and print the summary."""
    conn = open_existing_database(args.db)
    print(excel_summary(export_workbook(conn, args.excel, date.today()), args.excel))


def duplicates(args):
    """Print the groups of probable duplicates."""
    groups = probable_duplicates(open_existing_database(args.db))
    if not groups:
        print("Aucun doublon probable.")
    for group in groups:
        print(f"{group[0].offer.company} — {group[0].offer.title} ({len(group)} offres)")
        for stored in group:
            offer = stored.offer
            print(
                f"  {offer.reference} | {source_label(offer.source)} | {offer.title} | "
                f"{offer.company} | vue le {stored.first_seen:%d/%m/%Y}"
            )


def letters(args):
    """Write the letters of the offers « À rédiger », after confirmation."""
    letters_config = load_config(str(args.config), set(SOURCES)).letters
    conn = open_existing_database(args.db)
    targets = letters_to_write(conn, letters_config)
    if not targets:
        print("Aucune offre « À rédiger » : rien à faire.")
        return
    print(f"{len(targets)} offres « À rédiger » :")
    for stored, path in targets:
        present = " (lettre déjà présente)" if has_letter(stored) else ""
        print(f"  {stored.offer.title} — {stored.offer.company or '?'}{present}")
    # The choice made on the page with « Utiliser par défaut », if any.
    selection = load_selection(selection_path(args.db))
    print(inputs_line(selection or profile_files(letters_config).selection()))
    question = "Écrire ces lettres ? Chaque lettre utilise ton forfait Claude. [o/N] "
    if not args.yes and input(question).strip().lower() not in YES_ANSWERS:
        print("Annulé : aucune lettre écrite.")
        return
    now = datetime.now()
    backup_database(args.db, now)
    report = run_letters(
        conn,
        letters_config,
        [stored.id for stored, _ in targets],
        now,
        replace=args.replace,
        on_letter_done=lambda result: print(letter_line(result)),
        selection=selection,
    )
    print(letters_total(report))


def open_existing_database(path):
    """Open the database; stop if it does not exist yet."""
    if not path.exists():
        raise OffersError(f"Base introuvable : {path}. Lance d'abord python -m offers collect.")
    return connect(path)


def ui(args):
    """Run the Streamlit interface until Ctrl+C."""
    if not args.db.exists():
        raise OffersError(f"Base introuvable : {args.db}. Lance d'abord python -m offers collect.")
    # The interface writes the follow-up, and may migrate the database.
    backup_database(args.db, datetime.now())
    print("Ouverture de l'interface dans le navigateur. Ctrl+C pour l'arrêter.")
    try:
        subprocess.run(streamlit_command(args.db, args.config, args.excel), check=False)
    except KeyboardInterrupt:
        # Streamlit receives the Ctrl+C too and stops on its own.
        pass
    print("Interface arrêtée.")


def streamlit_command(db_path, config_path, excel_path):
    """Return the command that runs the interface on these files."""
    return [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(UI_APP),
        *STREAMLIT_OPTIONS,
        "--",
        "--db",
        str(db_path),
        "--config",
        str(config_path),
        "--excel",
        str(excel_path),
    ]


COMMANDS = {
    "collect": collect,
    "export": export,
    "duplicates": duplicates,
    "letters": letters,
    "ui": ui,
}


def main(argv=None):
    """Run the command and return the exit code."""
    args = build_parser().parse_args(argv)
    try:
        COMMANDS[args.command](args)
    except OffersError as err:
        print(f"Erreur : {err}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
