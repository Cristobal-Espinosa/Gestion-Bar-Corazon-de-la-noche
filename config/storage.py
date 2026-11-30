import cloudinary.uploader
from cloudinary.utils import cloudinary_url
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible


@deconstructible
class CloudinaryMediaStorage(Storage):
    def _save(self, name, content):
        public_id, _, ext = name.rpartition(".")
        content.seek(0)
        result = cloudinary.uploader.upload(
            content, public_id=public_id, overwrite=True, resource_type="image"
        )
        return f"{result['public_id']}.{result.get('format', ext)}"

    def url(self, name):
        public_id, _, ext = name.rpartition(".")
        return cloudinary_url(public_id, format=ext, secure=True)[0]

    def exists(self, name):
        return False  # permite sobrescribir sin renombrar

    def delete(self, name):
        cloudinary.uploader.destroy(name.rpartition(".")[0])

    def _open(self, name, mode="rb"):
        raise NotImplementedError("Las imágenes se leen por URL")