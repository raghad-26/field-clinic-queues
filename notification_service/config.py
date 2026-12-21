import os


DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg2://clinic_user:clinic_dev_password@localhost:5432/notification_db"
)

RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "localhost")
RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))
RABBITMQ_USER = os.getenv("RABBITMQ_USER", "clinic_user")
RABBITMQ_PASSWORD = os.getenv(
    "RABBITMQ_PASSWORD",
    "clinic_dev_password"
)

EXCHANGE_NAME = "clinic.events"
QUEUE_NAME = "clinic.notifications"
RETRY_QUEUE_NAME = "clinic.notifications.retry"
DLQ_NAME = "clinic.notifications.dlq"

MAX_RETRY_ATTEMPTS = int(
    os.getenv("NOTIFICATION_MAX_RETRY_ATTEMPTS", "3")
)
RETRY_DELAY_MS = int(
    os.getenv("NOTIFICATION_RETRY_DELAY_MS", "5000")
)

NOTIFICATION_CHANNEL = os.getenv("NOTIFICATION_CHANNEL", "console")
SMTP_HOST = os.getenv("SMTP_HOST", "localhost")
SMTP_PORT = int(os.getenv("SMTP_PORT", "1025"))
SMTP_FROM = os.getenv(
    "SMTP_FROM",
    "clinic-notifications@fieldclinic.local"
)
