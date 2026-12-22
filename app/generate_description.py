# Generate a randomized game description with a title and a list of features.

import dataclasses
import logging
import random
import re
import string
from types import SimpleNamespace

from app import model_specs
from app.generator import generator
from app.utils import gcs, common, data_files


logger = logging.getLogger("app")
screenshot_pool = None

class DescriptionGenerator():
	"""Generates formatted game description consisting of multiple items:
	 * a title
	 * >= 1 main description paragraphs
	 * >= 0 sub sections with titles
	 * >= 0 bullet point list of features
	 * randomly selected tags
	 * developer name
	 * 0-4 randomly selected positive or negative reviews
	"""

	def __init__(self, context_config):
		"""Create generators for each description component.
		Model content is expected to be available in Cloud Storage.

		Args:
			context_config (dict): additional context to provide to the generator
		"""
		model_data = gcs._download_all_model_files()

		# Helper function to create a Generator instance with its identity
		def create_generator(key):
			return generator.Generator(model_data[key + ".pkl"], name=key)

		self.generators = SimpleNamespace(
			description=create_generator("description"),
			names=create_generator("names"),
			feature=create_generator("feature"),
			tagline=create_generator("tagline"),
			review_positive=create_generator("review_positive"),
			review_negative=create_generator("review_negative"),

			system_requirements=SimpleNamespace(
				os=create_generator("requirements_OS"),
				processor=create_generator("requirements_Processor"),
				memory=create_generator("requirements_Memory"),
				graphics=create_generator("requirements_Graphics"),
				storage=create_generator("requirements_Storage"),
				sound_card=create_generator("requirements_Sound_Card"),
				additional_notes=create_generator("requirements_Additional_Notes")
			)
		)

		self.ENABLE_SEMANTIC_CONTEXT = context_config.get("ENABLE_SEMANTIC_CONTEXT", False)
		if self.ENABLE_SEMANTIC_CONTEXT:
			logger.info("Semantic context enabled for description generation.")

	def __call__(self):
		"""Generate a description with random number of paragraphs and content types."""
		# Randomize a new content config for each run
		config = create_description_config()
		logger.debug(config)

		seeds = data_files.SEEDS
		tags = common.select_tags()

		description = []

		# Generate n paragraphs as main content
		paragraphs = []
		for _ in range(config.num_paragraphs):
			size = int(abs(random.gauss(15, 3)))
			seed = random.choice(seeds["text"])

			# Use the genre as context for the description if enabled
			context = tags.genre if self.ENABLE_SEMANTIC_CONTEXT else None
			paragraphs.append(
				self.generators.description.generate(
					seed=seed,
					size=size,
					complete_sentence=True,
					context=context
				)
			)

		description.append({
			"title": self.generate_title(enable_extended_vocabulary=config.extended_title),
			"content": "\n\n".join(paragraphs)
		})

		# Repeat for sub sections if included in the config;
		# 1 paragraph per section
		for _ in range(config.num_subsections):
			seed = random.choice(seeds["headers"])
			header = self.generators.description.generate(
				seed=seed, size=3, continue_until_valid=True
			)
			header = string.capwords(header.rstrip("."))
			
			self.generators.description.ff_to_next_sentence()
			size = int(abs(random.gauss(15, 3)))
			context = header if self.ENABLE_SEMANTIC_CONTEXT else None

			paragraph = self.generators.description.generate(
				size=size,
				complete_sentence=True,
				context=context
			)

			description.append({
				"title": header,
				"content": paragraph
			})

		# List of features
		features = []
		for _ in range(config.num_features):
			# set a shorthish upper bound
			size = min(int(abs(random.gauss(12, 4))), 22)
			features.append(
				self.generators.feature.generate(size=size, complete_sentence=True)
			)

		# Tagline
		tagline = ""
		if config.tagline:
			tagline = self.generators.tagline.generate(size=4, complete_sentence=True)

		# System requirements;
		# use a list to guarentee ordering
		system_requirements = [
			{
				"name": "OS",
				"value": self.generators.system_requirements.os.generate(
					size=abs(random.gauss(4, 2))
				)
			},
			{
				"name": "Processor",
				"value": self.generators.system_requirements.processor.generate(
					size=abs(random.gauss(9, 4))
				)
			},
			{
				"name": "Memory",
				"value": self.generators.system_requirements.memory.generate(
					size=min(abs(random.gauss(5, 4)), 10)
				)
			},
			{
				"name": "Graphics",
				"value": self.generators.system_requirements.graphics.generate(
					size=min(abs(random.gauss(9, 4)), 20)
				)
			},
			{
				"name": "Storage",
				"value": self.generators.system_requirements.storage.generate(
					size=abs(random.gauss(4, 2))
				)
			}
		]

		# add other categories only if specified in the config
		if config.system_requirements.sound_card:
			system_requirements.append(
				{
					"name": "Sound Card",
					"value": self.generators.system_requirements.sound_card.generate(
						size=abs(random.gauss(4, 2))
					)
				}
			)

		if config.system_requirements.additional_notes:
			system_requirements.append(
				{
					"name": "Additional Notes",
					"value": self.generators.system_requirements.additional_notes.generate(
						size=abs(random.gauss(9, 4)),
						continue_until_valid=True
					)
				}
			)


		# Screenshot
		global screenshot_pool
		# Lazy load the screenshot pool on first use
		if screenshot_pool is None:
			screenshot_pool = gcs.list_image_bucket()

		screenshots = select_screenshots(screenshot_pool, tags)

		description_model = model_specs.GameDescription(
			description=description,
			features=features,
			tagline=tagline,
			tags=tags,
			developer=generate_developer(),
			system_requirements=system_requirements,
			screenshots=[s.public_url for s in screenshots],
			reviews=self.generate_reviews(config.review_sentiments)
		)

		# Return a json serializable dict
		return dataclasses.asdict(description_model)

	def generate_reviews(self, sentiments: list[model_specs.ReviewSentiment]):
		"""Generate review text for the sentiments chosen in the config.
		Args:
			sentiments (list): the list of review sentiments to generate
		Returns:
			list[model_specs.GeneratedReview]: the list of generated reviews
		"""
		reviews = []
		for sentiment in sentiments:
			review_generator = (
				self.generators.review_positive if sentiment == "positive"
				else self.generators.review_negative
			)
			reviews.append(model_specs.GeneratedReview(
				sentiment=sentiment,
				text=review_generator.generate(size=25, complete_sentence=True),
			))
		return reviews

	def generate_title(self, enable_extended_vocabulary=False):
		"""Generate a title.

		A title is a rendered template using either POS tagged words
		or generated words.

		Args:
			enable_extended_vocabulary (boolean): whether to include generated
				words to the title
		Return:
			the title
		"""
		template = random.choice(data_files.TITLE_TEMPLATES).rstrip()

		if enable_extended_vocabulary:
			size = max(5, int(abs(random.gauss(6, 2.5))))
			# generate a word until we get one with alphabethic only characters
			for _ in range(10):
				word = self.generators.names.generate(size=size).replace(" ", "")
				if re.match(r"^[a-zA-Z]*$", word):
					break

			# replace the first token with the word
			m = re.search(r"{{[A-Z]+}}", template)
			template = template.replace(m.group(), word)

		return _render_template(template).strip("- ").title()

