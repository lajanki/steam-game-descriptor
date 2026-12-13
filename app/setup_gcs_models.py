import logging
import os
from collections import defaultdict

from app import parser, utils, BASE
from app.generator import trainer
from app.utils import common


logger = logging.getLogger("app")


def setup():
    """Train new generator models and store in Cloud Storage bucket.
    Existing models will be overwritten.
    """
    logger.info("Downloading source files... ")
    source_data_list = utils.gcs.download_all_source_files()

    logger.info("Preparing model training data...")
    description_text = " ".join([item["detailed_description"] for item in source_data_list])
    feature_text = common.get_text_file(os.path.join(BASE, "data", "features.txt"))
    taglines_text = common.get_text_file(os.path.join(BASE, "data", "taglines.txt"))
    models = [
        trainer.Trainer(description_text, "description.pkl"),
        trainer.Trainer(description_text, "names.pkl", n=4, character_level=True),
        trainer.Trainer(feature_text, "feature.pkl"),
        trainer.Trainer(taglines_text, "tagline.pkl"),
    ]

    extracted_requirement_map = _merge_requirements(source_data_list)
    for key, values in extracted_requirement_map.items():
        models.append(trainer.Trainer(" ".join(values), f"requirements_{key.replace(' ', '_')}.pkl"))

    ratings = [ " ".join(item.get("ratings", [])) for item in source_data_list ]
    models.append(trainer.Trainer(" ".join(ratings), "ratings.pkl"))

    for sentiment in ("positive", "negative"):
        review_text = " ".join(
            review
            for item in source_data_list
            for review in item.get("reviews", {}).get(sentiment, [])
        )
        models.append(trainer.Trainer(review_text, f"review_{sentiment}.pkl"))

    for model in models:
        model.validate_input()

    for model in models:
        logger.info("Creating %s model...", model.filename)
        model.run()

    logger.info("Models saved in gs://%s", utils.gcs.DATA_BUCKET)

def _merge_requirements(source_data_list):
    """Merge a list of requirement dicts.
    Args:
        source_data_list(list): list of requirements parsed from list of source description files
    Return:
        single dict with list of values from selected keys
    """
    requirements = ( [item["requirements"] for item in source_data_list if "requirements" in item] )

    # Merge individual items in requirements
    CATEGORIES_TO_EXTRACT = (
        "OS",
        "Processor",
        "Memory",
        "Graphics",
        "DirectX",
        "Storage",
        "Hard Drive",
        "Hard Disk Space",
        "Sound Card",
        "Additional",
        "Additional Notes"
    )

    extracted_requirement_map = defaultdict(list)
    for d in requirements:
        for key, value in d.items():
            if key in CATEGORIES_TO_EXTRACT:
                extracted_requirement_map[key].extend(value)

    # Merge keys denoting the same category
    extracted_requirement_map["Storage"].extend(extracted_requirement_map.pop("Hard Drive", []))
    extracted_requirement_map["Storage"].extend(extracted_requirement_map.pop("Hard Disk Space", []))
    extracted_requirement_map["Additional Notes"].extend(extracted_requirement_map.pop("Additional", []))
    return extracted_requirement_map