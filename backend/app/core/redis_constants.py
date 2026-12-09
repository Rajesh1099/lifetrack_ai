
#Redis Stream that stores email job messages
EMAIL_OUTBOX_STREAM = "email:outbox"  # Redis Stream where email job IDs are published

#Consumer group that allows multiple workers to process messages
EMAIL_OUTBOX_GROUP = "email:workers"  # Consumer group used by email workers
