import logging

from flask import (
    abort,
    Flask,
    jsonify,
    render_template,
    request
)

from app import generate_description


app = Flask(__name__)
app.config.from_prefixed_env()

# Set the logging level to DEBUG if Flask is in debug mode.
if app.debug:
    logger = logging.getLogger("app")
    logger.setLevel(logging.DEBUG)


# Initialize global variables for lazy loading
generator = None


@app.route("/")
def index():
    return render_template("index.html")

@app.route("/_generate")
def generate_game_description():
    """Endpoint for generating a description."""
    # Only respond, if a custom header was set
    if "X-Button-Callback" in request.headers:

        # Instantiate a new generator if one doesn't already exist
        global generator
        if generator is None:
            generator = generate_description.DescriptionGenerator(app.config)

        description = generator()
        return jsonify(description)

    abort(500, "Bad request")
