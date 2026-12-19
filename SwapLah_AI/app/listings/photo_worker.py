"""Runs inside the disposable Daytona sandbox."""
import io
import sys
from PIL import Image, ImageOps

def clean(source, destination):
    with Image.open(source, formats=['JPEG', 'PNG', 'WEBP']) as photo:
        if photo.width * photo.height > 24000000 or getattr(photo, 'is_animated', False):
            raise ValueError('Unsupported size or animation')
        photo.thumbnail((1280, 1280))
        pixels = ImageOps.exif_transpose(photo).convert('RGBA')
        canvas = Image.new('RGB', pixels.size, 'white')
        canvas.paste(pixels, mask=pixels.getchannel('A'))
        canvas.save(destination, 'JPEG', quality=87)

if __name__ == '__main__':
    try:
        if '--stdio' in sys.argv:
            out = io.BytesIO()
            clean(io.BytesIO(sys.stdin.buffer.read()), out)
            sys.stdout.buffer.write(out.getvalue())
        else:
            clean('/tmp/input.bin', '/tmp/output.jpg')
    except (ValueError, OSError, SyntaxError, Image.DecompressionBombError):
        sys.exit(42)
