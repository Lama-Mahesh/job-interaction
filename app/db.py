import os
from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient

# Load variables from .env file (MONGO_URL, DB_NAME, etc.)
load_dotenv()

# MongoDB connection string and database name
MONGO_URL = os.getenv("MONGO_URL", "mongodb://localhost:27017")
DB_NAME   = os.getenv("DB_NAME", "job_interaction")

# Create an async MongoDB client and database handle
client = AsyncIOMotorClient(MONGO_URL)
db = client[DB_NAME]
