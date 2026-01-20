from rest_framework.views import exception_handler
from rest_framework.response import Response
from rest_framework import status
from django.core.exceptions import ValidationError
import logging

logger = logging.getLogger(__name__)

class OICSException(Exception):
    """Base exception for OICS"""
    def __init__(self, message, code=None, status_code=400):
        self.message = message
        self.code = code
        self.status_code = status_code
        super().__init__(self.message)

class OfflineModeRequired(OICSException):
    """Raised when internet connection is detected but system should be offline"""
    def __init__(self, message="System must run in offline mode"):
        super().__init__(message, code='offline_mode_required', status_code=403)

class ClassroomFullException(OICSException):
    """Raised when classroom reaches maximum capacity"""
    def __init__(self, message="Classroom is full"):
        super().__init__(message, code='classroom_full', status_code=400)

class MediaProcessingException(OICSException):
    """Raised when media processing fails"""
    def __init__(self, message="Media processing failed"):
        super().__init__(message, code='media_processing_error', status_code=500)

class InvalidQRCodeException(OICSException):
    """Raised when QR code is invalid"""
    def __init__(self, message="Invalid QR code"):
        super().__init__(message, code='invalid_qr_code', status_code=400)

def custom_exception_handler(exc, context):
    """Custom exception handler for DRF"""
    
    # Call REST framework's default exception handler first
    response = exception_handler(exc, context)
    
    if response is not None:
        # Add custom error format
        response.data = {
            'error': {
                'code': getattr(exc, 'code', 'unknown_error'),
                'message': str(exc.detail if hasattr(exc, 'detail') else exc),
                'details': exc.get_full_details() if hasattr(exc, 'get_full_details') else {},
            }
        }
    else:
        # Handle non-DRF exceptions
        if isinstance(exc, OICSException):
            response = Response(
                {
                    'error': {
                        'code': exc.code,
                        'message': exc.message,
                    }
                },
                status=exc.status_code
            )
        elif isinstance(exc, ValidationError):
            response = Response(
                {
                    'error': {
                        'code': 'validation_error',
                        'message': 'Validation error',
                        'details': exc.message_dict if hasattr(exc, 'message_dict') else str(exc),
                    }
                },
                status=status.HTTP_400_BAD_REQUEST
            )
        else:
            # Log unexpected errors
            logger.error(f"Unhandled exception: {exc}", exc_info=True)
            
            response = Response(
                {
                    'error': {
                        'code': 'internal_server_error',
                        'message': 'An unexpected error occurred',
                    }
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
    
    return response