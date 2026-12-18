import json
import jsonschema
import pickle
import random
from collections import Counter
from types import SimpleNamespace
from unittest.mock import patch, MagicMock

import pytest

with patch("google.cloud.storage.Client"):
    from app import generate_description, model_specs, views


@pytest.fixture
def mock_generator():
    with patch("app.generator.generator.Generator") as MockGenerator:
        mock_gen_instance = MagicMock()
        MockGenerator.return_value = mock_gen_instance
        yield MockGenerator


def test_generated_description_schema(mock_generator):
    """Generated description object should match the schema
    in description_schema.json.
    """
    # Mock each generator to return a dummy string
    mock_generator().generate.return_value = ""
    with patch("app.utils.gcs._download_all_model_files") as mock_download_all_model_files:
        g = generate_description.DescriptionGenerator(MagicMock())

    with open("tests/description_schema.json") as f:
        schema = json.load(f)

    jsonschema.validate(instance=g(), schema=schema)


def test_generated_reviews_use_separate_models_and_reach_api():
    """Load both review models and serialize reviews in the API response."""
    model_names = [
        "description", "names", "feature", "tagline", "review_positive", "review_negative",
        "requirements_OS", "requirements_Processor", "requirements_Memory", "requirements_Graphics",
        "requirements_Storage", "requirements_Sound_Card", "requirements_Additional_Notes",
    ]
    model_data = {f"{name}.pkl": name.encode() for name in model_names}
    generators = {name: MagicMock() for name in model_names}
    for name, gen in generators.items():
        gen.generate.return_value = f"{name} text"
    config = SimpleNamespace(
        num_paragraphs=1, num_subsections=0, num_features=0, tagline=False,
        extended_title=False, system_requirements=SimpleNamespace(sound_card=False, additional_notes=False),
    )
    with patch("app.utils.gcs._download_all_model_files", return_value=model_data), \
         patch("app.generator.generator.Generator", side_effect=lambda data, name: generators[name]) as factory, \
         patch.object(generate_description, "create_description_config", return_value=config), \
         patch.object(generate_description, "screenshot_pool", []), \
         patch.object(generate_description.DescriptionGenerator, "generate_title", return_value="Title"), \
         patch.object(generate_description.DescriptionGenerator, "generate_reviews", return_value=[
             model_specs.GeneratedReview("positive", "good"),
             model_specs.GeneratedReview("negative", "bad"),
         ]):
        generator = generate_description.DescriptionGenerator({})
        with patch.object(views, "generator", generator):
            response = views.app.test_client().get("/_generate", headers={"X-Button-Callback": "true"})

    assert response.status_code == 200
    assert response.get_json()["reviews"] == [
        {"sentiment": "positive", "text": "good"},
        {"sentiment": "negative", "text": "bad"},
    ]
    factory.assert_any_call(model_data["review_positive.pkl"], name="review_positive")
    factory.assert_any_call(model_data["review_negative.pkl"], name="review_negative")

@pytest.mark.parametrize("sentiments", [
    [],
    ["negative"],
    ["positive", "positive", "negative", "positive"],
])
def test_generated_review_count_and_sentiment(sentiments):
    """Generate the selected number of reviews with matching sentiment models."""
    generator = generate_description.DescriptionGenerator.__new__(generate_description.DescriptionGenerator)
    positive = MagicMock()
    negative = MagicMock()
    positive.generate.return_value = "positive text"
    negative.generate.return_value = "negative text"
    generator.generators = SimpleNamespace(review_positive=positive, review_negative=negative)
    with patch.object(generate_description.random, "choices", return_value=[len(sentiments)]) as count_choice, \
         patch.object(generate_description.random, "choice", side_effect=sentiments) as sentiment_choice:
        reviews = generator.generate_reviews()

    count_choice.assert_called_once_with(range(5), weights=(1, 3, 4, 3, 1), k=1)
    assert sentiment_choice.call_count == len(sentiments)
    assert [(review.sentiment, review.text) for review in reviews] == [
        (sentiment, f"{sentiment} text") for sentiment in sentiments
    ]
    assert positive.generate.call_count == sentiments.count("positive")
    assert negative.generate.call_count == sentiments.count("negative")
    for call in positive.generate.call_args_list + negative.generate.call_args_list:
        assert call.kwargs == {"size": 25, "complete_sentence": True}


def test_review_count_distribution_and_sentiments():
    """Favor middle review counts while sampling both sentiments."""
    generator = generate_description.DescriptionGenerator.__new__(generate_description.DescriptionGenerator)
    review_generator = SimpleNamespace(generate=lambda **kwargs: "review")
    generator.generators = SimpleNamespace(review_positive=review_generator, review_negative=review_generator)
    rng = random.Random(42)
    counts = Counter()
    sentiments = Counter()
    with patch.object(generate_description.random, "choices", side_effect=rng.choices), \
         patch.object(generate_description.random, "choice", side_effect=rng.choice):
        for _ in range(5000):
            reviews = generator.generate_reviews()
            counts[len(reviews)] += 1
            sentiments.update(review.sentiment for review in reviews)

    assert set(counts) == {0, 1, 2, 3, 4}
    assert sum(counts[i] for i in (1, 2, 3)) > 0.75 * sum(counts.values())
    assert counts[2] > max(counts[1], counts[3]) > max(counts[0], counts[4])
    assert 0.45 < sentiments["positive"] / sum(sentiments.values()) < 0.55


