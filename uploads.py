"""Saving and removing uploaded images."""
import os
import secrets

from flask import current_app, request

IMAGE_SIGNATURES = {
    'jpg': (b'\xff\xd8\xff',),
    'jpeg': (b'\xff\xd8\xff',),
    'png': (b'\x89PNG\r\n\x1a\n',),
    'gif': (b'GIF87a', b'GIF89a'),
    'webp': (b'RIFF',),
}


def store_image(file, folder, prefix):
    """Check that the file really is an image and save it under a generated name."""
    extension = file.filename.rsplit('.', 1)[-1].lower()
    header = file.stream.read(12)
    file.stream.seek(0)
    valid = header.startswith(IMAGE_SIGNATURES.get(extension, ()))
    if extension == 'webp':
        valid = valid and header[8:12] == b'WEBP'
    if not valid:
        raise ValueError('Upload a JPG, PNG, GIF, or WebP image.')
    upload_dir = os.path.join(current_app.static_folder, 'uploads', folder)
    os.makedirs(upload_dir, exist_ok=True)
    filename = f"{prefix}_{secrets.token_hex(8)}.{extension}"
    file.save(os.path.join(upload_dir, filename))
    return f"uploads/{folder}/{filename}"


def save_image(field, folder, prefix):
    """Save the image sent in a form field. Returns None if no file was sent."""
    file = request.files.get(field)
    if not file or not file.filename:
        return None
    return store_image(file, folder, prefix)


def delete_upload(path, folder):
    """Delete a previously uploaded file, only if it really is inside its upload folder."""
    if not path:
        return
    base = os.path.realpath(os.path.join(current_app.static_folder, 'uploads', folder))
    target = os.path.realpath(os.path.join(base, os.path.basename(path)))
    if os.path.dirname(target) == base and os.path.isfile(target):
        os.remove(target)
