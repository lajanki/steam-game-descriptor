# steam-game-descriptor

A Flask based webapp for generating random game descriptions modeled after Steam store. 

## About
A [Markov Chain](https://en.wikipedia.org/wiki/Markov_chain) based text generator trained on a random sample of [Steam store](https://store.steampowered.com/) game descriptions.

In short, a Markov model based text generator splits the training data as ngrams and generates a sequence of words such that every consecutive of _n_ words generated exists somewhere in the training data. In Python terms, the model is a simple dictionary mapping _n-1_ consecutive words to a list of their successors. 

The application consists of three parts:
 1. **parsing for training data**  
    The official [Steamworks API](https://partner.steamgames.com/doc/webapi/ISteamApps) does not support fetching application descriptions. Instead the undocumented API [store.steampowered.com/api](https://store.steampowered.com/api) is used. The community Wiki: [https://wiki.teamfortress.com/wiki/User:RJackson/StorefrontAPI](https://wiki.teamfortress.com/wiki/User:RJackson/StorefrontAPI) has a reference of the its endpoints.

    This API is rate limited (possibly to 200 requests per 5 minute window) and when it comes to descriptions only supports making single requests at a time. To work wihtin these limits, only a small sample of all available Steam apps is used in the training and that sample is slowly fetched via multiple requests.

    For each accepted app, up to 100 English reviews are also fetched using
    [IUserReviewsService.GetAppReviews](https://partner.steamgames.com/doc/webapi/IUserReviewsService#GetAppReviews).
    Review bodies are stored separately by recommendation (positive or negative).
    Anonymous review requests have a shared rate limit; HTTP errors are reported by the parsing job.
    Apps without returned reviews are still saved. A completely empty response is logged
    as a warning because it does not confirm whether reviews exist.

 1. **training the model**  
    Model training is a simple matter of mapping every sequence of _n-1_ words to their successors. The model is serialized to a Google Cloud Storage bucket for later usage and retrained regularly.

    Review bodies train separate `review_positive.pkl` and `review_negative.pkl` models.
    Older snapshots without reviews remain usable. If there is insufficient text for
    either model, training logs a warning and leaves any existing model unchanged.

 1. **text generation**  
    The user facing side of the webapp. This involves fetching the model and querying it for a sequence of words:

![Webapp flows](./overview.drawio.png)

 
Hosted on Google Cloud Run.


## Running locally
The project is managed using `uv`.

To setup a development environment with dependencies, run
```shell
uv sync
```

Then, run in localhost with
```shell
uv run flask --app app.views:app run --debug
```

Backend endpoints for parsing new training content as well as training new models are
secured with OIDC authentication. Requests are accepted with the correct authentication
headers.

For instance, to parse new content run:
```shell
token=$(gcloud --project webhost-common auth print-identity-token \
  --impersonate-service-account="job-trigger@webhost-common.iam.gserviceaccount.com" \
  --audiences="https://game-descriptor-232474345248.europe-north1.run.app" \
  --include-email)

curl -X POST "127.0.0.1:5000/_parse_descriptions?batch_size=10" -H "Authorization: Bearer $token"
```
This sends a valid token along with the request.

> [!NOTE]
> In most cases it's easier to run the maintenance tasks locally without Flask application context,
see below.


### Running locally in production mode
When run locally, training data is loaded from a dedicated dev bucket in Cloud Storage.
To run the app locally against production backend, override the environment with
```shell
uv run flask -e vars.prod.env --app app.views:app run --debug
```

### Enable semantic context similarity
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
| `show-model-stats` | Show performance statistics for the current description model. |
| `train`            | Train new models and store to Cloud Storage bucket.            |
| `create-pos-map`   | Download nltk part-of-speech map as JSON file. Requires additional nltk library setup. |


To execute these tasks from the root folder, run with something like:
```shell
uv run flask --app app.cli:app task demo
```


## Unit tests
Unit tests can be run from the root folder with
```shell
uv run pytest
```

## Deploy to Google Cloud Run
Deployed as a Google Cloud Run service through GitHub Actions workflow.