import pickle
import runpy
import sys
from unittest.mock import patch

import pytest
from click.testing import CliRunner

with patch("google.cloud.storage.Client"):
    from app import cli, views


@pytest.mark.parametrize(("args", "batch_size"), [
    (["parse"], 200),
    (["parse", "--batch-size", "150"], 150),
])
def test_parse_command_invokes_parser(args, batch_size):
    with patch.object(cli.parser, "upload_description_batch") as parse:
        result = CliRunner().invoke(cli.task_cli, args=args)

    assert result.exit_code == 0, result.output
    parse.assert_called_once_with(batch_size)


def test_module_entrypoint_runs_parse(monkeypatch):
    monkeypatch.setattr("sys.argv", ["app.cli", "parse", "--batch-size", "150"])
    monkeypatch.delitem(sys.modules, "app.cli", raising=False)
    with patch.object(cli.parser, "upload_description_batch") as parse, \
         pytest.raises(SystemExit) as exit_info:
        runpy.run_module("app.cli", run_name="__main__")

    assert exit_info.value.code == 0
    parse.assert_called_once_with(150)


@pytest.mark.parametrize(("command", "target"), [
    ("parse", "parser.upload_description_batch"),
    ("train", "setup_gcs_models.setup"),
    ("generate-image", "create_image.upload_image"),
])
def test_job_command_reports_failures(command, target):
    with patch(f"app.cli.{target}", side_effect=RuntimeError("job failed")):
        result = CliRunner().invoke(cli.task_cli, args=[command])

    assert result.exit_code != 0
    assert isinstance(result.exception, RuntimeError)
    assert str(result.exception) == "job failed"


def test_training_command_invokes_trainer():
    with patch.object(cli.setup_gcs_models, "setup") as train:
        result = CliRunner().invoke(cli.task_cli, args=["train"])

    assert result.exit_code == 0, result.output
    train.assert_called_once_with()


def test_model_stats_uses_configured_bucket_and_prefix():
    gcs = cli.get_model_stats.gcs
    with patch.object(gcs, "DATA_BUCKET", "example-bucket"), \
         patch.object(gcs, "MODEL_PREFIX", "custom-models/"), \
         patch.object(gcs, "download_from_gcs", return_value=pickle.dumps({("a", "b"): {"c"}})) as download:
        result = CliRunner().invoke(cli.task_cli, args=["show-model-stats"])

    assert result.exit_code == 0, result.output
    download.assert_called_once_with("example-bucket", "custom-models/description.pkl")
    assert "example-bucket/custom-models/description.pkl" in result.output


def test_image_command_invokes_generator():
    with patch.object(cli.create_image, "upload_image") as generate:
        result = CliRunner().invoke(cli.task_cli, args=["generate-image"])

    assert result.exit_code == 0, result.output
    generate.assert_called_once_with()


@pytest.mark.parametrize(("setting", "expected"), [
    (None, False),
    ("true", True),
    ("false", False),
    ("1", 1),
    ("enabled", "enabled"),
])
def test_demo_preserves_environment_configuration(monkeypatch, setting, expected):
    if setting is None:
        monkeypatch.delenv("FLASK_ENABLE_SEMANTIC_CONTEXT", raising=False)
    else:
        monkeypatch.setenv("FLASK_ENABLE_SEMANTIC_CONTEXT", setting)
    with patch.object(cli.generate_description, "DescriptionGenerator") as generator:
        generator.return_value.return_value = {"description": "example"}
        result = CliRunner().invoke(cli.task_cli, args=["demo"])

    assert result.exit_code == 0, result.output
    generator.assert_called_once_with({"ENABLE_SEMANTIC_CONTEXT": expected})


@pytest.mark.parametrize("path", ["/_parse_descriptions", "/_train", "/_generate_image"])
def test_maintenance_routes_removed(path):
    assert views.app.test_client().post(path).status_code == 404
