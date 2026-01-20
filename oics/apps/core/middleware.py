# apps/core/middleware.py
import time
from django.utils.deprecation import MiddlewareMixin
from django.conf import settings
import json

class OfflineTrackingMiddleware(MiddlewareMixin):
    """Middleware for tracking offline system usage"""
    
    def process_request(self, request):
        request.start_time = time.time()
        
        # Track device info for offline systems
        device_info = {
            'user_agent': request.META.get('HTTP_USER_AGENT', ''),
            'ip_address': self.get_client_ip(request),
            'is_mobile': self.is_mobile(request),
            'offline_mode': request.META.get('HTTP_X_OFFLINE_MODE', 'false') == 'true',
        }
        
        request.device_info = device_info
        
        return None
    
    def process_response(self, request, response):
        if hasattr(request, 'start_time'):
            duration = time.time() - request.start_time
            
            # Log slow requests in offline mode
            if duration > 2.0:  # More than 2 seconds
                self.log_slow_request(request, duration)
            
            # Add performance header
            response['X-Response-Time'] = f'{duration:.3f}s'
        
        return response
    
    def get_client_ip(self, request):
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            ip = x_forwarded_for.split(',')[0]
        else:
            ip = request.META.get('REMOTE_ADDR')
        return ip
    
    def is_mobile(self, request):
        user_agent = request.META.get('HTTP_USER_AGENT', '').lower()
        mobile_indicators = ['mobile', 'android', 'iphone', 'ipad']
        return any(indicator in user_agent for indicator in mobile_indicators)
    
    def log_slow_request(self, request, duration):
        import logging
        logger = logging.getLogger('slow_requests')
        
        log_data = {
            'method': request.method,
            'path': request.path,
            'duration': duration,
            'device_info': getattr(request, 'device_info', {}),
            'user': str(request.user) if request.user.is_authenticated else 'anonymous',
        }
        
        logger.warning(f"Slow request detected: {json.dumps(log_data)}")