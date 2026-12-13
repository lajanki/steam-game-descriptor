import json
from unittest.mock import Mock, patch

import pytest
import requests

with patch("google.cloud.storage.Client"):
    from app import parser


def store_data(**overrides):
    data = {
        "name": "Example", "type": "game", "steam_appid": 10,
        "detailed_description": "<p>Description</p>",
        "pc_requirements": [], "mac_requirements": [], "linux_requirements": [],
        "ratings": None,
    }
    data.update(overrides)
    return data


def test_upload_batch_collects_reviews_by_recommendation():
    app_response = Mock()
    app_response.json.return_value = {
        "10": {"success": True, "data": store_data()}
    }
    review_response = Mock()
    review_response.json.return_value = {"response": {"reviews": [
        {"review": "  A great game!\nPlay it.  ", "voted_up": True, "author": {"steamid": "123"}},
        {"review": "Not for me.", "voted_up": False},
        {"review": "  ", "voted_up": False},
    ]}}
    session = Mock()
    session.get.side_effect = [app_response, review_response]

    with patch.object(parser, "get_app_id_batch", return_value=[10]), \
         patch.object(parser.requests, "Session") as session_class, \
         patch.object(parser.gcs, "upload_to_gcs") as upload:
        session_class.return_value.__enter__.return_value = session
        parser.upload_description_batch(1)

    assert session.get.call_args_list[0].args == (parser.API_ENDPOINT,)
    assert session.get.call_args_list[0].kwargs["params"] == {"appids": 10}
    assert session.get.call_args_list[1].args == (parser.REVIEWS_API_ENDPOINT,)
    assert json.loads(session.get.call_args_list[1].kwargs["params"]["input_json"]) == {
        "appid": 10, "languages": ["english"], "num_per_page": 100
    }
    snapshot = json.loads(upload.call_args.args[0])
    assert snapshot == {
        "detailed_description": "Description",
        "requirements": {},
        "ratings": [],
        "metadata": {"source": f"{parser.API_ENDPOINT}?appids=10"},
        "reviews": {
            "positive": ["A great game!\nPlay it."],
            "negative": ["Not for me."],
        },
    }
    app_response.raise_for_status.assert_called_once()
    review_response.raise_for_status.assert_called_once()


def test_fetch_reviews_returns_unformatted_data():
    data = {"reviews": [{"review": "  A review  ", "voted_up": True}]}
    response = Mock()
    response.json.return_value = {"response": data}
    session = Mock()
    session.get.return_value = response
    assert parser.get_app_reviews(session, 10) == data


@pytest.mark.parametrize("result", [
    {"success": False},
    {"success": True, "data": store_data(detailed_description="")},
    {"success": True, "data": store_data(type="movie")},
    {"success": True, "data": store_data(supported_languages="french")},
])
def test_ineligible_apps_do_not_fetch_reviews_or_upload(result):
    response = Mock()
    response.json.return_value = {"10": result}
    session = Mock()
    session.get.return_value = response
    with patch.object(parser, "get_app_id_batch", return_value=[10]), \
         patch.object(parser.requests, "Session") as session_class, \
         patch.object(parser.gcs, "upload_to_gcs") as upload:
        session_class.return_value.__enter__.return_value = session
        parser.upload_description_batch(1)
    session.get.assert_called_once_with(parser.API_ENDPOINT, params={"appids": 10})
    upload.assert_not_called()


def test_store_http_error_is_not_silenced():
    response = Mock()
    response.raise_for_status.side_effect = requests.HTTPError("rate limited")
    session = Mock()
    session.get.return_value = response
    with pytest.raises(requests.HTTPError, match="rate limited"):
        parser.get_app_data(session, 10)


def test_review_http_error_is_not_silenced():
    response = Mock()
    response.raise_for_status.side_effect = requests.HTTPError("rate limited")
    session = Mock()
    session.get.return_value = response
    with pytest.raises(requests.HTTPError, match="rate limited"):
        parser.get_app_reviews(session, 10)


@pytest.mark.parametrize("response_data", [
    {"query_summary": {"num_reviews": 0}, "cursor": "*", "total_matching": 0},
    {},
    {"query_summary": {"num_reviews": 0}, "reviews": []},
])
def test_upload_batch_with_no_reviews(response_data):
    app_response = Mock()
    app_response.json.return_value = {
        "10": {"success": True, "data": store_data()}
    }
    review_response = Mock()
    review_response.json.return_value = {"response": response_data}
    session = Mock()
    session.get.side_effect = [app_response, review_response]

    with patch.object(parser, "get_app_id_batch", return_value=[10]), \
         patch.object(parser.requests, "Session") as session_class, \
         patch.object(parser.gcs, "upload_to_gcs") as upload:
        session_class.return_value.__enter__.return_value = session
        parser.upload_description_batch(1)

    assert json.loads(upload.call_args.args[0])["reviews"] == {"positive": [], "negative": []}


