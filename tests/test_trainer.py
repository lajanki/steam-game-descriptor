from unittest.mock import patch

import pytest

with patch("google.cloud.storage.Client"):
    from app.generator import trainer


@pytest.mark.parametrize(("text", "error"), [
    ("a b " + "c" * 95, "99 characters"),
    ("a " + "b" * 98, "2 words"),
])
def test_input_validation_rejects_below_threshold(text, error):
    t = trainer.Trainer(text, "test.pkl")
    with pytest.raises(RuntimeError, match=error):
        t.validate_input()


def test_input_validation_accepts_minimum():
    t = trainer.Trainer("a b " + "c" * 96, "test.pkl")
    with patch.object(trainer.gcs, "upload_to_gcs") as upload:
        t.run()
    upload.assert_called_once()


def test_model_train():
    """Test model train output on given input data."""
    train_text_data = "I am not a Russian spy, cross my heart and hope to die"
    t = trainer.Trainer(train_text_data, "dummy_filename")
    t.train()

    expected = {
        ("I", "am"): {"not"},
        ("am", "not"): {"a"},
        ("not", "a"): {"Russian"},
        ("a", "Russian"): {"spy,"},
        ("Russian", "spy,"): {"cross"},
        ("spy,", "cross"): {"my"},
        ("cross", "my"): {"heart"},
        ("my", "heart"): {"and"},
        ("heart", "and"): {"hope"},
        ("and", "hope"): {"to"},
        ("hope", "to"): {"die"}
    }
    assert t.model == expected

def test_character_level_model_train():
    """Test character level model train output."""
    train_text_data = "abcdefg"
    t = trainer.Trainer(train_text_data, "dummy_filename", character_level=True)
    t.train()

    expected = {
        ("a", "b"): {"c"},
        ("b", "c"): {"d"},
        ("c", "d"): {"e"},
        ("d", "e"): {"f"},
        ("e", "f"): {"g"},
    }
    assert t.model == expected

def test_model_on_duplicate_successors():
    """Test model train with duplicate ngrams."""
    train_text_data = "almost too hot, almost too cold. almost too hot,"
    t = trainer.Trainer(train_text_data, "dummy_filename")
    t.train()

    expected = {
        ("almost", "too"): {"hot,", "cold."},
        ("too", "hot,"): {"almost"},
        ("hot,", "almost"): {"too"},
        ("too", "cold."): {"almost"},
        ("cold.", "almost"): {"too"}
    }
    assert t.model == expected
