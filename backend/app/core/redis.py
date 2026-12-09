'''
Redis is an in-memory data store that stores and retrieves data very quickly, usually using RAM instead of reading from a disk database every time.

Think of it as a very fast temporary storage system.
Simple example
Imagine PostgreSQL is your permanent storage cupboard and Redis is your quick-access desk.
- PostgreSQL: Stores permanent data, such as users and email jobs.
- Redis: Holds jobs that need to be processed quickly.
- Background worker: Picks up those jobs and performs the work.

Uses:
Caching: Store frequently accessed data.
Message queues: Distribute background jobs.
Rate limiting: Restrict excessive API requests.
Session storage: Store temporary user-session data.
Real-time applications: Support fast communication.
'''

from redis.asyncio import Redis  # Import the asynchronous Redis client

from app.core.config import settings  # Import application settings

'''
Redis.from_url() creates a client and connection pool. It does not necessarily establish a network connection immediately.
decode_responses=True means Redis responses are returned as Python strings rather than bytes.
'''

redis_client = Redis.from_url(  # Create a Redis client using the configured URL
    settings.REDIS_URL,  # Read the Redis connection URL from .env
    decode_responses=True,  # Return strings instead of bytes
    socket_timeout=10,  # Allow Redis operations to wait up to 10 seconds
)


async def get_redis() -> Redis:  # Provide the Redis client to application code
    return redis_client  # Return the shared Redis client