# CLI commands for manual maintenance tasks


import json
import os

import click

from app import create_image, generate_description, parser, setup_gcs_models
from app.tools import get_model_stats


@click.group()
def task_cli():
    """Run maintenance tasks."""

@task_cli.command("create-pos-map", help="Create a mapping of nltk POS tags to their descriptions. Requires nltk library setup.")
def create_pos_map():
    from app.tools import nltk_pos_tag_download

    nltk_pos_tag_download.create_pos_tag_mapping()

@task_cli.command("show-model-stats", help="Write statistics for all stored models to model-stats.txt.")
def show_model_stats():
    get_model_stats.write_model_stats_report()

@task_cli.command("demo", help="Generate a sample game description in JSON format.")
def show_demo():
    value = os.environ.get("FLASK_ENABLE_SEMANTIC_CONTEXT", "false")
    try:
        value = json.loads(value)
    except json.JSONDecodeError:
        pass
    generator = generate_description.DescriptionGenerator({"ENABLE_SEMANTIC_CONTEXT": value})
    print(json.dumps(generator(), indent=4))

@task_cli.command("train", help="Train new models and store to remote bucket.")
def setup_gcs_models_():
    setup_gcs_models.setup()

@task_cli.command("parse", help="Fetch and store a batch of training descriptions.")
@click.option("--batch-size", type=int, default=200, show_default=True)
def parse_descriptions(batch_size):
    parser.upload_description_batch(batch_size)

@task_cli.command("generate-image", help="Generate images and store them in Cloud Storage.")
def generate_image():
    create_image.upload_image()


if __name__ == "__main__":
    task_cli()