def test_missing_review_list_with_nonzero_count_is_an_error():
    with pytest.raises(ValueError, match="10"):
        parser.format_snapshot(store_data(), {"query_summary": {"num_reviews": 2}}, 10)


def test_description_parsing_on_html_tags():
    """Are html tags remoevd and whitespace added between where a newline would be originalyl rendered?"""
    ## Simple example with headers and emphasis tags
    html = '<h2 class="bb_tag"><strong>INTRODUCTION</strong></h2><strong>Fight against all odds and repel an entire army from the great city of Itenbaal! \
    </strong><br><br>Without warning, an experimental battalion composed entirely of humadroids went haywire during a sandstorm and turned on their \
    very own place of creation.'
    
    expected = 'INTRODUCTION Fight against all odds and repel an entire army from the great city of Itenbaal! \
    Without warning, an experimental battalion composed entirely of humadroids went haywire during a sandstorm and turned on their \
    very own place of creation.'

    # Compare word list to avoid whitespace differences
    assert parser._html_string_to_text(html).split() == expected.split()

    ## More tag filtering with an img src reference
    html = '</strong><br><br>Newgame+ is more than just a higher difficulty, more vicous enemies and boss encounters awaits you ahead! \
    <br><br><img src="https://cdn.akamai.steamstatic.com/steam/apps/359970/extras/Encounter.png?t=1608617814" />'
    
    expected = 'Newgame+ is more than just a higher difficulty, more vicous enemies and boss encounters awaits you ahead!'

    assert parser._html_string_to_text(html).split() == expected.split()

def test_description_parsing_with_whitespacing():
    """Is a whitespace added between sentences where a linebreak was originally rendered?"""
    html = 'low-maintenance as possible!<br><br><i>Which makes the current situation much worse. </i><br>'
    expected = 'low-maintenance as possible! Which makes the current situation much worse.'

    assert parser._html_string_to_text(html).split() == expected.split()

def test_description_parsing_on_special_tokens():
    """Are Twitter handles and other blacklisted tokens filtered?"""
    text = "<p>Wes Smith of Juice Recordings, San DiegoFollow us on fb.com/playrise and Twitter @PlayriseDigitalMore \
    information at the Playrise Digital website www.playrisedigital.com *Please adhere to the laws and age</p>"
    
    expected = "Wes Smith of Juice Recordings, San DiegoFollow us on and Twitter \
    information at the Playrise Digital website *Please adhere to the laws and age"

    assert parser._html_string_to_text(text).split() == expected.split()

def test_description_parsing_on_regular_string():
    """html parsing should have no effect on regular string."""
    text = 'Fight against all odds and repel an entire army from the great city of Itenbaal! \
    Without warning, an experimental battalion composed entirely of humadroids went haywire during a sandstorm and turned on their \
    very own place of creation.'

    assert parser._html_string_to_text(text).split() == text.split()

