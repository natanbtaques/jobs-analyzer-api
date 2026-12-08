"""AWS Lambda entry point (not deployed yet). Settings come from the Lambda environment variables."""

import logging

from mangum import Mangum

from app.main import create_app

logging.getLogger().setLevel(logging.INFO)

# create_app builds its resources eagerly, so the lifespan events Lambda never delivers are not needed
handler = Mangum(create_app(), lifespan="off")
