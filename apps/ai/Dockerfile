FROM python:3.12-slim

WORKDIR /app

# Install system dependencies if any are needed for pgvector/psycopg
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Copy packaging files and application
COPY . .

# Install dependencies
RUN pip install --no-cache-dir .

# The actual application code will be mounted as a volume in docker-compose for dev,


# Expose port
EXPOSE 8000

# Command to run the application with reload enabled for development
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
