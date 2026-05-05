"""
mongodb.py — PyMongo helper with connection pooling
=====================================================
Provides get_collection() for raw MongoDB queries.
MongoEngine is the primary ODM (configured in settings.py).
Use this for advanced/raw operations only.
"""

from pymongo import MongoClient
from django.conf import settings
import certifi

_client = None
_database = None


def get_mongodb_client():
    """Get or create a pooled PyMongo client."""
    global _client
    if _client is None:
        _client = MongoClient(
            settings.MONGODB_URI,
            serverSelectionTimeoutMS=5000,
            maxPoolSize=50,
            minPoolSize=10,
            tlsCAFile=certifi.where(),
        )
        _client.admin.command('ping')  # Verify connection on first use
    return _client


def get_database():
    """Get the aldra database instance."""
    global _database
    if _database is None:
        client = get_mongodb_client()
        _database = client[settings.MONGODB_NAME]
    return _database


def get_collection(collection_name):
    """Get a MongoDB collection by name for raw queries."""
    db = get_database()
    return db[collection_name]
