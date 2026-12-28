from app.core.observability import configure_logging
from app.events.rabbitmq import run_dispatcher

configure_logging()
run_dispatcher()
