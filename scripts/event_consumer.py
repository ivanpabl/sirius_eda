import argparse

from app.core.observability import configure_logging
from app.events.consumers import consume_forever

parser = argparse.ArgumentParser()
parser.add_argument("consumer", choices=("kitchen", "delivery", "saga", "cancelled"))
args = parser.parse_args()
configure_logging()
consume_forever(args.consumer)
