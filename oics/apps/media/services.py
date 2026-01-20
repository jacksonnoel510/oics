import os
import subprocess
import mimetypes
from pathlib import Path
from django.conf import settings
from django.core.files.storage import default_storage
from django.utils import timezone
import logging
from PIL import Image
import ffmpeg
import magic

logger = logging.getLogger(__name__)

class MediaProcessor:
    """Process and transform media files"""
    
    @staticmethod
    def get_file_info(file_path):
        """Get detailed file information"""
        path = Path(file_path)
        
        if not path.exists():
            return None
        
        info = {
            'path': str(path),
            'name': path.name,
            'size': path.stat().st_size,
            'modified': path.stat().st_mtime,
            'extension': path.suffix.lower().lstrip('.'),
        }
        
        # Get MIME type
        mime = magic.Magic(mime=True)
        info['mime_type'] = mime.from_file(str(path))
        
        # Get dimensions for images/videos
        if info['mime_type'].startswith('image/'):
            try:
                with Image.open(path) as img:
                    info['dimensions'] = {
                        'width': img.width,
                        'height': img.height,
                        'format': img.format
                    }
            except Exception as e:
                logger.error(f"Error getting image dimensions: {e}")
        
        elif info['mime_type'].startswith('video/'):
            try:
                probe = ffmpeg.probe(str(path))
                video_stream = next((s for s in probe['streams'] if s['codec_type'] == 'video'), None)
                
                if video_stream:
                    info['dimensions'] = {
                        'width': int(video_stream.get('width', 0)),
                        'height': int(video_stream.get('height', 0))
                    }
                    
                    # Get duration
                    duration = float(probe.get('format', {}).get('duration', 0))
                    info['duration'] = int(duration)
                    
                    # Get video codec
                    info['codec'] = video_stream.get('codec_name')
                    
                    # Get bitrate
                    info['bitrate'] = int(probe.get('format', {}).get('bit_rate', 0))
            except Exception as e:
                logger.error(f"Error getting video info: {e}")
        
        elif info['mime_type'].startswith('audio/'):
            try:
                probe = ffmpeg.probe(str(path))
                
                # Get duration
                duration = float(probe.get('format', {}).get('duration', 0))
                info['duration'] = int(duration)
                
                # Get audio info
                audio_stream = next((s for s in probe['streams'] if s['codec_type'] == 'audio'), None)
                if audio_stream:
                    info['sample_rate'] = audio_stream.get('sample_rate')
                    info['channels'] = audio_stream.get('channels')
                    info['codec'] = audio_stream.get('codec_name')
            except Exception as e:
                logger.error(f"Error getting audio info: {e}")
        
        return info
    
    @staticmethod
    def generate_thumbnail(input_path, output_path, size=(256, 256), quality=85, time_offset=0):
        """Generate thumbnail for media file"""
        try:
            input_path = str(input_path)
            output_path = str(output_path)
            
            # Ensure output directory exists
            output_dir = Path(output_path).parent
            output_dir.mkdir(parents=True, exist_ok=True)
            
            mime_type = magic.Magic(mime=True).from_file(input_path)
            
            if mime_type.startswith('image/'):
                # Generate thumbnail from image
                with Image.open(input_path) as img:
                    # Maintain aspect ratio
                    img.thumbnail(size, Image.Resampling.LANCZOS)
                    
                    # Convert to RGB if necessary
                    if img.mode in ('RGBA', 'LA'):
                        background = Image.new('RGB', img.size, (255, 255, 255))
                        background.paste(img, mask=img.split()[-1] if img.mode == 'RGBA' else None)
                        img = background
                    
                    img.save(output_path, 'JPEG', quality=quality)
                    return True
            
            elif mime_type.startswith('video/'):
                # Generate thumbnail from video at specific time
                (
                    ffmpeg
                    .input(input_path, ss=time_offset)
                    .filter('scale', size[0], -1)
                    .output(output_path, vframes=1)
                    .overwrite_output()
                    .run(quiet=True)
                )
                return True
            
            elif mime_type.startswith('audio/'):
                # Generate waveform image for audio
                # This requires more complex processing
                waveform_path = output_path.replace('.jpg', '_waveform.png')
                
                # Generate waveform using ffmpeg
                (
                    ffmpeg
                    .input(input_path)
                    .filter('showwavespic', s=f'{size[0]}x{size[1]}')
                    .output(waveform_path)
                    .overwrite_output()
                    .run(quiet=True)
                )
                
                # Convert to JPEG
                with Image.open(waveform_path) as img:
                    img.convert('RGB').save(output_path, 'JPEG', quality=quality)
                
                # Cleanup waveform file
                if os.path.exists(waveform_path):
                    os.remove(waveform_path)
                
                return True
            
            return False
            
        except Exception as e:
            logger.error(f"Error generating thumbnail: {e}")
            return False
    
    @staticmethod
    def transcode_video(input_path, output_path, quality='medium', format='mp4'):
        """Transcode video to different quality/format"""
        try:
            # Quality settings
            quality_settings = {
                'low': {
                    'video_bitrate': '500k',
                    'audio_bitrate': '64k',
                    'resolution': '640x360'
                },
                'medium': {
                    'video_bitrate': '1000k',
                    'audio_bitrate': '128k',
                    'resolution': '854x480'
                },
                'high': {
                    'video_bitrate': '2500k',
                    'audio_bitrate': '192k',
                    'resolution': '1280x720'
                },
                'hd': {
                    'video_bitrate': '5000k',
                    'audio_bitrate': '256k',
                    'resolution': '1920x1080'
                }
            }
            
            settings = quality_settings.get(quality, quality_settings['medium'])
            
            # Ensure output directory exists
            output_dir = Path(output_path).parent
            output_dir.mkdir(parents=True, exist_ok=True)
            
            # Transcode video
            (
                ffmpeg
                .input(str(input_path))
                .output(
                    str(output_path),
                    **{
                        'c:v': 'libx264',
                        'b:v': settings['video_bitrate'],
                        's': settings['resolution'],
                        'c:a': 'aac',
                        'b:a': settings['audio_bitrate'],
                        'preset': 'medium',
                        'crf': '23'
                    }
                )
                .overwrite_output()
                .run(quiet=True)
            )
            
            return True
            
        except Exception as e:
            logger.error(f"Error transcoding video: {e}")
            return False
    
    @staticmethod
    def extract_audio(input_path, output_path, format='mp3'):
        """Extract audio from video file"""
        try:
            output_dir = Path(output_path).parent
            output_dir.mkdir(parents=True, exist_ok=True)
            
            (
                ffmpeg
                .input(str(input_path))
                .output(
                    str(output_path),
                    **{
                        'c:a': 'libmp3lame' if format == 'mp3' else 'aac',
                        'b:a': '192k',
                        'vn': None  # No video
                    }
                )
                .overwrite_output()
                .run(quiet=True)
            )
            
            return True
            
        except Exception as e:
            logger.error(f"Error extracting audio: {e}")
            return False
    
    @staticmethod
    def compress_image(input_path, output_path, quality=85, max_size=None):
        """Compress image file"""
        try:
            with Image.open(input_path) as img:
                # Convert to RGB if necessary
                if img.mode in ('RGBA', 'LA'):
                    background = Image.new('RGB', img.size, (255, 255, 255))
                    background.paste(img, mask=img.split()[-1] if img.mode == 'RGBA' else None)
                    img = background
                
                # Resize if max_size specified
                if max_size:
                    img.thumbnail(max_size, Image.Resampling.LANCZOS)
                
                # Save with compression
                img.save(output_path, 'JPEG', quality=quality, optimize=True)
                
                return True
                
        except Exception as e:
            logger.error(f"Error compressing image: {e}")
            return False
    
    @staticmethod
    def merge_video_segments(segments, output_path):
        """Merge multiple video segments into one"""
        try:
            # Create concat file for ffmpeg
            concat_file = Path(output_path).parent / 'concat.txt'
            
            with open(concat_file, 'w') as f:
                for segment in segments:
                    f.write(f"file '{segment}'\n")
            
            # Merge segments
            (
                ffmpeg
                .input(str(concat_file), format='concat', safe=0)
                .output(str(output_path), c='copy')
                .overwrite_output()
                .run(quiet=True)
            )
            
            # Cleanup concat file
            concat_file.unlink()
            
            return True
            
        except Exception as e:
            logger.error(f"Error merging video segments: {e}")
            return False
    
    @staticmethod
    def calculate_storage_usage(user_id):
        """Calculate storage usage for user"""
        from .models import MediaFile
        from django.db.models import Sum
        
        total_size = MediaFile.objects.filter(
            uploaded_by_id=user_id,
            is_active=True
        ).aggregate(
            total_size=Sum('file_size')
        )['total_size'] or 0
        
        return total_size