def test_missing_review_model_is_reported():
    """Reject initialization when a review model is missing."""
    model_data = {f"{name}.pkl": b"model" for name in ["description", "names", "feature", "tagline"]}
    with patch("app.utils.gcs._download_all_model_files", return_value=model_data), \
         patch("app.generator.generator.Generator"):
        with pytest.raises(KeyError, match="review_positive.pkl"):
            generate_description.DescriptionGenerator({})


def test_generated_reviews_with_real_models():
    """Generate both sentiments using real Markov models."""
    model_names = [
        "description", "names", "feature", "tagline", "review_positive", "review_negative",
        "requirements_OS", "requirements_Processor", "requirements_Memory", "requirements_Graphics",
        "requirements_Storage", "requirements_Sound_Card", "requirements_Additional_Notes",
    ]
    model_data = {
        f"{name}.pkl": pickle.dumps({(f"{name}.", f"{name}."): {f"{name}."}})
        for name in model_names
    }
    for sentiment in ("positive", "negative"):
        word = f"{sentiment}."
        model_data[f"review_{sentiment}.pkl"] = pickle.dumps({(word, word): {word}})
    with patch("app.utils.gcs._download_all_model_files", return_value=model_data):
        generator = generate_description.DescriptionGenerator({})
    with patch.object(generate_description.random, "choices", return_value=[2]), \
         patch.object(generate_description.random, "choice", side_effect=["positive", "negative"]):
        reviews = generator.generate_reviews()

    assert reviews[0].sentiment == "positive"
    assert reviews[0].text == " ".join(["Positive."] + ["positive."] * 25)
    assert reviews[1].sentiment == "negative"
    assert reviews[1].text == " ".join(["Negative."] + ["negative."] * 25)


def test_render_template_with_no_tokens():
    """Template rendering should return the original value
    when there's no tokens to replace.
    """
    rendered = generate_description._render_template("A B C")
    assert rendered == "A B C"

@patch("random.randint")
@patch("random.choice")
def test_render_template_with_open_token(mock_choice, mock_randint):
    """Test template rendering with {{}} token."""

    # mock random calls to select 2 items
    mock_randint.return_value = 2
    mock_choice.side_effect = ["A", "B"]

    template = "{{}} System Works"
    rendered = generate_description._render_template(template)
    assert rendered == "A B System Works"

@patch("random.randint")
@patch("random.choice")
def test_render_template_with_undetermined_token(mock_choice, mock_randint):
    """Test template rendering with {{?}} token."""

    # One replacement items
    mock_randint.return_value = 1
    mock_choice.return_value = "A"

    template = "{{?}} Gaming"
    rendered = generate_description._render_template(template)
    assert rendered == "A Gaming"

    # No replacement items
    mock_randint.return_value = 0

    template = "{{?}} Gaming"
    rendered = generate_description._render_template(template)
    assert rendered == "Gaming"

@patch("random.sample")
def test_render_template_with_determined_token(mock_sample):
    """Test template rendering with known tokens like {{NOUN}}."""
    mock_sample.side_effect = [["A", "B"], ["C"]]

    template = "{{VERB}} of the {{NOUN}}"
    rendered = generate_description._render_template(template)
    assert rendered == "A B of the C"

@patch("random.choice")
def test_title_generation_with_extended_vocabulary(mock_choice, mock_generator):
    """Test title template filling with generated words."""

    with patch("app.utils.gcs._download_all_model_files"):
        g = generate_description.DescriptionGenerator(MagicMock())

    # Template with one token
    mock_generator().generate.side_effect = ["Ad-numbus", "Jessoor"]
    mock_choice.return_value = "{{NOUN}} Realms"

    title = g.generate_title(enable_extended_vocabulary=True)
    # the first generated word should be discarded as non-alphabetic
    assert title == "Jessoor Realms"


    # Template with multiple tokens; the first token should be replaced
    # by the generated word
    mock_generator().generate.side_effect = ["Ichor"]
    mock_choice.return_value = "{{ADJ}} {{NOUN}}"
    title = g.generate_title(enable_extended_vocabulary=True)

    assert title.startswith("Ichor")
    assert "{{NOUN}}" not in title

def test_number_of_paragraphs_in_config():
    """Test exclusivity of features and subsections in the config:
     * either subsections or features should be enabled
    """
    # since the numbers are randomized, roll n dice rolls and validate counts
    for _ in range(10):
        c = generate_description.create_description_config()

        assert c.num_subsections * c.num_features == 0
        assert max(c.num_subsections, c.num_features) > 0
