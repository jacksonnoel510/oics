#!/bin/bash
# Backup script for OICS

set -e

TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
BACKUP_DIR="/var/backups/oics"
DEPLOY_DIR="$(cd "$(dirname "$0")/.." && pwd)"

# Create backup directory
mkdir -p "$BACKUP_DIR"

echo "📦 Starting OICS Backup: $TIMESTAMP"

# Backup database
echo "💾 Backing up database..."
docker-compose exec -T postgres pg_dump -U oics_user oics_db > "$BACKUP_DIR/db_$TIMESTAMP.sql"

# Backup media files
echo "🖼️  Backing up media files..."
tar -czf "$BACKUP_DIR/media_$TIMESTAMP.tar.gz" -C "$DEPLOY_DIR/media" .

# Backup configuration
echo "⚙️  Backing up configuration..."
tar -czf "$BACKUP_DIR/config_$TIMESTAMP.tar.gz" \
    "$DEPLOY_DIR/.env" \
    "$DEPLOY_DIR/docker-compose.yml" \
    "$DEPLOY_DIR/nginx/"

# Create complete backup
echo "📁 Creating complete backup..."
tar -czf "$BACKUP_DIR/oics_backup_$TIMESTAMP.tar.gz" \
    "$BACKUP_DIR/db_$TIMESTAMP.sql" \
    "$BACKUP_DIR/media_$TIMESTAMP.tar.gz" \
    "$BACKUP_DIR/config_$TIMESTAMP.tar.gz"

# Cleanup intermediate files
rm -f "$BACKUP_DIR/db_$TIMESTAMP.sql" \
      "$BACKUP_DIR/media_$TIMESTAMP.tar.gz" \
      "$BACKUP_DIR/config_$TIMESTAMP.tar.gz"

# Keep only last 7 backups
echo "🧹 Cleaning up old backups..."
ls -t "$BACKUP_DIR"/oics_backup_*.tar.gz | tail -n +8 | xargs -r rm -f

echo "✅ Backup completed: $BACKUP_DIR/oics_backup_$TIMESTAMP.tar.gz"
echo "📊 Backup size: $(du -h "$BACKUP_DIR/oics_backup_$TIMESTAMP.tar.gz" | cut -f1)"