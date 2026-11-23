import pytest


@pytest.fixture(autouse=True)
def _isolated_data(tmp_path, monkeypatch):
    """Aucun test n'écrit dans la vraie base ni le vrai dossier de données."""
    monkeypatch.setenv("COLISEE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("COLISEE_DB", str(tmp_path / "data" / "test.db"))
    monkeypatch.setenv("COLISEE_AUTO_JUDGE", "0")  # les tests du juge l'activent eux-mêmes