def create_description_config():
	"""Create a randomized description config for what the generated content
	should include.
	
	Main content should include either:
		* main paragraph(s) and a number of subsections with headers, or
		* main paragraph(s) and a list of features
	
	Optional system requirements include a sound card and additional notes.

	Return:
		a DescriptionConfig instance
	"""
	# randomly determine whether to add a list of features or subsections
	num_features = random.randint(2,5) if random.randint(0,1) else 0
	num_subsections = random.randint(1,2) if num_features == 0 else 0
	num_reviews = random.choices(range(5), weights=(2, 3, 4, 3, 1), k=1)[0]
	review_sentiments = [
		random.choice(("positive", "negative")) for _ in range(num_reviews)
	]

	return model_specs.DescriptionConfig(
		extended_title=random.randint(0,1),
        num_paragraphs=random.randint(1,2),
        num_features=num_features,
        num_subsections=num_subsections,
        tagline=random.randint(0,1),
		review_sentiments=review_sentiments,
        system_requirements=model_specs._SystemRequirementsConfig(
            sound_card=random.random() > 0.75,
			additional_notes=random.random() > 0.75
		)
    )

def _render_template(template):
	"""Fill a POS tagged template string.

	Uses a static POS map extracted from nltk corpus.
	Template tags in the input can be either:
	  * undetermined, such as "{{}} Software",
	  	where 1-2 nouns and adjectives is randomly chosen, or
	  * determined, such as {{NOUN}}ware, where a noun is chosen
	Additionally, a {{?}} token will be filled with randomly selected tag

	Args:
		template (str): the template to fill
	Return
		the rendered template
	"""
	pos_map = data_files.POS_MAP
	VALID_TAGS = ["NOUN", "ADJ", "VERB", "ADV"]

	# empty token; select 1-n random tags
	if "{{}}" in template:
		k = random.randint(1,2)
		# select random tags with replacement
		tags = random.choices(VALID_TAGS, k=k)

		# select 1 word from each tag
		new_words = []
		for tag in tags:
			word = random.choice(pos_map[tag])
			new_words.append(word)

		template = template.replace("{{}}", " ".join(new_words))

	# ?; select 0-1 random tags
	if "{{?}}" in template:
		k = random.randint(0,1)
		tags = random.choices(VALID_TAGS, k=k)

		if not tags:
			word = ""
		else:
			word = random.choice(pos_map[tags[0]])

		template = template.replace("{{?}}", word).strip()

	# otherwise extract the tag from the token and fill accordingly
	for tag_template in re.findall("{{[A-Z]+}}", template):
		tag = tag_template[2:-2]  # tag name within {{ }}

		k = random.randint(1,2)
		new_words = random.sample(pos_map[tag], k)
		template = template.replace(tag_template, " ".join(new_words))

	return template

