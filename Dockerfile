# Multi-stage build for production
FROM python:3.11-slim as builder

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    gcc \
    libpq-dev \
    curl \
    libmagic1 \
    && rm -rf /var/lib/apt/lists/*

# Create virtual environment
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Install dependencies
COPY requirements/base.txt .
RUN pip install --no-cache-dir -r base.txt

# Copy application 
COPY oics /app/oics/
COPY manage.py /app/
# Production stage
# ... (builder stage remains the same) ...

# Production stage
FROM python:3.11-slim

# Create non-root user
RUN useradd -m -u 1000 -s /bin/bash oics

# Install runtime dependencies
RUN apt-get update && apt-get install -y \
    libpq-dev \
    libmagic1 \
    nginx \
    supervisor \
    && rm -rf /var/lib/apt/lists/*

# Copy virtual environment
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Set Python path to include /app
ENV PYTHONPATH=/app:$PYTHONPATH

# Create app directory
WORKDIR /app

# First copy the oics directory
COPY --from=builder --chown=oics:oics /app/oics /app/oics/

# Then copy manage.py to /app (root directory)
COPY --from=builder --chown=oics:oics /app/oics/manage.py /app/manage.py

# Create directories
RUN mkdir -p /app/media /app/static /app/logs /app/backups \
    && chown -R oics:oics /app

# Copy configuration files
COPY --chown=oics:oics scripts/ /app/scripts/
COPY --chown=oics:oics nginx/ /etc/nginx/
COPY --chown=oics:oics supervisord.conf /etc/supervisor/conf.d/

# Switch to non-root user
USER oics

# Expose ports
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8000/api/health/ || exit 1

# Start command
CMD ["supervisord", "-c", "/etc/supervisor/conf.d/supervisord.conf"]