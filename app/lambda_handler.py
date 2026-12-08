"""AWS Lambda entry point. Settings come from the Lambda environment variables."""

import logging

from mangum import Mangum

from app.main import create_app

logging.getLogger().setLevel(logging.INFO)

handler = Mangum(create_app(), lifespan="off")