def generate_developer():
	"""Generate a developer name by filling a random developer template.

	Return:
		the rendered developer name
	"""
	template = random.choice(data_files.DEVELOPER_TEMPLATES).rstrip()
	return _render_template(template).strip("- ").title()

def select_screenshots(screenshot_pool, tags):
	"""Select screenshots from the screenshot pool matching given tags.
	
	Args:
		screenshot_pool (list): a list of image blobs
		tags (TagSet): content tags

	Return:
		a list of image blobs. The first item is an artwork blob (if available),
		the rest are screenshots.
	"""
	matching_full_blobs = [b for b in screenshot_pool if f"{tags.genre}/{tags.context[0]}" in b.name]
	matching_genre_blobs = [b for b in screenshot_pool if f"{tags.genre}/" in b.name]

	if matching_full_blobs:
		logger.debug("Found matching screenshots.")
		screenshot_blobs = matching_full_blobs
	elif matching_genre_blobs:
		logger.debug("Found matching screenshots for the genre.")
		screenshot_blobs = matching_genre_blobs
	else:
		logger.debug("No matching screenshots found.")
		return []

	# Split the blobs into 1 artwork and 1-n screenshots
	artwork_blobs = [b for b in screenshot_blobs if "/art/" in b.name]
	screenshot_blobs = [b for b in screenshot_blobs if "/art/" not in b.name]

	SIZE = min(random.randint(1,2), len(screenshot_blobs))
	screenshots = random.sample(screenshot_blobs, SIZE)
	if artwork_blobs:
		logger.debug("Found matching artwork.")
		screenshots = [random.choice(artwork_blobs)] + screenshots

	return screenshots
