# steam-game-descriptor

A Flask based webapp for generating random game descriptions modeled after Steam store. 

## About
A [Markov Chain](https://en.wikipedia.org/wiki/Markov_chain) based text generator trained on a random sample of [Steam store](https://store.steampowered.com/) game descriptions.

In short, a Markov model based text generator splits the training data as ngrams and generates a sequence of words such that every consecutive of _n_ words generated exists somewhere in the training data. In Python terms, the model is a simple dictionary mapping _n-1_ consecutive words to a list of their successors. 

The application consists of three parts:
 1. **Parsing for training data**  
    The official [Steamworks API](https://partner.steamgames.com/doc/webapi/ISteamApps) does not support fetching application descriptions. Instead the undocumented API [store.steampowered.com/api](https://store.steampowered.com/api) is used. The community Wiki: [https://wiki.teamfortress.com/wiki/User:RJackson/StorefrontAPI](https://wiki.teamfortress.com/wiki/User:RJackson/StorefrontAPI) has a reference of the its endpoints.

    This API is rate limited (possibly to 200 requests per 5 minute window) and when it comes to descriptions only supports making single requests at a time. To work wihtin these limits, only a small sample of all available Steam apps is used in the training and that sample is slowly fetched via multiple requests.

    For each accepted app, up to 100 English reviews are also fetched using
    [IUserReviewsService.GetAppReviews](https://partner.steamgames.com/doc/webapi/IUserReviewsService#GetAppReviews).
    Review bodies are stored separately by recommendation (positive or negative).
    Anonymous review requests have a shared rate limit; HTTP errors are reported by the parsing job.
    Apps without returned reviews are still saved. A completely empty response is logged
    as a warning because it does not confirm whether reviews exist.

 1. **Training the model**  
    Model training is a simple matter of mapping every sequence of _n-1_ words to their successors. The model is serialized to a Google Cloud Storage bucket for later usage and retrained regularly.

 1. **Text generation**  
    The user facing side of the webapp. This involves fetching the models and querying them for sequences of words.

```mermaid
flowchart LR
    scheduler["Cloud Scheduler"]
    openai["OpenAI images API"]
    browser(["User browser"])

    subgraph sources["Training sources"]
        store["Steam store API"]
        reviews["Steam reviews API"]
        static["Bundled features and taglines"]
    end

    subgraph jobs["Cloud Run jobs"]
        parse["Parse descriptions"]
        train["Train models"]
        images["Generate images"]
    end

    subgraph data["Cloud Storage"]
        snapshots[("Training snapshots")]
        models[("Trained models")]
        screenshots[("Generated images")]
    end

    service["Cloud Run web service"]
    scheduler --> parse
    scheduler --> train
    scheduler --> images
    store -->|Store data| parse
    reviews -->|Reviews| parse
    parse -->|JSON| snapshots
    snapshots --> train
    static --> train
    train -->|Markov models| models
    images -->|Image prompts| openai
    openai -->|Images| images
    images --> screenshots
    models -->|Load models| service
    screenshots -->|List image URLs| service
    browser -->|Generate request| service
    service -->|Description, reviews and image URLs| browser
    screenshots -->|Image content| browser

    classDef external stroke-dasharray: 2 3
    class store,reviews,openai external
```

 
Hosted on Google Cloud Run.


## Running locally
The project requires Python 3.11.5 or newer and is managed using `uv`.

To setup a development environment with dependencies, run
```shell
uv sync
```

Then, run in localhost with
```shell
uv run flask --app app.views:app run --debug
```

Parsing, training, and image generation can be run locally as CLI tasks, see below. 


### Running locally in production mode
When run locally, training data is loaded from a dedicated dev bucket in Cloud Storage.
To run the app locally against production backend, override the environment with
```shell
uv run flask -e vars.prod.env --app app.views:app run --debug
```

### Enabling semantic context similarity
By default text generation is based on selecting a random successor from the model for each word generated.
An optional semantic context can be enabled in which the most similar word is chosen if there are multiple
to choose from.

This is implemented via [spaCy](https://spacy.io/) NLP library, but does introduce a delay on text generation.
To enable, install with the optional spaCy dependencies:
```shell
uv sync --extra spacy
```

Then, run with the `FLASK_ENABLE_SEMANTIC_CONTEXT` environment variable set:
```shell
FLASK_ENABLE_SEMANTIC_CONTEXT=1 uv run flask --app app.views:app run --debug
```


### Local maintenance tasks
Certain maintenance tasks can be run locally without the webserver context.
These include:

| Command              | Description                                                  |
|------------------- |----------------------------------------------------------------|
| `demo`             | Generate a sample game description in JSON format.             |
| `show-model-stats` | Write structural statistics for all stored models to `model-stats.txt`. |
| `train`            | Train new models and store to Cloud Storage bucket.            |
| `parse`            | Fetch and store training descriptions; accepts `--batch-size` (default 200). |
| `generate-image`   | Generate images and upload them to Cloud Storage; requires `OPENAI_API_KEY`. |
| `create-pos-map`   | Download nltk part-of-speech map as JSON file. Requires additional nltk library setup. |


To execute these tasks from the root folder, run with something like:
```shell
uv run python -m app.cli demo
```

For example, `uv run python -m app.cli parse --batch-size 10` fetches
a small batch. These tasks use the configured Cloud Storage bucket.

Running against production state is possible with something like
```shell
uv run --env-file vars.prod.env python -m app.cli show-model-stats
```

## Unit tests
Unit tests can be run from the root folder with
```shell
uv run pytest
```

## Deploy to Google Cloud Run
The GitHub Actions workflow builds the Dockerfile, pushes the image to Artifact
Registry, and deploys a Cloud Run service and separate parse, training, and image
generation jobs from it.

Background task scheduling is managed manually, see [infra.md](./infra.md) 