import hashlib
import os
from datetime import datetime, timedelta
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
import jwt
from pathlib import Path
import mimetypes

class OICSUtils:
    """Utility class for OICS common operations"""
    
    @staticmethod
    def generate_classroom_code():
        """Generate unique classroom code"""
        import random
        import string
        
        while True:
            code = ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
            from oics.apps.classroom.models import Classroom
            if not Classroom.objects.filter(code=code).exists():
                return code
    
    @staticmethod
    def generate_qr_data(classroom_id, lecture_id=None):
        """Generate QR code data for attendance"""
        data = {
            'classroom_id': str(classroom_id),
            'timestamp': int(timezone.now().timestamp()),
            'type': 'lecture' if lecture_id else 'classroom',
        }
        
        if lecture_id:
            data['lecture_id'] = str(lecture_id)
        
        # Sign the data
        token = jwt.encode(
            data,
            settings.SECRET_KEY,
            algorithm='HS256'
        )
        
        return token
    
    @staticmethod
    def verify_qr_token(token):
        """Verify QR token"""
        try:
            data = jwt.decode(
                token,
                settings.SECRET_KEY,
                algorithms=['HS256']
            )
            
            # Check if token is not expired (5 minutes)
            token_time = datetime.fromtimestamp(data['timestamp'])
            if timezone.now() - token_time > timedelta(minutes=5):
                return None
            
            return data
        except:
            return None
    
    @staticmethod
    def get_file_hash(file_path):
        """Get MD5 hash of file"""
        hash_md5 = hashlib.md5()
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(4096), b""):
                hash_md5.update(chunk)
        return hash_md5.hexdigest()
    
    @staticmethod
    def get_file_info(file_path):
        """Get detailed file information"""
        path = Path(file_path)
        
        if not path.exists():
            return None
        
        stat = path.stat()
        
        return {
            'name': path.name,
            'size': stat.st_size,
            'modified': stat.st_mtime,
            'hash': OICSUtils.get_file_hash(file_path),
            'extension': path.suffix[1:].lower() if path.suffix else '',
            'mime_type': mimetypes.guess_type(str(path))[0] or 'application/octet-stream',
        }
    
    @staticmethod
    def format_file_size(bytes_size):
        """Format file size in human readable format"""
        for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
            if bytes_size < 1024.0:
                return f"{bytes_size:.2f} {unit}"
            bytes_size /= 1024.0
        return f"{bytes_size:.2f} PB"
    
    @staticmethod
    def get_system_stats():
        """Get system statistics"""
        import psutil
        
        stats = {
            'cpu': {
                'percent': psutil.cpu_percent(interval=1),
                'count': psutil.cpu_count(),
                'load': psutil.getloadavg(),
            },
            'memory': {
                'total': psutil.virtual_memory().total,
                'available': psutil.virtual_memory().available,
                'percent': psutil.virtual_memory().percent,
                'used': psutil.virtual_memory().used,
            },
            'disk': {
                'total': psutil.disk_usage('/').total,
                'used': psutil.disk_usage('/').used,
                'free': psutil.disk_usage('/').free,
                'percent': psutil.disk_usage('/').percent,
            },
            'network': {
                'bytes_sent': psutil.net_io_counters().bytes_sent,
                'bytes_recv': psutil.net_io_counters().bytes_recv,
            },
        }
        
        return stats

class CacheManager:
    """Cache management utilities"""
    
    @staticmethod
    def get_classroom_cache_key(classroom_id):
        return f'classroom_{classroom_id}_stats'
    
    @staticmethod
    def get_user_cache_key(user_id):
        return f'user_{user_id}_activity'
    
    @staticmethod
    def cache_classroom_stats(classroom_id, stats, timeout=300):
        """Cache classroom statistics"""
        cache_key = CacheManager.get_classroom_cache_key(classroom_id)
        cache.set(cache_key, stats, timeout)
    
    @staticmethod
    def get_classroom_stats(classroom_id):
        """Get cached classroom statistics"""
        cache_key = CacheManager.get_classroom_cache_key(classroom_id)
        return cache.get(cache_key)
    
    @staticmethod
    def invalidate_classroom_cache(classroom_id):
        """Invalidate classroom cache"""
        cache_key = CacheManager.get_classroom_cache_key(classroom_id)
        cache.delete(cache_key)