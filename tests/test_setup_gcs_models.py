import pickle
from unittest.mock import patch

with patch("google.cloud.storage.Client"):
    from app import setup_gcs_models


def test_review_models_use_separate_sentiments_and_support_old_snapshots():
    positive = "A great game with wonderful gameplay. " * 4
    negative = "A disappointing game with frustrating gameplay. " * 4
    sources = [
        {"detailed_description": "Old snapshot", "requirements": {}},
        {"detailed_description": "New snapshot", "requirements": {},
         "reviews": {"positive": [positive], "negative": [negative]}},
    ]
    with patch.object(setup_gcs_models.utils.gcs, "download_all_source_files", return_value=sources), \
         patch.object(setup_gcs_models.common, "get_text_file", return_value="placeholder"), \
         patch.object(setup_gcs_models.trainer, "Trainer") as trainer:
        setup_gcs_models.setup()

    calls = [(call.args[0], call.args[1]) for call in trainer.call_args_list]
    assert (positive, "review_positive.pkl") in calls
    assert (negative, "review_negative.pkl") in calls


def test_review_models_are_trained_and_uploaded():
    positive = "Delightful adventures await every player. " * 5
    negative = "Frustrating battles waste every evening. " * 5
    generic_text = "Enough source words for a working model. " * 5
    sources = [{
        "detailed_description": generic_text,
        "requirements": {"Storage": [generic_text], "Additional Notes": [generic_text]},
        "ratings": [generic_text],
        "reviews": {"positive": [positive], "negative": [negative]},
    }]
    with patch.object(setup_gcs_models.utils.gcs, "download_all_source_files", return_value=sources), \
         patch.object(setup_gcs_models.common, "get_text_file", return_value=generic_text), \
         patch.object(setup_gcs_models.utils.gcs, "upload_to_gcs") as upload:
        setup_gcs_models.setup()

    models = {
        call.args[2].rsplit("/", 1)[-1]: pickle.loads(call.args[0])
        for call in upload.call_args_list
    }
    assert models["review_positive.pkl"][("Delightful", "adventures")] == {"await"}
    assert models["review_negative.pkl"][("Frustrating", "battles")] == {"waste"}
