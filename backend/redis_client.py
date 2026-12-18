import json

def get_cache(key):
    data = redis_client.get(key)
    if data:
        return json.loads(data)
    return None

def set_cache(key, data, expiration=60):
    redis_client.setex(
        key,
        expiration,
        json.dumps(data, default=str)
    )