def test_requirements_parsing():
    """Test system requirement extraction on html strings."""
    ## pc_requirements only; minimum and recommended
    data = {
        "pc_requirements": {
            "minimum":"""
            <strong>Minimum:</strong><br>
            <ul class="bb_ul">
                <li><strong>OS *:</strong> Windows 7/8.1/10 (64-bit versions)<br></li>
                <li><strong>Processor:</strong> Intel Core i5-2400/AMD FX-8320 or better<br></li>
                <li><strong>Memory:</strong> 8 GB RAM<br></li>
                <li><strong>Graphics:</strong> NVIDIA GTX 670 2GB/AMD Radeon HD 7870 2GB or better<br></li>
                <li><strong>Storage:</strong> 55 GB available space<br></li>
                <li><strong>Additional Notes:</strong> Requires Steam activation and broadband internet connection for Multiplayer and SnapMap</li>
            </ul>""",
            "recommended":"""
                <strong>Recommended:</strong><br>
                <ul class="bb_ul">
                    <li><strong>OS *:</strong> Windows 7/8.1/10 (64-bit versions)<br></li>
                    <li><strong>Processor:</strong> Intel Core i7-3770/AMD FX-8350 or better<br></li>
                    <li><strong>Memory:</strong> 8 GB RAM<br></li><li><strong>Graphics:</strong> NVIDIA GTX 970 4GB/AMD Radeon R9 290 4GB or better<br></li>
                    <li><strong>Storage:</strong> 55 GB available space<br></li>
                    <li><strong>Additional Notes:</strong> Requires Steam activation and broadband internet connection for Multiplayer and SnapMap</li>
                </ul>""",
        },
        "mac_requirements": [],
        "linux_requirements": [],
    }

    expected = {
        "OS": {"Windows 7/8.1/10 (64-bit versions)"},
        "Processor": {
            "Intel Core i5-2400/AMD FX-8320 or better",
            "Intel Core i7-3770/AMD FX-8350 or better",
        },
        "Memory": {"8 GB RAM"},
        "Graphics": {
            "NVIDIA GTX 670 2GB/AMD Radeon HD 7870 2GB or better",
            "NVIDIA GTX 970 4GB/AMD Radeon R9 290 4GB or better",
        },
        "Storage": {"55 GB available space"},
        "Additional Notes": {
            "Requires Steam activation and broadband internet connection for Multiplayer and SnapMap"
        },
    }

    ## More complex example; minimum requirements for multiple OS
    data = {
        "pc_requirements": {
            "minimum": """
                <strong>Minimum:</strong><br>
                <ul class="bb_ul">
                    <li><strong>OS *:</strong> Windows 7/8 64 bit or higher<br></li>
                    <li><strong>Processor:</strong> Intel Core2 Duo or better<br></li>
                    <li><strong>Memory:</strong> 4 GB RAM<br></li><li><strong>Graphics:</strong> DirectX 10.1 compatible 512 MB<br></li>
                    <li><strong>DirectX:</strong> Version 11<br></li><li><strong>Storage:</strong> 700 MB available space<br></li>
                    <li><strong>Sound Card:</strong> DirectX 9.0c compatible<br></li>
                    <li><strong>Additional Notes:</strong> Mouse recommended. Passing can be difficult with the touch pad on some laptops.</li>
                </ul>"""
        },
        "mac_requirements": {
            "minimum": """
                <strong>Minimum:</strong><br>
                <ul class="bb_ul">
                    <li><strong>OS:</strong> Mac OS X 10.6<br></li>
                    <li><strong>Processor:</strong> Quad core Intel or AMD processor, 2.5 GHz +<br></li>
                    <li><strong>Memory:</strong> 4 GB RAM</li>
                </ul>"""
        },
        "linux_requirements": {
            "minimum": """
                <strong>Minimum:</strong><br>
                <ul class="bb_ul">
                    <li><strong>Processor:</strong> Quad core Intel or AMD processor, 2.5 GHz +<br></li>
                    <li><strong>Memory:</strong> 4 GB RAM</li>
                </ul>"""
        },
    }

    expected = {
        "OS": {"Mac OS X 10.6", "Windows 7/8 64 bit or higher"},
        "Processor": {
            "Intel Core2 Duo or better",
            "Quad core Intel or AMD processor, 2.5 GHz +",
        },
        "Memory": {"4 GB RAM"},
        "Graphics": {"DirectX 10.1 compatible 512 MB"},
        "DirectX": {"Version 11"},
        "Storage": {"700 MB available space"},
        "Sound Card": {"DirectX 9.0c compatible"},
        "Additional Notes": {
            "Mouse recommended. Passing can be difficult with the touch pad on some laptops."
        },
    }

    assert parser._extract_requirements(data) == expected

def test_ratings_parsing():
    """Test ratings parsing to a list."""

    # Valid rating providers
    data = {
        "ratings": {
            "esrb": {
                "rating": "m",
                "use_age_gate": "true",
                "required_age": "17",
                "descriptors": "Intense Violence\r\nBlood and Gore\r\nNudity\r\nMature Humor\r\nStrong Language\r\nStrong Sexual Content\r\nUse of Drugs and Alcohol"
            },
            "kgrb": {
                "rating": "18",
                "use_age_gate": "true",
                "required_age": "18",
                "descriptors": "Game Descriptive: Sexual Content, Violence, Inappropriate Language, Drug, Crime, Gambling \r\n\r\nTitle Name:"
            },
            "pegi": {
                "rating": "18",
                "descriptors": "Violence\r\nOnline Play,\r\nStrong Language",
                "use_age_gate": "true",
                "required_age": "17"
            },
            "usk": {
                "rating": "18",
                "use_age_gate": "true",
                "required_age": "17"
            }
        }
    }

    expected = [
        "Intense Violence Blood and Gore Nudity Mature Humor Strong Language Strong Sexual Content Use of Drugs and Alcohol",
        "Violence Online Play, Strong Language",
        "Game Descriptive: Sexual Content, Violence, Inappropriate Language, Drug, Crime, Gambling   Title Name:"
    ]

    assert parser._extract_content_rating(data) == expected

    # Missing ratings
    data = {
        "ratings": None
    }
    assert parser._extract_content_rating(data) == []

    # No valid providers
    data = {
        "ratings": {
            "foo": {
                "descriptors": "Intense Violence\r\nBlood and Gore"
            },
            "bar": {
                "descriptors": "Game Descriptive: Sexual Content"
            }
        }
    }

    assert parser._extract_content_rating(data) == []
