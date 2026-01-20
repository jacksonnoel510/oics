# Minimal health check
from rest_framework.views import APIView
from rest_framework.response import Response
from django.db import connection
from django.conf import settings
from datetime import datetime

class SimpleHealthCheckView(APIView):
    permission_classes = []
    
    def get(self, request):
        try:
            # Check database
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
            
            return Response({
                'status': 'healthy',
                'timestamp': datetime.now().isoformat(),
                'database': 'connected',
                'service': 'OICS API',
            })
        except Exception as e:
            return Response({
                'status': 'unhealthy',
                'timestamp': datetime.now().isoformat(),
                'error': str(e),
            }, status=503)