class ChunkedUploader:
    """Handle chunked file uploads"""
    
    def __init__(self, user, file_name, total_chunks):
        self.user = user
        self.file_name = file_name
        self.total_chunks = total_chunks
        self.chunk_dir = Path(settings.MEDIA_ROOT) / 'chunks' / str(user.id) / file_name
        self.chunk_dir.mkdir(parents=True, exist_ok=True)
    
    def save_chunk(self, chunk_number, chunk_data):
        """Save a chunk of the file"""
        chunk_path = self.chunk_dir / f'chunk_{chunk_number:04d}'
        
        with open(chunk_path, 'wb') as f:
            for chunk in chunk_data.chunks():
                f.write(chunk)
        
        # Check if all chunks are uploaded
        uploaded_chunks = len(list(self.chunk_dir.glob('chunk_*')))
        
        if uploaded_chunks == self.total_chunks:
            return self.merge_chunks()
        
        return None
    
    def merge_chunks(self):
        """Merge all chunks into final file"""
        from django.utils.text import get_valid_filename
        import shutil
        
        # Generate unique filename
        valid_name = get_valid_filename(self.file_name)
        timestamp = timezone.now().strftime('%Y%m%d_%H%M%S')
        final_name = f"{timestamp}_{valid_name}"
        
        final_path = Path(settings.MEDIA_ROOT) / 'uploads' / str(self.user.id) / final_name
        final_path.parent.mkdir(parents=True, exist_ok=True)
        
        # Merge chunks
        with open(final_path, 'wb') as output_file:
            for i in range(1, self.total_chunks + 1):
                chunk_path = self.chunk_dir / f'chunk_{i:04d}'
                with open(chunk_path, 'rb') as chunk_file:
                    output_file.write(chunk_file.read())
        
        # Cleanup chunks
        shutil.rmtree(self.chunk_dir)
        
        return final_path
    
    def cleanup(self):
        """Cleanup incomplete upload"""
        import shutil
        if self.chunk_dir.exists():
            shutil.rmtree(self.chunk_dir)