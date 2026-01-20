#!/bin/bash
set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

echo -e "${BLUE}🚀 OICS Deployment Script${NC}"
echo "================================"

# Check if running as root
if [ "$EUID" -ne 0 ]; then 
    echo -e "${YELLOW}⚠️  Please run as root or with sudo${NC}"
    exit 1
fi

# Configuration
BACKUP_DIR="/var/backups/oics"
LOG_DIR="/var/log/oics"
DEPLOY_DIR="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="$DEPLOY_DIR/.env"

# Load environment variables
if [ -f "$ENV_FILE" ]; then
    source "$ENV_FILE"
    echo -e "${GREEN}✅ Loaded environment variables${NC}"
else
    echo -e "${YELLOW}⚠️  .env file not found, creating from template${NC}"
    cp "$DEPLOY_DIR/.env.example" "$ENV_FILE"
    echo -e "${YELLOW}⚠️  Please edit .env file and run again${NC}"
    exit 1
fi

# Create directories
echo -e "${BLUE}📁 Creating directories...${NC}"
mkdir -p "$BACKUP_DIR" "$LOG_DIR" "$DEPLOY_DIR/media" "$DEPLOY_DIR/static"
chmod -R 755 "$BACKUP_DIR" "$LOG_DIR"
chown -R www-data:www-data "$DEPLOY_DIR/media" "$DEPLOY_DIR/static"

# Backup existing data
echo -e "${BLUE}💾 Backing up existing data...${NC}"
BACKUP_TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
BACKUP_PATH="$BACKUP_DIR/backup_$BACKUP_TIMESTAMP.tar.gz"

if docker-compose ps | grep -q "postgres"; then
    echo "Backing up database..."
    docker-compose exec -T postgres pg_dump -U "$DB_USER" "$DB_NAME" > "$BACKUP_DIR/db_$BACKUP_TIMESTAMP.sql"
fi

tar -czf "$BACKUP_PATH" \
    --exclude="__pycache__" \
    --exclude="*.pyc" \
    --exclude="node_modules" \
    "$DEPLOY_DIR/media" \
    "$DEPLOY_DIR/static" \
    "$DEPLOY_DIR/.env" \
    "$BACKUP_DIR/db_$BACKUP_TIMESTAMP.sql" 2>/dev/null || true

echo -e "${GREEN}✅ Backup created: $BACKUP_PATH${NC}"

# Stop existing services
echo -e "${BLUE}🛑 Stopping existing services...${NC}"
docker-compose down --remove-orphans

# Pull latest images
echo -e "${BLUE}⬇️  Pulling latest images...${NC}"
docker-compose pull

# Build images
echo -e "${BLUE}🔨 Building images...${NC}"
docker-compose build --no-cache

# Start services
echo -e "${BLUE}🚀 Starting services...${NC}"
docker-compose up -d

# Wait for services to be ready
echo -e "${BLUE}⏳ Waiting for services to be ready...${NC}"
sleep 30

# Run database migrations
echo -e "${BLUE}🗄️  Running database migrations...${NC}"
docker-compose exec backend python manage.py migrate --noinput

# Collect static files
echo -e "${BLUE}📁 Collecting static files...${NC}"
docker-compose exec backend python manage.py collectstatic --noinput

# Create cache table
echo -e "${BLUE}💾 Creating cache table...${NC}"
docker-compose exec backend python manage.py createcachetable

# Create superuser if not exists
echo -e "${BLUE}👑 Creating superuser...${NC}"
docker-compose exec backend python manage.py shell << EOF
from django.contrib.auth import get_user_model
User = get_user_model()
if not User.objects.filter(username='admin').exists():
    User.objects.create_superuser(
        username='admin',
        email='admin@oics.local',
        password='$DB_PASSWORD'
    )
    print('✅ Superuser created')
else:
    print('✅ Superuser already exists')
EOF

# Set up default classroom
echo -e "${BLUE}🏫 Setting up default classroom...${NC}"
docker-compose exec backend python manage.py shell << EOF
from apps.classroom.models import Classroom
from apps.users.models import User

teacher = User.objects.filter(user_type='teacher').first()
if teacher and not Classroom.objects.exists():
    Classroom.objects.create(
        code='DEFAULT101',
        name='Default Classroom',
        teacher=teacher,
        description='Welcome to your first classroom!'
    )
    print('✅ Default classroom created')
EOF

# Set permissions
echo -e "${BLUE}🔒 Setting permissions...${NC}"
chmod -R 755 "$DEPLOY_DIR"
chown -R www-data:www-data "$DEPLOY_DIR/media" "$DEPLOY_DIR/static"

# Generate SSL certificates if not exists
echo -e "${BLUE}🔐 Generating SSL certificates...${NC}"
if [ ! -f "$DEPLOY_DIR/nginx/ssl/server.crt" ]; then
    mkdir -p "$DEPLOY_DIR/nginx/ssl"
    openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
        -keyout "$DEPLOY_DIR/nginx/ssl/server.key" \
        -out "$DEPLOY_DIR/nginx/ssl/server.crt" \
        -subj "/C=US/ST=State/L=City/O=School/CN=oics.local"
    echo -e "${GREEN}✅ SSL certificates generated${NC}"
fi

# Create nginx password file for admin
echo -e "${BLUE}🔑 Creating admin password...${NC}"
if [ ! -f "$DEPLOY_DIR/nginx/.htpasswd" ]; then
    echo "admin:\$(openssl passwd -crypt $DB_PASSWORD)" > "$DEPLOY_DIR/nginx/.htpasswd"
    echo -e "${GREEN}✅ Admin password file created${NC}"
fi

# Restart nginx
echo -e "${BLUE}🔄 Restarting nginx...${NC}"
docker-compose restart nginx

# Health check
echo -e "${BLUE}🏥 Running health check...${NC}"
sleep 10
if curl -f http://localhost/api/health/ > /dev/null 2>&1; then
    echo -e "${GREEN}✅ Health check passed${NC}"
else
    echo -e "${RED}❌ Health check failed${NC}"
    echo "Checking service status..."
    docker-compose ps
    exit 1
fi

# Print deployment info
echo ""
echo -e "${GREEN}🎉 Deployment complete!${NC}"
echo "=================================="
echo -e "${BLUE}📊 Service Status:${NC}"
docker-compose ps
echo ""
echo -e "${BLUE}🔗 Access URLs:${NC}"
echo "   Admin Panel:    https://$(hostname -I | awk '{print $1}')/admin"
echo "   API:            https://$(hostname -I | awk '{print $1}')/api/v1/"
echo "   API Docs:       https://$(hostname -I | awk '{print $1}')/api/docs/"
echo "   Health Check:   https://$(hostname -I | awk '{print $1}')/api/health/"
echo ""
echo -e "${BLUE}🔧 Default Credentials:${NC}"
echo "   Username: admin"
echo "   Password: $DB_PASSWORD"
echo ""
echo -e "${YELLOW}⚠️  IMPORTANT: Change default password immediately!${NC}"
echo ""
echo -e "${BLUE}📋 Next Steps:${NC}"
echo "   1. Configure Wi-Fi hotspot"
echo "   2. Set static IP on teacher laptop"
echo "   3. Connect student devices to OICS-Classroom Wi-Fi"
echo "   4. Access system via teacher's IP address"
echo ""
echo -e "${GREEN}✅ OICS is ready for classroom use!${NC}"