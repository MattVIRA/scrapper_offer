"""Tests of the log file of the collections."""

import logging
from datetime import datetime

import pytest

from offers.config import Config
from offers.errors import OffersError
from offers.logs import LogError, log_path, log_to_file
from offers.pipeline import run_collect
from tests.factories import FakeSource, make_offer

NOW = datetime(2026, 11, 30, 17, 0)
CONFIG = Config(sources=[], keywords_include=["data"], keywords_exclude=[])


@pytest.fixture
def db(tmp_path):
    return tmp_path / "data" / "offers.db"


def collect(db, *sources):
    """Run a collection and return its report."""
    return run_collect(CONFIG, str(db), str(db.parent / "offres.xlsx"), NOW, sources=sources)


def log_text(db):
    return log_path(db).read_text(encoding="utf-8")


def failing_source(name):
    """Source whose error has a technical cause."""
    error = OffersError("site en panne")
    error.__cause__ = ValueError("cause technique")
    return FakeSource(name=name, error=error)


def test_successful_collection_is_logged(db):
    offers = [make_offer(source="fake")]
    collect(db, FakeSource(found=offers, online=offers))
    text = log_text(db)
    assert "Début de la collecte" in text and "Fin de la collecte" in text
    assert "fake : 1 offres trouvées" in text


def test_collection_without_online_list_is_logged(db):
    collect(db, FakeSource(found=[make_offer(source="fake")], online=None))
    assert "Fin de la collecte" in log_text(db)


def test_source_error_is_logged_with_its_cause(db):
    with pytest.raises(OffersError):
        collect(db, failing_source("fake"))
    text = log_text(db)
    assert "fake : en erreur" in text and "site en panne" in text
    assert "cause technique" in text and "Collecte arrêtée" in text


def test_unexpected_error_is_logged_and_raised(db):
    class BuggySource(FakeSource):
        def collect(self):
            raise ZeroDivisionError("bug")

    with pytest.raises(ZeroDivisionError):
        collect(db, BuggySource())
    assert "ZeroDivisionError: bug" in log_text(db)


def test_skipped_export_is_logged(db):
    db.parent.mkdir()
    (db.parent / "~$offres.xlsx").touch()
    collect(db, FakeSource())
    assert "Export de l'Excel sauté" in log_text(db)


def test_collections_follow_each_other_in_the_log(db):
    collect(db, FakeSource())
    collect(db, FakeSource())
    # Twice, not three times: the first handler was removed.
    assert log_text(db).count("Début de la collecte") == 2


def test_logger_is_restored(db):
    logger = logging.getLogger("offers")
    before = (logger.level, list(logger.handlers))
    with log_to_file(log_path(db)):
        assert logger.handlers != before[1]
    assert (logger.level, logger.handlers) == before


def test_unwritable_log_stops_before_any_change(db):
    log_path(db).mkdir(parents=True)
    with pytest.raises(LogError, match="Impossible d'écrire le journal"):
        collect(db, FakeSource())
    assert not db.exists()
